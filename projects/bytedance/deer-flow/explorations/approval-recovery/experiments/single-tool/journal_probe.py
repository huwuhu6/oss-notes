"""P2 SQLite observations. Run a copy next to audit.py and check.py."""
import concurrent.futures
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from audit import env

# Inject only in a temporary copy, after the real record_decision returns.
HOOK = '''
        import asyncio
        j = self.journal
        assert asyncio.get_running_loop() is j._owner_loop
        pending = [e["content"] for e in j._buffer if e["event_type"] == "middleware:tool_approval"]
        assert len(pending) == 1 and pending[0]["action"] == decision
        assert pending[0]["changes"]["request_id"] == plan["request_id"]
        mark(f"buffer {decision} {len(j._buffer)}/{j._flush_threshold}")
        if os.getenv("P2_FLUSH") == "1" and decision == "approve":
            await j.flush()
            assert not any(e["event_type"] == "middleware:tool_approval" for e in j._buffer)
            mark("flushed approve")
'''


def snapshot(root):
    request = json.loads((root / "state").read_text())[3]
    path = root / "deer-flow-home/db/deerflow.db"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("select request_id, kind, status, decision from tool_approvals").fetchall()
        assert len(rows) == 1 and rows[0][:3] == (request, "audit", "consumed")
        events = [json.loads(row[0]) for row in db.execute(
            "select content from run_events where event_type='middleware:tool_approval' order by created_at, seq"
        )]
        assert all(event["changes"]["request_id"] == request for event in events)
        return [rows[0][3], [event["action"] for event in events]]


def probe(case):
    flush = case.endswith("-flush")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / case
        script = Path(work) / "observe.py"
        source = Path(__file__).with_name("check.py").read_text()
        anchor = "        result = await record(self, plan, decision, **kwargs)"
        assert source.count(anchor) == 1
        script.write_text(source.replace(anchor, anchor + HOOK))
        snapshots = []
        for mode, code in [("after", 72), ("restart", 0)]:
            result = subprocess.run([sys.executable, str(script), str(root), mode],
                                    env=dict(env, P2_FLUSH=str(int(flush))), capture_output=True, timeout=240)
            if result.returncode != code:
                raise RuntimeError((case, mode, result.returncode, result.stderr.decode()[-600:]))
            if mode == "restart":
                assert b"attempt reject 200" in result.stdout and b"attempt new 200" in result.stdout
            snapshots.append(snapshot(root))
        trace = (root / "events").read_text().splitlines()
        assert trace.count("enter") == 1
        assert [p.read_bytes() for p in root.rglob("hitl-test-1.txt")] == [b"ok"]
        markers = [s for s in trace if s.startswith(("buffer ", "flushed ", "enter", "written "))]
        return dict(case=case, trace=markers, snapshots=snapshots)


if __name__ == "__main__":
    cases = [f"{storage}-{control}" for storage in ("full", "delta") for control in ("default", "flush")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for row in pool.map(probe, cases):
            print(json.dumps(row), flush=True)
