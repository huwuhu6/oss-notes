"""Observe actual sandbox calls in the two offline Goal controls."""
import functools
import importlib
import inspect
import json
import sys
import tempfile
from pathlib import Path

import pytest

scenario = sys.argv.pop(1)
assert scenario in {"goal_path", "reverse_goal"}
probe = importlib.import_module(scenario)
from deerflow.sandbox.tools import read_file_tool, write_file_tool

executed = []
approved = []


def observe(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        executed.append([fn.__name__, inspect.signature(fn).bind(*args, **kwargs).arguments["path"]])
        return fn(*args, **kwargs)
    return wrapper


original = probe.h._run


def resume(client, csrf, tid, body):
    if "command" in body:
        answer, = body["command"]["resume"]["responses"]
        approved.append(answer["args"]["path"] if answer["option_id"] == "edit" else probe.calls[-1])
    return original(client, csrf, tid, body)


with tempfile.TemporaryDirectory() as work, pytest.MonkeyPatch.context() as mp:
    mp.setattr(probe.h, "_run", resume)
    for tool in (write_file_tool, read_file_tool):
        mp.setattr(tool, "func", observe(tool.func))
    probe.run(Path(work), mp)
    assert approved == [path for _, path in executed]
    assert len(executed) == len(probe.observations)
    print(json.dumps(dict(scenario=scenario, case=sys.argv[1], proposed=probe.calls[::2],
                          approved=approved, executed=executed)))
