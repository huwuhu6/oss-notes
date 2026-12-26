"""Queue one message while the first model call is blocked. Offline Gateway test."""
import json
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_hitl_approval_api as h


def probe(root, mp, mode):
    h.isolated_deer_flow_home.__wrapped__(root, mp)
    home = root / "deer-flow-home"
    app = h.isolated_app.__wrapped__(SimpleNamespace(param="full"), home, mp)
    h._enable_approval()
    if mode == "direct":
        h.get_app_config().hitl_approval.enabled = False
    entered, release = threading.Event(), threading.Event()
    original = h._StateAwareModel._generate
    seen = []
    text = "Then summarize it"

    def generate(self, messages, *args, **kwargs):
        if not entered.is_set():
            entered.set()
            assert release.wait(20)
        if any(m.type == "human" and text in str(m.content) for m in messages):
            seen.append(True)
        return original(self, messages, *args, **kwargs)

    mp.setattr(h._StateAwareModel, "_generate", generate)
    with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(app) as c:
        csrf = h._register_user(c)
        tid = h._create_thread(c, csrf)
        thread = f"/api/threads/{tid}"
        headers = {"X-CSRF-Token": csrf}
        body = h._run_body(input={"messages": [{"role": "user", "content": "write"}]})
        rid = h._run(c, csrf, tid, body).raise_for_status().json()["run_id"]
        url = f"{thread}/runs/{rid}/inputs"

        def snapshot():
            path = home / "db/deerflow.db"
            with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
                rows = dict(db.execute("select run_id, run_inputs_json from runs where thread_id=?", (tid,)))
            item, = json.loads(rows[rid])["items"]
            assert item["text"] == text
            return dict(status=item["status"], runs=len(rows), seen=len(seen)), item.get("run_id")

        report = dict(mode=mode)
        try:
            assert entered.wait(20)
            data = dict(mode="queue", request_id="later", text=text)
            c.post(url, headers=headers, json=data).raise_for_status()
            report["queued"] = snapshot()[0]
        finally:
            release.set()
        if mode != "direct":
            h._wait_run_status(c, tid, rid, "waiting_for_input")
            report["pause"] = snapshot()[0]
            req = h._approval_request_id(c, tid, "call_hitl_1")
            resume = h._resume(c, csrf, tid, mode, request_id=req).raise_for_status().json()["run_id"]
            assert resume != rid
        else:
            resume = rid
        assert h._wait_run_terminal(c, tid, resume)["status"] == "success"
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not snapshot()[1]:
            time.sleep(0.05)
        report["auto"], target = snapshot()
        if not target:
            items = c.get(thread + "/inputs").raise_for_status().json()["items"]
            report["visible"] = [i["status"] for i in items if i["id"] == "later"]
            target = c.post(url + "/later/retry", headers=headers).raise_for_status().json()["run_id"]
            report["manual"] = True
        assert h._wait_run_terminal(c, tid, target)["status"] == "success"
        report["final"], linked = snapshot()
        assert linked == target and len(seen) == 1
        report["writes"] = sum(f.read_bytes() == b"ok" for f in home.rglob("hitl-test-1.txt"))
        return report


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, pytest.MonkeyPatch.context() as mp:
        print(json.dumps(probe(Path(work), mp, sys.argv[1])))
