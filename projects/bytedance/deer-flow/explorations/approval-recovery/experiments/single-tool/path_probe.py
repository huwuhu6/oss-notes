"""Offline Gateway: read the proposed file, then use a known target as a positive control."""
import json
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from recovery_probe import child, env

REGISTER = """
from deerflow.config.tool_config import ToolConfig
cfg = h.get_app_config()
if not any(t.name == "read_file" for t in cfg.tools):
    cfg.tools.append(ToolConfig(name="read_file", use="deerflow.sandbox.tools:read_file_tool", group="file:read"))
"""

READ = """
        messages = a[1] if len(a)>1 else kw["messages"]
        tools = {m.tool_call_id:m for m in messages if isinstance(m,h.ToolMessage)}
        if "call_hitl_1" in tools:
            proposal, = [c["args"]["path"] for m in messages for c in getattr(m,"tool_calls",[]) if c["id"]=="call_hitl_1"]
            if "read_original" not in tools:
                receipt = tools["call_hitl_1"].content
                mark("proposal "+pathlib.Path(proposal).name)
                mark("receipt "+str(receipt))
                mark("target_visible "+str(any("P9-B.txt" in str(m.content) or "P9-B.txt" in str(getattr(m,"tool_calls",[])) for m in messages)))
                target, ident = proposal, "read_original"
            elif "read_control" not in tools:
                mark("original "+str(tools["read_original"].content).replace("\\n"," ")[:350])
                target, ident = "/mnt/user-data/workspace/P9-B.txt", "read_control"
            else:
                mark("control "+str(tools["read_control"].content).replace("\\n"," ")[:350])
                return h.ChatResult(generations=[h.ChatGeneration(message=h.AIMessage(content="done"))])
            msg = h.AIMessage(content="",tool_calls=[dict(name="read_file",args=dict(path=target),id=ident)])
            return h.ChatResult(generations=[h.ChatGeneration(message=msg)])
"""


def probe(case):
    storage, action = case.split("-")
    source = child()
    for key, value in [
        ('            inspect_api("final")', '            # Read calls have separate approval events.'),
        ("h._enable_approval()", "h._enable_approval()" + REGISTER),
        ('hitl-test-1.txt",content="edited"', 'P9-B.txt",content="ok"'),
        ('path=next(home.rglob("hitl-test-1.txt"))', 'path=next((p for p in home.rglob("*.txt") if p.name in ("hitl-test-1.txt","P9-B.txt")))'),
        ('        for message in a[1]', READ + '        for message in a[1]'),
    ]:
        assert source.count(key) == 1
        source = source.replace(key, value)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / storage
        script = Path(work) / "observe.py"
        script.write_text(source)
        r = subprocess.run([sys.executable, str(script), str(root), "plain"], env=dict(env, P2_ACTION=action),
                           capture_output=True, timeout=240)
        if r.returncode:
            raise RuntimeError((case, r.returncode, r.stderr[-650:]))
        with sqlite3.connect((root / "deer-flow-home/db/deerflow.db").as_uri()+"?mode=ro", uri=True) as db:
            request_id = json.loads((root / "state").read_text())[-1]
            (path, decision), = db.execute("select json_extract(payload,'$.arguments.path'),decision from tool_approvals where request_id=?", (request_id,))
            assert decision == action
        files = {p.name:p.read_text() for p in root.rglob("*.txt") if p.name in ("hitl-test-1.txt","P9-B.txt")}
        trace = (root / "events").read_text().splitlines()
        assert trace.count("enter") == 1
        assert files == {Path(path).name:"ok"}
        assert Path(path).name == ("P9-B.txt" if action == "edit" else "hitl-test-1.txt")
        for key in ("original", "control"):
            line, = [v for v in trace if v.startswith(key+" ")]
            content = json.loads(line.split(" ", 1)[1])["content"]
            if (key == "original") == (action == "approve"):
                assert content == "ok"
            else:
                assert "File not found" in content
        return dict(case=case, approval=Path(path).name, files=files,
                    trace=[s for s in trace if s.startswith(("proposal ", "receipt ", "target_visible ", "original ", "control "))])


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(probe, ["full-approve","full-edit","delta-approve","delta-edit"]):
            print(json.dumps(row), flush=True)
