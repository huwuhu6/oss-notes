"""Run one phase in an isolated process. Launch through run.sh."""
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
case = root.name.split('-')[-1]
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

def mark(text):
    with (root / 'events').open('a') as f:
        print(text, file=f, flush=True)
        os.fsync(f.fileno())

def wrapped(*a, **kw):
    if not str(a[1] if len(a) > 1 else kw['path']).endswith('hitl-test-1.txt'):
        return orig(*a, **kw)
    time.sleep(1)
    if case=='partial' and first:
        time.sleep(30)  # keep C from touching the file until the test kills the process
    mark('enter C')
    result = orig(*a, **kw)
    path = next(home.rglob('hitl-test-1.txt'))
    with path.open('rb') as f:
        os.fsync(f.fileno())
    mark('written ' + str(path.stat().st_size))

    return result
mp.setattr(LocalSandbox, 'write_file', wrapped)
gen = h._StateAwareModel._generate

def generate(*a, **kw):
    mark('model sees ' + str([(m.tool_call_id, m.status, str(m.content)[:115]) for m in a[1] if isinstance(m, h.ToolMessage)]))
    if not first:
        mark('model read only')
        return h.ChatResult(generations=[h.ChatGeneration(message=h.AIMessage(content='status'))])
    result = gen(*a, **kw)
    msg = result.generations[0].message
    if msg.tool_calls:
        msg.tool_calls[0]['args']['append'] = True
        msg.tool_calls = [msg.tool_calls[0] if v == 'C' else dict(name='ls', args=dict(path='/mnt/user-data/workspace', description=v), id=v, type='tool_call') for v in 'ABCD']

    mark('model ' + str(len(msg.tool_calls)))
    return result
mp.setattr(h._StateAwareModel, '_generate', generate)
import asyncio, threading, sqlite3
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
def emit(event, **data):
    print(json.dumps(dict(event=event,**data)),flush=True)
def counts():
    with sqlite3.connect(home/'db/deerflow.db') as db:
        return db.execute("select count(*) from writes where channel='messages' and checkpoint_id=(select max(checkpoint_id) from checkpoints)").fetchone()[0]
def crash(reason):
    emit('crash',reason=reason,head_messages=counts())
    os._exit(77)
put=AsyncSqliteSaver.aput
writes=AsyncSqliteSaver.aput_writes
tool_step=False
async def checkpoint(self,config,cp,*a,**kw):
    global tool_step
    if tool_step and case=='complete':
        await asyncio.sleep(15)
    result=await put(self,config,cp,*a,**kw)
    if tool_step and case=='advance':crash('next checkpoint')
    tasks=cp.get('channel_values',{}).get('__pregel_tasks',[])
    if len(tasks)==4:
        tool_step=True
    return result
async def after_writes(self,config,items,*a,**kw):
    items=list(items)
    result=await writes(self,config,items,*a,**kw)
    if case!='advance' and any(k=='messages' for k,v in items):
        if counts()==(3 if case=='partial' else 4):crash('pending writes')
    return result
if first:
    mp.setattr(AsyncSqliteSaver,'aput_writes',after_writes)
    mp.setattr(AsyncSqliteSaver,'aput',checkpoint)
with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(app) as c:

    def msg(text):
        return h._run(c, csrf, tid, h._run_body(input={'messages': [{'role': 'user', 'content': text}]}))

    def inspect(label):
        res = c.get(f'/api/threads/{tid}')
        s = res.json()
        data = [('C' if m['tool_call_id'] == 'call_hitl_1' else m['tool_call_id']) + ':' + str(m.get('status')) for m in s.get('values', {}).get('messages', []) if m['type'] == 'tool']
        emit(label, http=res.status_code, thread=s.get('status'), pending=bool(s.get('interrupts')), tools=data)
        return bool(s.get('interrupts'))

    if first:
        csrf=h._register_user(c)
        tid=h._create_thread(c,csrf)
        (root/'state').write_text(json.dumps([dict(c.cookies),csrf,tid]))
        rid=msg('write').json()['run_id']
        h._wait_run_terminal(c,tid,rid,timeout=40)
        raise RuntimeError('missed crash point')
    else:
        cookies,csrf,tid=json.loads((root/'state').read_text())
        c.cookies.update(cookies)
        assert not inspect('before')
        for i in range(1,4):
            response=msg('status only '+str(i))
            assert response.status_code==200
            assert h._wait_run_terminal(c,tid,response.json()['run_id'])['status']=='success'
            inspect('followup'+str(i))
        import ast
        lines=(root/'events').read_text().splitlines()
        for line in lines:
            if line.startswith('model sees '):
                emit('model',tools=[(i,s,m if s=='error' else '') for i,s,m in ast.literal_eval(line[11:])])
        emit('totals',starts=[l for l in lines if l.startswith(('start ','enter '))], file_bytes=sum(p.stat().st_size for p in home.rglob('hitl-test-1.txt')))
