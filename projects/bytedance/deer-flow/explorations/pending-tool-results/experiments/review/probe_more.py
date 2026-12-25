from test_run_worker_delta_resume import _FullChannelState, _DeltaChannelState, _ids, _run_config
from test_deferred_filter_middleware import _Req, mcp_a, mcp_b, active_c
from deerflow.agents.middlewares.deferred_tool_filter_middleware import DeferredToolFilterMiddleware
from deerflow.tools.builtins.tool_search import DeferredToolCatalog, build_tool_search_tool
from deerflow.tools.builtins.present_file_tool import present_file_tool
from deerflow.agents.thread_state import merge_promoted, merge_artifacts
from deerflow.runtime.runs.worker import RunContext, run_agent
from deerflow.runtime.runs.manager import RunManager
from deerflow.runtime.runs.schemas import RunStatus
from langgraph.graph import StateGraph
from langgraph.types import Send
from langgraph.checkpoint.memory import InMemorySaver
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from types import SimpleNamespace
from typing import Annotated, TypedDict
from unittest.mock import patch, AsyncMock
import pytest, asyncio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Fields(TypedDict):
    artifacts: Annotated[list[str], merge_artifacts]
    promoted: Annotated[dict | None, merge_promoted]


class Full(_FullChannelState, Fields):
    pass


class Delta(_DeltaChannelState, Fields):
    pass


@pytest.mark.anyio
@pytest.mark.parametrize("mode,schema", [("full", Full), ("delta", Delta)])
@pytest.mark.parametrize("partial", [True, False])
async def test_more(mode, schema, partial, tmp_path):
    cat = DeferredToolCatalog((mcp_a, mcp_b))
    search = build_tool_search_tool(cat)
    mw = DeferredToolFilterMiddleware(cat.names, cat.hash)

    def visible(state):
        req = _Req([mcp_a, mcp_b, active_c], state)
        return [t.name for t in mw._filter_tools(req).overridden]

    user = HumanMessage(content="Find a and present files", id="old")
    initial = mw.before_model({"messages": [user]}, None)
    runtime = SimpleNamespace(
        state={"thread_data": {"outputs_path": str(tmp_path)}}, context={"thread_id": "interrupted-tools"}, config={}
    )
    for file in ("old", "x", "y"):
        (tmp_path / (file + ".txt")).write_text(file)
    prefix = "/mnt/user-data/outputs/"
    paths = [prefix + k + ".txt" for k in ("old", "x", "y")]
    ids = ["x", "y", "search"] + (["other"] if partial else [])
    batch = AIMessage(
        content="",
        id="batch",
        tool_calls=[
            dict(name={"search": "tool_search", "other": "other"}.get(k, "present_files"), id=k, args={}) for k in ids
        ],
    )
    saver = InMemorySaver()
    cfg = _run_config("interrupted-tools")
    calls = []
    seen = []
    saved = set()
    ready = asyncio.Event()
    save = saver.aput
    write = saver.aput_writes

    async def track(config, writes, task_id, task_path=""):
        await write(config, writes, task_id, task_path)
        for key, v in writes:
            if key == "messages" and isinstance(v, list) and isinstance(v[0], ToolMessage):
                saved.add(v[0].tool_call_id)
        if len(saved) == 3:
            ready.set()

    async def fail(config, checkpoint, metadata, new_versions):
        if metadata["step"] == 1:
            raise RuntimeError("checkpoint interrupted")
        return await save(config, checkpoint, metadata, new_versions)

    async def tools(k):
        calls.append(k)
        if k == "other":
            await asyncio.wait_for(ready.wait(), 5)
            raise RuntimeError("tool interrupted")
        if k == "search":
            u = search.func(query="select:mcp_a", tool_call_id=k).update
        else:
            u = present_file_tool.func(runtime=runtime, filepaths=[str(tmp_path / (k + ".txt"))], tool_call_id=k).update
        u["messages"][0].id = k
        return u

    def answer(state):
        seen.append(state)
        return {**mw.before_model(state, None), "messages": [AIMessage(content="done", id="answer")]}

    builder = StateGraph(schema)
    builder.add_node("tools", tools)
    builder.add_node("answer", answer)
    builder.set_conditional_entry_point(
        lambda s: "answer" if isinstance(s["messages"][-1], HumanMessage) else [Send("tools", k) for k in ids]
    )
    graph = builder.compile(checkpointer=saver)
    with (
        patch.object(saver, "aput", fail),
        patch.object(saver, "aput_writes", track),
        pytest.raises(RuntimeError, match="tool interrupted" if partial else "checkpoint interrupted"),
    ):
        await graph.ainvoke({**initial, "messages": [user, batch], "artifacts": paths[:1]}, cfg, durability="sync")
    before = await graph.aget_state(cfg)
    assert before.values["artifacts"] == paths
    assert visible(before.values) == ["mcp_a", "active_c"]
    manager = RunManager()
    record = await manager.create("interrupted-tools")
    await run_agent(
        SimpleNamespace(publish=AsyncMock(), publish_end=AsyncMock(), cleanup=AsyncMock()),
        manager,
        record,
        ctx=RunContext(checkpointer=saver, checkpoint_channel_mode=mode),
        agent_factory=lambda *, config: graph,
        graph_input={"messages": [HumanMessage(content="status?", id="new")]},
        config=_run_config("interrupted-tools"),
        stream_modes=["values"],
    )
    assert record.status == RunStatus.success
    (state,) = seen
    after = await graph.aget_state(cfg)
    assert sorted(calls) == sorted(ids)
    assert _ids(after) == _ids(before) + ["new", "answer"]
    assert visible(state) == visible(after.values) == ["active_c"]
    assert after.values["promoted"] == {"names": [], "turn_id": "new", "catalog_hash": cat.hash}
    print(mode, partial, after.values["artifacts"], state["promoted"]["names"], visible(after.values))
    assert (state["artifacts"], after.values["artifacts"], state["promoted"]) == (
        paths,
        paths,
        before.values["promoted"],
    )
