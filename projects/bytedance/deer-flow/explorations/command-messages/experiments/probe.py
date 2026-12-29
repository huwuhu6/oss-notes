from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from test_tool_approval import build_single_tool_call_model
from deerflow.agents.middlewares.tool_error_handling_middleware import ToolErrorHandlingMiddleware
from deerflow.agents.middlewares.tool_receipt_middleware import ToolReceiptMiddleware
from deerflow.agents.middlewares.tool_result_meta import TOOL_META_KEY
from deerflow.agents.middlewares.tool_receipt import extract_tool_receipts
import asyncio
from dataclasses import replace
from langchain_core.messages import convert_to_messages
from deerflow.agents.middlewares import tool_error_handling_middleware as errors
from test_command_tool_result_semantics import _progress_mw, _request

original = errors.normalize_tool_result


def prototype(result, *, tool_call_id):
    # Only the list form exercised by this probe.
    if isinstance(result, Command) and isinstance(result.update, dict) and isinstance(result.update.get("messages"), list):
        messages = list(result.update["messages"])
        for i, row in enumerate(messages):
            if isinstance(row, dict) and row.get("role", row.get("type")) == "tool" and row.get("tool_call_id") == tool_call_id:
                messages[i], = convert_to_messages([row])
        if any(a is not b for a, b in zip(messages, result.update["messages"])):
            result = replace(result, update={**result.update, "messages": messages})
    return original(result, tool_call_id=tool_call_id)


def progress(kind):
    mw = _progress_mw()
    req = _request(tool_name="web_search", tool_call_id="call")
    data = dict(content="Error: unavailable", name="web_search", tool_call_id="call")
    msg = ToolMessage(**data) if kind == "object" else {kind: "tool", **data}
    cmd = Command(update={"messages": [msg]})
    mw.wrap_tool_call(req, lambda r: ToolErrorHandlingMiddleware().wrap_tool_call(r, lambda _: cmd))
    state = mw._phase_states.get("t1", {}).get("web_search")
    print("progress", kind, getattr(state, "consecutive_problems", None))




async def run(kind, content, async_mode):
    @tool
    def reserve(value: str) -> Command:
        """Reserve a meeting room."""
        data = dict(content=content, name="reserve", tool_call_id="call")
        msg = ToolMessage(**data) if kind == "object" else {kind: "tool", **data}
        return Command(update={"messages": [msg]})

    model = build_single_tool_call_model(tool_name="reserve", tool_args={"value": "A"}, tool_call_id="call")
    graph = create_agent(model, tools=[reserve], middleware=[ToolReceiptMiddleware(), ToolErrorHandlingMiddleware()])
    state = {"messages": [("user", "reserve A")]}
    result = await graph.ainvoke(state) if async_mode else graph.invoke(state)
    messages = result["messages"]
    msg, = [m for m in messages if isinstance(m, ToolMessage)]
    receipts = extract_tool_receipts(messages)
    print(async_mode, kind, content, msg.additional_kwargs.get(TOOL_META_KEY, {}).get("status"), [r["status"] for r in receipts])


import sys
if "--tests" in sys.argv:
    import pytest
    errors.normalize_tool_result = prototype
    raise SystemExit(pytest.main(["-q", *sys.argv[2:]]))

for fn in (original, prototype):
    print(fn.__name__)
    errors.normalize_tool_result = fn
    for kind in ("object", "role", "type"):
        progress(kind)
        for flag in (False, True):
            for content in ("reserved", "Error: unavailable"):
                asyncio.run(run(kind, content, flag))
