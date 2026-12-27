"""Offline P9 intervention. Only fixture-specific read/write ToolMessages."""
import sys
import tempfile
from pathlib import Path

import pytest

case = sys.argv[1]
storage, direction, variant = case.split("-")
assert direction in ("read", "write") and variant in ("base", "same", "trial", "direct")
sys.argv[1] = storage + "-" + (variant if variant in ("same","direct") else "edit")
if direction == "read":
    import reverse_goal as probe
    probe.label = case
else:
    import goal_path as probe
    probe.case = case

from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.runtime import goal_progress

field = "p9_fixture_operations"


def install(mp):
    wrap = ToolApprovalMiddleware.awrap_tool_call
    operation = goal_progress._successful_operation_key

    async def instrument(self, request, handler):
        async def capture(actual):
            result = await handler(actual)
            if isinstance(result, probe.h.ToolMessage) and actual.tool_call["args"] != request.tool_call["args"]:
                before = operation(request.tool_call, result)
                after = operation(actual.tool_call, result)
                if before and after:
                    result.additional_kwargs[field] = [before, after]
            return result
        return await wrap(self, request, capture)

    def effective(call, message):
        key = operation(call, message)
        pair = message.additional_kwargs.get(field)
        if key and pair and pair[0] == key:
            return pair[1]
        return key

    mp.setattr(ToolApprovalMiddleware, "awrap_tool_call", instrument)
    mp.setattr(goal_progress, "_successful_operation_key", effective)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, pytest.MonkeyPatch.context() as mp:
        if variant == "trial":
            install(mp)
        probe.run(Path(work), mp)
        print("finished", case, file=sys.stderr)
