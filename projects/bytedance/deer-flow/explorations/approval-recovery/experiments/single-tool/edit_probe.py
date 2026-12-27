"""Compare edited write arguments, side effects and model history in the offline fixture."""
import json
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from recovery_probe import child, env


def observe(root):
    with sqlite3.connect((root / "deer-flow-home/db/deerflow.db").as_uri() + "?mode=ro", uri=True) as db:
        row, = db.execute("select decision, json_extract(payload,'$.arguments.content') from tool_approvals")
    return dict(row=row, files=[p.read_text() for p in root.rglob("hitl-test-1.txt")])


def probe(case):
    source = child().replace('content="edited"', 'content="P9_VALUE_0742"')
    for key, value in [
        ('        for message in a[1]', '        mark("visible "+str(any("P9_VALUE_0742" in str(m.content) or "P9_VALUE_0742" in str(getattr(m, "tool_calls", [])) for m in (a[1] if len(a)>1 else kw["messages"]))))\n        for message in a[1]'),
        ('    mark("enter")', '    mark("enter "+__import__("inspect").signature(orig).bind(*a, **kw).arguments["content"])'),
        ('            if isinstance(message,h.ToolMessage)', '''            for call in getattr(message, "tool_calls", []):
                if call["id"] == "call_hitl_1":
                    mark("history "+call["args"]["content"])
            if isinstance(message,h.ToolMessage)'''),
        ('                category =', '                mark("mentions_edited "+str("P9_VALUE_0742" in content))\n                category ='),
    ]:
        assert source.count(key) == 1
        source = source.replace(key, value)
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "observe.py"
        script.write_text(source)
        root = Path(work) / case
        mode = case.split("-")[1]
        steps = [(mode, {"before": 71, "after": 72, "plain": 0}[mode])]
        if mode != "plain":
            steps.append(("restart", 0))
        snapshots = []
        for stage, code in steps:
            r = subprocess.run([sys.executable, str(script), str(root), stage],
                               env=dict(env, P2_ACTION="edit"), capture_output=True, timeout=180)
            if r.returncode != code:
                raise RuntimeError((case, stage, r.returncode, r.stderr[-900:]))
            snapshots.append(observe(root))
        trace = (root / "events").read_text().splitlines()
        assert [t for t in trace if t.startswith("enter")] == ["enter P9_VALUE_0742"]
        assert all(s["files"] == ([] if mode == "before" else ["P9_VALUE_0742"]) for s in snapshots)
        return dict(case=case, states=snapshots, trace=[t for t in trace if t.startswith(("visible", "enter", "history", "mentions_", "model "))])


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(probe, [f"{db}-{m}" for db in ("full", "delta") for m in ("plain", "before", "after")]):
            print(json.dumps(result), flush=True)
