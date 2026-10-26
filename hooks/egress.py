#!/usr/bin/env python3
"""pre_tool_call hook. Unreadable input blocks. A match exits 2 and names the reason as the message."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "kernel"))


def _run_on_the_plugin_venv():
    """A host whose `python3` lacks PyYAML (macOS ships one without it, and Hermes cron runs with a bare PATH) re-execs on the
    plugin's own venv when one exists beside it: `python3 -m venv .venv && .venv/bin/pip install -e .` in the plugin folder."""
    try:
        import yaml  # noqa: F401
        return
    except ImportError:
        pass
    root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    venv = os.path.join(root, ".venv", "bin", "python")
    if os.path.exists(venv) and os.path.realpath(sys.executable) != os.path.realpath(venv) and not os.environ.get("COCKPIT_NO_VENV"):
        os.execv(venv, [venv, os.path.realpath(__file__), *sys.argv[1:]])


_run_on_the_plugin_venv()


def _complete_a_bare_path():
    """Hermes cron and the shell hook start without a login PATH. git, gh, gpg and hermes may live in a directory that PATH lacks
    (Homebrew on macOS, ~/.local/bin, Hermes's own bin): add the usual ones that exist, after what PATH already has."""
    have = os.environ.get("PATH", "")
    parts = have.split(os.pathsep) if have else []
    home = os.path.expanduser("~")
    for extra in ("/usr/local/bin", "/opt/homebrew/bin", os.path.join(home, ".local", "bin"), os.path.join(home, ".hermes", "bin"), os.path.dirname(sys.executable)):
        if extra and extra not in parts and os.path.isdir(extra):
            parts.append(extra)
    os.environ["PATH"] = os.pathsep.join(parts)


_complete_a_bare_path()


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps({"action": "block", "message": "unreadable tool call", "reason": "unreadable tool call"}))
        return 2
    tool_input = payload.get("tool_input") or payload.get("args") or {}
    name = str(payload.get("tool") or payload.get("tool_name") or "")
    from cockpitlib.egress import DELEGATE_TOOLS
    if name in DELEGATE_TOOLS:
        from cockpitlib.egress import check_delegate
        request = tool_input if isinstance(tool_input, dict) else {}
        reason = check_delegate(request)
        if reason:
            print(json.dumps({"action": "block", "message": reason, "reason": reason}))
            return 2
        return 0
    from cockpitlib.egress import check_tool, explained
    reason = check_tool(name, tool_input)
    if reason:
        message = explained(reason)
        print(json.dumps({"action": "block", "message": message, "reason": message}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
