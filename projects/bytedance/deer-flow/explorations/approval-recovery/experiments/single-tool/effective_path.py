"""Isolated causal control for goal_path. Test-only metadata, no changes to the checkout."""
import sys
import tempfile
import time
from pathlib import Path

import pytest

case = sys.argv[1]
storage, variant = case.split("-")
assert variant in ("direct", "edit", "fixed")
sys.argv[1] = case.replace("-fixed", "-edit")
import goal_path as probe
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.runtime import goal_progress

probe.case = case
field = "p9_fixture_target"


def install(mp):
    wrap = ToolApprovalMiddleware.awrap_tool_call
    operation = goal_progress._successful_operation_key

    async def instrument(self, request, handler):
        async def capture(actual):
            result = await handler(actual)
            if actual.tool_call["name"] == "write_file" and isinstance(result, probe.h.ToolMessage):
                result.additional_kwargs[field] = actual.tool_call["args"]["path"]
            return result
        return await wrap(self, request, capture)

    def effective(call, message):
        key = operation(call, message)
        if key is None or call["name"] != "write_file":
            return key
        target = message.additional_kwargs[field]
        adjusted = {**call, "args": {**call["args"], "path": target}}
        return operation(adjusted, message)

    mp.setattr(ToolApprovalMiddleware, "awrap_tool_call", instrument)
    mp.setattr(goal_progress, "_successful_operation_key", effective)


def wait_final(client, tid, rid, **kwargs):
    terminal = original_wait(client, tid, rid, **kwargs)
    if terminal["status"] == "success" and len(probe.observations) == 4:
        for _ in range(100):
            if client.get(f"/api/threads/{tid}/goal").json()["goal"] is None:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Goal still present five seconds after successful fourth turn")
    return terminal


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, pytest.MonkeyPatch.context() as mp:
        original_wait = probe.h._wait_run_terminal
        mp.setattr(probe.h, "_wait_run_terminal", wait_final)
        if variant == "fixed":
            install(mp)
        probe.run(Path(work), mp)
        assert probe.observations == ([1, 0, 0] if variant == "edit" else [1]*4)
