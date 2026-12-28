"""P9 v3 independent review. Real approval graph, scripted replies and in-memory business tool."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from _agent_e2e_helpers import build_single_tool_call_model, FakeToolCallingModel
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage, HumanMessage
from langchain.tools import tool, ToolRuntime
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from test_tool_approval import response
from test_goal_operation_progress_worker import (
    _seed,
    _summary_middleware,
    _config,
    _operations,
)
from deerflow.agents.middlewares.tool_error_handling_middleware import (
    ToolErrorHandlingMiddleware,
)
from deerflow.agents.middlewares.tool_receipt_middleware import ToolReceiptMiddleware
from deerflow.agents.middlewares.tool_result_meta import (
    APPROVED_ARGS_KEY,
    tool_result_for_model,
)
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.config.app_config import AppConfig
from deerflow.config.hitl_approval_config import HitlApprovalConfig
from deerflow.runtime.goal import (
    format_visible_conversation,
    visible_conversation_signature,
)
from deerflow.runtime.goal_progress import observe_goal_operations

A, B, C = "slot-alpha", "slot-beta", "slot-gamma"


async def probe(mode="ask", kind="normal", action="edit", value=B, receipt="outer"):
    calls = []

    @tool
    def reserve(slot: str, runtime: ToolRuntime):
        """Simulate a booking."""
        calls.append(slot)
        if kind == "exception":
            raise ValueError("Unavailable")
        if kind in ("dict", "object", "dict_named"):
            msg = ToolMessage(content="OK", tool_call_id=runtime.tool_call_id)
            if kind.startswith("dict"):
                msg = {
                    "role": "tool",
                    "tool_call_id": runtime.tool_call_id,
                    "content": "OK",
                }
                if kind == "dict_named":
                    msg["name"] = "reserve"
            return Command(update={"messages": [msg]})
        return "OK"

    class Guard(AgentMiddleware):
        async def awrap_tool_call(self, request, handler):
            if kind.startswith("guard"):
                return ToolMessage(
                    content="Denied by account permission",
                    status="error",
                    name="reserve" if kind == "guard_named" else None,
                    tool_call_id=request.tool_call["id"],
                )
            return await handler(request)

    policy = HitlApprovalConfig(
        enabled=True,
        tools=["reserve"],
        default_mode=mode,
        allowed_modes=["ask", "auto", "full"],
        always_ask_tools=["reserve"] if kind == "force" else [],
    )
    app = AppConfig(
        sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"},
        hitl_approval=policy,
    )
    verdict = AsyncMock(
        return_value={
            "risk": "low",
            "outcome": kind if kind in ("allow", "deny") else "ask",
            "authorization": "explicit",
            "reason": "Fixture",
        }
    )
    approval = ToolApprovalMiddleware(policy, app_config=app, reviewer=verdict)
    chain = [approval, Guard(), ToolErrorHandlingMiddleware()]
    if receipt != "off":
        chain.insert(
            0 if receipt == "outer" else 1,
            ToolReceiptMiddleware(render_mode="delegation_only"),
        )
    model = build_single_tool_call_model(
        tool_name="reserve", tool_args={"slot": A}, tool_call_id="booking"
    )
    delivered = []

    class Capture(FakeToolCallingModel):
        def _generate(self, messages, *args, **kwargs):
            delivered.extend(m.content for m in messages if isinstance(m, ToolMessage))
            return super()._generate(messages, *args, **kwargs)

    model = Capture(responses=model.responses)
    graph = create_agent(
        model, tools=[reserve], middleware=chain, checkpointer=InMemorySaver()
    )
    config = _config("test")
    state = await graph.ainvoke(
        {"messages": [HumanMessage(content="Book a slot")]}, config
    )
    paused = bool(state.get("__interrupt__"))
    if paused:
        args = {"args": {"slot": value}} if action == "edit" else {}
        state = await graph.ainvoke(
            Command(resume=response(state, action, **args)), config
        )
    history = (await graph.aget_state(config)).values["messages"]
    proposal = next(m for m in history if isinstance(m, AIMessage) and m.tool_calls)
    result = next(m for m in history if isinstance(m, ToolMessage))
    assert proposal.tool_calls[0]["args"] == {"slot": A}
    view = tool_result_for_model(result)
    assert delivered == [view.content]
    assert "reviewer_edit" not in str(result.content)
    keys = observe_goal_operations({}, history)["seen_keys"]

    def direct(slot):
        call = {"name": "reserve", "args": {"slot": slot}, "id": "booking"}
        return observe_goal_operations(
            {},
            [
                AIMessage(content="", tool_calls=[call]),
                ToolMessage(
                    name="reserve", content=result.content, tool_call_id="booking"
                ),
            ],
        )["seen_keys"]

    report = dict(
        mode=mode,
        kind=kind,
        action=action if paused else None,
        receipt=receipt,
        review_count=verdict.await_count,
        calls=calls,
        status=result.status,
        name=result.name,
        stamp=APPROVED_ARGS_KEY in result.additional_kwargs,
        model="reviewer_edit" in view.content and value in view.content,
        evaluator="Reviewer edit:" in format_visible_conversation(history)
        and value in format_visible_conversation(history),
        goal=next((k for k in (A, B, C) if keys and direct(k) == keys), None),
    )
    print(json.dumps(report), flush=True)
    return [proposal, result]


async def compact(pair, mode):
    saver = InMemorySaver()
    accessor = await _seed(saver, mode, "review", [*pair, *_operations(range(1, 9))])
    snap = await accessor.aget(_config("review"))
    mid = _summary_middleware(keep=3)
    sources = []
    original = mid._summary_source_text

    def capture(messages):
        text = original(messages)
        sources.append(text)
        return text

    with patch.object(
        type(mid), "_summary_source_text", lambda self, messages: capture(messages)
    ):
        compacted = await mid.acompact_state(
            dict(snap.values),
            SimpleNamespace(context={}),
            force=True,
            raise_on_failure=True,
        )
    assert compacted and sources
    return {
        "mode": mode,
        "kept": any(
            getattr(m, "tool_call_id", "") == "booking"
            for m in compacted.preserved_messages
        ),
        "source": sources,
        "keys": observe_goal_operations({}, list(snap.values["messages"]))["seen_keys"],
    }


async def main():
    b = await probe()
    c = await probe(value=C)
    from deerflow.agents.middlewares.loop_detection_middleware import (
        _previous_observation,
    )

    next_reply = AIMessage(content="done")
    left_obs, right_obs = (
        _previous_observation([*b, next_reply]),
        _previous_observation([*c, next_reply]),
    )
    assert left_obs.successes and right_obs.successes
    print(
        json.dumps(
            dict(
                loop_success_equal=left_obs.successes == right_obs.successes,
                evaluator_evidence_equal=format_visible_conversation(b)
                == format_visible_conversation(c),
                evaluator_signature_equal=visible_conversation_signature(b)
                == visible_conversation_signature(c),
            )
        )
    )
    for mode in ("full", "delta"):
        left, right = await compact(b, mode), await compact(c, mode)
        source = " ".join(left["source"])
        print(
            json.dumps(
                dict(
                    checkpoint=mode,
                    kept=left["kept"],
                    summary_equal=left["source"] == right["source"],
                    summary_A=A in source,
                    summary_B=B in source,
                    summary_result="OK" in source,
                    goal_diff=left["keys"] != right["keys"],
                )
            ),
            flush=True,
        )
    for receipt in ("off", "inner"):
        await probe(receipt=receipt)
    for mode, kinds in [
        ("auto", ["normal", "allow", "deny"]),
        ("full", ["normal", "force"]),
        ("ask", ["guard", "guard_named", "exception", "dict", "dict_named", "object"]),
    ]:
        for kind in kinds:
            await probe(mode, kind)
    for ordering in ("off", "inner"):
        await probe(kind="dict", receipt=ordering)
        await probe(kind="guard", receipt=ordering)
    for action in ("approve", "reject"):
        await probe(action=action)
    await probe(value=A)


asyncio.run(main())
