"""Observe loop scope and inject a controlled refusal downstream of approval."""
import batch_probe as p
import json
from concurrent.futures import ThreadPoolExecutor

p.HOOK+='''
from deerflow.agents.middlewares.loop_detection_middleware import LoopDetectionMiddleware as L
track=L._track_and_check
scopes=[]
def trace(self,state,runtime):
    key=self._run_scope_key(runtime)
    scopes.append((key,bool(self._history.get(key))))
    return track(self,state,runtime)
mp.setattr(L,"_track_and_check",trace)
'''
p.HOOK=p.HOOK.replace("        result=await handler(actual)", """
        if os.environ["SECOND"]=="stop" and actual.tool_call["id"]=="call_hitl_2":
            return h.ToolMessage(content="fixture stopped before write",status="error",name="write_file",tool_call_id="call_hitl_2")
        result=await handler(actual)""")
p.SUBMIT+='''
        report.update(loop_checks=len(scopes),scope_count=len({k for k,_ in scopes}),history_before=[v for _,v in scopes],
                      results=sorted([m["tool_call_id"],m.get("status")] for m in state if m["type"]=="tool"))
        (root/"report").write_text(json.dumps(report))
'''
if __name__=="__main__":
    with ThreadPoolExecutor(2) as pool:
        for row in pool.map(p.run,["full-pre-edit","full-pre-stop","full-post-stop","full-view-stop"]):
            print(json.dumps(row),flush=True)
