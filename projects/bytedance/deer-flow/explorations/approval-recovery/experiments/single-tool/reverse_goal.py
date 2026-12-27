"""Goal + approval, offline Gateway. Run one case per isolated interpreter."""
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from deerflow.config.tool_config import ToolConfig

import pytest
import test_hitl_approval_api as h
from deerflow.runtime import goal
from deerflow.runtime.runs import worker

label = sys.argv[1]
storage, variant = label.split("-")
assert storage in ("full", "delta") and variant in ("same", "edit")
names = [f"/mnt/user-data/workspace/p9-{i}.txt" for i in "ABCD"]
calls = []
observations = []


def generate(self, messages, stop=None, run_manager=None, **kwargs):
    if len(calls) % 2 == 0:
        n = len(calls) // 2
        assert n < 5
        args = dict(path=names[n-1 if variant == "edit" else 0]) if n else dict(path=names[0], content="ok", append=True)
        message = h.AIMessage(content="", tool_calls=[dict(name="read_file" if n else "write_file", args=args, id=f"p9_{n}")])
        calls.append(args["path"])
    else:
        receipt, = [m for m in messages if isinstance(m, h.ToolMessage) and m.tool_call_id == f"p9_{len(calls)//2}"]
        assert json.loads(receipt.content)["content"] == ("OK" if len(calls)==1 else "ok"), receipt.content
        message = h.AIMessage(content="Processed one file.")
        calls.append("result")
    return h.ChatResult(generations=[h.ChatGeneration(message=message)])


async def evaluate(state, messages, **kwargs):
    progress = worker.observe_goal_operations(state, messages)
    observations.append(progress["new_keys"])
    return goal.GoalEvaluation(satisfied=False, blocker="goal_not_met_yet",
                               reason="Fixed unresolved control", evidence_summary="")


def run(root, mp):
    home = h.isolated_deer_flow_home.__wrapped__(root, mp)
    app = h.isolated_app.__wrapped__(SimpleNamespace(param=storage), home, mp)
    h._enable_approval()
    cfg = h.get_app_config()
    cfg.hitl_approval.tools = ["read_file", "write_file"]
    if not any(t.name == "read_file" for t in cfg.tools):
        cfg.tools.append(ToolConfig(name="read_file", use="deerflow.sandbox.tools:read_file_tool", group="file:read"))
    mp.setattr(h._StateAwareModel, "_generate", generate)
    mp.setattr(worker, "evaluate_goal_completion", evaluate)
    with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(app) as c:
        csrf = h._register_user(c)
        tid = h._create_thread(c, csrf)
        url = f"/api/threads/{tid}/goal"
        objective = "Create A and check the files one per turn."
        response = c.put(url, headers={"X-CSRF-Token": csrf}, json={"objective":objective})
        assert response.status_code == 200, response.status_code
        response = h._run(c, csrf, tid, h._run_body(input={"messages":[{"role":"user","content":objective}]}))
        for n in range(5):
            assert response.status_code == 200, response.status_code
            terminal = h._wait_run_terminal(c, tid, response.json()["run_id"], timeout=90)
            state = c.get(url).json()["goal"] or {}
            last = state.get("last_evaluation") or {}
            files = sorted(p.name for p in home.rglob("p9-*.txt") if p.read_text() == "ok")
            print(json.dumps(dict(case=label, step=n, status=terminal["status"], files=files,
                                  new=list(observations), count=state.get("no_progress_count"),
                                  continuations=state.get("continuation_count"), goal=state.get("status"),
                                  reason=last.get("stand_down_reason"), blocker=last.get("blocker"))), flush=True)
            assert files == (["p9-A.txt"] if n else [])
            if n == 4:
                assert len(observations) == 4
                assert terminal["status"] in ("success", "waiting_for_input")
                return
            if terminal["status"] != "waiting_for_input":
                assert terminal["status"] == "success"
                return
            ident = f"p9_{n}"
            answer = dict(tool_call_id=ident, request_id=h._approval_request_id(c,tid,ident), option_id="approve")
            if variant == "edit" and n > 1:
                answer.update(option_id="edit", args=dict(path=names[0]))
            response = h._run(c, csrf, tid, {"command":{"resume":{"responses":[answer]}}})


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, pytest.MonkeyPatch.context() as mp:
        run(Path(work), mp)
