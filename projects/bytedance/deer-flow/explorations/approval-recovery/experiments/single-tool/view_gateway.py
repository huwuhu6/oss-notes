"""Fixture-only model projection. Run against the P9 review patch, one request per thread."""
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from path_probe import REGISTER, child, env

HOOK = '''
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.agents.middlewares import tool_error_handling_middleware as errors
from deerflow.agents.middlewares.loop_detection_middleware import _previous_observation
from deerflow.runtime.goal import format_visible_conversation
from deerflow.runtime.goal_progress import observe_goal_operations
from langchain_core.messages import HumanMessage
import copy
wrap = ToolApprovalMiddleware.awrap_tool_call
original_view = errors.tool_result_for_model
report = {}
def project(message):
    view = original_view(message)
    edit = message.additional_kwargs.get("fixture_path_edit")
    if not edit:
        return view
    record = json.loads(view.content)
    record["user_edit"] = edit
    return view.model_copy(update={"content":json.dumps(record)})

async def observe(self, request, handler):
    async def capture(actual):
        result = await handler(actual)
        if request.tool_call["name"] == "write_file":
            before = request.tool_call["args"]["path"]
            after = actual.tool_call["args"]["path"]
            assert result.status == "success" and result.content == "OK"
            assert pathlib.Path(after).name in ("hitl-test-1.txt","P9-B.txt")
            if before != after and os.environ["VIEW"] == "project":
                result.additional_kwargs["fixture_path_edit"] = {"path":after}
            report["actual"] = after
        return result
    result = await wrap(self,request,capture)
    if request.tool_call["name"] == "write_file" and isinstance(result,h.ToolMessage):
        ai = next(m for m in reversed(request.state["messages"]) if isinstance(m,h.AIMessage))
        pair = [HumanMessage(content="write"),ai,result,h.AIMessage(content="done")]
        prior = copy.deepcopy(pair)
        shown = project(result)
        model_pair = [pair[0],ai,shown,pair[-1]]
        report["goal_raw_B"] = "P9-B.txt" in format_visible_conversation(pair)
        report["goal_view_B"] = "P9-B.txt" in format_visible_conversation(model_pair)
        seen = observe_goal_operations({},pair)["seen_keys"]
        direct = copy.deepcopy(ai)
        direct.tool_calls[0]["args"]["path"] = report["actual"]
        clean = h.ToolMessage(content="OK",name="write_file",tool_call_id=result.tool_call_id)
        report["counts_actual"] = len(seen)==1 and seen==observe_goal_operations({},[direct,clean])["seen_keys"]
        report["loop_written"] = sorted(_previous_observation(pair).written_paths)
        assert pair == prior
    return result

mp.setattr(ToolApprovalMiddleware,"awrap_tool_call",observe)
mp.setattr(errors,"tool_result_for_model",project)
'''
READ = '''
        messages = a[1] if len(a)>1 else kw["messages"]
        tools = {m.tool_call_id:m for m in messages if isinstance(m,h.ToolMessage)}
        if "call_hitl_1" in tools:
            if "next_read" not in tools:
                proposal, = [c["args"]["path"] for m in messages for c in getattr(m,"tool_calls",[]) if c["id"]=="call_hitl_1"]
                received = json.loads(tools["call_hitl_1"].content)
                target = received.get("user_edit",{}).get("path",proposal)
                report.update(proposal=proposal, next_read=target, result=received["content"])
                msg = h.AIMessage(content="",tool_calls=[dict(name="read_file",args=dict(path=target),id="next_read")])
            else:
                report["read_ok"] = json.loads(tools["next_read"].content)["content"] == "ok"
                (root/"report").write_text(json.dumps(report))
                msg = h.AIMessage(content="done")
            return h.ChatResult(generations=[h.ChatGeneration(message=msg)])
'''


def run(case):
    storage, action, view = case.split("-")
    source = child()
    for key, value in [
        ('            inspect_api("final")', '            pass'),
        ("h._enable_approval()", "h._enable_approval()" + REGISTER + HOOK),
        ('hitl-test-1.txt",content="edited"', 'P9-B.txt",content="ok"'),
        ('path=next(home.rglob("hitl-test-1.txt"))', 'path=next(p for p in home.rglob("*.txt") if p.name in ("hitl-test-1.txt","P9-B.txt"))'),
        ('        for message in a[1]', READ + '        for message in a[1]'),
    ]:
        assert source.count(key)==1
        source = source.replace(key,value)
    with tempfile.TemporaryDirectory() as work:
        script = Path(work)/"observe.py"
        root = Path(work)/storage
        script.write_text(source)
        r = subprocess.run([sys.executable,str(script),str(root),"plain"],env=dict(env,P2_ACTION=action,VIEW=view),capture_output=True,timeout=240)
        if r.returncode:
            raise RuntimeError((case,r.stderr[-550:]))
        report = json.loads((root/"report").read_text())
        assert [p.name for p in root.rglob("*.txt") if p.name in ("hitl-test-1.txt","P9-B.txt") and p.read_text()=="ok"] == [Path(report["actual"]).name]
        return dict(case=case,**report)


if __name__=="__main__":
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(run,["full-approve-project","full-edit-raw","full-edit-project","delta-edit-project"]):
            print(json.dumps(row),flush=True)
