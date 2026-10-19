"""Hermes plugin entry. Registers the bundled migrate skill and the egress hook."""
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_ROOT, "kernel"))


def register(ctx):
    root = _ROOT
    for name in ("outbox", "cockpit-ops", "cockpit-migrate", "platform-map"):
        ctx.register_skill(name, os.path.join(root, "skills", name, "SKILL.md"))

    def on_tool(tool_name, params, **_kwargs):
        from cockpitlib.egress import check_bound, check_delegate
        if tool_name in ("delegate", "subagent"):
            reason = check_delegate(params if isinstance(params, dict) else {})
            if reason:
                return {"action": "block", "reason": reason}
            return None
        command = ""
        if isinstance(params, dict):
            command = params.get("command") or ""
        reason = check_bound(command)
        if reason:
            return {"action": "block", "reason": reason}
        return None

    ctx.register_hook("pre_tool_call", on_tool)
