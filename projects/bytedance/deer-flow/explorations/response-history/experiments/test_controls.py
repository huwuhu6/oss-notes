import pytest
import test_model_length_responses as upstream

@pytest.mark.parametrize("stream",[False,True])
@pytest.mark.parametrize("mode",["text-cap","complete-call"])
def test_preserved(monkeypatch,stream,mode):
    original=upstream._response
    def fixture(**kw):
        result=original(**kw)
        if not kw["final"]:
            result["id"]="resp_preserve"
            if mode=="text-cap":
                result["output"]=original(final=True)["output"]
            else:
                result.update(status="completed",incomplete_details=None)
                result["output"][-1]["status"]="completed"
        return result
    monkeypatch.setattr(upstream,"_response",fixture)
    transport,requests,_=upstream.responses_transport.__wrapped__()
    with upstream.httpx.Client(transport=transport) as http:
        model=upstream.ChatOpenAI(model="gpt-6",api_key="offline",use_responses_api=True,use_previous_response_id=True,http_client=http,max_retries=0,max_tokens=8,streaming=stream)
        writes=[]
        @upstream.tool
        def record_write()->str:
            """Track writes."""
            writes.append(1)
            return "saved"
        graph=upstream.create_agent(model,[record_write],middleware=[upstream.ModelLengthFinishReasonMiddleware()],checkpointer=upstream.InMemorySaver())
        config={"configurable":{"thread_id":"test"}}
        graph.invoke({"messages":[upstream.HumanMessage("Save.")]},config=config,context={})
        if mode=="text-cap":
            graph.invoke({"messages":[upstream.HumanMessage("Continue.")]},config=config,context={})
            assert not writes
        else:
            assert writes==[1]
            assert any(i.get("type")=="function_call_output" for i in requests[1]["input"])
        assert len(requests)==2 and requests[1].get("previous_response_id")=="resp_preserve"
