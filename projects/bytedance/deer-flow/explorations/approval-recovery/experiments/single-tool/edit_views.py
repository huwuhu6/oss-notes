"""P9: compare message updates, Goal observations and offline provider serialization."""
import asyncio
import json
import tempfile
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from deerflow.agents.middlewares.tool_call_args import rewrite_messages_tool_call_args, rewrite_tool_call_args
from deerflow.agents.middlewares.tool_receipt import make_tool_receipt, TOOL_RECEIPT_KEY
from deerflow.runtime.checkpoint_state import CheckpointStateAccessor, build_state_mutation_graph
from langgraph.graph import START, END, MessagesState, StateGraph
from deerflow.runtime.goal_progress import observe_goal_operations


def emit(**row):
    print(json.dumps(row), flush=True)


def call(path, ident="one"):
    return dict(name="read_file", id=ident, args=dict(path=path))


def proposal(*paths):
    return AIMessage(id="proposal", content="", tool_calls=[call(p, i) for p, i in zip(paths, ("one", "two"))])


def result(content="same", ident="one"):
    return ToolMessage(content=content, name="read_file", tool_call_id=ident, id="result-"+ident)


async def checkpoints(root, mode, variant):
    config = {"configurable":{"thread_id":variant,"checkpoint_ns":""}}
    graph = build_state_mutation_graph("goal_evaluator", mode, snapshot_frequency=1000)
    db = str(root/f"{mode}-{variant}.db")
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        await saver.setup()
        access = CheckpointStateAccessor.bind(graph, saver, mode=mode)
        ai = proposal("A","C")
        cp = await access.aupdate(config, {"messages":[HumanMessage(content="read"),ai]}, as_node="goal_evaluator")
        old = (await access.aget(cp)).config
        # Simulate two writers starting from the same assistant message.
        left = rewrite_tool_call_args(ai, {"one":{"path":"B"}})
        right = rewrite_tool_call_args(ai, {"two":{"path":"D"}})
        updates = {"left_first":[left,right], "right_first":[right,left],
                   "combined":[rewrite_tool_call_args(ai, {"one":{"path":"B"},"two":{"path":"D"}})],
                   "keep":[]}[variant]
        await access.aupdate(config, {"messages":[*updates, result("B"), result("D","two")]}, as_node="goal_evaluator")
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        await saver.setup()
        access = CheckpointStateAccessor.bind(graph, saver, mode=mode)
        async def paths(c):
            messages = (await access.aget(c)).values["messages"]
            msg, = [m for m in messages if isinstance(m, AIMessage)]
            return [t["args"]["path"] for t in msg.tool_calls]
        emit(mode=mode, update=variant, before=await paths(old), after=await paths(config))


async def fanout(root, combined):
    graph = StateGraph(MessagesState)
    def branch(ident, target):
        def step(state):
            ai = state["messages"][0]
            answer = result(target, ident)
            if combined:
                answer.additional_kwargs["fixture_edit"] = target
                return {"messages":[answer]}
            return {"messages":[rewrite_tool_call_args(ai,{ident:{"path":target}}),answer]}
        return step
    for name, target in [("one","B"),("two","D")]:
        graph.add_node(name,branch(name,target))
        graph.add_edge(START,name)
    def merge(state):
        if not combined:
            return {}
        ai = state["messages"][0]
        edits = {m.tool_call_id:{"path":m.additional_kwargs["fixture_edit"]} for m in state["messages"][1:]}
        return {"messages":[rewrite_tool_call_args(ai,edits)]}
    graph.add_node("merge",merge)
    graph.add_edge(["one","two"],"merge")
    graph.add_edge("merge",END)
    config = {"configurable":{"thread_id":"fanout"}}
    async with AsyncSqliteSaver.from_conn_string(str(root/f"{combined}.db")) as saver:
        compiled = graph.compile(checkpointer=saver)
        await compiled.ainvoke({"messages":[proposal("A","C")]}, config)
        final = (await compiled.aget_state(config)).values["messages"]
        emit(fanout="merge" if combined else "per_task",
             paths=[t["args"]["path"] for t in final[0].tool_calls],
             results=sorted(m.content for m in final[1:]))


def provider():
    model = ChatOpenAI(model="gpt-4.1", api_key="offline", use_responses_api=True, use_previous_response_id=True)
    ai = proposal("A")
    ai.response_metadata = {"id":"resp_original"}
    ai.content = [dict(type="function_call", name="read_file", call_id="one", id="fc_1", arguments=json.dumps(dict(path="A")))]
    history = [HumanMessage(content="read"),ai,result()]
    for variant in ("call_only", "rewrite_all", "replay", "project_result"):
        if variant=="replay":
            view = rewrite_messages_tool_call_args(history, lambda m,c: dict(path="B"))
        else:
            view = list(history)
            if variant=="call_only":
                view[1] = ai.model_copy(update={"tool_calls":[call("B")]})
            elif variant=="rewrite_all":
                view[1] = rewrite_tool_call_args(ai, {"one":{"path":"B"}})
            else:
                view[2] = view[2].model_copy(update={"content":"User edited path A to B. Result: same"})
        payload = model._get_request_payload(view)
        items = payload["input"]
        emit(provider=variant, local=view[1].tool_calls[0]["args"]["path"],
             block=json.loads(view[1].content[0]["arguments"])["path"],
             chained="previous_response_id" in payload,
             sent_calls=[json.loads(x["arguments"])["path"] for x in items if x.get("type")=="function_call"],
             sent_results=[x["output"] for x in items if x.get("type")=="function_call_output"])


def goal():
    for storage in ("original", "executed"):
        for stamp in ("none","original","executed"):
            for note in (False,True):
                def key(source):
                    ai = proposal(source if storage=="original" else "B")
                    tool = result()
                    if stamp!="none":
                        tool.additional_kwargs[TOOL_RECEIPT_KEY] = make_tool_receipt(call(source if stamp=="original" else "B"),tool)
                    if note:
                        tool.content = f"Edited {source} to B. Result: same"
                    return observe_goal_operations({}, [ai,tool])["seen_keys"]
                a, c = key("A"), key("C")
                assert len(a)==len(c)==1
                emit(storage=storage, raw_receipt=stamp, inline_note=note, same_operation=a==c)


async def main():
    with tempfile.TemporaryDirectory() as work:
        for mode in ("full","delta"):
            for v in ("left_first","right_first","combined","keep"):
                await checkpoints(Path(work),mode,v)
        for flag in (False, True):
            await fanout(Path(work),flag)
    provider()
    goal()


if __name__=="__main__":
    asyncio.run(main())
