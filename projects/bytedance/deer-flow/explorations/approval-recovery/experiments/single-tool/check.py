import pathlib,sys,os,json,pytest,time
from types import SimpleNamespace
import test_hitl_approval_api as h
root=pathlib.Path(sys.argv[1]).resolve()
mode=sys.argv[2]
first=not (root/'state').exists()
root.mkdir(exist_ok=True)
mp=pytest.MonkeyPatch()
home=root/'deer-flow-home'
if first: h.isolated_deer_flow_home.__wrapped__(root,mp)
else:
    for k,v in dict(DEER_FLOW_HOME=home,DEER_FLOW_CONFIG_PATH=root/'config.yaml',DEER_FLOW_EXTENSIONS_CONFIG_PATH=root/'extensions_config.json',OPENAI_API_KEY='offline',OPENAI_API_BASE='https://example.invalid').items():mp.setenv(k,str(v))
if first and os.getenv("P1_DB"):
    cfg = root / "config.yaml"
    raw = cfg.read_text()
    changed = raw.replace("run_events:\n  backend: memory", "run_events:\n  backend: db")
    assert changed != raw
    cfg.write_text(changed)
app=h.isolated_app.__wrapped__(SimpleNamespace(param='delta' if first and 'delta' in root.name else 'full'),home,mp)
h._enable_approval()
from deerflow.sandbox.tools import write_file_tool
orig=write_file_tool.func
def mark(text):
    with (root/'events').open('a') as f:
        print(text,file=f,flush=True); os.fsync(f.fileno())
# Optional P1 observations. Log only decisions and fixed message categories.
if os.environ.get('P1_TRACE'):
    from deerflow.approvals.runtime import ApprovalRuntime
    record = ApprovalRuntime.record_decision
    async def observed(self, plan, decision, **kwargs):
        old = await self.store.get(plan["request_id"], scope=self.scope)
        result = await record(self, plan, decision, **kwargs)
        mark(f"decision {old and old['decision']} -> {decision}")
        if mode == "cleanup" and decision == "reject":
            os._exit(73)
        return result
    mp.setattr(ApprovalRuntime, "record_decision", observed)
def wrapped(*a,**kw):
    mark("enter")
    if mode=='before':os._exit(71)
    result=orig(*a,**kw)
    path=next(home.rglob("hitl-test-1.txt"))
    with path.open('rb') as f: os.fsync(f.fileno())
    mark("written "+str(path.stat().st_size))
    if mode=='after':os._exit(72)
    return result
mp.setattr(write_file_tool,'func',wrapped)
gen=h._StateAwareModel._generate
def generate(*a,**kw):
    if os.environ.get("P1_TRACE"):
        for message in a[1] if len(a)>1 else kw["messages"]:
            if isinstance(message,h.ToolMessage) and message.tool_call_id == "call_hitl_1":
                content = str(message.content)
                category = "unknown" if "execution is unknown" in content else "not-executed" if "was not executed" in content else "other"
                mark("model "+category)
    if not first:
        mark("model read only")
        return h.ChatResult(generations=[h.ChatGeneration(message=h.AIMessage(content="status"))])
    result=gen(*a,**kw)
    msg=result.generations[0].message
    if msg.tool_calls:msg.tool_calls[0]['args']['append']=True
    mark('model '+str(len(msg.tool_calls)))
    return result
mp.setattr(h._StateAwareModel,'_generate',generate)
with h.patch(h._MODEL_PATCH,new=h._fake_model), h.TestClient(app) as c:
    if first:
        csrf=h._register_user(c); tid=h._create_thread(c,csrf)
        rid=h._run(c,csrf,tid,h._run_body(input={"messages":[{"role":"user","content":"write"}]})).json()["run_id"]
        h._wait_run_status(c,tid,rid,"waiting_for_input")
        req=h._approval_request_id(c,tid,'call_hitl_1')
        (root/'state').write_text(json.dumps([dict(c.cookies),csrf,tid,req]))
        if mode == "normal":
            a=h._resume(c,csrf,tid,"reject",request_id=req)
            assert a.status_code == 200
            assert h._wait_run_terminal(c,tid,a.json()['run_id'])['status'] == "success"
            sys.exit(0)
        a=h._resume(c,csrf,tid,"approve",request_id=req)
        print("resume",a.status_code,flush=True)
        print(h._wait_run_terminal(c,tid,a.json()['run_id'])['status'])
    else:
        cookies,csrf,tid,req=json.loads((root/'state').read_text()); c.cookies.update(cookies)
        def inspect():
            r=c.get(f'/api/threads/{tid}/runs')
            print('runs',r.status_code,[(i['status'],i.get('stop_reason')) for i in r.json()] if r.status_code==200 else '')
            s=c.get(f'/api/threads/{tid}').json()
            print('thread',s.get('status'),bool(s.get('interrupts')),[(m.get('type'),m.get('tool_call_id')) for m in s.get('values',{}).get('messages',[])])
        inspect()
        for act in ["reject","new"]:
            if act=="new":
                a=h._run(c,csrf,tid,h._run_body(input={"messages":[{"role":"user","content":"check status only"}]}))
            else:
                a=h._resume(c,csrf,tid,act,request_id=req)
            print("attempt",act,a.status_code,a.json().get("detail"),flush=True)
            if a.status_code==200:
                terminal=h._wait_run_terminal(c,tid,a.json()["run_id"])
                if os.environ.get("P1_TRACE"):
                    assert terminal["status"] == "success"
            elif os.environ.get("P1_TRACE"):
                raise AssertionError((act,a.status_code))
            inspect()
        print((root/'events').read_text())
        print('TOOL',[(m.get('status'),str(m.get('content'))[:290]) for m in c.get(f'/api/threads/{tid}').json()['values']['messages'] if m['type']=='tool'])
