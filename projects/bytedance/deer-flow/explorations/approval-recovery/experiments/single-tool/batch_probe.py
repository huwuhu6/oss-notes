"""Two native interrupts in one resume. All hooks are fixture-only."""
from recovery_probe import child, env
import json, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOOK = '''
from deerflow.approvals.middleware import ToolApprovalMiddleware as M
from deerflow.agents.middlewares.tool_call_args import rewrite_tool_call_args
from langgraph.types import Command
from deerflow.agents.middlewares import tool_error_handling_middleware as errors
variant=os.environ["VARIANT"]
def paths(ai):
    return [pathlib.Path(t["args"]["path"]).stem for t in ai.tool_calls]
init=Command.__init__
def inject(self,*args,**kw):
    resume=kw.get("resume")
    if isinstance(resume,dict) and len(resume)==2 and all(isinstance(r,dict) and "responses" in r for r in resume.values()):
        mark("batch")
        if variant=="pre":
            edits={r["tool_call_id"]:r["args"] for part in resume.values() for r in part["responses"] if r["option_id"]=="edit"}
            kw["update"]={"messages":[rewrite_tool_call_args(proposal,edits)]}
    init(self,*args,**kw)
mp.setattr(Command,"__init__",inject)
wrap=M.awrap_tool_call
async def capture(self,request,handler):
    global proposal
    proposal=next(m for m in reversed(request.state["messages"]) if isinstance(m,h.AIMessage))
    async def observe(actual):
        result=await handler(actual)
        if variant in ("post","view") and result.status=="success" and request.tool_call["args"]!=actual.tool_call["args"]:
            result.additional_kwargs["fixture_path"]=actual.tool_call["args"]["path"]
        return result
    return await wrap(self,request,observe)
mp.setattr(M,"awrap_tool_call",capture)
before=M.abefore_model
async def merge(self,state,runtime):
    await before(self,state,runtime)
    results=[m for m in state["messages"] if isinstance(m,h.ToolMessage)]
    if results and variant=="post":
        ai=next(m for m in reversed(state["messages"]) if isinstance(m,h.AIMessage))
        by_id={r.tool_call_id:r.additional_kwargs["fixture_path"] for r in results if "fixture_path" in r.additional_kwargs}
        edits={t["id"]:dict(t["args"],path=by_id[t["id"]]) for t in ai.tool_calls if t["id"] in by_id}
        return {"messages":[rewrite_tool_call_args(ai,edits)]}
mp.setattr(M,"abefore_model",merge)
original=errors.tool_result_for_model
def present(msg):
    copy=original(msg)
    if variant=="view" and "fixture_path" in msg.additional_kwargs:
        data=json.loads(copy.content)
        data["user_edit"]=msg.additional_kwargs["fixture_path"]
        return copy.model_copy(update={"content":json.dumps(data)})
    return copy
mp.setattr(errors,"tool_result_for_model",present)
'''
SUBMIT = '''
        answers=[]
        for i,name in [(2,"D"),(1,"B")]:
            key=f"call_hitl_{i}"
            item=dict(request_id=h._approval_request_id(c,tid,key),tool_call_id=key,option_id="edit")
            if i==2 and os.environ["SECOND"]=="reject":
                item.update(option_id="reject",value="skip")
            else:
                item["args"]=dict(path="/mnt/user-data/workspace/"+name+".txt",content="ok")
            answers.append(item)
        body={"command":{"resume":{"responses":answers}}}
        a=c.post(f"/api/threads/{tid}/runs",json=body,headers={"X-CSRF-Token":csrf})
        assert a.status_code==200,a.status_code
        new=a.json()["run_id"]
        assert new!=rid
        status=h._wait_run_terminal(c,tid,new)["status"]
        state=c.get(f"/api/threads/{tid}").json()["values"]["messages"]
        stored=[[pathlib.Path(t["args"]["path"]).stem for t in m["tool_calls"]] for m in state if m.get("tool_calls")]
        report=dict(status=status,stored=stored,files=sorted(p.stem for p in home.rglob("*.txt") if p.name in ["A.txt","B.txt","C.txt","D.txt"]),batches=(root/"events").read_text().splitlines().count("batch"))
        if (root/"seen").exists():report.update(json.loads((root/"seen").read_text()))
        (root/"report").write_text(json.dumps(report))
'''
GEN = '''
    a[0].call_count=2
    result=gen(*a,**kw)
    msg=result.generations[0].message
    if msg.tool_calls:
        for t,name in zip(msg.tool_calls,["A","C"]):
            t["args"]["path"]="/mnt/user-data/workspace/"+name+".txt"
    else:
        messages=a[1] if len(a)>1 else kw["messages"]
        ai=next(m for m in reversed(messages) if isinstance(m,h.AIMessage))
        notes=sorted(pathlib.Path(json.loads(m.content)["user_edit"]).stem for m in messages if isinstance(m,h.ToolMessage) and '"user_edit"' in str(m.content))
        (root/"seen").write_text(json.dumps(dict(model=paths(ai),notes=notes)))
    return result
'''
def run(case):
    storage,variant,second=case.split("-")
    src=child().split("        req=h._approval_request_id")[0]+SUBMIT
    src=src[:src.index("    result=gen")]+GEN+src[src.index("mp.setattr(h._StateAwareModel"):]
    src=src[:src.index("    path=next(home")]+src[src.index("    return result\nmp.setattr(write_file"):]
    src=src.replace("h._enable_approval()", "h._enable_approval()"+HOOK)
    with tempfile.TemporaryDirectory() as work:
        script=Path(work)/"run.py"
        script.write_text(src)
        root=Path(work)/storage
        r=subprocess.run([sys.executable,str(script),str(root),"plain"],capture_output=True,env=dict(env,VARIANT=variant,SECOND=second),timeout=180)
        if r.returncode:raise RuntimeError((case,r.stderr[-650:]))
        return dict(case=case,**json.loads((root/"report").read_text()))

if __name__=="__main__":
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(run,[f"{s}-{v}-{a}" for s in ("full","delta") for v in ("raw","pre","post","view") for a in ("edit","reject")]):
            print(json.dumps(row),flush=True)
