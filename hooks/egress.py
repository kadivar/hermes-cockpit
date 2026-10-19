#!/usr/bin/env python3
"""pre_tool_call hook. Unreadable input blocks. A match exits 2."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "kernel"))

from cockpitlib.egress import check_bound  # noqa: E402


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps({"action": "block", "reason": "unreadable tool call"}))
        return 2
    command = ""
    tool_input = payload.get("tool_input") or payload.get("args") or {}
    if isinstance(tool_input, dict):
        command = tool_input.get("command") or ""
    elif isinstance(tool_input, str):
        command = tool_input
    name = str(payload.get("tool") or payload.get("tool_name") or "")
    if name in ("delegate", "subagent"):
        from cockpitlib.egress import check_delegate
        request = tool_input if isinstance(tool_input, dict) else {}
        reason = check_delegate(request)
        if reason:
            print(json.dumps({"action": "block", "reason": reason}))
            return 2
        return 0
    reason = check_bound(command)
    if reason:
        print(json.dumps({"action": "block", "reason": reason}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
