# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hermes plugin entry. Registers the bundled migrate skill and the egress hook."""

import contextlib
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_ROOT, "kernel"))


def _register_barrier(ctx) -> None:
    """The terminal backend a seat runs in when its pack's barrier is on. A Hermes without host sandboxes gets none, and
    cockpit then refuses to turn a barrier on."""
    register = getattr(ctx, "register_terminal_environment_provider", None)
    if register is None:
        return
    try:
        from cockpitlib.barrier_backend import Barrier
    except ImportError:  # a Hermes that has the registration and no host sandbox
        return
    register(Barrier())


def _hold_a_seats_process() -> None:
    """A seat's own process reads and writes without the barrier: where a pack's barrier is on it follows no link a lane
    made past that lane's reach, and a seat of that pack starts in no folder its lanes do not see."""
    # nothing here may stop the hooks below from being registered: they refuse what cannot be judged
    with contextlib.suppress(Exception):
        from cockpitlib import barrier_seat, caller, links, paths

        pack = caller.seat().get(paths.PACK_ENV)
        if pack and paths.several():
            links.guard()
            if paths.barred(pack):
                barrier_seat.start_inside(pack)


def register(ctx):
    _hold_a_seats_process()
    root = _ROOT
    # A cockpit process outside Hermes (a cron job, the CLI) calls Hermes's connectors on Hermes's interpreter.
    try:
        from cockpitlib.connector import record_runtime

        record_runtime()
    except Exception:  # noqa: BLE001, S110 - the record of the runtime is advisory: the load goes on without it
        pass
    for name in ("outbox", "cockpit-ops", "cockpit-migrate", "platform-map"):
        ctx.register_skill(name, os.path.join(root, "skills", name, "SKILL.md"))

    # Hermes calls hooks by keyword (tool_name=, args=, ...) and keeps a block only when it carries a message. A hook
    # that raises is passed over and the call runs as asked, so an error of cockpit's own is a block.
    def on_tool(tool_name=None, args=None, **_kwargs):
        try:
            from cockpitlib.caller import pack_context

            with pack_context():
                return _judge(tool_name, args, _kwargs)
        except Exception as exc:  # noqa: BLE001 - a check that failed never lets the call through
            return {"action": "block", "message": f"cockpit could not check this call ({type(exc).__name__}: {exc})"}

    def _judge(tool_name, args, _kwargs):
        from cockpitlib.barrier_seat import moved
        from cockpitlib.egress import DELEGATE_TOOLS, check_delegate, check_tool, explained

        if tool_name in DELEGATE_TOOLS:
            reason = check_delegate(args if isinstance(args, dict) else {})
            if reason:
                return {"action": "block", "message": reason}
            return None
        reason = check_tool(tool_name or "", args, payload=_kwargs)  # the keywords may name the running card
        if reason:
            return {"action": "block", "message": explained(reason)}
        from cockpitlib.approval_gate import refusal

        reason = refusal(tool_name or "", args)
        if reason:
            return {"action": "block", "message": reason}
        inside = moved(tool_name or "", args)
        if inside is not None:
            return {"action": "modify", "args": inside}
        return None

    def _scrubbed(text):
        from cockpitlib.caller import pack_context
        from cockpitlib.vault import scrub_result

        if not isinstance(text, str) or not text:
            return None
        with pack_context():
            cleaned = scrub_result(text)
        if cleaned == text:
            return None
        return cleaned

    def on_result(result=None, tool_name=None, args=None, **_kwargs):
        if tool_name == "skill_view":
            # Recording never changes or breaks the result the lane sees.
            try:
                from cockpitlib.skill_log import record_view

                record_view(args, result)
            except Exception:  # noqa: BLE001, S110 - the view record is advisory: the tool's result is returned either way
                pass
        return _scrubbed(result)

    def on_terminal(output=None, **_kwargs):
        return _scrubbed(output)

    _register_barrier(ctx)
    ctx.register_hook("transform_tool_result", on_result)
    ctx.register_hook("transform_terminal_output", on_terminal)
    ctx.register_hook("pre_tool_call", on_tool)
    from cockpitlib.approval_gate import mark

    mark()
