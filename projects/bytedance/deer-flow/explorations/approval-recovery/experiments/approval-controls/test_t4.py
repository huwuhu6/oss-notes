"""T4: two HTTP submissions for the same pending approval, one app."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
import test_hitl_approval_api as h
from test_hitl_approval_api import isolated_app, isolated_deer_flow_home  # noqa: F401
from deerflow.sandbox.local.local_sandbox import LocalSandbox
from app.gateway import hitl_approval as api


@pytest.mark.no_auto_user
@pytest.mark.parametrize("choices", [("approve", "approve"), ("approve", "reject"), ("reject", "approve"), ("reject", "reject")])
def test_t4(isolated_app, choices, request):
    h._enable_approval()
    validate = api.validate_resume_request
    write = LocalSandbox.write_file
    writes = []
    seen = []
    ready = asyncio.Event()

    def count(self, path, *args, **kwargs):
        if str(path).endswith("hitl-test-1.txt"):
            writes.append(1)
        return write(self, path, *args, **kwargs)

    async def rendezvous(**kwargs):
        ids = await validate(**kwargs)
        seen.append(ids)
        if len(seen) == 2:
            ready.set()
        await asyncio.wait_for(ready.wait(), 15)
        return ids

    with patch(h._MODEL_PATCH, h._fake_model), h.TestClient(isolated_app) as client, patch.object(LocalSandbox, "write_file", count):
        csrf = h._register_user(client)
        tid = h._create_thread(client, csrf)
        body = h._run_body(input={"messages": [{"role": "user", "content": "write"}]})
        rid = h._run(client, csrf, tid, body).json()["run_id"]
        assert h._wait_run_status(client, tid, rid, "waiting_for_input")["status"] == "waiting_for_input"
        key = h._approval_request_id(client, tid, "call_hitl_1")

        def send(choice):
            return h._resume(client, csrf, tid, choice, "stop" if choice == "reject" else None, request_id=key)

        with patch.object(api, "validate_resume_request", rendezvous), ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(send, choices))
        assert len(seen) == 2 and all(key in ids.values() for ids in seen)
        status = [r.status_code for r in replies]
        runs = [h._wait_run_terminal(client, tid, r.json()["run_id"])["status"] for r in replies if r.status_code == 200]
        state = client.get(f"/api/threads/{tid}").json()
        results = [m["content"] for m in state["values"]["messages"] if m.get("type") == "tool"]
        print("T4DATA " + json.dumps(dict(case=request.node.name, http=status, runs=runs, writes=len(writes),
              ok=results.count("OK"), rejected=sum("stop" in str(x) for x in results), state=state["status"])))
        assert sorted(status) == [200, 409]
        approved = choices[status.index(200)] == "approve"
        assert runs == ["success"] and state["status"] == "idle"
        assert len(results) == 1 and len(writes) == int(approved)
        assert results == ["OK"] if approved else "stop" in str(results[0])
