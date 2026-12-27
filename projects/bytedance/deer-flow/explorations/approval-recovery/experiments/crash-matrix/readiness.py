"""Inject one extra Web-style POST only where the baseline expects a conflict."""
from pathlib import Path

source = Path("probe.py").read_text()
assert not Path("results.json").exists() and "emit(\"stream\"" not in source, "use a fresh scratch copy"
needle = "    def act(action, wait=True):"
assert source.count(needle) == 1
probe = '''
        if action == "approve" and (not first or not release.is_set()):
            run = c.get(f"/api/threads/{tid}/runs").json()
            assert len(run) == 1
            response = c.post(f"/api/threads/{tid}/runs/stream",
                json={"command": {"resume": {"responses": [
                    {"option_id": "approve", "tool_call_id": "call_hitl_1", "request_id": req}
                ]}}, "stream_mode": ["values"]}, headers={"X-CSRF-Token": csrf})
            assert response.status_code == 409, response.status_code
            detail = response.json().get("detail")
            emit("stream", run=run[0]["status"], http=response.status_code,
                 code=detail.get("code") if isinstance(detail, dict) else None)
            assert inspect("reload")
            assert h._approval_request_id(c, tid, "call_hitl_1") == req
'''
Path("probe.py").write_text(source.replace(needle, needle + probe))
