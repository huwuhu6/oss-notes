"""Run a copy next to audit.py and check.py with the isolated backend interpreter."""

import concurrent.futures
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from audit import env

# Child code runs only in a disposable copy of check.py.
INSPECT = """
def inspect_api(stage):
    base = f"/api/threads/{tid}"
    headers = {"X-CSRF-Token": csrf}
    replies = [c.get(base), c.get(base+"/runs"), c.get(base+"/tool-approvals"),
               c.post(base+"/history", headers=headers, json={"limit":100})]
    assert all(r.status_code == 200 for r in replies), [r.status_code for r in replies]
    assert len(replies[-1].json()) < 100
    def choices(x):
        if isinstance(x, list):
            return [v for item in x for v in choices(item)]
        if not isinstance(x, dict):
            return []
        found = [x["option_id"]] if x.get("request_id")==req and "option_id" in x else []
        return found + choices(list(x.values()))
    summary = {k:[req in r.text, choices(r.json())] for k,r in
               zip(["thread","runs","approvals","history"],replies)}
    summary["granted"] = any(g["request_id"]==req for g in replies[2].json()["grants"])
    actions = []
    for run in replies[1].json():
        events = c.get(base+"/runs/"+run["run_id"]+"/events",params={"event_types":"middleware:tool_approval"})
        assert events.status_code==200
        for event in events.json():
            value = event["content"]
            entry = json.loads(value) if isinstance(value,str) else value
            assert entry["changes"]["request_id"]==req
            actions.append(entry["action"])
    summary["events"] = actions
    (root/stage).write_text(json.dumps(summary))
"""
FIRST = """
        action = os.environ["P2_ACTION"]
        answer = dict(request_id=req,tool_call_id="call_hitl_1",option_id=action)
        if action=="edit":
            answer["args"]=dict(path="/mnt/user-data/workspace/hitl-test-1.txt",content="edited",append=True)
        body={"command":{"resume":{"responses":[answer]}}}
        headers={"X-CSRF-Token":csrf}
        if mode=="complete":
            headers["Idempotency-Key"]="fixture-resume-1"
        def submit():
            r=c.post(f"/api/threads/{tid}/runs",json=body,headers=headers)
            assert r.status_code==200, r.status_code
            mark("sent "+action)
            return r
        a=submit()
        if mode in ("complete","plain"):
            rid=a.json()["run_id"]
            assert h._wait_run_terminal(c,tid,rid)["status"]=="success"
            if mode=="complete":
                assert submit().json()["run_id"]==rid
            inspect_api("final")
            sys.exit(0)
"""
RESTART = """
        inspect_api("pre_"+mode)
        if os.environ["P2_ACTION"]=="approve_thread":
            r=c.delete(f"/api/threads/{tid}/tool-approvals/grants",headers={"X-CSRF-Token":csrf})
            assert r.status_code==200 and r.json()["revoked"]
            inspect_api("revoked")
        mark("sent reject")
"""


def child():
    source = Path(__file__).with_name("check.py").read_text()
    for key, replacement in [
        ("with h.patch(h._MODEL_PATCH", INSPECT + "\nwith h.patch(h._MODEL_PATCH"),
        ('        a=h._resume(c,csrf,tid,"approve",request_id=req)', FIRST),
        ("        def inspect():", RESTART + "\n        def inspect():"),
        (
            '            if act=="new":',
            '            if act=="new": inspect_api("post_reject")\n            if act=="new":',
        ),
        ("        print((root", '        inspect_api("final")\n        print((root'),
        (
            "        old = await",
            '        mark("record "+decision)\n        old = await',
        ),
    ]:
        assert source.count(key) == 1
        source = source.replace(key, replacement)
    return source


def snapshot(root):
    req = json.loads((root / "state").read_text())[-1]
    path = root / "deer-flow-home/db/deerflow.db"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "select request_id,status,decision,response,payload from tool_approvals"
        ).fetchall()
        assert len(rows) == 1 and rows[0][0] == req
        _, status, decision, response, payload = rows[0]
        assert not json.loads(response or "null")
        events = [
            json.loads(v)
            for (v,) in db.execute(
                "select content from run_events where event_type='middleware:tool_approval' order by id"
            )
        ]
        assert all(e["changes"]["request_id"] == req for e in events)
        result = dict(
            row=[status, decision, json.loads(payload)["arguments"]["content"]],
            events=[e["action"] for e in events],
        )
        # Fixed ASCII keys survive uncompressed SQLite msgpack/JSON. Do not load arbitrary objects.
        for name, sql in [
            ("cp", "select type,checkpoint,metadata from checkpoints"),
            ("writes", "select type,value,channel from writes"),
            (
                "runs",
                "select kwargs_json,run_inputs_json,metadata_json,idempotency_request_json from runs",
            ),
            ("completed", "select snapshot_json from completed_run_snapshots"),
        ]:
            matches, options = set(), set()
            for row in db.execute(sql):
                if name in ("cp", "writes"):
                    assert row[0] in ("msgpack", "null", "json", "bytes"), row[0]
                label = row[2] if name == "writes" else name
                for value in row:
                    data = value if isinstance(value, bytes) else str(value).encode()
                    if req.encode() in data:
                        matches.add(label)
                        if b"option_id" in data:
                            options.add(label)
            result[name] = [sorted(matches), sorted(options)]
        result["resume"] = [
            s
            for (blob,) in db.execute(
                "select value from writes where channel='__resume__'"
            )
            for s in decode(blob, req)
        ]
        result["keyed"] = db.execute(
            "select count(*) from runs where json_extract(idempotency_request_json,'$.kind')='resume'"
        ).fetchone()[0]
        return result


def decode(blob, req):
    import ormsgpack

    def walk(obj):
        if isinstance(obj, list):
            for item in obj:
                yield from walk(item)
        elif isinstance(obj, dict):
            if obj.get("request_id") == req and "option_id" in obj:
                yield obj["option_id"]
            yield from walk(list(obj.values()))

    return list(walk(ormsgpack.unpackb(blob)))


def probe(case):
    action = case.split("-")[1]
    modes = (
        [("complete", 0)]
        if case.endswith("complete")
        else [("after", 72), ("restart", 0)]
    )
    if case.endswith("plain"):
        modes = [("plain", 0)]
    if case.endswith("repeat"):
        modes.insert(1, ("cleanup", 73))
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "observe.py"
        script.write_text(child())
        root = Path(work) / case
        states = []
        for mode, code in modes:
            r = subprocess.run(
                [sys.executable, str(script), str(root), mode],
                env=dict(env, P2_ACTION=action),
                capture_output=True,
                timeout=300,
            )
            if r.returncode != code:
                raise RuntimeError((case, mode, r.returncode))
            states.append(snapshot(root))
        trace = (root / "events").read_text().splitlines()
        assert trace.count("enter") == 1
        assert [p.read_text() for p in root.rglob("hitl-test-1.txt")] == [
            "edited" if action == "edit" else "ok"
        ]
        api = {
            p.name: json.loads(p.read_text())
            for p in sorted(root.iterdir())
            if p.name.startswith("pre_")
            or p.name in ("revoked", "post_reject", "final")
        }
        assert api["final"]["events"] == states[-1]["events"]
        if "post_reject" in api:
            assert api["post_reject"]["events"] == api["final"]["events"]
        assert all(s["row"][2] in ("ok", "edited") for s in states)
        return dict(
            case=case,
            states=states,
            api=api,
            trace=[
                v
                for v in trace
                if v.startswith(("sent ", "record ", "decision ", "enter"))
            ],
        )


if __name__ == "__main__":
    cases = [
        f"{m}-{a}"
        for m in ("full", "delta")
        for a in (
            "approve",
            "edit",
            "approve_thread",
            "approve-repeat",
            "approve-complete",
            "approve-plain",
        )
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [
            pool.submit(probe, case)
            for case in os.environ.get("P2_CASES", "").split() or cases
        ]
        for job in concurrent.futures.as_completed(jobs):
            try:
                print(json.dumps(job.result()), flush=True)
            except Exception as error:
                print(repr(error), file=sys.stderr, flush=True)
        assert all(job.exception() is None for job in jobs)
