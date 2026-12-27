"""Observer controls for operation_control; no Gateway or real tool execution."""
import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

sys.argv[1:] = ["full-read-trial"]
from operation_control import ToolApprovalMiddleware, field, goal_progress, install, probe


def call(path, description="first"):
    return dict(name="read_file", args=dict(path=path, description=description), id="read-1")


async def main(mp):
    original = goal_progress._successful_operation_key

    async def forward(self, request, handler):
        return await handler(actual)

    mp.setattr(ToolApprovalMiddleware, "awrap_tool_call", forward)
    install(mp)
    operation = goal_progress._successful_operation_key
    for scenario in ("edited", "unchanged", "description", "failure", "changed_output", "legacy"):
        proposal = call("A")
        target = call("A" if scenario in ("unchanged", "description") else "B", "second" if scenario == "description" else "first")
        actual = SimpleNamespace(tool_call=target)

        async def handler(request):
            assert request.tool_call == target
            return probe.h.ToolMessage(content="ok", name="read_file", tool_call_id="read-1",
                                       status="error" if scenario == "failure" else "success")

        result = await ToolApprovalMiddleware.awrap_tool_call(None, SimpleNamespace(tool_call=proposal), handler)
        if scenario == "changed_output":
            result.content = "different"
        if scenario == "legacy":
            result.additional_kwargs.clear()
        key = operation(proposal, result)
        if scenario == "failure":
            assert key is None and field not in result.additional_kwargs
        elif scenario in ("changed_output", "legacy"):
            assert key == original(proposal, result) != original(target, result)
        else:
            assert key == original(target, result)
            assert (key == original(proposal, result)) == (scenario != "edited")
        print(json.dumps(dict(case=scenario, passed=True, pair_present=field in result.additional_kwargs)))


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as mp:
        asyncio.run(main(mp))
