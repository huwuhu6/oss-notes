from pathlib import Path
import sys, tempfile, subprocess, os
source=Path('probe.py').read_text().split("        pending = inspect('beforeAction')")[0]
source+='''
        print("READY",tid,flush=True)
        for line in sys.stdin:
            method,suffix,body=json.loads(line)
            assert suffix in ("","/history","/runs","/runs/stream","/state","/inputs","/tool-approvals","/coordination-tasks")
            if suffix=="/runs/stream":
                responses=body["command"]["resume"]["responses"]
                assert len(responses)==1 and responses[0]["request_id"]==req
            r=c.request(method,f"/api/threads/{tid}"+suffix,json=body,headers={"X-CSRF-Token":csrf})
            if suffix=="/runs/stream":
                db("submit")
            print("RESULT",json.dumps([r.status_code,r.headers.get("content-type"),r.text]),flush=True)
'''
backend=Path(sys.argv[1]).resolve()/'backend'
os.environ['PYTHONPATH']=os.pathsep.join(str(backend/d) for d in ('packages/harness','packages/extension-api','.','tests'))
with tempfile.TemporaryDirectory() as work:
    home=Path(work)/'full-early'
    script=Path(work)/'test.py'
    script.write_text(source)
    cmd=[sys.executable,str(script),str(home)]
    rc=subprocess.run(cmd+['early'],stdout=subprocess.DEVNULL).returncode
    assert rc==77,rc
    subprocess.run(cmd+['restart'],check=True)
    print((home/'rows').read_text())
