"""P9: compare argument matching rules on real budget transforms. Offline fixture only."""

import json
from tempfile import TemporaryDirectory
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from test_tool_output_budget_middleware import _make_request, _tm, ToolOutputConfig, ToolOutputBudgetMiddleware
from deerflow.agents.middlewares.tool_receipt import TOOL_RECEIPT_KEY, make_tool_receipt
from deerflow.agents.middlewares.tool_transform_meta import read_tool_transforms
from deerflow.runtime.goal_progress import _successful_operation_key


def call(path):
    return {"name": "remote_executor", "id": "tc-1", "args": {"path": path}}


def probe(mode, stamp, command, check=None):
    a, b = call("A"), call("B")
    msg = _tm("x" * 10000, name="remote_executor")
    msg.additional_kwargs[TOOL_RECEIPT_KEY] = make_tool_receipt(a if stamp == "proposal" else b, msg)
    msg.additional_kwargs["deerflow_approved_args"] = b["args"]
    cfg = ToolOutputConfig(externalize_min_chars=100, fallback_max_chars=500, preview_head_chars=50, preview_tail_chars=30)
    mw = ToolOutputBudgetMiddleware(config=cfg)
    with TemporaryDirectory() as tmp:
        incoming = Command(update={"messages": [msg]}) if command else msg
        out = mw.wrap_tool_call(_make_request(outputs_path=tmp if mode == "disk" else None), lambda _: incoming)
        final = out.update["messages"][0] if command else out
        assert len(final.content) < 10000
        assert final.additional_kwargs["deerflow_approved_args"] == b["args"]
        transformed = [t["kind"] for t in read_tool_transforms(final)]
        assert transformed and ("externalized" in transformed) == (mode == "disk")
        if check is None:
            # Original Goal exits before args_key if the transformed receipt cannot match.
            passed = _successful_operation_key(a, final) is not None
            assert passed == (stamp == "proposal")
            assert _successful_operation_key(b, final) is not None or passed
        else:
            passed = bool(check(a, final))
            assert passed
        return dict(mode=mode, stamp=stamp, command=command, transforms=transformed, metadata_kept=True, reaches_args_key=passed)


def size(n):
    serde = JsonPlusSerializer()

    def cost(r):
        return len(serde.dumps_typed(r)[1])

    msg = _tm("OK", name="write_file")
    base = cost(msg)
    proposed = dict(id="tc-1", name="write_file", args=dict(path="A", content="x" * n))
    approved = dict(proposed, args=dict(path="B", content="x" * n))
    msg.additional_kwargs["deerflow_approved_args"] = approved["args"]
    extra = cost(msg) - base
    msg.additional_kwargs.clear()
    msg.additional_kwargs["deerflow_approval_edit"] = {"args_sha256": make_tool_receipt(approved, msg)["args_sha256"], "notice": "The reviewer changed the path to B."}
    return dict(content_bytes=n, full_extra=extra, compact_extra=cost(msg) - base)


if __name__ == "__main__":
    for mode in ("disk", "inline"):
        for stamp in ("proposal", "approved"):
            for command in (False, True):
                print(json.dumps(probe(mode, stamp, command)))
    for n in (10, 200000, 500000):
        print(json.dumps(size(n)))
