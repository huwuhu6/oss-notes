"""Run on the P9 experimental copy. No tool invocations or provider requests."""
import json
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from deerflow.agents.middlewares import tool_output_budget_middleware as budget
from deerflow.agents.middlewares.tool_receipt import make_tool_receipt
from deerflow.agents.middlewares.tool_result_meta import normalize_tool_message
from deerflow.config.tool_output_config import ToolOutputConfig
from deerflow.runtime import goal_progress as gp


def sample(tmp_path, proposed, actual, *, stamp="original", output="same", ident="one", note="inspect", old=False):
    call = dict(id=ident, name="ls", args={"path":proposed, "description":note})
    executed = dict(call, args={**call["args"], "path":actual})
    result = normalize_tool_message(ToolMessage(content=(output+" data\n")*2000, tool_call_id=ident, name=call["name"]))
    if not old:
        result = gp.record_approved_args(call, executed, result)
    if stamp:
        source = {"original":call, "actual":executed, "unrelated":dict(call,args={"path":"other"})}[stamp]
        result.additional_kwargs["deerflow_tool_receipt"] = make_tool_receipt(source, result)
    if actual != proposed and not old:
        assert actual not in json.dumps(result.additional_kwargs[gp._EDIT])
    visible = budget._patch_tool_message(result, ToolOutputConfig(), str(tmp_path))
    assert result.content != visible.content
    return [AIMessage(content="",tool_calls=[call]),visible]


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setattr(budget,"get_blob_store_if_enabled",lambda:None)


def keys(pair):
    return gp.observe_goal_operations({}, pair)["seen_keys"]


@pytest.mark.parametrize("stamp", ["original", "actual"])
@pytest.mark.parametrize("serialized", [False, True])
def test_externalized(tmp_path, stamp, serialized):
    first = sample(tmp_path, "file-A", "file-B", stamp=stamp)
    repeat = sample(tmp_path, "file-C", "file-B", stamp=stamp, ident="two", note="recheck")
    direct = sample(tmp_path, "file-B", "file-B", ident="three", old=True)
    other = sample(tmp_path, "file-A", "file-C", stamp=stamp, ident="four")
    changed = sample(tmp_path, "file-A", "file-B", stamp=stamp, ident="five", output="changed")
    assert first[1].content != repeat[1].content
    if serialized:
        first = [m.model_dump() for m in first]
    assert len(keys(first)) == 1
    assert keys(first) == keys(repeat) == keys(direct)
    assert len(keys(other)) == len(keys(changed)) == 1
    assert keys(first) != keys(other) and keys(first) != keys(changed)


@pytest.mark.parametrize("stamp", [None,"unrelated"])
def test_missing_or_unrelated(tmp_path,stamp):
    assert keys(sample(tmp_path,"file-A","file-B",stamp=stamp)) == []


@pytest.mark.parametrize("field", ["id","name","proposal","actual","operation"])
def test_incompatible(tmp_path,field):
    pair = sample(tmp_path,"file-A","file-B",stamp="actual")
    pair[1].additional_kwargs[gp._EDIT][field] = None
    assert keys(pair) == []


@pytest.mark.parametrize("status", ["error","legacy","changed"])
def test_plain(status):
    call = dict(id="one", name="write_file", args={"path":"file-A"})
    actual = dict(call,args={"path":"file-B"})
    result = ToolMessage(content="OK", tool_call_id="one")
    result = gp.record_approved_args(call, actual, result)
    if status == "error":
        result.status = "error"
        assert gp._successful_operation_key(call,result) is None
    elif status == "legacy":
        result.additional_kwargs.clear()
        assert gp._successful_operation_key(call,result) != gp._successful_operation_key(actual,result)
    else:
        result.content = "changed"
        assert gp._successful_operation_key(call,result) == gp._successful_operation_key(actual,result)


@pytest.mark.parametrize("scenario", ["proposal_receipt", "actual_receipt", "rewritten", "no_receipt"])
def test_compare_operation_pair(tmp_path, scenario):
    # Same old operation-pair rule as operation_control.py, with fixed arguments.
    proposed = dict(id="x", name="ls", args={"path":"file-A"})
    actual = dict(proposed, args={"path":"file-B"})
    raw = normalize_tool_message(ToolMessage(content="same data\n"*2000, name="ls", tool_call_id="x"))
    key = gp._successful_operation_key
    if scenario == "actual_receipt":
        raw.additional_kwargs["deerflow_tool_receipt"] = make_tool_receipt(actual, raw)
    before, after = key(proposed, raw), key(actual, raw)
    updated = gp.record_approved_args(proposed, actual, raw)
    if scenario == "proposal_receipt":
        receipt = make_tool_receipt(proposed, raw)
        raw.additional_kwargs["deerflow_tool_receipt"] = receipt
        updated.additional_kwargs["deerflow_tool_receipt"] = receipt
    if scenario == "rewritten":
        raw.content = updated.content = "edited preview"
        expected = key(actual, raw)
    else:
        raw = budget._patch_tool_message(raw, ToolOutputConfig(), str(tmp_path))
        updated = updated.model_copy(update={"content": raw.content, "additional_kwargs": {**raw.additional_kwargs, gp._EDIT:updated.additional_kwargs[gp._EDIT]}})
        assert raw.content != "same data\n"*2000
        expected = None if scenario == "no_receipt" else after
    observed = key(proposed, raw)
    previous = after if observed and observed == before else observed
    assert key(proposed, updated) == expected
    assert (previous == expected) == (scenario in ("proposal_receipt","no_receipt"))


@pytest.mark.parametrize("action", ["approve", "edit", "reject", "unchanged"])
def test_sync_approval(action):
    from langgraph.types import Command
    from test_tool_approval import graph_fixture, response

    graph, config, calls = graph_fixture()
    paused = graph.invoke({"messages":[("user","write original")]}, config)
    assert not calls
    option = "edit" if action == "unchanged" else action
    value = "revised" if action == "edit" else "original"
    extra = {"args":{"value":value}} if option == "edit" else {}
    resumed = graph.invoke(Command(resume=response(paused,option,**extra)),config)
    assert calls == ([] if action=="reject" else [value])
    msg, = [m for m in resumed["messages"] if isinstance(m, ToolMessage)]
    assert (gp._EDIT in msg.additional_kwargs) == (action=="edit")
    if action=="edit":
        call = dict(name="external_write", args={"value":"original"}, id="call")
        direct = dict(call,args={"value":value})
        assert gp._successful_operation_key(call,msg) == gp._successful_operation_key(direct,msg) is not None
        assert value not in json.dumps(msg.additional_kwargs[gp._EDIT])
