import os, asyncio, sys, pathlib
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from _approval_test_helpers import StateAwareToolModel
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.config.hitl_approval_config import HitlApprovalConfig
from deerflow.config.app_config import AppConfig

root = pathlib.Path(sys.argv[1])


def record(name):
    with (root / "calls").open("a") as f:
        print(name, file=f, flush=True)
        os.fsync(f.fileno())
    if name.endswith("C") and sys.argv[2] == "crash":
        os._exit(72)
    return "done " + name


@tool
def allowed(value: str) -> str:
    """Log an ordinary operation."""
    return record(value)


@tool
def gated(value: str) -> str:
    """Log a gated operation."""
    return record(value)


async def run():
    policy = HitlApprovalConfig(enabled=True, allow_tools=["allowed"], always_ask_tools=["gated"])
    app = AppConfig(sandbox={"use": "deerflow.sandbox.local:LocalSandboxProvider"}, hitl_approval=policy)
    async with AsyncSqliteSaver.from_conn_string(str(root / "db")) as saver:
        for batch in ["C"]:
            for option in ["approve"]:
                tid = batch + "-" + option
                cfg = {"configurable": {"thread_id": tid}}
                calls = [
                    dict(name="gated" if v in batch else "allowed", args=dict(value=tid + v), id=v) for v in "ABCD"
                ]
                model = StateAwareToolModel(responses=[], calls=calls)
                g = create_agent(
                    model,
                    tools=[allowed, gated],
                    middleware=[ToolApprovalMiddleware(policy, app_config=app)],
                    checkpointer=saver,
                )
                if sys.argv[2] == "start":
                    result = await g.ainvoke({"messages": [("user", "simulate")]}, cfg)
                    assert len(result["__interrupt__"]) == len(batch)
                    continue
                state = await g.aget_state(cfg)
                print("next", state.next, "interrupts", len(state.interrupts), flush=True)
                if sys.argv[2] == "restart":
                    result = await g.ainvoke(None, cfg)
                    print("after", result["messages"][-1].content, len(result.get("__interrupt__", [])))
                    continue
                decisions = {}
                for i in state.interrupts:
                    a = i.value["actions"][0]
                    decisions[i.id] = {
                        "responses": [
                            dict(
                                tool_call_id=a["tool_call_id"],
                                request_id=a["request_id"],
                                option_id=option if a["tool_call_id"] == "C" else "approve",
                            )
                        ]
                    }
                assert len(decisions) == len(batch)
                result = await g.ainvoke(Command(resume=decisions), cfg)
                print(
                    tid,
                    [(x.tool_call_id, x.status) for x in result["messages"] if isinstance(x, ToolMessage)],
                    result["messages"][-1].content,
                )
        print(sys.argv[2], sorted((root / "calls").read_text().splitlines()))


asyncio.run(run())
