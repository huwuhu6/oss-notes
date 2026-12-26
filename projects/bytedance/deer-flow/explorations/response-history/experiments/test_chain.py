"""Run the existing continuation cases with the lead middleware builder."""
import pytest
import test_model_length_responses as upstream
from test_controls import test_preserved
from test_followup import test_followup

from deerflow.agents.lead_agent.agent import build_middlewares
from deerflow.agents.thread_state import get_thread_state_schema, normalize_middleware_state_schemas
from deerflow.config.app_config import AppConfig, set_app_config, reset_app_config
from deerflow.config.model_config import ModelConfig
from deerflow.config.sandbox_config import SandboxConfig


@pytest.fixture(autouse=True)
def lead(monkeypatch):
    cfg = AppConfig(
        models=[ModelConfig(name="gpt-6", display_name="gpt-6", model="gpt-6", use="langchain_openai:ChatOpenAI")],
        sandbox=SandboxConfig(use="deerflow.sandbox.local:LocalSandboxProvider"),
    )
    set_app_config(cfg)
    original = upstream.create_agent

    def create(model, tools, *, middleware, checkpointer):
        chain = build_middlewares({"configurable": {"thread_id": "test"}}, "gpt-6", memory_enabled=False, app_config=cfg)
        assert any(isinstance(m, upstream.ModelLengthFinishReasonMiddleware) for m in chain)
        mode = cfg.database.checkpoint_channel_mode
        print("CHAIN", ",".join(type(m).__name__ for m in chain))
        return original(model, tools, middleware=normalize_middleware_state_schemas(chain, mode),
                        state_schema=get_thread_state_schema(mode), context_schema=dict, checkpointer=checkpointer)

    monkeypatch.setattr(upstream, "create_agent", create)
    yield
    reset_app_config()


@pytest.mark.parametrize("stream", [False, True])
def test_earlier_response(monkeypatch, stream):
    original = upstream._response

    def response(**kwargs):
        data = original(**kwargs)
        if not kwargs["final"]:
            data["id"] = "resp_capped"
        return data

    monkeypatch.setattr(upstream, "_response", response)
    transport, requests, _ = upstream.responses_transport.__wrapped__()
    with upstream.httpx.Client(transport=transport) as http:
        model = upstream.ChatOpenAI(model="gpt-6", api_key="offline", use_responses_api=True,
                                    use_previous_response_id=True, http_client=http, max_retries=0,
                                    max_tokens=8, streaming=stream)

        @upstream.tool
        def record_write() -> str:
            """Track writes."""
            pytest.fail("Unexpected write")

        graph = upstream.create_agent(model, [record_write], middleware=[], checkpointer=upstream.InMemorySaver())
        config = {"configurable": {"thread_id": "test"}}
        history = [upstream.HumanMessage("Hello"), upstream.AIMessage("Hi", response_metadata={"id": "resp_prior"}),
                   upstream.HumanMessage("Save the result.")]
        ctx = {"thread_id": "test", "run_id": "first"}
        graph.invoke({"messages": history}, config=config, context=ctx)
        assert ctx["stop_reason"] == "model_length_capped"
        assert requests[0].get("previous_response_id") == "resp_prior"
        graph.invoke({"messages": [upstream.HumanMessage("Continue.")]}, config=config, context={})
        assert len(requests) == 2
        body = requests[1]
        items = body["input"]
        flags = [s in str(items) for s in ("Save the result.", "reached its output limit", "Continue.")]
        print("PRIOR", stream, body.get("previous_response_id"), len(items), *flags)
        assert not any(x.get("type") in ("function_call", "function_call_output") for x in items)
        assert body.get("previous_response_id") == "resp_prior" and all(flags)
