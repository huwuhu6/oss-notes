"""Offline experiment only. Install before building any graphs."""

import json

from deerflow.agents.middlewares import tool_result_meta as meta
from deerflow.approvals import middleware
from deerflow.runtime import goal

original_edit = middleware._approval_edit
original_notice = meta.approval_notice


def snapshot(*args, **kwargs):
    edit = original_edit(*args, **kwargs)
    if edit and edit["changes"]:
        edit["changes"] = json.loads(json.dumps(edit["changes"], ensure_ascii=False, allow_nan=False))
    return edit


def valid(item):
    if not isinstance(item, dict):
        return False
    path = item.get("path")
    if not isinstance(path, list) or not path or not all(isinstance(k, str) for k in path):
        return False
    return len(item) == 2 and ("value" in item or item.get("removed") is True or item.get("omitted") is True)


def checked(kwargs, *, redact=False):
    edit = kwargs.get(meta.APPROVED_ARGS_KEY)
    if not isinstance(edit, dict):
        return original_notice(kwargs, redact=redact)
    changes = edit.get("changes")
    if not redact and isinstance(changes, list) and isinstance(edit.get("omitted"), bool):
        try:
            if all(map(valid, changes)):
                encoded = json.dumps(changes, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
                if len(encoded.encode()) <= meta.EDIT_DETAIL_BYTES:
                    return original_notice(kwargs)
        except (TypeError, ValueError, RecursionError):
            pass
    return original_notice({meta.APPROVED_ARGS_KEY: {"changes": [], "omitted": True}})


middleware._approval_edit = snapshot
meta.approval_notice = goal.approval_notice = checked
