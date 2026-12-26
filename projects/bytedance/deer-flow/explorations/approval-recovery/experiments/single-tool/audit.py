"""Run against a separate DeerFlow checkout. Requires the backend test environment."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import sqlite3


def audit(root):
    snapshot = {}
    for path in (root / "deer-flow-home" / "db").rglob("*"):
        if not path.is_file() or path.name.endswith(("-wal", "-shm", "-journal")):
            continue
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
            tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
            if "run_events" in tables:
                snapshot["events"] = [json.loads(r[0]).get("action") for r in db.execute("select content from run_events where event_type='middleware:tool_approval' order by seq")]
                snapshot["event_count"] = db.execute("select count(*) from run_events").fetchone()[0]
            if "tool_approvals" in tables:
                snapshot["approval"] = list(db.execute("select decision, json_extract(response,'$.prior_authorization') from tool_approvals"))
    return snapshot

backend = Path(sys.argv[1]).resolve() / "backend"
expected = sys.argv[2]
assert expected in {"not-executed", "unknown"}
env = dict(os.environ, P1_TRACE="1", P1_DB="1", PYTHONPATH=os.pathsep.join(map(str, (
    backend / "packages/harness", backend / "packages/extension-api", backend, backend / "tests"
))))


def probe(case):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / case

        def run(mode, code=0):
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("check.py")), str(root), mode],
                                    env=env, capture_output=True, timeout=240)
            if result.returncode != code:
                raise RuntimeError((case, mode, result.returncode, result.stderr.decode()[-700:]))
            return result.stdout.decode()

        mode = case.split("-")[1]
        snapshots = []
        if mode == "normal":
            run(mode)
        else:
            run(mode, 71 if mode == "before" else 72)
            snapshots.append(audit(root))
            if case.endswith("repeat"):
                run("cleanup", 73)
                snapshots.append(audit(root))
            output = run("restart")
            assert "attempt reject 200" in output and "attempt new 200" in output
            assert "Do not retry without new user authorization" in output
        events = (root / "events").read_text().splitlines()
        paths = list(root.rglob("hitl-test-1.txt"))
        assert [p.read_bytes() for p in paths] == ([b"ok"] if mode == "after" else [])
        assert events.count("enter") == int(mode != "normal")
        seen = [e.split()[1] for e in events if e in ("model unknown", "model not-executed", "model other")]
        assert seen == (["not-executed"] if mode == "normal" else [expected] * 2), (case, seen, events)
        return dict(case=case, audit=snapshots + [audit(root)], bytes=2 if paths else 0, entries=events.count("enter"),
                    decisions=[e[9:] for e in events if e.startswith("decision ")], model=seen)


if __name__ == "__main__":
    cases = [f"{storage}-{mode}" for storage in ("full", "delta") for mode in ("before", "after-repeat", "normal")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for row in pool.map(probe, cases):
            print(json.dumps(row), flush=True)
