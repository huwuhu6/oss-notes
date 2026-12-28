"""Compare offline OpenAI chat payloads for two possible reviewer edits."""

import json

from langchain_core.messages import AIMessage, ToolMessage
from langchain_openai import ChatOpenAI

from deerflow.agents.middlewares.tool_result_meta import APPROVED_ARGS_KEY, tool_result_for_model
from deerflow.runtime.goal_progress import approved_args_identity

chat = ChatOpenAI(model="gpt-4o", api_key="offline", use_responses_api=False)
root = "/mnt/user-data/workspace/"
call = {"id": "call", "name": "write_file", "args": {"path": root + "A.txt"}}


def payload(filename, show_path):
    path = root + filename
    edit = approved_args_identity(call, {"path": path})
    if show_path:
        edit["display"] = {"path": path}
    result = ToolMessage(name="write_file", tool_call_id="call", content="OK", additional_kwargs={APPROVED_ARGS_KEY: edit})
    messages = [AIMessage(content="", tool_calls=[call]), tool_result_for_model(result)]
    wire = chat._get_request_payload(messages)
    assert "original proposal" in wire["messages"][-1]["content"]
    assert edit["actual"] not in json.dumps(wire)
    assert (path in json.dumps(wire)) == show_path
    return wire


for show in (False, True):
    same = payload("B.txt", show) == payload("D.txt", show)
    print(json.dumps({"show_path": show, "same_request": same}))
    assert same != show
