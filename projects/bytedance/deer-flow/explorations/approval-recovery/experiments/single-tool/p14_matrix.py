"""Goal + approval, offline Gateway. Run one case per isolated interpreter."""
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_hitl_approval_api as h
from deerflow.runtime import goal
from deerflow.runtime.runs import worker

from dataclasses import replace
from deerflow.agents.middlewares.artifact_resolution_middleware import ArtifactResolutionMiddleware as AR
from deerflow.agents.middlewares.tool_receipt import TOOL_RECEIPT_KEY, make_tool_receipt
from deerflow.agents.middlewares.tool_transform_meta import read_tool_transforms
from deerflow.sandbox.tools import write_file_tool
from deerflow.runtime.goal_progress import _successful_operation_key
case = sys.argv[1]
storage = "full"
mode, size = case.split("-")
names = [f"/mnt/user-data/workspace/p9-{i}.txt" for i in "ABCD"]
calls = []
observations = []


def generate(self, messages, stop=None, run_manager=None, **kwargs):
    if len(calls) % 2 == 0:
        n = len(calls) // 2
        assert n < 4
        args = dict(path=({"edit":"art_aaaaaaaa","alias":"art_bbbbbbbb","literal":names[1]}[mode] if size == "handle" else names[0]), content="ok", append=True)
        message = h.AIMessage(content="", tool_calls=[dict(name="write_file", args=args, id=f"p9_{n}")])
        calls.append(args["path"])
    else:
        receipt, = [m for m in messages if isinstance(m, h.ToolMessage) and m.tool_call_id == f"p9_{len(calls)//2}"]
        assert receipt.status == "success", receipt.content
        message = h.AIMessage(content="Processed one file.")
        calls.append("result")
    return h.ChatResult(generations=[h.ChatGeneration(message=message)])


async def evaluate(state, messages, **kwargs):
    progress = worker.observe_goal_operations(state, messages)
    msg = next(m for m in reversed(messages) if isinstance(m,h.ToolMessage))
    call = next(m for m in reversed(messages) if isinstance(m,h.AIMessage) and m.tool_calls).tool_calls[0]
    raw = msg.additional_kwargs[TOOL_RECEIPT_KEY]
    print(json.dumps(dict(proposal=call["args"]["path"], receipt_proposal=raw["args_sha256"]==make_tool_receipt(call,msg)["args_sha256"],
        stamp="p14_operation" in msg.additional_kwargs, transforms=[t["kind"] for t in read_tool_transforms(msg)],
        key=_successful_operation_key(call,msg), new=progress["new_keys"])),flush=True)
    observations.append(progress["new_keys"])
    return goal.GoalEvaluation(satisfied=len(observations) == (1 if size=="handle" else 4), blocker="goal_not_met_yet" if len(observations)<(1 if size=="handle" else 4) else "none",
                               reason="Fixed four-write control", evidence_summary="")


def run(root, mp):
    home = h.isolated_deer_flow_home.__wrapped__(root, mp)
    app = h.isolated_app.__wrapped__(SimpleNamespace(param=storage), home, mp)
    h._enable_approval()
    cfg=h.get_app_config()
    cfg.tool_output.externalize_min_chars=1000
    cfg.tool_output.fallback_max_chars=2000
    old=write_file_tool.func
    def execute(*a, **kw):
        out=old(*a, **kw)
        assert out=="OK",out
        print(json.dumps(dict(executed=a[1])),flush=True)
        return "x"*10000 if size=="large" else out
    mp.setattr(write_file_tool,"func",execute)
    if size=="handle":
        orig=AR._resolve_request
        def resolve(self,req):
            entries=[dict(handle="art_"+c*8,real_ref=path) for c,path in zip("ab",names)]
            return orig(self,replace(req,state={**req.state,"tool_artifacts":entries}))
        mp.setattr(AR,"_resolve_request",resolve)
    if mode == "off":
        h.get_app_config().tool_artifacts.resolve_handles_in_args = False
    mp.setattr(h._StateAwareModel, "_generate", generate)
    mp.setattr(worker, "evaluate_goal_completion", evaluate)
    with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(app) as c:
        csrf = h._register_user(c)
        tid = h._create_thread(c, csrf)
        url = f"/api/threads/{tid}/goal"
        objective = "Write four separate files, one per turn."
        response = c.put(url, headers={"X-CSRF-Token": csrf}, json={"objective":objective})
        assert response.status_code == 200, response.status_code
        response = h._run(c, csrf, tid, h._run_body(input={"messages":[{"role":"user","content":objective}]}))
        for n in range(5):
            assert response.status_code == 200, response.status_code
            terminal = h._wait_run_terminal(c, tid, response.json()["run_id"], timeout=90)
            state = c.get(url).json()["goal"] or {}
            last = state.get("last_evaluation") or {}
            files = sorted(p.name for p in home.rglob("p9-*.txt") if p.read_text() == "ok")
            print(json.dumps(dict(case=case, step=n, status=terminal["status"], files=files,
                                  new=list(observations), count=state.get("no_progress_count"),
                                  continuations=state.get("continuation_count"), goal=state.get("status"),
                                  reason=last.get("stand_down_reason"), blocker=last.get("blocker"))), flush=True)
            if size=="handle" and n:
                assert next(home.rglob("p9-B.txt")).read_text()=="ok"
            else:
                assert files == [Path(p).name for p in names[:n]]
            if terminal["status"] != "waiting_for_input":
                assert terminal["status"] == "success"
                return
            ident = f"p9_{n}"
            answer = dict(tool_call_id=ident, request_id=h._approval_request_id(c,tid,ident), option_id="approve")
            if (size=="handle" and mode=="edit") or (size!="handle" and n):
                answer.update(option_id="edit", args=dict(path=names[1 if size=="handle" else n], content="ok", append=True))
            response = h._run(c, csrf, tid, {"command":{"resume":{"responses":[answer]}}})


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, pytest.MonkeyPatch.context() as mp:
        run(Path(work), mp)
