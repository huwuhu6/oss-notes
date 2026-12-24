import pytest
import test_model_length_responses as upstream

@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("chain", [False, True])
@pytest.mark.parametrize("rid", ["resp-length","resp_length"])
@pytest.mark.parametrize("batch",[1,3])
def test_followup(monkeypatch,stream,chain,rid,batch):
    original=upstream._response
    def fixture(**kw):
        result=original(**kw)
        if not kw["final"]:
            result["id"]=rid
            if batch==3:
                item=result["output"][-1]
                result["output"][1:]=[dict(item,id=f"fc_{i}",call_id=f"call_{i}",arguments="{}" if i<2 else '{"x":',status="completed" if i<2 else "incomplete") for i in range(3)]
        return result
    monkeypatch.setattr(upstream,"_response",fixture)
    with upstream.httpx.Client(transport=(transport:=upstream.responses_transport.__wrapped__())[0]) as http:
        requests=transport[1]
        model=upstream.ChatOpenAI(model="gpt-6",api_key="offline",use_responses_api=True,use_previous_response_id=chain,http_client=http,max_retries=0,max_tokens=8,streaming=stream)
        writes=[]
        @upstream.tool
        def record_write()->str:
            """Track writes."""
            writes.append(1)
            return "saved"
        graph=upstream.create_agent(model,[record_write],middleware=[upstream.ModelLengthFinishReasonMiddleware()],checkpointer=upstream.InMemorySaver())
        config={"configurable":{"thread_id":"test"}}
        ctx={"thread_id":"test","run_id":"first"}
        a=graph.invoke({"messages":[upstream.HumanMessage("Save the result.")]},config=config,context=ctx)
        assert ctx["stop_reason"]=="model_length_capped" and len(requests)==1 and not writes
        msg=a["messages"][-1]
        assert not msg.tool_calls and not msg.invalid_tool_calls
        graph.invoke({"messages":[upstream.HumanMessage("Continue.")]},config=config,context={})
        assert not writes and len(requests)==2
        b=requests[-1]
        print("RESULT",batch,rid,chain,stream,b.get("previous_response_id"),len(b["input"]),len(writes))
        assert not any(x.get("type") in ("function_call","function_call_output") for x in b["input"])
        assert b.get("previous_response_id")!=rid

