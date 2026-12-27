"""Observe real stamped argument identities without altering approval or receipt code."""
import batch_probe as b
from concurrent.futures import ThreadPoolExecutor
import json

b.HOOK=b.HOOK.split("wrap=M.awrap_tool_call")[0]+'''
from deerflow.agents.middlewares.tool_receipt import make_tool_receipt, TOOL_RECEIPT_KEY
cfg=h.get_app_config()
cfg.verification.receipts_enabled=True
cfg.tool_artifacts.enabled=True
cfg.tool_artifacts.resolve_handles_in_args=variant=="resolve"
'''
b.GEN=b.GEN.replace('        notes=sorted', '''
        keys=[]
        for t in ai.tool_calls:
            observed=next(m for m in messages if isinstance(m,h.ToolMessage) and m.tool_call_id==t["id"])
            approved=dict(t["args"],path="/mnt/user-data/workspace/"+("B" if t["id"]=="call_hitl_1" else "D")+".txt")
            digest=observed.additional_kwargs.get(TOOL_RECEIPT_KEY,{}).get("args_sha256")
            keys.append("proposal" if digest==make_tool_receipt(t,observed)["args_sha256"] else
                        "approved" if digest==make_tool_receipt(dict(t,args=approved),observed)["args_sha256"] else "unmatched" if digest else "absent")
        notes=sorted''').replace("notes=notes","receipts=keys")
if __name__=="__main__":
    with ThreadPoolExecutor(2) as pool:
        for row in pool.map(b.run,["full-resolve-edit","full-noresolve-edit"]):
            assert row["status"]=="success" and row["files"]==["B","D"]
            print(json.dumps(row),flush=True)
