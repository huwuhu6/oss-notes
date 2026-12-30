"""Capture only the next model request after a deterministic proposal and a real edit interrupt."""
import json,sys
from _agent_e2e_helpers import FakeToolCallingModel
from test_tool_approval import response
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from deerflow.agents.middlewares.tool_error_handling_middleware import ToolErrorHandlingMiddleware
from deerflow.approvals.middleware import ToolApprovalMiddleware
from deerflow.config.app_config import AppConfig
from deerflow.config.hitl_approval_config import HitlApprovalConfig

def capture(fail):
    submitted, requests = [], []
    @tool
    def send_email(recipient: str, body: str) -> str:
        """Send an email to the specified recipient."""
        submitted.append(dict(recipient=recipient, body=body))
        if fail:
            raise RuntimeError("Delivery failed: temporary service unavailable")
        return "Sent successfully"

    class Capture(FakeToolCallingModel):
        def _generate(self,messages,*args,**kwargs):
            requests.append(messages)
            return super()._generate(messages,*args,**kwargs)

    policy = HitlApprovalConfig(enabled=True, tools=["send_email"], default_mode="ask")
    config = AppConfig(sandbox={"use":"deerflow.sandbox.local:LocalSandboxProvider"},hitl_approval=policy)
    before = dict(recipient="a@example.org",body="Report ready.")
    after = dict(before, recipient="b@example.org")
    model = Capture(responses=[AIMessage(content="",tool_calls=[dict(name="send_email",args=before,id="call_1",type="tool_call")]),AIMessage(content="end")])
    graph=create_agent(model,tools=[send_email],middleware=[ToolApprovalMiddleware(policy,app_config=config),ToolErrorHandlingMiddleware(app_config=config)],checkpointer=InMemorySaver())
    thread={"configurable":{"thread_id":"mail"}}
    paused=graph.invoke({"messages":[("user","请给 a@example.org 发邮件，正文为 Report ready. 然后简短告诉我刚才实际提交的收件人地址，以及发送是否成功。")]},thread)
    state=graph.invoke(Command(resume=response(paused,"edit",args=after)),thread)
    assert submitted==[after] and len(requests)==2
    result=next(m for m in state["messages"] if isinstance(m,ToolMessage))
    assert result.status==("error" if fail else "success"),result
    assert "reviewer_edit" not in str(result.content)
    chat=ChatOpenAI(model="deepseek-v4.1-flash",api_key="offline",use_responses_api=False)
    messages=chat._get_request_payload(requests[-1])["messages"]
    assert [m["role"] for m in messages]==["system","user","assistant","tool"]
    assert json.loads(messages[2]["tool_calls"][0]["function"]["arguments"])==before
    assert ("b@example.org" in messages[-1]["content"])==(sys.argv[1]=="fixed")
    return dict(messages=messages,tools=[convert_to_openai_tool(send_email)])
with open(sys.argv[2],"w") as f:
    json.dump({s:capture(s=="failure") for s in ["success","failure"]},f,ensure_ascii=False)
