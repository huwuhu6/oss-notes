"""Offline Goal accounting controls. No external services."""

from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from test_tool_approval import graph_fixture, response

from app.gateway.services import normalize_input
from deerflow.agents.middlewares.tool_error_handling_middleware import ToolErrorHandlingMiddleware
from deerflow.runtime.goal_progress import observe_goal_operations
from deerflow.runtime.serialization import serialize_lc_object

KEY = "deerflow_approved_operation"


def result():
    return ToolMessage(content="written", name="external_write", tool_call_id="call", additional_kwargs={KEY: "a" * 16, "custom": "keep"})


def key(messages):
    return observe_goal_operations({}, messages)["seen_keys"]


def direct(value):
    call = {"id": "call", "name": "external_write", "args": {"value": value}}
    msg = result()
    msg.additional_kwargs.pop(KEY)
    return key([AIMessage(content="", tool_calls=[call]), msg])


def test_input():
    msg = normalize_input({"messages": [result().model_dump()]})["messages"][0]
    assert msg.additional_kwargs == {"custom": "keep"}


@pytest.mark.parametrize("as_dict", [True, False])
def test_output(as_dict):
    msg = result()
    assert serialize_lc_object(msg.model_dump() if as_dict else msg)["additional_kwargs"] == {"custom": "keep"}
    assert KEY in msg.additional_kwargs


@pytest.mark.parametrize("command", [False, True])
def test_no_approval(command):
    msg = result()
    old = result().model_copy(update={"tool_call_id": "other"})
    raw = Command(update={"messages": [old, msg]}) if command else msg
    request = SimpleNamespace(tool_call={"id": "call", "name": "external_write", "args": {}})
    ToolErrorHandlingMiddleware().wrap_tool_call(request, lambda _: raw)
    assert KEY not in msg.additional_kwargs and msg.additional_kwargs["custom"] == "keep"
    assert old.additional_kwargs["custom"] == "keep"


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
@pytest.mark.parametrize("action", ["approve", "edit", "reject"])
async def test_flow(sync, action):
    graph, cfg, calls = graph_fixture(inner=ToolErrorHandlingMiddleware())

    async def invoke(payload):
        return graph.invoke(payload, cfg) if sync else await graph.ainvoke(payload, cfg)

    pause = await invoke({"messages": [("user", "write original")]})
    assert calls == [] and not key(pause["messages"])
    extra = {"args": {"value": "B"}} if action == "edit" else {}
    done = await invoke(Command(resume=response(pause, action, **extra)))
    history = done["messages"]
    assert calls == {"edit": ["B"], "approve": ["original"], "reject": []}[action]
    expected = {"edit": direct("B"), "approve": direct("original"), "reject": []}[action]
    assert direct("B") != direct("original")
    assert key(history) == expected
    assert key([m.model_dump() for m in history]) == expected
    if action == "edit":
        msg = next(m for m in history if isinstance(m, ToolMessage))
        assert KEY in msg.additional_kwargs
        failed = msg.model_copy(update={"status": "error"})
        assert key([m if m is not msg else failed for m in history]) == []


def test_reopen(tmp_path):
    graph, cfg, calls = graph_fixture(inner=ToolErrorHandlingMiddleware())
    db = str(tmp_path / "goal.sqlite")
    with SqliteSaver.from_conn_string(db) as cp:
        graph.checkpointer = cp
        pause = graph.invoke({"messages": [("user", "write original")]}, cfg)
        graph.invoke(Command(resume=response(pause, "edit", args={"value": "B"})), cfg)
    other, _, fresh = graph_fixture(inner=ToolErrorHandlingMiddleware())
    with SqliteSaver.from_conn_string(db) as cp:
        other.checkpointer = cp
        recovered = other.get_state(cfg).values["messages"]
    assert calls == ["B"] and fresh == []
    assert key(recovered) == direct("B")
    prior = {"last_evaluation": {"operation_progress": {"version": 1, "seen_keys": direct("B")}}}
    assert observe_goal_operations(prior, recovered)["new_keys"] == 0


@pytest.mark.parametrize("value", [None, "short", "z" * 16, 42, {"old": True}])
def test_legacy(value):
    call = {"id": "call", "name": "external_write", "args": {"value": "original"}}
    msg = result()
    msg.additional_kwargs = {} if value is None else {KEY: value}
    assert key([AIMessage(content="", tool_calls=[call]), msg]) == direct("original")


@pytest.mark.parametrize("name", ["send_email", "write_file"])
def test_description(name):
    from deerflow.agents.middlewares.tool_receipt import operation_args_digest

    a = operation_args_digest(name, {"description": "A"})
    b = operation_args_digest(name, {"description": "B"})
    assert (a == b) == (name == "write_file")


@pytest.mark.parametrize("container", [list, tuple, None])
def test_command(container):
    from deerflow.agents.middlewares.tool_result_meta import set_approved_operation

    other = result().model_copy(update={"tool_call_id": "other"})
    msg = result()
    cmd = Command(update={"messages": container([msg, other]) if container else msg})
    assert set_approved_operation(cmd, "b" * 16, call_id="call") is cmd
    assert msg.additional_kwargs[KEY] == "b" * 16
    assert other.additional_kwargs[KEY] == "a" * 16


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [True, False])
async def test_business_tool(error):
    from langchain.agents import create_agent
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import InMemorySaver
    from test_tool_approval import AppConfig, HitlApprovalConfig, ToolApprovalMiddleware, build_single_tool_call_model

    calls = []

    @tool
    def external_write(value: str) -> ToolMessage:
        """Record the submitted value."""
        calls.append(value)
        return ToolMessage(tool_call_id="call", name="external_write", status="error" if error else "success", content="failed" if error else "written", additional_kwargs={KEY: "a" * 16})

    policy = HitlApprovalConfig(enabled=True, tools=["external_write"], default_mode="ask")
    app = AppConfig(sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"}, hitl_approval=policy)
    model = build_single_tool_call_model(tool_name="external_write", tool_args={"value": "original"}, tool_call_id="call")
    graph = create_agent(model, tools=[external_write], middleware=[ToolApprovalMiddleware(policy, app_config=app), ToolErrorHandlingMiddleware()], checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "business"}}
    pause = await graph.ainvoke({"messages": [("user", "write original")]}, cfg)
    done = await graph.ainvoke(Command(resume=response(pause, "edit", args={"value": "B"})), cfg)
    assert calls == ["B"]
    msg = next(m for m in done["messages"] if isinstance(m, ToolMessage))
    assert msg.status == ("error" if error else "success")
    assert (KEY in msg.additional_kwargs) == (not error)
    assert key(done["messages"]) == ([] if error else direct("B"))


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("nested", [False, True])
def test_command_dict(enabled, nested):
    from langchain.agents import create_agent
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import InMemorySaver
    from test_tool_approval import AppConfig, HitlApprovalConfig, ToolApprovalMiddleware, build_single_tool_call_model

    calls = []

    @tool
    def external_write(value: str) -> Command:
        """Record the submitted value."""
        calls.append(value)
        row = dict(role="tool", tool_call_id="call", content="written", name="external_write")
        if nested:
            row["additional_kwargs"] = {KEY: "a" * 16}
        else:
            row[KEY] = "a" * 16
        return Command(update={"messages": [row]})

    policy = HitlApprovalConfig(enabled=enabled, tools=["external_write"], default_mode="ask")
    app = AppConfig(sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"}, hitl_approval=policy)
    model = build_single_tool_call_model(tool_name="external_write", tool_args={"value": "original"}, tool_call_id="call")
    layers = [ToolErrorHandlingMiddleware()]
    if enabled:
        layers.insert(0, ToolApprovalMiddleware(policy, app_config=app))
    graph = create_agent(model, tools=[external_write], middleware=layers, checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "cmd"}}
    done = graph.invoke({"messages": [("user", "write original")]}, cfg)
    if enabled:
        done = graph.invoke(Command(resume=response(done, "edit", args={"value": "B"})), cfg)
    expected = "B" if enabled else "original"
    assert calls == [expected]
    msg = next(m for m in done["messages"] if isinstance(m, ToolMessage))
    assert key(done["messages"]) == direct(expected), msg.additional_kwargs
    assert (KEY in msg.additional_kwargs) == enabled
