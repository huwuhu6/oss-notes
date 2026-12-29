"""Run under the DeerFlow test environment. All writes are temporary."""

import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml
from _agent_e2e_helpers import FakeToolCallingModel
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from test_tool_approval import response

from deerflow.agents.middlewares.read_before_write_middleware import (
    ReadBeforeWriteMiddleware,
)
from deerflow.agents.middlewares.tool_error_handling_middleware import (
    ToolErrorHandlingMiddleware,
)
from deerflow.agents.thread_state import ThreadState
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.config.app_config import AppConfig
from deerflow.config.hitl_approval_config import HitlApprovalConfig
from deerflow.config.paths import Paths
from deerflow.persistence.agents.file import FileAgentStore
from deerflow.runtime.goal import format_visible_conversation
from deerflow.sandbox.local.local_sandbox import LocalSandbox
from deerflow.sandbox.tools import read_file_tool, str_replace_tool
from deerflow.tools.builtins.update_agent_tool import update_agent


async def run(root, agent, edit, version):
    paths = Paths(base_dir=root)
    owner, name = "probe-user", "test-agent"
    a, b = "Weekly briefing", "Monthly briefing"
    ctx = dict(agent_name=name, user_id=owner, thread_id="probe")
    sandbox = LocalSandbox("local:batch-test")
    state = {
        "sandbox": {"sandbox_id": sandbox.id},
        "thread_data": {"workspace_path": str(root)},
        "messages": [
            HumanMessage(
                content="Update the description" if agent else "Replace the text"
            )
        ],
    }
    path = "/mnt/user-data/workspace/test.txt"

    def call(n, args):
        return AIMessage(content="", tool_calls=[dict(name=n, id=n, args=args)])

    if agent:
        file = paths.user_agent_dir(owner, name) / "config.yaml"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(yaml.safe_dump(dict(name=name, description="Original")))
        tools, turns = [update_agent], []
    else:
        file = root / "test.txt"
        file.write_text("Original")
        tools, turns = (
            [read_file_tool, str_replace_tool],
            [call("read_file", dict(path=path))],
        )

    def value():
        return (
            yaml.safe_load(file.read_text())["description"]
            if agent
            else file.read_text()
        )

    def args(v):
        return (
            dict(description=v)
            if agent
            else dict(path=path, old_str="Original", new_str=v)
        )

    n = tools[-1].name
    seen = []

    class Capture(FakeToolCallingModel):
        def _generate(self, messages, *args, **kw):
            seen.append(messages)
            return super()._generate(messages, *args, **kw)

    model = Capture(responses=turns + [call(n, args(a)), AIMessage(content="done")])
    policy = HitlApprovalConfig(enabled=True, tools=[n], default_mode="ask")
    app = AppConfig(
        sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"},
        hitl_approval=policy,
    )
    chain = [ToolApprovalMiddleware(policy, app_config=app)]
    if not agent:
        chain.append(ReadBeforeWriteMiddleware())
    chain.append(ToolErrorHandlingMiddleware(app_config=app))
    graph = create_agent(
        model,
        tools=tools,
        middleware=chain,
        state_schema=ThreadState,
        checkpointer=InMemorySaver(),
    )
    cfg = {"configurable": {"thread_id": "probe"}}
    mod = "deerflow.tools.builtins.update_agent_tool."
    with (
        patch(mod + "get_paths", return_value=paths),
        patch("deerflow.config.agents_config.get_paths", return_value=paths),
        patch(mod + "get_agent_store", return_value=FileAgentStore()),
        patch(
            "deerflow.sandbox.tools.ensure_sandbox_initialized", return_value=sandbox
        ),
        patch(
            "deerflow.sandbox.tools.ensure_sandbox_initialized_async",
            return_value=sandbox,
        ),
    ):
        pause = await graph.ainvoke(state, cfg, context=ctx)
        assert value() == "Original"
        cmd = (
            response(pause, "edit", args=args(b))
            if edit
            else response(pause, "approve")
        )
        end = await graph.ainvoke(Command(resume=cmd), cfg, context=ctx)
    history = end["messages"]
    result = next(
        m for m in history if isinstance(m, ToolMessage) and m.tool_call_id == n
    )
    wire = ChatOpenAI(
        model="offline", api_key="offline", use_responses_api=False
    )._get_request_payload(seen[-1])["messages"]
    expected = version == "fixed" and edit
    visible = b in json.dumps(wire)
    evaluator = b in format_visible_conversation(history)
    assert value() == (b if edit else a) and b not in str(result.content)
    assert visible == evaluator == expected
    assert (
        a in json.dumps(wire) and ("reviewer_edit" in wire[-1]["content"]) == expected
    )
    print(
        json.dumps(
            dict(
                version=version,
                tool=n,
                edit=edit,
                disk=value(),
                raw=result.content,
                model_sees_B=visible,
                evaluator_sees_B=evaluator,
            )
        )
    )


if __name__ == "__main__":
    assert sys.argv[1] in ("base", "fixed")
    for agent in [True, False]:
        for edit in [True, False]:
            with TemporaryDirectory() as d:
                asyncio.run(run(Path(d), agent, edit, sys.argv[1]))
