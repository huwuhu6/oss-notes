"""Run #9740's regression with a deterministic approved edit injected at ToolNode."""

import asyncio
import inspect
import json
import test_run_worker_delta_resume as case

from deerflow.agents.middlewares.tool_result_meta import (
    APPROVED_ARGS_KEY,
    tool_result_for_model,
)
from deerflow.approvals.middleware import _record_edit, _argument_changes
from deerflow.runtime.goal_progress import approved_args_identity

source = inspect.getsource(
    case.test_fresh_input_preserves_completed_tool_writes_without_restarting_tools
)
source = source[source.index("async def ") :]
source = source.replace("InjectedToolCallId])", "InjectedToolCallId], slot: str)")
source = source.replace(
    "calls.append(key)",
    'assert slot == ("B" if key=="a" else "A")\n        calls.append(key)',
)
source = source.replace('"args": {}', '"args": {"slot": "A"}')
source = source.replace(
    "ToolNode([read], handle_tool_errors=False)",
    "ToolNode([read], handle_tool_errors=False, awrap_tool_call=wrap)",
)
source += """
    def check(messages):
        result = next(m for m in messages if getattr(m,"tool_call_id",None)=="a")
        return [APPROVED_ARGS_KEY in result.additional_kwargs,"Approved changes" in tool_result_for_model(result).content]
    return [check(before.values["messages"]),check(answer_input["messages"]),check(after.values["messages"])]
"""


async def wrap(request, handler):
    call = request.tool_call
    if call["id"] != "a":
        return await handler(request)
    args = {"slot": "B"}
    identity = approved_args_identity(call, args)
    identity["changes"] = _argument_changes(call["args"], args)
    result = await handler(request.override(tool_call={**call, "args": args}))
    return _record_edit(result, call["id"], identity)


ns = {
    **vars(case),
    "wrap": wrap,
    "APPROVED_ARGS_KEY": APPROVED_ARGS_KEY,
    "tool_result_for_model": tool_result_for_model,
}
exec(compile(source, "<local #9740 fixture>", "exec"), ns)
test = ns[
    case.test_fresh_input_preserves_completed_tool_writes_without_restarting_tools.__name__
]


async def main():
    for mode, schema in [("full", case._FullTools), ("delta", case._DeltaTools)]:
        for partial in [False, True]:
            for raw in [False, True]:
                for rollback in (False, True):
                    before, followup, after = await test(
                        mode, schema, partial, raw, rollback
                    )
                    assert before == followup == after == [True, True]
                    print(
                        json.dumps(
                            dict(
                                mode=mode,
                                partial=partial,
                                raw=raw,
                                rollback=rollback,
                                before=before,
                                followup=followup,
                                after=after,
                            )
                        ),
                        flush=True,
                    )


asyncio.run(main())
