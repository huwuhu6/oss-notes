"""Two independent native approval batches with identical final paths and receipts disabled."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
import compact_gateway as c

b = c.b
b.HOOK = b.HOOK.replace("cfg.verification.receipts_enabled=True", "cfg.verification.receipts_enabled=False")
b.GEN = b.GEN.replace('["A","C"]', '(["A","A"] if variant=="same" else ["A","C"])')
b.SUBMIT += """
        pairs={}
        first=next(m for m in state if m.get("tool_calls"))
        for t in first["tool_calls"]:
            msg=next(m for m in state if m.get("tool_call_id")==t["id"])
            assert msg["content"]=="OK" and msg["status"]=="success"
            key,=observe_goal_operations({},[dict(first,tool_calls=[t]),msg])["seen_keys"]
            pairs[t["id"]]=key
        report["keys"]=pairs
        (root/"report").write_text(json.dumps(report))
"""
baseline = bool(os.getenv("BASE_HARNESS"))
if baseline:
    b.env["PYTHONPATH"] = os.environ["BASE_HARNESS"] + os.pathsep + b.env["PYTHONPATH"]
if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(b.run, ["full-same-edit", "full-distinct-edit"]))
    first, second = [r.pop("keys") for r in rows]
    for row in rows:
        assert row["status"] == "success" and row["receipts"] == ["absent", "absent"]
        assert row["raw_unchanged"] and row["files"] == ["B", "D"]
    report = dict(baseline=baseline, rows=rows, distinct_approved_distinct_keys=first["call_hitl_1"] != first["call_hitl_2"], same_approved_same_key=first["call_hitl_2"] == second["call_hitl_2"])
    assert report["distinct_approved_distinct_keys"] == report["same_approved_same_key"] == (not baseline)
    print(json.dumps(report))
