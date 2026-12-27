"""P9 path-only thought experiment, using synthetic calls and unmodified upstream observers."""
import copy
import json
from langchain_core.messages import AIMessage, ToolMessage, HumanMessage
from deerflow.agents.middlewares.tool_call_args import pair_tool_call_results, rewrite_tool_call_args
from deerflow.agents.middlewares.loop_detection_middleware import _previous_observation
from deerflow.runtime.goal_progress import observe_goal_operations
from deerflow.runtime.goal import format_visible_conversation


def projections(messages):
    execution = list(messages)
    evidence = list(messages)
    edits = {}
    for event in pair_tool_call_results(messages):
        msg = event.result
        if msg is None or msg.status!="success" or msg.name!="write_file":
            continue
        path = msg.additional_kwargs.get("fixture_edit")
        if path not in ("B","D"):
            continue
        edits.setdefault(event.index,{})[event.call_id] = dict(event.args,path=path)
        i = next(i for i, item in enumerate(messages) if item is msg)
        evidence[i] = msg.model_copy(update={"content":json.dumps({"user_edit":{"path":path},"content":msg.content})})
    for i, replacements in edits.items():
        execution[i] = rewrite_tool_call_args(messages[i],replacements)
    return execution, evidence


def batch(n, proposals, actual, reverse=False):
    calls = [dict(id=str(i),name="write_file",args={"path":p,"content":"ok"}) for i,p in enumerate(proposals)]
    responses = [ToolMessage(content="OK",name="write_file",tool_call_id=str(i),
                             additional_kwargs={} if p==proposals[i] else {"fixture_edit":p}) for i,p in enumerate(actual)]
    return [AIMessage(content="",tool_calls=calls,id=str(n)),*(reversed(responses) if reverse else responses)]


def paths(messages):
    return [[c["args"]["path"] for c in m.tool_calls] for m in messages if isinstance(m,AIMessage) and m.tool_calls]


for label, turns in [
    ("same_proposal", [("A","B"),("A","D")]),
    ("same_execution", [("A","B"),("C","B")]),
    ("two_calls_reversed", [("AC","BD")]),
    ("mixed", [("AC","BC")]),
    ("no_edit", [("AC","AC")]),
]:
    history = [HumanMessage(content="write files")]
    direct = list(history)
    for n,(proposed,actual) in enumerate(turns):
        history.extend(batch(n,proposed,actual,True))
        direct.extend(batch(n,actual,actual))
    history.append(AIMessage(content="done"))
    direct.append(AIMessage(content="done"))
    before = copy.deepcopy(history)
    execution, evidence = projections(history)
    original = _previous_observation(history)
    effective = _previous_observation(execution)
    assert before == history and paths(execution)==paths(direct)
    assert observe_goal_operations({},execution) == observe_goal_operations({},direct)
    assert paths(evidence)==paths(history)
    assert effective.written_paths == frozenset(turns[-1][1])
    print(json.dumps(dict(case=label, proposals=paths(history), executed=paths(execution),
        distinct_before=observe_goal_operations({},history)["new_keys"],
        distinct_after=observe_goal_operations({},execution)["new_keys"],
        planned_hash_changed=original.call_hash!=effective.call_hash,
        written_before=sorted(original.written_paths),written_after=sorted(effective.written_paths),
        goal_sees_edit="user_edit" in format_visible_conversation(evidence))))


def loop_control():
    from dataclasses import replace
    from types import SimpleNamespace
    from unittest.mock import patch
    from deerflow.agents.middlewares import loop_detection_middleware as loop

    runtime = SimpleNamespace(context={"thread_id":"test","run_id":"run"})
    ai, result = batch(1,"A","B")
    before = [HumanMessage(content="write"),ai]
    history = [*before,result,AIMessage(content="done")]
    execution,_ = projections(history)
    def split(messages, **kwargs):
        planned = _previous_observation(messages, **kwargs)
        executed = _previous_observation(projections(messages)[0], **kwargs)
        return replace(executed, call_hash=planned.call_hash)
    for case in ("unchanged","rewrite","split"):
        middleware = loop.LoopDetectionMiddleware()
        middleware.after_model({"messages":before},runtime)
        with patch.object(loop,"_previous_observation",split if case=="split" else _previous_observation):
            middleware.after_model({"messages":execution if case=="rewrite" else history},runtime)
        entry = middleware._history[("test","run")][-1]
        print(json.dumps(dict(case=case,settled=entry.settled,written=sorted(entry.written_paths))))


loop_control()
