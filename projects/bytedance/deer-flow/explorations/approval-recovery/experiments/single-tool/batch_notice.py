"""Show the approved path on the response copy even if a downstream step declines."""
import batch_boundary as b
import json
from concurrent.futures import ThreadPoolExecutor

p=b.p
p.HOOK=p.HOOK.replace('return h.ToolMessage(content="fixture stopped', 'result=h.ToolMessage(content="fixture stopped').replace('        result=await handler(actual)','        else:\n            result=await handler(actual)').replace(' and result.status=="success"','').replace('data["user_edit"]=msg.additional_kwargs["fixture_path"]','''data["user_edit"]={"approved_path":msg.additional_kwargs["fixture_path"],"status":msg.status}''')
p.HOOK=p.HOOK.replace("data=json.loads(copy.content)",'data=json.loads(copy.content) if copy is not msg else {"content":msg.content}')
p.GEN=p.GEN.replace('pathlib.Path(json.loads(m.content)["user_edit"]).stem','[m.tool_call_id,pathlib.Path(json.loads(m.content)["user_edit"]["approved_path"]).stem,json.loads(m.content)["user_edit"]["status"]]')
if __name__=="__main__":
    with ThreadPoolExecutor(2) as pool:
        for row in pool.map(p.run,["full-view-stop","delta-view-stop"]):
            assert row["notes"]==[["call_hitl_1","B","success"],["call_hitl_2","D","error"]]
            assert row["files"]==["B"] and row["stored"]==[["A","C"]]
            print(json.dumps(row),flush=True)
