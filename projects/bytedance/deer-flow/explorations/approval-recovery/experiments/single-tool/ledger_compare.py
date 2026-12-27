"""Receipt-only best case vs the P9 prototype. No file IO, network or model."""

import json
from types import SimpleNamespace
from langchain_core.messages import ToolMessage
from deerflow.agents.middlewares.tool_receipt import TOOL_RECEIPT_KEY, extract_tool_receipts
from deerflow.agents.middlewares.tool_receipt_middleware import ToolReceiptMiddleware
from deerflow.agents.middlewares.receipt_verification import verify_receipt_citations
from deerflow.approvals.middleware import _record_edit
from deerflow.runtime.goal_progress import _successful_operation_key, approved_args_identity

mw = ToolReceiptMiddleware()


def call(name, args):
    return dict(id="call", name=name, args=args)


def invoke(name, proposal, approved):
    old, new = call(name, proposal), call(name, approved)

    def run(req):
        return ToolMessage(content="OK", tool_call_id=req.tool_call["id"], name=name)

    # Give the receipt the approved request, even when using the proposal would be the default.
    stamped = mw.wrap_tool_call(SimpleNamespace(tool_call=new), run)
    receipt = stamped.additional_kwargs[TOOL_RECEIPT_KEY]
    ledger = extract_tool_receipts([stamped])
    assert verify_receipt_citations("[r1]", ledger)["citation_resolved"]
    raw = (name, receipt["args_sha256"], receipt["output_sha256"], receipt["output_bytes"])
    expected = _successful_operation_key(new, run(SimpleNamespace(tool_call=new)))
    _record_edit(stamped, "call", approved_args_identity(old, approved))
    assert expected and _successful_operation_key(old, stamped) == expected
    return raw, expected


cases = [
    ("different_paths", "write_file", {"path": "A"}, {"path": "A"}, {"path": "B"}, {"path": "D"}, False),
    ("same_path", "write_file", {"path": "A"}, {"path": "C"}, {"path": "D"}, {"path": "D"}, True),
    ("narration", "write_file", {"path": "A"}, {"path": "C"}, {"path": "D", "description": "first"}, {"path": "D", "description": "again"}, True),
    ("business_description", "create_issue", {"description": "A"}, {"description": "C"}, {"description": "first"}, {"description": "again"}, False),
]
for label, name, a, c, b, d, same in cases:
    raw1, op1 = invoke(name, a, b)
    raw2, op2 = invoke(name, c, d)
    assert (op1 == op2) == same
    assert ((raw1 == raw2) != same) == (label == "narration")
    print(json.dumps(dict(case=label, same_expected=same, same_by_approved_receipt=raw1 == raw2, same_by_compact=op1 == op2)))

# Coverage when a decision short-circuits prior to handler invocation.
req = SimpleNamespace(tool_call=call("write_file", {"path": "A"}))


def stop(request):
    return ToolMessage(content="Declined", tool_call_id="call", name="write_file", status="error")


for outside in (True, False):
    result = mw.wrap_tool_call(req, stop) if outside else stop(req)
    assert (TOOL_RECEIPT_KEY in result.additional_kwargs) == outside
    assert _successful_operation_key(req.tool_call, result) is None
    print(json.dumps(dict(synthetic_decline=True, receipt_outer=outside, stamped=TOOL_RECEIPT_KEY in result.additional_kwargs)))
