"""Read back the approved workspace file using only the model-facing notice."""

import json
from concurrent.futures import ThreadPoolExecutor
import view_gateway as v

# Reuse the previous fixture's isolated Gateway and file assertions, without its edit hook.
v.HOOK = """
report = {"actual": "P9-B.txt" if os.environ["P2_ACTION"] == "edit" else "hitl-test-1.txt"}
"""
v.READ = v.READ.replace(
    'target = received.get("user_edit",{}).get("path",proposal)',
    """
                notice = received.get("reviewer_edit")
                target = json.loads(notice.split("approved path is ",1)[1].removesuffix(".")) if notice else proposal
                report["notice"] = notice""",
)
if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        for row in pool.map(
            v.run, ["full-approve-review", "full-edit-review", "delta-edit-review"]
        ):
            assert row["read_ok"] and row["result"] == "OK"
            assert row["proposal"].endswith("/hitl-test-1.txt")
            assert row["next_read"].endswith("/" + row["actual"])
            assert bool(row["notice"]) == ("-edit-" in row["case"])
            print(json.dumps(row), flush=True)
