"""Synthetic message pairs for the Goal observer. No Gateway or live Goal."""
import json

from langchain_core.messages import AIMessage, ToolMessage

from deerflow.agents.middlewares.tool_receipt import TOOL_RECEIPT_KEY, make_tool_receipt
from deerflow.runtime.goal_progress import observe_goal_operations


def pair(number, proposed, stamped):
    def call(target):
        return dict(id=f"write_{number}", name="write_file", args=dict(path=target, content="ok", append=True))

    result = ToolMessage(content="OK", name="write_file", tool_call_id=f"write_{number}")
    result.additional_kwargs[TOOL_RECEIPT_KEY] = make_tool_receipt(call(stamped), result)
    return [AIMessage(content="", tool_calls=[call(proposed)]), result]


first = observe_goal_operations({}, pair(1, "A", "A"))
assert first["new_keys"] == 1
goal = {"last_evaluation": {"operation_progress": first}}
for proposal, receipt in [("A", "A"), ("A", "B"), ("B", "B")]:
    row = observe_goal_operations(goal, pair(2, proposal, receipt))
    print(json.dumps(dict(proposal=proposal, receipt=receipt, new_keys=row["new_keys"])))
