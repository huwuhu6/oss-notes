"""Compare how three authorizations survive the same recovery denial on P1."""

import concurrent.futures
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from recovery_probe import child, decode, env


def observe(root):
    req = json.loads((root / "state").read_text())[-1]
    path = root / "deer-flow-home/db/deerflow.db"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        (row,) = db.execute(
            "select request_id,kind,status,decision,response,payload,run_id from tool_approvals"
        )
        rid, kind, status, decision, response, payload, owner = row
        assert (rid, kind, status) == (req, "audit", "consumed")
        info = json.loads(response or "null")
        assert info in (None, {"prior_authorization": True})
        args = json.loads(payload)["arguments"]
        assert args["content"] == "ok" and args["append"] is True
        runs = (root / "observed").read_text().splitlines()
        assert len(runs) == len(set(runs))
        events = []
        for run, content in db.execute(
            "select run_id,content from run_events where event_type='middleware:tool_approval' order by id"
        ):
            event = json.loads(content)
            assert event["changes"]["request_id"] == req
            events.append([runs.index(run) + 1, event["action"]])
        resumes = [
            a
            for (blob,) in db.execute(
                "select value from writes where channel='__resume__'"
            )
            for a in decode(blob, req)
        ]
        return dict(
            decision=decision,
            prior=bool(info),
            row_run=runs.index(owner) + 1,
            events=events,
            resumes=resumes,
        )


def probe(case):
    action = case.split("-")[1]
    source = child()
    # Keep the grant until the rejection. Submit an edit with unchanged arguments.
    for old, new in [
        ('if os.environ["P2_ACTION"]=="approve_thread":', "if False:"),
        ('content="edited",append=True', 'content="ok",append=True'),
        (
            '        mark("record "+decision)',
            """        with (root/"observed").open("a") as stream:
            print(self.run_id,file=stream)
        mark("record "+decision)""",
        ),
    ]:
        assert source.count(old) == 1
        source = source.replace(old, new)
    stages = [("after", 72), ("restart", 0)]
    if case.endswith("repeat"):
        stages.insert(1, ("cleanup", 73))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / case
        script = Path(work) / "observe.py"
        script.write_text(source)
        states = []
        for mode, expected in stages:
            r = subprocess.run(
                [sys.executable, str(script), str(root), mode],
                env=dict(env, P2_ACTION=action),
                capture_output=True,
                timeout=300,
            )
            if r.returncode != expected:
                raise RuntimeError(case, mode, r.returncode)
            states.append(observe(root))
        trace = (root / "events").read_text().splitlines()
        assert trace.count("enter") == 1
        assert [p.read_bytes() for p in root.rglob("hitl-test-1.txt")] == [b"ok"]
        assert sum(s == "model unknown" for s in trace) == 2
        phases = (["pre_cleanup"] if len(stages) == 3 else []) + [
            "pre_restart",
            "post_reject",
            "final",
        ]
        grants = [json.loads((root / phase).read_text())["granted"] for phase in phases]
        return dict(
            case=case, states=states, grants=grants, entries=trace.count("enter")
        )


if __name__ == "__main__":
    cases = [
        f"{storage}-{a}"
        for storage in ("full", "delta")
        for a in ("approve", "edit", "approve_thread", "approve_thread-repeat")
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for row in pool.map(probe, cases):
            print(json.dumps(row), flush=True)
