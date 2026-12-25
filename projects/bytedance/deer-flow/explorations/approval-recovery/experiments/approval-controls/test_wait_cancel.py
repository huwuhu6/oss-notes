import test_hitl_approval_api as h
from test_hitl_approval_api import isolated_app, isolated_deer_flow_home
import pytest


@pytest.mark.no_auto_user
def test_wait_cancel(isolated_app):
    h._enable_approval()
    with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(isolated_app) as client:
        csrf = h._register_user(client)
        tid = h._create_thread(client, csrf)
        rid = h._run(client, csrf, tid, h._run_body(input={"messages": [{"role": "user", "content": "write"}]})).json()[
            "run_id"
        ]
        h._wait_run_status(client, tid, rid, "waiting_for_input")
        original = h._approval_request_id(client, tid, "call_hitl_1")
        cancel = client.post(f"/api/threads/{tid}/runs/{rid}/cancel", headers={"X-CSRF-Token": csrf})
        assert cancel.status_code == 409, cancel.text
        assert original == h._approval_request_id(client, tid, "call_hitl_1")
        denied = h._resume(client, csrf, tid, "reject", request_id=original)
        assert denied.status_code == 200, denied.text
        h._wait_run_terminal(client, tid, denied.json()["run_id"])
