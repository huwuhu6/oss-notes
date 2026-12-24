"""Run isolated failure injection cases. Only sanitized results leave the temporary directory."""
import argparse, ast, json, os, pathlib, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = 'normal reject live early pause admit consume worker before after natural writes advance next single'.split()

def summarize(root):
    rows = [json.loads(line) for line in (root/'rows').read_text().splitlines()]
    events = (root/'events').read_text().splitlines()
    calls = []
    for event in events:
        if event.startswith('model sees '):
            messages = ast.literal_eval(event.removeprefix('model sees '))
            calls.append([dict(tool='C' if i=='call_hitl_1' else i, status=s,
                               message=m if s=='error' else '') for i,s,m in messages])
    assert rows[-1]['event'] == 'finalDB'
    files = list(root.rglob('hitl-test-1.txt'))
    assert len(files) <= 1
    data = files[0].read_bytes() if files else b''
    assert data == b'ok' * events.count('written 2')
    assert len(data) <= 2
    return dict(trace=rows, model_inputs=calls, file_bytes=len(data),
                starts={i: events.count('enter C' if i=='C' else 'start '+i) for i in 'ABCD'})

def run(name):
    mode = name.split('-')[-1]
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/name
        def launch(stage):
            return subprocess.run([sys.executable,str(HERE/'probe.py'),str(path),stage],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=120).returncode
        rc = launch(mode)
        if mode in ('normal','reject','live'):
            if rc: raise RuntimeError(f'{name} control failed ({rc})')
        else:
            if rc != 77: raise RuntimeError(f'{name} missed injection ({rc})')
            rc = launch('restart')
            if rc: raise RuntimeError(f'{name} restart failed ({rc})')
        return name, summarize(path)

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('repo', type=Path)
    parser.add_argument('cases', nargs='*', default=None)
    parser.add_argument('--storage',choices=['full','delta','both'],default='full')
    parser.add_argument('--jobs',type=int,default=2)
    args=parser.parse_args()
    if set(args.cases)-set(CASES): parser.error('unknown case')
    backend=args.repo.resolve()/'backend'
    assert (backend/'tests/test_hitl_approval_api.py').is_file()
    os.environ['PYTHONPATH']=os.pathsep.join(str(backend/d) for d in ('packages/harness','packages/extension-api','.','tests'))
    modes=['full','delta'] if args.storage=='both' else [args.storage]
    names=[s+'-'+case for s in modes for case in (args.cases or CASES)]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for key,data in pool.map(run,names):
            print(json.dumps({key:data},ensure_ascii=False),flush=True)
