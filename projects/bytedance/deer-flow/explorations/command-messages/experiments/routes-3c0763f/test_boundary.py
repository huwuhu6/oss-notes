import pytest
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from deerflow.agents.middlewares.tool_result_meta import normalize_tool_result, TOOL_META_KEY
from deerflow.agents.thread_state import merge_message_writes
from langgraph.graph.message import add_messages


@pytest.mark.parametrize("container", [tuple, list])
@pytest.mark.parametrize("field", ["role", "type"])
def test_mixed(container, field):
    other = {field: "tool", "tool_call_id": "other", "content": "untouched"}
    bad = {field: "tool", "tool_call_id": "call"}
    user = {field: "user", "content": "question", "tool_call_id": "call"}
    row = {field: "tool", "tool_call_id": "call", "content": "Error: unavailable", "additional_kwargs": {"note": "keep"}}
    rows = container([other, bad, user, row])
    state = ["old"]
    cmd = Command(goto="next", update={"messages": rows, "history": state})
    result = normalize_tool_result(cmd, tool_call_id="call")
    out = result.update["messages"]
    assert isinstance(out, container) and result.goto == "next" and result.update["history"] is state
    assert all(a is b for a, b in zip(rows[:3], out[:3]))
    assert isinstance(out[3], ToolMessage)
    assert out[3].additional_kwargs[TOOL_META_KEY]["status"] == "error"
    assert out[3].additional_kwargs["note"] == "keep"
    assert row["additional_kwargs"] == {"note": "keep"}
    assert normalize_tool_result(result, tool_call_id="call") is result
    assert normalize_tool_result(cmd, tool_call_id="else") is cmd


@pytest.mark.parametrize("field", ["role", "type"])
@pytest.mark.parametrize("delta", [True, False])
def test_state_only(field, delta):
    rows = [{field: "tool", "content": "done", "tool_call_id": "call"}]
    (msg,) = merge_message_writes([], [rows]) if delta else add_messages([], rows)
    assert isinstance(msg, ToolMessage)
    assert TOOL_META_KEY not in msg.additional_kwargs
