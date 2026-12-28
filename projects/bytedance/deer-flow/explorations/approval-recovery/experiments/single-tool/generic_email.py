"""Offline approval graph and Chat Completions serialization. No external mail or model calls."""

import json

from _agent_e2e_helpers import build_single_tool_call_model
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from test_tool_approval import response

from deerflow.agents.middlewares.tool_result_meta import tool_result_for_model
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.config.app_config import AppConfig
from deerflow.config.hitl_approval_config import HitlApprovalConfig
from deerflow.runtime.goal import format_visible_conversation


def run(pii, body):
    submitted = []

    @tool
    def send_email(recipient: str, body: str) -> str:
        """Record a synthetic message in memory."""
        submitted.append({"recipient": recipient, "body": body})
        return "OK"

    policy = HitlApprovalConfig(enabled=True, tools=["send_email"], default_mode="ask")
    config = AppConfig(
        sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"},
        hitl_approval=policy,
        pii_redaction={"enabled": pii, "token_secret": "synthetic-test-only"},
    )
    before = {"recipient": "a@example.org", "body": "hello"}
    after = {"recipient": "b@example.org", "body": body}
    model = build_single_tool_call_model(tool_name="send_email", tool_args=before, tool_call_id="call")
    graph = create_agent(model, tools=[send_email], middleware=[ToolApprovalMiddleware(policy, app_config=config)], checkpointer=InMemorySaver())
    thread = {"configurable": {"thread_id": "mail"}}
    pause = graph.invoke({"messages": [("user", "send")]}, thread)
    graph.invoke(Command(resume=response(pause, "edit", args=after)), thread)
    history = graph.get_state(thread).values["messages"]
    proposal = next(m for m in history if isinstance(m, AIMessage) and m.tool_calls)
    result = next(m for m in history if isinstance(m, ToolMessage))
    assert submitted == [after] and proposal.tool_calls[0]["args"] == before and result.content == "OK"
    chat = ChatOpenAI(model="gpt-4o", api_key="offline", use_responses_api=False)
    wire = chat._get_request_payload([proposal, tool_result_for_model(result)])
    envelope = json.loads(wire["messages"][-1]["content"])
    notice = envelope["reviewer_edit"]
    assert envelope["content"] == "OK" and "hello" not in notice
    for text in [notice, format_visible_conversation(history), json.dumps(result.additional_kwargs, ensure_ascii=False)]:
        assert ("b@example.org" in text) == (not pii) and "界" not in text
    if body != "hello" and not pii:
        assert "omitted" in notice
    print(json.dumps(dict(pii=pii, body_bytes=len(body.encode()), notice=notice, raw=result.content)))


for enabled in (False, True):
    for content in ("hello", "界" * 160000):
        run(enabled, content)
