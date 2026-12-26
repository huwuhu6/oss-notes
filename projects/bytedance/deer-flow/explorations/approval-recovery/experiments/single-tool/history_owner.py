"""Compare the request row with the thread and per-Run history after a replay."""

import concurrent.futures
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from audit import env

HISTORY = """
        runs = (root/"observed").read_text().splitlines()
        assert len(set(runs)) == len(runs) == 2
        def results(path):
            r = c.get(f"/api/threads/{tid}" + path + "/messages")
            assert r.status_code == 200, r.status_code
            rows = r.json()
            if isinstance(rows,dict):
                rows = rows["data"]
            matches = [item["content"] for item in rows if item["event_type"]=="llm.tool.result"
                       and item["content"].get("tool_call_id")=="call_hitl_1"]
            return [dict(reason="fixture-stop" in str(m["content"]),
                         unknown="execution is unknown" in str(m["content"]),
                         not_executed="was not executed" in str(m["content"]),
                         has_request_id=req in json.dumps(m)) for m in matches]
        report = dict(thread=results(""), by_run=[results("/runs/"+run) for run in runs])
        (root/"report").write_text(json.dumps(report))
"""


def probe(storage):
    source = Path(__file__).with_name("check.py").read_text()
    for key, replacement in [
        (
            "        old = await",
            """        with (root/"observed").open("a") as f:
            print(self.run_id,file=f)
        old = await""",
        ),
        ("tid,act,request_id=req", 'tid,act,value="fixture-stop",request_id=req'),
        ("        print((root/'events')", HISTORY + "\n        print((root/'events')"),
    ]:
        assert source.count(key) == 1
        source = source.replace(key, replacement)
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "observe.py"
        script.write_text(source)
        root = Path(work) / storage
        for mode, code in [("after", 72), ("restart", 0)]:
            r = subprocess.run(
                [sys.executable, str(script), str(root), mode],
                env=env,
                capture_output=True,
                timeout=300,
            )
            if r.returncode != code:
                raise RuntimeError((storage, mode, r.returncode))
        assert [p.read_bytes() for p in root.rglob("hitl-test-1.txt")] == [b"ok"]
        assert (root / "events").read_text().splitlines().count("enter") == 1
        runs = (root / "observed").read_text().splitlines()
        req = json.loads((root / "state").read_text())[-1]
        path = root / "deer-flow-home/db/deerflow.db"
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
            (row,) = db.execute(
                "select run_id,decision from tool_approvals where request_id=?", (req,)
            )
            events = [
                runs.index(run) + 1
                for (run,) in db.execute(
                    "select run_id from run_events where event_type='middleware:tool_approval' and json_extract(content,'$.changes.request_id')=? and json_extract(content,'$.action')='reject'",
                    (req,),
                )
            ]
        return dict(
            storage=storage,
            row=[runs.index(row[0]) + 1, row[1]],
            reject_events=events,
            **json.loads((root / "report").read_text()),
        )


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(probe, ["full", "delta"]):
            print(json.dumps(result), flush=True)
