"""Native non-file tools with in-memory hosts. No model or scheduler service calls."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from _agent_e2e_helpers import build_single_tool_call_model
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from test_tool_approval import response

from deerflow.agents.middlewares.tool_result_meta import tool_result_for_model
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.config.app_config import AppConfig
from deerflow.config.hitl_approval_config import HitlApprovalConfig
from deerflow.runtime.goal import format_visible_conversation
from deerflow.runtime.goal_progress import observe_goal_operations
from deerflow.scheduler.runtime import SCHEDULER_CAPABILITY_CONTEXT_KEY
from deerflow.tools.builtins.background_tasks_tool import list_background_tasks
from deerflow.tools.scheduled_tasks import schedule_task


async def run(tool, before, after):
    policy = HitlApprovalConfig(enabled=True, tools=[tool.name], default_mode="ask")
    app = AppConfig(
        sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"},
        hitl_approval=policy,
        scheduler={"enabled": True, "tool_enabled": True},
    )
    model = build_single_tool_call_model(
        tool_name=tool.name, tool_args=before, tool_call_id="call"
    )
    graph = create_agent(
        model,
        tools=[tool],
        middleware=[ToolApprovalMiddleware(policy, app_config=app)],
        checkpointer=InMemorySaver(),
    )
    thread = {"configurable": {"thread_id": "native"}}
    host = SimpleNamespace(
        mode="interactive",
        manage=AsyncMock(return_value={"ok": True}),
        stop_current_schedule=AsyncMock(),
        list_tasks=AsyncMock(return_value=[]),
    )
    ctx = {
        "thread_id": "native",
        "thread_incarnation": "current",
        "user_id": "owner",
        "app_config": app,
        SCHEDULER_CAPABILITY_CONTEXT_KEY: host,
    }
    with patch(
        "deerflow.tools.builtins.background_tasks_tool.get_mcp_task_submitter",
        return_value=host,
    ):
        pause = await graph.ainvoke(
            {"messages": [("user", "test")]}, thread, context=ctx
        )
        reply = (
            response(pause, "edit", args=after)
            if before != after
            else response(pause, "approve")
        )
        await graph.ainvoke(Command(resume=reply), thread, context=ctx)
    history = (await graph.aget_state(thread)).values["messages"]
    proposal = next(m for m in history if isinstance(m, AIMessage) and m.tool_calls)
    result = next(m for m in history if isinstance(m, ToolMessage))
    assert proposal.tool_calls[0]["args"] == before
    if tool is schedule_task:
        host.manage.assert_awaited_once_with(
            action=after["action"],
            request={k: v for k, v in after.items() if k != "action"},
        )
    else:
        host.list_tasks.assert_awaited_once()
        assert host.list_tasks.await_args.kwargs["active_only"] is after["active_only"]
    view = json.loads(tool_result_for_model(result).content)
    notice = view.get("reviewer_edit")
    if before != after:
        assert view["content"] == result.content
        expected = "10:00" if tool is schedule_task else "true"
        assert expected in notice and expected in format_visible_conversation(history)
    else:
        assert notice is None
    keys = observe_goal_operations({}, history)["seen_keys"]
    assert len(keys) == 1
    print(
        json.dumps(
            dict(
                tool=tool.name,
                proposal=before,
                submitted=after,
                result=result.content,
                notice=notice,
                goal=keys,
            )
        ),
        flush=True,
    )
    return keys


async def main():
    def at(hour):
        return {
            "action": "update",
            "task_id": "demo",
            "schedule_type": "once",
            "schedule_spec": {"run_at": f"2027-01-05T{hour}:00:00"},
        }

    for tool, a, b in [
        (schedule_task, at("09"), at("10")),
        (list_background_tasks, {"active_only": False}, {"active_only": True}),
    ]:
        direct_a = await run(tool, a, a)
        edited_b = await run(tool, a, b)
        direct_b = await run(tool, b, b)
        assert direct_a != edited_b == direct_b


asyncio.run(main())
