"""Run against the P9 candidate plus compact-view experimental patch."""
import receipt_order as r
import json
from concurrent.futures import ThreadPoolExecutor
b=r.b
b.HOOK+='''
from deerflow.runtime.goal import format_visible_conversation
from deerflow.runtime.goal_progress import observe_goal_operations
from langchain_core.messages import HumanMessage
'''
b.GEN=b.GEN.replace('        notes=sorted','''        notices=[]
        for t in ai.tool_calls:
            m=next(i for i in messages if isinstance(i,h.ToolMessage) and i.tool_call_id==t["id"])
            notices.append(json.loads(m.content).get("reviewer_edit","") if "reviewer_edit" in m.content else "")
        notes=sorted''').replace("receipts=keys","receipts=keys,notices=notices")
b.SUBMIT+='''
        report=json.loads((root/"report").read_text())
        evidence=format_visible_conversation(state)
        report["goal_paths"]=[k for k in ("B","D") if k+".txt" in evidence]
        report["seen"]=len(observe_goal_operations({},state)["seen_keys"])
        report["raw_unchanged"]=all("reviewer_edit" not in str(m["content"]) and "reviewer changed" not in str(m["content"]) for m in state if m["type"]=="tool")
        (root/"report").write_text(json.dumps(report))
'''
if __name__=="__main__":
    with ThreadPoolExecutor(3) as pool:
        for row in pool.map(b.run,["full-resolve-edit","delta-noresolve-edit","full-resolve-reject"]):
            print(json.dumps(row),flush=True)
            assert row["status"]=="success" and row["raw_unchanged"]
            assert row["seen"]==len(row["files"]) and row["goal_paths"]==row["files"]
            assert all((path+".txt" in notice)==(path in row["files"]) for path,notice in zip(["B","D"],row["notices"]))
