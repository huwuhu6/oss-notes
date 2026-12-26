"""Single Gateway, hold the first decision between get and finish."""
import asyncio
import json
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_hitl_approval_api as h
from deerflow.approvals.store import ApprovalStore

import sys

for storage in sys.argv[1:]:
    assert storage in ("full", "delta")
    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        root = Path(tmp)
        home = h.isolated_deer_flow_home.__wrapped__(root, mp)
        app = h.isolated_app.__wrapped__(SimpleNamespace(param=storage), home, mp)
        h._enable_approval()
        original = ApprovalStore.finish
        gates = {}

        async def held(self, request_id, **kwargs):
            if request_id in gates:
                entered, release, calls = gates[request_id]
                calls.append(kwargs["decision"])
                if len(calls) == 1:
                    entered.set()
                    await asyncio.wait_for(asyncio.to_thread(release.wait, 15), 20)
            return await original(self, request_id, **kwargs)

        mp.setattr(ApprovalStore, "finish", held)
        with h.patch(h._MODEL_PATCH, new=h._fake_model), h.TestClient(app) as client, ThreadPoolExecutor(2) as pool:
            csrf = h._register_user(client)
            for first, second in (("approve","reject"),("reject","approve"),("reject","reject")):
                tid = h._create_thread(client,csrf)
                body = h._run_body(input={"messages":[{"role":"user","content":"write"}]})
                rid = h._run(client,csrf,tid,body).json()["run_id"]
                h._wait_run_status(client,tid,rid,"waiting_for_input")
                req = h._approval_request_id(client,tid,"call_hitl_1")
                entered, release, calls = gates[req] = threading.Event(), threading.Event(), []
                a = h._resume(client,csrf,tid,first,request_id=req)
                assert a.status_code==200 and entered.wait(12)
                try:
                    fut=pool.submit(h._resume,client,csrf,tid,second,request_id=req)
                    b=fut.result(timeout=10)
                finally:
                    release.set()
                state=h._wait_run_terminal(client,tid,a.json()["run_id"])
                print(json.dumps(dict(mode=storage,first=first,second=second,http=b.status_code,finish=calls,terminal=state["status"])),flush=True)
                assert calls==[first] and b.status_code in (409,422) and state["status"]=="success"
