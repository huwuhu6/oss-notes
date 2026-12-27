"""Run the offline P9 candidate with separate SQLite writer and reader processes."""
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace


async def phase(root, writing):
    import test_goal_operation_progress_worker as w
    from test_tool_approval import Command, graph_fixture, response
    from deerflow.runtime.goal_progress import APPROVED_ARGS_KEY

    async def unresolved(*args, **kwargs):
        return w.GoalEvaluation(satisfied=False, blocker="goal_not_met_yet", reason="Offline", evidence_summary="")

    w.worker.evaluate_goal_completion = unresolved
    for mode in ("full", "delta"):
        async with w.AsyncSqliteSaver.from_conn_string(str(root / (mode + ".db"))) as saver:
            await saver.setup()
            if writing:
                graph, config, calls = graph_fixture()
                paused = await graph.ainvoke({"messages": [("user","write original")]}, config)
                result = await graph.ainvoke(Command(resume=response(paused,"edit",args={"value":"revised"})), config)
                assert calls == ["revised"]
                messages = [m for m in result["messages"] if isinstance(m, (w.ToolMessage,w.AIMessage))]
                accessor = await w._seed(saver, mode, mode, [*w._operations(range(10,20)), *messages])
                snapshot = await accessor.aget(w._config(mode))
                summarizer = w._summary_middleware(keep=3)
                compact = await summarizer.acompact_state(dict(snapshot.values), SimpleNamespace(context={}), force=True, raise_on_failure=True)
                assert compact and summarizer.summary_call_count > 0
                await accessor.aupdate(w._config(mode), {"messages":[w.RemoveMessage(id=w.REMOVE_ALL_MESSAGES),*compact.preserved_messages],"summary_text":compact.summary_text},as_node="goal_evaluator")
                continue
            accessor = w._accessor(saver, mode)
            snapshot = await accessor.aget(w._config(mode))
            tool, = [m for m in snapshot.values["messages"] if isinstance(m,w.ToolMessage)]
            assert APPROVED_ARGS_KEY in tool.additional_kwargs
            counts = []
            for n,value in enumerate((None,"revised","original")):
                if n:
                    call = dict(name="external_write",id=f"new-{n}",args={"value":value})
                    messages = [w.AIMessage(content="",tool_calls=[call]),w.ToolMessage(content=tool.content,name=tool.name,tool_call_id=call["id"]),w.AIMessage(content="More work")]
                    await w._append_turn(accessor,mode,messages,turn=n+1)
                _, state = await w._decide(saver,accessor,mode)
                counts.append(state["no_progress_count"])
            assert counts == [0,1,0], counts
            print(json.dumps(dict(mode=mode,retained_edit=True,no_progress=counts)))


if __name__ == "__main__":
    if len(sys.argv)==1:
        with tempfile.TemporaryDirectory() as work:
            for stage in ("write","read"):
                subprocess.run([sys.executable,__file__,work,stage],check=True,timeout=180)
    else:
        asyncio.run(phase(Path(sys.argv[1]),sys.argv[2]=="write"))
