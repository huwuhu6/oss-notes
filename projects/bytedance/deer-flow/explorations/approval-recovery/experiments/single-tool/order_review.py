"""Exercise the receipt anchor on a native approval batch, without applying #9317."""

from concurrent.futures import ThreadPoolExecutor
import json
import compact_gateway as c

b = c.b
b.HOOK += """
import importlib
lead=importlib.import_module("deerflow.agents.lead_agent.agent")
orig_insert=lead._insert_hitl_approval_middleware
def insert(chain,*a,**kw):
    orig_insert(chain,*a,**kw)
    if variant=="anchor":
        approval=next(x for x in chain if isinstance(x,M))
        chain.remove(approval)
        assert not any(type(m).__name__=="ArtifactResolutionMiddleware" for m in chain)
        index=next(i for i,m in enumerate(chain) if type(m).__name__=="ToolReceiptMiddleware")
        chain.insert(index+1,approval)
mp.setattr(lead,"_insert_hitl_approval_middleware",insert)
"""
if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        for row in pool.map(b.run, ["full-noresolve-reject", "full-anchor-reject"]):
            print(json.dumps(row), flush=True)
            assert (
                row["status"] == "success"
                and row["files"] == ["B"]
                and row["seen"] == 1
            )
            assert row["receipts"] == (
                ["proposal", "proposal"]
                if "anchor" in row["case"]
                else ["approved", "absent"]
            )
