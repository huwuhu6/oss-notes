from __future__ import annotations
import asyncio, operator
from types import SimpleNamespace
from typing import Annotated, TypedDict
from unittest.mock import AsyncMock, patch
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph
from langgraph.types import Send
from deerflow.agents.thread_state import merge_viewed_images
from deerflow.runtime.runs.manager import RunManager
from deerflow.runtime.runs.schemas import RunStatus
from deerflow.runtime.runs.worker import RunContext, run_agent
from test_run_worker_delta_resume import _FullChannelState, _DeltaChannelState, _ids, _run_config

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class _ToolUpdates(TypedDict):
    viewed_images: Annotated[dict, merge_viewed_images]
    history: Annotated[list[str], operator.add]
    marker: str


class _FullTools(_FullChannelState, _ToolUpdates):
    pass


class _DeltaTools(_DeltaChannelState, _ToolUpdates):
    pass


@pytest.mark.parametrize(("mode", "schema"), [("full", _FullTools), ("delta", _DeltaTools)])
@pytest.mark.parametrize("partial", [False, True])
async def test_fresh_input_preserves_completed_tool_writes_without_restarting_tools(
    mode, schema, partial, tmp_path, monkeypatch
):
    """Fail the step before the next checkpoint, then submit a normal follow-up."""
    saver = InMemorySaver()
    config = _run_config("interrupted-tools")
    calls = []
    seen = []
    import base64
    from pathlib import Path
    from test_view_image_tool import PNG_BYTES, view_image_tool
    from test_view_image_middleware import _authorized_host_view, _model_request, ViewImageMiddleware
    from deerflow.agents.middlewares.dangling_tool_call_middleware import DanglingToolCallMiddleware

    path, meta = _authorized_host_view(tmp_path, monkeypatch)
    file = Path(meta["actual_path"])
    file.write_bytes(PNG_BYTES)
    data = {k + "_path": str(file.parent.parent / k) for k in ["uploads", "outputs", "workspace"]}
    runtime = SimpleNamespace(
        state={"thread_data": data}, context={"thread_id": "thread-test", "user_id": "user-test"}, config={}
    )
    images = {}

    def route(state):
        if isinstance(state["messages"][-1], HumanMessage):
            return "answer"
        return [Send("tools", key) for key in ("a", "b")]

    first_saved = asyncio.Event()
    save_writes = saver.aput_writes

    async def track_writes(config, writes, task_id, task_path=""):
        await save_writes(config, writes, task_id, task_path)
        if any(
            channel == "messages" and isinstance(value, list) and value and isinstance(value[0], ToolMessage)
            for channel, value in writes
        ):
            first_saved.set()

    async def tools(key):
        calls.append(key)
        if partial and key == "b":
            await asyncio.wait_for(first_saved.wait(), timeout=5)
            raise RuntimeError("tool interrupted")
        if key == "a":
            updates = view_image_tool.func(runtime=runtime, image_path=path, tool_call_id=key).update
            assert updates["messages"][0].content == "Successfully read image"
            updates["messages"][0].id = "result-a"
            images.update(updates["viewed_images"])
            return {
                "messages": updates["messages"],
                "viewed_images": images,
                "history": [key],
                "marker": "previous",
            }
        return {
            "messages": [ToolMessage(content=key, tool_call_id=key, id="result-b", status="error")],
            "history": [key],
        }

    def answer(state):
        seen.append(state)
        return {"messages": [AIMessage(content="done", id="answer")]}

    builder = StateGraph(schema)
    builder.add_node("tools", tools)
    builder.add_node("answer", answer)
    builder.set_conditional_entry_point(route)
    graph = builder.compile(checkpointer=saver)
    save = saver.aput

    async def fail_before_commit(config, checkpoint, metadata, new_versions):
        if metadata["step"] == 1:
            raise RuntimeError("checkpoint interrupted")
        return await save(config, checkpoint, metadata, new_versions)

    ai = AIMessage(
        content="",
        id="batch",
        tool_calls=[{"id": k, "name": "view_image" if k == "a" else "read", "args": {}} for k in ("a", "b")],
    )
    with (
        patch.object(saver, "aput", fail_before_commit),
        patch.object(saver, "aput_writes", track_writes),
        pytest.raises(RuntimeError, match="tool interrupted" if partial else "checkpoint interrupted"),
    ):
        await graph.ainvoke({"messages": [ai], "history": ["prior"]}, config, durability="sync")

    expected = ["batch", "result-a"] if partial else ["batch", "result-a", "result-b"]
    before = await graph.aget_state(config)
    assert _ids(before) == expected
    assert before.values["viewed_images"] == images
    assert before.values["history"] == (["prior", "a"] if partial else ["prior", "a", "b"])
    manager = RunManager()
    record = await manager.create("interrupted-tools")
    await run_agent(
        SimpleNamespace(publish=AsyncMock(), publish_end=AsyncMock(), cleanup=AsyncMock()),
        manager,
        record,
        ctx=RunContext(checkpointer=saver, checkpoint_channel_mode=mode),
        agent_factory=lambda *, config: graph,
        graph_input={"messages": [HumanMessage(content="status?", id="question")], "marker": "current"},
        config=_run_config("interrupted-tools"),
        stream_modes=["values"],
    )
    assert record.status == RunStatus.success
    assert sorted(calls) == ["a", "b"]
    (answer_input,) = seen
    assert [m.id for m in answer_input["messages"]] == [*expected, "question"]
    after = await graph.aget_state(config)
    assert _ids(after) == [*expected, "question", "answer"]
    for values in (answer_input, after.values):
        assert "base64," not in str(values)
        msgs = (
            DanglingToolCallMiddleware()._build_patched_messages(answer_input["messages"]) or answer_input["messages"]
        )
        req = _model_request(msgs, values.get("viewed_images"))
        req.runtime.context = runtime.context
        blocks = ViewImageMiddleware()._inject(req).messages[-1].content
        urls = [b["image_url"]["url"] for b in blocks if isinstance(b, dict) and b.get("type") == "image_url"]
        assert urls == ["data:image/png;base64," + base64.b64encode(PNG_BYTES).decode()], blocks
        assert values["viewed_images"] == images
        assert values["history"] == before.values["history"]
        assert values["marker"] == "current"
