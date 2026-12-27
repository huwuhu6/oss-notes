"""Check which write arguments the next model call's stored receipt describes."""
from concurrent.futures import ThreadPoolExecutor
import json
import path_probe as base

REGISTER, READ = base.REGISTER, base.READ
CHECK = """
                from deerflow.agents.middlewares.tool_receipt import TOOL_RECEIPT_KEY, make_tool_receipt
                message = tools["call_hitl_1"]
                stamped = message.additional_kwargs[TOOL_RECEIPT_KEY]
                call, = [c for m in messages for c in getattr(m,"tool_calls",[]) if c["id"]=="call_hitl_1"]
                other = dict(call, args=dict(call["args"], path="/mnt/user-data/workspace/P9-B.txt"))
                def matches(candidate):
                    return make_tool_receipt(candidate, message)["args_sha256"] == stamped["args_sha256"]
                mark("receipt "+json.dumps(dict(original=matches(call), changed=matches(other),
                    status=stamped["status"], resolve=cfg.tool_artifacts.resolve_handles_in_args,
                    artifacts=cfg.tool_artifacts.enabled, receipts=cfg.verification.receipts_enabled)))
"""


def run(case):
    data = base.probe(case)
    item, = [s for s in data["trace"] if s.startswith("receipt ")]
    return dict(case=case, approval=data["approval"], files=data["files"], receipt=json.loads(item[8:]))


if __name__ == "__main__":
    key = '                mark("receipt "+str(receipt))'
    assert READ.count(key) == 1
    base.READ = READ.replace(key, CHECK)
    for setting, cases in [("default", ["full-approve","full-edit","delta-edit"]), ("off", ["full-edit"])]:
        base.REGISTER = REGISTER + ("\ncfg.tool_artifacts.resolve_handles_in_args = False\n" if setting == "off" else "")
        with ThreadPoolExecutor(3) as pool:
            for row in pool.map(run, cases):
                print(json.dumps(row), flush=True)
