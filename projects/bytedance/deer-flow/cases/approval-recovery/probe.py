"""Run one phase in an isolated process. Launch through run.py."""
import pathlib, sys, os, json, pytest, time
from types import SimpleNamespace
import test_hitl_approval_api as h
root = pathlib.Path(sys.argv[1]).resolve()
mode = sys.argv[2]
first = not (root / 'state').exists()
root.mkdir(exist_ok=True)
mp = pytest.MonkeyPatch()
home = root / 'deer-flow-home'
if first:
    h.isolated_deer_flow_home.__wrapped__(root, mp)
else:
    for k, v in dict(DEER_FLOW_HOME=home, DEER_FLOW_CONFIG_PATH=root / 'config.yaml', DEER_FLOW_EXTENSIONS_CONFIG_PATH=root / 'extensions_config.json', OPENAI_API_KEY='offline', OPENAI_API_BASE='https://example.invalid').items():
        mp.setenv(k, str(v))
app = h.isolated_app.__wrapped__(SimpleNamespace(param='delta' if first and 'delta' in root.name else 'full'), home, mp)
h._enable_approval()
from deerflow.sandbox.local.local_sandbox import LocalSandbox
from deerflow.sandbox.tools import ls_tool
from deerflow.config.tool_config import ToolConfig
cfg = h.get_app_config()
cfg.tools.append(ToolConfig(name='ls', use='deerflow.sandbox.tools:ls_tool', group='file:read'))
cfg.hitl_approval.allow_tools = ['ls']
single = root.name.endswith('-single')
if single:
    cfg.hitl_approval.enabled = False
orig = LocalSandbox.write_file
lsorig = ls_tool.func

def ls(*a, **kw):
    name = kw.get('description', str(a[-1])[-1:])
    mark('start ' + name)
    time.sleep(dict(A=0.35, B=0.2, D=0.05).get(name, 0.1))
    r = lsorig(*a, **kw)
    mark('end ' + name)
    return r
mp.setattr(ls_tool, 'func', ls)

def snap(label):
    import sqlite3
    d = sqlite3.connect(home / 'db/deerflow.db')
    mark(label + ' ' + str(d.execute('select status,stop_reason from runs order by created_at').fetchall()) + ' approvals ' + str(d.execute('select kind,status,decision from tool_approvals').fetchall()))
    mark(str(d.execute('select substr(checkpoint_id,-5), group_concat(channel) from writes group by checkpoint_id order by checkpoint_id desc limit 3').fetchall()))
    d.close()

def mark(text):
    with (root / 'events').open('a') as f:
        print(text, file=f, flush=True)
        os.fsync(f.fileno())

def wrapped(*a, **kw):
    if not str(a[1] if len(a) > 1 else kw['path']).endswith('hitl-test-1.txt'):
        return orig(*a, **kw)
    if mode == 'single':
        time.sleep(1)
        (root / 'resuming').touch()
    mark('enter C')
    snap('executing')
    if mode == 'before':
        stop()
    result = orig(*a, **kw)
    path = next(home.rglob('hitl-test-1.txt'))
    with path.open('rb') as f:
        os.fsync(f.fileno())
    mark('written ' + str(path.stat().st_size))
    if mode == 'after':
        stop()
    return result
mp.setattr(LocalSandbox, 'write_file', wrapped)
gen = h._StateAwareModel._generate

def generate(*a, **kw):
    mark('model sees ' + str([(m.tool_call_id, m.status, str(m.content)[:115]) for m in a[1] if isinstance(m, h.ToolMessage)]))
    if mode == 'next' and any((isinstance(m, h.ToolMessage) for m in a[1])):
        time.sleep(0.4)
        snap('inModel2')
        stop()
    if not first:
        mark('model read only')
        return h.ChatResult(generations=[h.ChatGeneration(message=h.AIMessage(content='status'))])
    result = gen(*a, **kw)
    msg = result.generations[0].message
    if msg.tool_calls:
        msg.tool_calls[0]['args']['append'] = True
        msg.tool_calls = [msg.tool_calls[0] if v == 'C' else dict(name='ls', args=dict(path='/mnt/user-data/workspace', description=v), id=v, type='tool_call') for v in 'ABCD']
    if single and msg.tool_calls:
        msg.tool_calls = [msg.tool_calls[2]]
    mark('model ' + str(len(msg.tool_calls)))
    return result
mp.setattr(h._StateAwareModel, '_generate', generate)
import asyncio, threading, sqlite3
from deerflow.runtime import RunManager
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from deerflow.approvals.middleware import ToolApprovalMiddleware

def emit(event, **data):
    with (root / 'rows').open('a') as f:
        print(json.dumps(dict(event=event, **data)), file=f, flush=True)

def db(label):
    d = sqlite3.connect(home / 'db/deerflow.db')
    cp = d.execute('select checkpoint_id from checkpoints order by checkpoint_id desc limit 1').fetchone()[0]
    rows = d.execute("select checkpoint_id,channel from writes where task_id in (select task_id from writes where channel='__interrupt__') order by rowid").fetchall()
    if single:
        rows = d.execute("select checkpoint_id,channel from writes where channel='messages' and checkpoint_id=?", (cp,)).fetchall()
    info = dict(runs=[i[0] + ('/' + i[1] if i[1] else '') for i in d.execute('select status,stop_reason from runs order by created_at')], C=[i[0] for i in d.execute("select decision from tool_approvals where decision!='allow'")], writes=[i[1] for i in rows], head='pause' if rows and rows[0][0] == cp else 'advanced', bytes=sum((p.stat().st_size for p in home.rglob('hitl-test-1.txt'))))
    d.close()
    emit(label, **info)

def stop():
    db('crash')
    os._exit(77)
hold = threading.Event()
release = threading.Event()
status = RunManager.set_status_if_not_cancelled

async def wait_status(self, run_id, status_value, *a, **kw):
    if status_value.value == 'waiting_for_input' and (not hold.is_set()):
        hold.set()
        await asyncio.wait_for(asyncio.to_thread(release.wait, 12), 15)
    return await status(self, run_id, status_value, *a, **kw)
answer = RunManager.mark_approval_answered

async def consume(*args, **kw):
    if mode == 'admit':
        stop()
    value = await answer(*args, **kw)
    if mode == 'consume' and value:
        stop()
    return value
decide = ToolApprovalMiddleware._decide

async def before_decision(self, request, plan):
    if plan['tool_call_id'] == 'call_hitl_1' and (root / 'state').exists():
        stop()
    return await decide(self, request, plan)
put = AsyncSqliteSaver.aput
writes = AsyncSqliteSaver.aput_writes

async def after_writes(self, config, items, *args, **kwargs):
    items = list(items)
    result = await writes(self, config, items, *args, **kwargs)
    if single and (root / 'resuming').exists() and any((k == 'messages' and 'call_hitl_1' in str(v) for k, v in items)) or any((k == '__resume__' for k, v in items)):
        stop()
    return result

async def checkpoint(self, config, *a, **kw):
    if (root / 'resuming').exists() and mode in ('single', 'writes'):
        await asyncio.sleep(8)
    result = await put(self, config, *a, **kw)
    if (root / 'resuming').exists() and mode == 'advance':
        stop()
    return result
if mode in ('early', 'live'):
    mp.setattr(RunManager, 'set_status_if_not_cancelled', wait_status)
if mode in ('admit', 'consume'):
    mp.setattr(RunManager, 'mark_approval_answered', consume)
if mode == 'worker':
    mp.setattr(ToolApprovalMiddleware, '_decide', before_decision)
if mode in ('writes', 'advance', 'natural', 'single'):
    if mode != 'advance':
        mp.setattr(AsyncSqliteSaver, 'aput_writes', after_writes)
    mp.setattr(AsyncSqliteSaver, 'aput', checkpoint)
with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(app) as c:

    def msg(text):
        return h._run(c, csrf, tid, h._run_body(input={'messages': [{'role': 'user', 'content': text}]}))

    def inspect(label):
        res = c.get(f'/api/threads/{tid}')
        s = res.json()
        data = [('C' if m['tool_call_id'] == 'call_hitl_1' else m['tool_call_id']) + ':' + str(m.get('status')) for m in s.get('values', {}).get('messages', []) if m['type'] == 'tool']
        emit(label, http=res.status_code, thread=s.get('status'), pending=bool(s.get('interrupts')), tools=data)
        return bool(s.get('interrupts'))

    def act(action, wait=True):
        a = msg('check status only') if action == 'new' else h._resume(c, csrf, tid, action, request_id=req)
        detail = a.json().get('detail') or {}
        if isinstance(detail, str):
            mark('HTTP error ' + detail[:180])
        emit('action', action=action, http=a.status_code, code=detail.get('code') if isinstance(detail, dict) else None)
        if wait and a.status_code == 200:
            emit('terminal', status=h._wait_run_terminal(c, tid, a.json()['run_id'])['status'])
        return a.status_code
    if first:
        csrf = h._register_user(c)
        tid = h._create_thread(c, csrf)
        if mode == 'single':
            (root / 'state').write_text(json.dumps([dict(c.cookies), csrf, tid, None]))
        rid = msg('write').json()['run_id']
        if mode == 'single':
            h._wait_run_terminal(c, tid, rid)
            raise AssertionError('missed crash point')
        if mode in ('early', 'live'):
            assert hold.wait(20)
        else:
            assert h._wait_run_status(c, tid, rid, 'waiting_for_input')['status'] == 'waiting_for_input'
        req = h._approval_request_id(c, tid, 'call_hitl_1')
        (root / 'state').write_text(json.dumps([dict(c.cookies), csrf, tid, req]))
        inspect('visible')
        db('initial')
        if mode in ('early', 'pause'):
            stop()
        if mode == 'live':
            try:
                code = act('approve', False)
            finally:
                release.set()
            h._wait_run_status(c, tid, rid, 'waiting_for_input')
            db('released')
            if code != 200 and inspect('recheck'):
                act('approve')
        else:
            (root / 'resuming').touch()
            act('reject' if mode == 'reject' else 'approve')
    else:
        cookies, csrf, tid, req = json.loads((root / 'state').read_text())
        c.cookies.update(cookies)
        db('restarted')
        pending = inspect('beforeAction')
        if pending:
            if mode != 'direct':
                act('new')
            if mode == 'direct' or act('approve') != 200:
                act('reject')
                inspect('cleared')
                db('clearedDB')
                act('new')
        else:
            act('new')
    inspect('final')
    db('finalDB')
