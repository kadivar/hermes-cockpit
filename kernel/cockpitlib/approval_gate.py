# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A seat whose unattended runs Hermes approves is still refused what Hermes would have refused it, all but the browser.

Hermes asks a person before a `browser_exec` script, and one setting, `approvals.single_query_mode`, answers for every
question it asks in a run nobody watches: `deny` refuses the browser with the rest, `approve` allows the rest with the
browser. A tester's card is such a run and the browser is its work, so its seat says `approve` (setup), and this module
keeps the rest refused: a terminal command Hermes finds dangerous or a remote write, a code script, a desktop action, and
a patch that names a file outside the seat's roots.

It runs inside Hermes (the plugin's pre_tool_call hook) and asks Hermes's own detector, so the list is Hermes's and does
not age here. A detector that cannot be asked refuses. The command hook runs outside Hermes and cannot ask it; it refuses
the same tools when the plugin is not loaded in the Hermes that called it (`mark`, `unloaded`).
"""

import importlib
import os
import re

from .ids import Lane

# The seats whose unattended runs Hermes approves: the browser is their work. Every other seat is on `deny`.
BROWSER_SEATS = ("tester",)
# Which process loaded the plugin, for the command hook, which is that process's child.
MARK = "COCKPIT_APPROVAL_GATE"
# Hermes 1.0 keeps the gate in `approval`; the versions before it, in `tools`.
GATES = ("approval.gate", "tools.approval")
CONTEXTS = ("approval.context", "tools.approval_context")
DESKTOP_READS = ("capture", "wait", "list_apps", "list_windows", "focus_app")  # none of them raises a window by itself
PATCHED = re.compile(r"^\s*\*\*\*\s*(?:Update|Add|Delete)\s+File:\s*(.+?)\s*$", re.M)
MOVED = re.compile(r"^\s*\*\*\*\s*Move\s+(?:File:\s*(.+?)\s*->\s*|to:\s*)(.+?)\s*$", re.M)
GUARDED = ("terminal", "execute_code", "computer_use", "patch", "apply_patch")
NOBODY = "and nobody is watching this run to approve it. Find another way, or block the card with the question"


def single_query_mode(kind: str, held=()) -> str:
    """What the seat's Hermes answers for a person who is not there. `held`: what else on the seat may ask for one."""
    return "approve" if kind in BROWSER_SEATS and not held else "deny"


def may_ask(settings: dict, folders: dict, hook: str) -> list:
    """What in a seat's Hermes settings may answer a tool call with "ask a person": enabled plugins and pre_tool_call
    commands, by name, cockpit's own left out. `folders`: where each plugin's manifest is. `hook`: cockpit's command."""
    enabled = (settings.get("plugins") or {}).get("enabled") or []
    found = [name for name in enabled if name != "cockpit" and _may_hook(folders.get(name))]
    for item in (settings.get("hooks") or {}).get("pre_tool_call") or []:
        command = str(item.get("command") if isinstance(item, dict) else item)
        if os.path.realpath(command) != os.path.realpath(hook):
            found.append(command)
    return found


def _may_hook(folder) -> bool:
    """A plugin may step in unless its manifest lists the hooks it has and pre_tool_call is not one. Hermes does not make
    a plugin declare them, so a manifest that is missing, unreadable or silent counts as may."""
    import yaml

    if not folder:
        return True
    try:
        with open(os.path.join(folder, "plugin.yaml"), encoding="utf-8") as handle:
            meta = yaml.safe_load(handle)
    except (OSError, ValueError, yaml.YAMLError):
        return True
    hooks = meta.get("provides_hooks", meta.get("hooks")) if isinstance(meta, dict) else None
    return not isinstance(hooks, list) or "pre_tool_call" in hooks


def guards(tool: str) -> bool:
    from .caller import lane

    kind = Lane.parse(lane()).role
    return kind in BROWSER_SEATS and tool in GUARDED


def mark() -> None:
    """The plugin is loaded in this process: its hook asks for every tool call."""
    os.environ[MARK] = str(os.getpid())


def unloaded(tool: str) -> str:
    """For the command hook: why the tool is refused when the Hermes that called it has not loaded the plugin, or ''."""
    from .barrier_seat import required

    # beside another pack the barrier is registered by the plugin: without it no call of a lane is judged or held in
    if not (guards(tool) or required()) or os.environ.get(MARK) == str(os.getppid()):
        return ""
    return f"{tool} is refused: cockpit's plugin is not loaded in this Hermes, so nothing judges it (cockpit doctor)"


def _module(names):
    for name in names:
        try:
            return importlib.import_module(name)
        except ImportError:
            continue
    return None


def _watched() -> bool:
    """A person can answer Hermes's own question in this run. Unknown is no."""
    asked = getattr(_module(CONTEXTS), "_is_single_query_approval_context", None)
    return asked is not None and not asked()


def _contained(gate) -> bool:
    """The terminal is a container Hermes itself lets run unasked."""
    try:
        terminal = importlib.import_module("tools.terminal_tool")
        config = terminal._get_env_config()
        host = terminal._docker_has_host_access(config)
        return bool(gate._should_skip_container_guards(config["env_type"], has_host_access=host))
    except Exception:  # noqa: BLE001 - a backend that cannot be read is this machine's own shell
        return False


def _finding(gate, command: str) -> str:
    """What Hermes finds in the command that the person has not allowed for good, or ''."""
    kept = getattr(gate, "_command_matches_permanent_allowlist", None)
    if kept is not None and kept(command):
        return ""
    allowed = getattr(gate, "_is_permanently_approved", None) or (lambda _key: False)
    every = getattr(gate, "_unapproved_findings", None)
    if every is not None:
        found = every(command, allowed)
        if found:
            return str(found[1])
    else:
        dangerous, key, description = gate.detect_dangerous_command(command)
        if dangerous and not allowed(key):
            return str(description)
    writes = getattr(gate, "detect_remote_writes", None)
    return "; ".join(key for key in writes(command) if not allowed(key)) if writes else ""


def _patch(text: str) -> str:
    """A patch in one text names its files inside it, where the fence of the write tools does not look."""
    from .egress import _bound_pack, _readonly_write, explained

    moves = [path for pair in MOVED.findall(text) for path in pair if path]
    targets = PATCHED.findall(text) + moves
    return explained(_readonly_write("", _bound_pack(), targets=targets)) if targets else ""


def refusal(tool: str, args) -> str:
    """Why Hermes would have refused this call to a seat on `deny`, or ''."""
    if not guards(tool):
        return ""
    try:
        return _refusal(tool, args if isinstance(args, dict) else {})
    except Exception as exc:  # noqa: BLE001 - a question that fails is a refusal, never a yes
        return f"{tool} is refused: Hermes's approval rules could not be read ({type(exc).__name__}: {exc})"


def _refusal(tool: str, args: dict) -> str:
    if tool in ("patch", "apply_patch"):
        return _patch(str(args.get("patch") or ""))
    if _watched():
        return ""
    if tool == "computer_use":
        action = str(args.get("action") or "")
        raises = args.get("bring_to_front") or args.get("raise_window")
        return (
            ""
            if action in DESKTOP_READS and not raises
            else f"a desktop action ({action}) needs a person's yes, {NOBODY}"
        )
    gate = _module(GATES)
    if gate is None:
        return f"{tool} is refused: Hermes's approval rules were not found"
    if _contained(gate):
        return ""
    if tool == "execute_code":
        return f"a code script needs a person's yes, {NOBODY}"
    found = _finding(gate, str(args.get("command") or ""))
    return f"Hermes flags this command ({found}), {NOBODY}" if found else ""
