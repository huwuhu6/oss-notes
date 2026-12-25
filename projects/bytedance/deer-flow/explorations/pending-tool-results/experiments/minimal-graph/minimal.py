"""No DeerFlow, API, or model. Test three branches from copies of the same SQLite state."""
from typing import Annotated, TypedDict
from pathlib import Path
import os, operator, json, sqlite3, subprocess, tempfile, time, sys
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Send, Command

class State(TypedDict):
    log: Annotated[list[str], operator.add]

def build(saver, path, partial):
    def dispatch(state):
        if state['log'][-1] != 'first':
            return END
        return [Send('task', name) for name in 'ABCD']
    def task(name):
        if partial and name == 'C':
            time.sleep(20)
        with (path/'ran').open('a') as out:
            print(name, file=out, flush=True)
            os.fsync(out.fileno())
        return {'log':[name]}
    graph=StateGraph(State)
    graph.add_node('task',task)
    graph.add_conditional_edges(START,dispatch)
    graph.add_edge('task',END)
    return graph.compile(checkpointer=saver)

cfg={'configurable':{'thread_id':'T'}}
def crash(path,partial):
    class Failpoint(SqliteSaver):
        def put(self, config, checkpoint, metadata, new_versions):
            # Delay saving the next full snapshot so pending task writes commit first.
            if len(checkpoint['channel_values'].get('log',[]))>1:
                time.sleep(10)
            return super().put(config,checkpoint,metadata,new_versions)
        def put_writes(self,config,writes,task_id,task_path=''):
            super().put_writes(config,writes,task_id,task_path)
            with sqlite3.connect(path/'base') as conn:
                count=conn.execute("select count(*) from writes where channel='log' and checkpoint_id=(select max(checkpoint_id) from checkpoints)").fetchone()[0]
            if count==(3 if partial else 4):
                os._exit(77)
    saver=Failpoint(sqlite3.connect(path/'base',check_same_thread=False))
    build(saver,path,partial).invoke({'log':['first']},cfg,durability='sync')

def test(path,partial):
    rc=subprocess.run([sys.executable,__file__,str(path),str(int(partial))],timeout=35).returncode
    assert rc==77,rc
    assert sorted((path/'ran').read_text().split())==list('ABD' if partial else 'ABCD')
    for method in ['fresh','resume','command']:
        with sqlite3.connect(path/'base') as src, sqlite3.connect(path/method) as dst:
            src.backup(dst)
        (path/'ran').write_text('')
        with SqliteSaver.from_conn_string(str(path/method)) as saver:
            g=build(saver,path,False)
            raw=saver.get_tuple(cfg)
            before=g.get_state(cfg)
            assert saver.get_tuple(cfg).checkpoint['id']==raw.checkpoint['id']
            msg={'log':['followup']}
            if method=='resume':
                g.invoke(None,cfg)
            output=g.invoke(Command(update=msg) if method=='command' else msg,cfg)
            print(json.dumps(dict(partial=partial,method=method,stored=raw.checkpoint['channel_values']['log'],
                view=before.values['log'],next=list(before.next),output=output['log'],
                ran=(path/'ran').read_text().split())))
if __name__=='__main__':
    if len(sys.argv)>1:
        crash(Path(sys.argv[1]),bool(int(sys.argv[2])))
    else:
        for partial in [False,True]:
            with tempfile.TemporaryDirectory() as name:
                test(Path(name),partial)
