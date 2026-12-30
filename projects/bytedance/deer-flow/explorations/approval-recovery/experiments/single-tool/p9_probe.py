"""Run from backend with tests on PYTHONPATH. No provider calls."""

import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from _agent_e2e_helpers import build_single_tool_call_model
from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from deerflow.agents.middlewares.tool_error_handling_middleware import ToolErrorHandlingMiddleware
from deerflow.agents.middlewares.tool_result_meta import APPROVED_ARGS_KEY
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.approvals.policy import canonical_json
from deerflow.config.app_config import AppConfig
from deerflow.config.hitl_approval_config import HitlApprovalConfig
from deerflow.runtime.goal import format_visible_conversation

if "--candidate" in sys.argv:
    import p9_candidate  # noqa: F401

config = {"configurable": {"thread_id": "p9"}}
policy = HitlApprovalConfig(enabled=True, tools=["dispatch"], default_mode="ask")
app = AppConfig(sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"}, hitl_approval=policy)
long = "x" * 5000


def agent(saver, mode="keep"):
    @tool
    def dispatch(payload: dict) -> str:
        """Simulate dispatch."""
        items = payload["items"]
        assert items == ["B"]
        if mode == "clear":
            items.clear()
        if mode == "grow":
            items.append(long)
        return "OK"

    model = build_single_tool_call_model(tool_name="dispatch", tool_args={"payload": {"items": ["A"]}}, tool_call_id="call")
    return create_agent(model, tools=[dispatch], middleware=[ToolApprovalMiddleware(policy, app_config=app)], checkpointer=saver), model


def execute(graph, sync):
    def run(data):
        return graph.invoke(data, config) if sync else asyncio.run(graph.ainvoke(data, config))

    action = run({"messages": [("user", "dispatch")]})["__interrupt__"][0].value["actions"][0]
    run(
        Command(
            resume={
                "responses": [
                    {"tool_call_id": "call", "request_id": action["request_id"], "option_id": "edit", "args": {"payload": {"items": ["B"]}}}
                ]
            }
        )
    )


def result(history):
    return next(m for m in history if isinstance(m, ToolMessage))


def report(case, graph, model):
    history = graph.get_state(config).values["messages"]
    assert history[1].tool_calls[0]["args"]["payload"]["items"] == ["A"]
    assert result(history).content == "OK"
    changes = result(history).additional_kwargs.get(APPROVED_ARGS_KEY, {}).get("changes", [])
    try:
        size = len(canonical_json(changes).encode())
    except TypeError:
        size = "bytes"

    def request():
        req = ModelRequest(model=model, messages=history[:-1])
        content = result(ToolErrorHandlingMiddleware()._model_request(req).messages).content
        return "" if content == "OK" else json.loads(content)["reviewer_edit"]

    def read(fn):
        try:
            text = fn()
            if "Reviewer edit: " in text:
                text = json.JSONDecoder().raw_decode(text.split("Reviewer edit: ", 1)[1])[0]
            if case == "none":
                assert "original proposal" not in text
                return "absent"
            assert "original proposal" in text
        except TypeError as exc:
            return str(exc)
        return next(
            (
                label
                for token, label in [
                    ('"removed":true', "removed"),
                    ('"omitted":true', "path-only"),
                    (long, "5000x"),
                    ("x" * 997, "long"),
                    ("中" * 333, "unicode"),
                    ('"value":[]', "empty"),
                    ('"B"', "B"),
                    ("omitted", "omitted"),
                ]
                if token in text
            ),
            "other",
        )

    if case.endswith(("-clear", "-keep", "-grow")):
        assert changes[0]["value"] in ([], ["B"], ["B", long])
    model_view, goal_view = read(request), read(lambda: format_visible_conversation(history))
    assert model_view == goal_view != "other"
    if "--candidate" in sys.argv:
        expected = {"limit": "long", "removed": "removed", "path-only": "path-only", "none": "absent"}
        if case.startswith(("sync-", "async-")):
            assert changes == [{"path": ["payload", "items"], "value": ["B"]}]
            assert model_view == "B"
        else:
            assert model_view == expected.get(case, "omitted")
    print(case, size if case != "none" else "-", model_view, goal_view)


for sync in (True, False):
    for mode in ("keep", "clear", "grow"):
        graph, model = agent(InMemorySaver(), mode)
        execute(graph, sync)
        report(("sync" if sync else "async") + "-" + mode, graph, model)

for case, value in [
    ("binary", b"raw"),
    ("large", long),
    ("limit", "x" * 997),
    ("plus1", "x" * 998),
    ("unicode", "中" * 333),
    ("bad-path", "B"),
    ("removed", None),
    ("path-only", None),
    ("mixed", None),
    ("none", None),
]:
    with TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "p9.sqlite")
        with SqliteSaver.from_conn_string(db) as saver:
            graph, model = agent(saver)
            execute(graph, True)
            message = result(graph.get_state(config).values["messages"])
            edit = message.additional_kwargs[APPROVED_ARGS_KEY]
            edit["changes"] = [{"path": ["p"], "value": value}]
            if case == "bad-path":
                edit["changes"][0]["path"] = "p"
            if case == "removed":
                edit["changes"] = [{"path": ["p"], "removed": True}]
            if case == "path-only":
                edit["changes"] = [{"path": ["p"], "omitted": True}]
            if case == "mixed":
                edit["changes"] = [{"path": ["p"], "value": "B"}, {"path": ["q"], "value": long}]
            if case == "none":
                del message.additional_kwargs[APPROVED_ARGS_KEY]
            graph.update_state(config, {"messages": [message]}, as_node="tools")
        with SqliteSaver.from_conn_string(db) as saver:
            graph, model = agent(saver)
            report(case, graph, model)
