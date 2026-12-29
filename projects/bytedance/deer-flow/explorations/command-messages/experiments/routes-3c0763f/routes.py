import asyncio

from deerflow.agents.lead_agent.agent import (
    _insert_hitl_approval_middleware,
    build_middlewares,
)
from deerflow.agents.middlewares import tool_error_handling_middleware as errors
from deerflow.agents.middlewares.tool_error_handling_middleware import (
    build_subagent_runtime_middlewares,
)
from deerflow.agents.middlewares.tool_receipt import TOOL_RECEIPT_KEY
from deerflow.agents.middlewares.tool_result_meta import TOOL_META_KEY
from deerflow.config.app_config import AppConfig
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from test_tool_approval import build_single_tool_call_model, response


@tool
def reserve(value: str) -> Command:
    """Reserve a room."""
    calls.append(value)
    return Command(
        update={
            "messages": [dict(role="tool", content="reserved", tool_call_id="call")]
        }
    )


def build(sub, handles=True):
    app = AppConfig(
        sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"},
        verification={"receipts_enabled": True},
        tool_progress={"enabled": True},
        tool_artifacts={"enabled": True, "resolve_handles_in_args": handles},
        hitl_approval={"enabled": True, "tools": ["reserve"], "default_mode": "ask"},
    )
    chain = (
        build_subagent_runtime_middlewares(app_config=app)
        if sub
        else build_middlewares({}, None, app_config=app, memory_enabled=False)
    )
    if not sub:
        _insert_hitl_approval_middleware(chain, [reserve], app, supports_resume=True)
    return [
        m
        for m in chain
        if any(
            getattr(type(m), n) != getattr(AgentMiddleware, n)
            for n in ("wrap_tool_call", "awrap_tool_call")
        )
    ]


for sub, handles in [(False, True), (False, False), (True, True)]:
    print(sub, handles, [type(m).__name__ for m in build(sub, handles)])
original = errors.normalize_tool_result
calls = []
seen = []


def record(result, **kwargs):
    seen.append(type(result).__name__)
    return original(result, **kwargs)


errors.normalize_tool_result = record


class Early(AgentMiddleware):
    async def awrap_tool_call(self, request, handler):
        return Command(
            update={
                "messages": [dict(role="tool", tool_call_id="call", content="skipped")]
            }
        )


async def run(sub, handles, action):
    seen.clear()
    calls.clear()
    chain = build(sub, handles)
    if action == "early":
        chain.insert(
            next(
                i
                for i, m in enumerate(chain)
                if isinstance(m, errors.ToolErrorHandlingMiddleware)
            ),
            Early(),
        )
    model = build_single_tool_call_model(
        tool_name="reserve", tool_args={"value": "A"}, tool_call_id="call"
    )
    graph = create_agent(
        model, tools=[reserve], middleware=chain, checkpointer=InMemorySaver()
    )
    cfg = {"configurable": {"thread_id": "test"}}
    result = await graph.ainvoke(
        {"messages": [("user", "reserve A")]}, cfg, context={"thread_id": "test"}
    )
    if not sub:
        result = await graph.ainvoke(
            Command(
                resume=response(
                    result,
                    action,
                    **({"args": {"value": "B"}} if action == "edit" else {}),
                )
            ),
            cfg,
            context={"thread_id": "test"},
        )
    (msg,) = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    print(
        sub,
        handles,
        action,
        calls,
        seen,
        msg.name,
        msg.status,
        msg.additional_kwargs.get(TOOL_META_KEY, {}).get("status"),
        msg.additional_kwargs.get(TOOL_RECEIPT_KEY, {}).get("status"),
    )


for sub, handles in [(False, True), (False, False), (True, True)]:
    for action in ["direct", "early"] if sub else ["approve", "edit", "reject"]:
        asyncio.run(run(sub, handles, action))
