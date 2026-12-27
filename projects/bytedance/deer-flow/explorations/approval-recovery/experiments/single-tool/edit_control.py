"""Compare the proposal and receipt in the next offline model call, without a crash."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from edit_probe import child, env, observe

CAPTURE = """
        messages = a[1] if len(a)>1 else kw["messages"]
        calls = [call for m in messages for call in getattr(m, "tool_calls", []) if call["id"] == "call_hitl_1"]
        receipts = [m.content for m in messages if isinstance(m, h.ToolMessage) and m.tool_call_id == "call_hitl_1"]
        if receipts:
            call, = calls
            receipt, = receipts
            (root/"pair").write_text(json.dumps([call["args"]["content"], receipt]))
"""


def run(action):
    source = child()
    key = "        for message in a[1]"
    assert source.count(key) == 1
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "full"
        script = Path(work) / "observe.py"
        script.write_text(source.replace(key, CAPTURE + key))
        subprocess.run([sys.executable, str(script), str(root), "plain"], env=dict(env, P2_ACTION=action),
                       capture_output=True, timeout=180, check=True)
        state = observe(root)
        expected = "ok" if action == "approve" else "edited"
        assert state["files"] == [expected]
        proposal, receipt = json.loads((root/"pair").read_text())
        return dict(action=action, state=state, proposal=proposal, receipt=receipt)


if __name__ == "__main__":
    for action in ("approve", "edit"):
        print(json.dumps(run(action)), flush=True)
