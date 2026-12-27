"""P9 compact prototype: checks downstream of the approval decision."""

from receipt_budget import call, probe
import receipt_budget as budget
from deerflow.approvals.middleware import _record_edit, _notice
from deerflow.runtime.goal_progress import approved_args_identity, _successful_operation_key
from deerflow.agents.middlewares.tool_result_meta import tool_result_for_model, TOOL_META_KEY
from deerflow.runtime.goal import format_visible_conversation
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
import json


def edited(a, b):
    mark = approved_args_identity(a, b["args"])
    mark["notice"] = _notice(a["name"], a["args"], b["args"])
    return mark


def transforms():
    def check(a, final):
        b = call("B")
        final.additional_kwargs.pop("deerflow_approved_args")
        _record_edit(final, a["id"], edited(a, b))
        key = _successful_operation_key(a, final)
        assert key == _successful_operation_key(b, budget._tm("x" * 10000, name="remote_executor")) and key
        assert "reviewer" in tool_result_for_model(final).content
        return key

    for mode in ("disk", "inline"):
        for stamp in ("proposal", "approved"):
            for command in (False, True):
                print(json.dumps(probe(mode, stamp, command, check)))


def visible(kind):
    a = dict(call("A"), name="write_file")
    b = dict(call("B"), name="write_file")
    if kind == "large":
        b["args"]["content"] = "x" * 500000
    text = [{"type": "text", "text": "ok"}] if kind == "blocks" else "x" * 4000
    status = "error" if kind in ("error", "analysis") else "success"
    result = ToolMessage(content=text, status=status, name=a["name"], tool_call_id=a["id"])
    if kind == "analysis":
        result.additional_kwargs[TOOL_META_KEY] = {"source": "content_analysis", "status": "error"}
    base = len(JsonPlusSerializer().dumps_typed(result)[1])
    other = ToolMessage(content="ok", tool_call_id="other")
    _record_edit(Command(update={"messages": [other, result]}), a["id"], edited(a, b))
    assert not other.additional_kwargs
    saved = JsonPlusSerializer().dumps_typed(result)
    loaded = JsonPlusSerializer().loads_typed(saved)
    copy = tool_result_for_model(loaded)
    assert loaded.content == text and tool_result_for_model(copy).content == copy.content
    assert "reviewer" in str(copy.content) and "x" * 5000 not in str(copy.content)
    evidence = format_visible_conversation([HumanMessage(content="test"), AIMessage(content="", tool_calls=[a]), loaded, AIMessage(content="done")])
    assert "approved path" in evidence
    if status == "error":
        assert _successful_operation_key(a, loaded) is None
    print(json.dumps(dict(kind=kind, goal_notice=True, model_notice=True, stored_content_unchanged=True, extra_bytes=len(saved[1]) - base)))


if __name__ == "__main__":
    transforms()
    for k in ("error", "analysis", "blocks", "large"):
        visible(k)
