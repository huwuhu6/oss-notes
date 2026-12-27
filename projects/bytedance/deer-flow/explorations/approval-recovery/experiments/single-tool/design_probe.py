"""P9 design spike. Test the additional notice independently of the Goal identity."""
import json
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from deerflow.agents.middlewares.tool_result_meta import tool_result_for_model, TOOL_META_KEY
from deerflow.approvals.middleware import _record_edit
from deerflow.runtime.goal_progress import approved_args_identity, observe_goal_operations
from deerflow.runtime.goal import format_visible_conversation

KEY = "approval_edit"
LIMIT = 512

def encode(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":")).encode()

def notice(call, approved):
    before = call["args"]
    if encode(dict(sorted(before.items()))) == encode(dict(sorted(approved.items()))):
        return None
    if call["name"] not in ("write_file", "read_file", "str_replace"):
        return {"arguments_changed": True}
    note = {"arguments_changed": True}
    old, new = before.get("path"), approved.get("path")
    if old != new:
        note["path_changed"] = True
        if isinstance(new, str) and new and len(new) <= LIMIT and len(encode({**note, "approved_path": new, "other_changes": True})) <= LIMIT:
            note["approved_path"] = new
    if any(encode(before.get(k)) != encode(approved.get(k)) or (k in before) != (k in approved) for k in (before.keys() | approved.keys()) - {"path"}):
        note["other_changes"] = True
    return note

def project(result):
    view = tool_result_for_model(result)
    meta = result.additional_kwargs.get(KEY)
    if not meta:
        return view
    data = json.loads(view.content) if view is not result else {"content": result.content, "status": result.status}
    return view.model_copy(update={"content": encode({**data, KEY: meta}).decode()})

def exercise(label, args, status="success", name="write_file", plain=False):
    call = {"name":name,"args":{"path":"A","content":"old"},"id":"test"}
    ai = AIMessage(content="",tool_calls=[call])
    text = "OK" if status=="success" else "Error: stopped"
    meta = {} if plain else {TOOL_META_KEY: {"source":"tool_return","status":status}}
    result = ToolMessage(content=text, tool_call_id="test", name=name,status=status,additional_kwargs=meta)
    identity = approved_args_identity(call,args)
    _record_edit(result,"test",identity)
    def keys(a,r):
        return observe_goal_operations({},[a,r])["seen_keys"]
    expected = keys(AIMessage(content="",tool_calls=[{**call,"args":args}]),ToolMessage(content=text,tool_call_id="test",name=name,status=status,additional_kwargs=dict(meta)))
    assert keys(ai,result)==expected
    note = notice(call,args)
    if note:
        result.additional_kwargs[KEY]=note
    saved = result.model_dump_json()
    loaded = ToolMessage.model_validate_json(saved)
    model = project(loaded)
    def evidence(r):
        return format_visible_conversation([HumanMessage(content="write"),ai,r,AIMessage(content="done")])
    assert keys(ai,loaded)==expected and loaded.model_dump_json()==saved
    assert bool(expected)==(status=="success")
    assert (KEY in evidence(model))==bool(note)
    assert KEY not in evidence(loaded)
    assert "PRIVATE_BODY" not in saved+model.content+evidence(model)
    size = len(encode(note)) if note else 0
    assert size<=LIMIT
    print(json.dumps(dict(case=label,argument_bytes=len(encode(args)),notice_bytes=size,notice=note,operations=len(expected),raw_goal_notice=KEY in evidence(loaded),projected_goal_notice=KEY in evidence(model),model_notice=KEY in model.content)))

if __name__=="__main__":
    for n in [10,200_000,500_000]:
        exercise(f"body-{n}",dict(path="B",content="PRIVATE_BODY"+"z"*n))
    exercise("path",dict(path="B",content="old"))
    exercise("body-only",dict(path="A",content="PRIVATE_BODY"))
    exercise("failure",dict(path="D",content="old"),"error")
    exercise("plain-failure",dict(path="D",content="old"),"error",plain=True)
    exercise("long-path",dict(path="界"*400,content="old"))
    exercise("unknown-tool",dict(path="PRIVATE_BODY",content="old"),name="external_tool")
    exercise("unchanged",dict(path="A",content="old"))
    # A long result pushes a trailing approval note outside Goal's evidence window.
    call = dict(name="write_file",id="call",args={"path":"A"})
    ai = AIMessage(content="",tool_calls=[call])
    target = {"path":"B.txt"}
    note = notice(call,target)
    raw = ToolMessage(content="x"*4000,name="write_file",tool_call_id="call",additional_kwargs={KEY:note})
    def goal_text(result):
        return format_visible_conversation([HumanMessage(content="write"),ai,result,AIMessage(content="done")])
    assert "B.txt" not in goal_text(project(raw))
    front = raw.model_copy(update={"content":encode({KEY:note}).decode()+"\n"+raw.content})
    assert "B.txt" in goal_text(front)
    print(json.dumps(dict(case="long-output",trailing_visible=False,leading_visible=True)))
    # Competing proposals ending in the same work must share a key, even if notices differ.
    def operation(original, approved):
        item = dict(name="write_file",id="test",args=original)
        response = ToolMessage(content="OK",name="write_file",tool_call_id="test")
        _record_edit(response,"test",approved_args_identity(item,approved))
        response.additional_kwargs[KEY]=notice(item,approved)
        return observe_goal_operations({},[AIMessage(content="",tool_calls=[item]),response])["seen_keys"]
    left = operation({"path":"A"},target)
    right = operation({"path":"C","content":"original"},target)
    other = operation({"path":"A"},{"path":"D.txt"})
    assert len(left)==1 and left==right and left!=other
    print(json.dumps(dict(case="keys",same_approved_same_key=True,different_approved_different_key=True)))
