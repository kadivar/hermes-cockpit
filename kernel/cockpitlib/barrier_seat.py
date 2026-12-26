# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A seat once several packs are bound. Setup renders its terminal (and with it the file and image tools), its browser
and its MCP servers to start inside the barrier; the hook moves a browser script in; every tool not listed here is
refused, as is every tool of a seat that was not rendered so. With one pack nothing here changes anything."""

import json
import os
import re
import shlex
import subprocess
import sys

from . import barrier, caller, paths
from .errors import CockpitError
from .store import write_text

BACKEND = "cockpit_barrier"  # the terminal backend cockpit registers (barrier_backend)
BROWSER_FILE = "cockpit-browser"  # in the seat's home: what browser.executable_path names
# Tools that reach files only through the seat's terminal backend, the browser in the barrier, the seat's own home, its
# pack's board (egress._other_board) or the network. Anything else runs in Hermes's own process, outside the barrier.
TOOLS = frozenset(
    {
        "terminal",
        "process_manage",
        "read_file",
        "write_file",
        "patch",
        "search_files",
        "vision_analyze",  # Hermes reads through the terminal backend when that is not the local one
        "browser_exec",
        "browser_cdp",
        "browser_dialog",
        "browser_vault",
        "web_search",
        "web_extract",
        "skills_list",
        "skill_view",
        "skill_manage",
        "todo_list",
        "memory",
        "session_search",
        "clarify",
        "delegate_task",  # a child's calls come through this same hook
        "tool_search",
        "tool_describe",
        "manage_connections",
    }
)
URL_TOOLS = ("web_search", "web_extract", "kanban_attach_url")
# Run by the outer browser harness in place of the lane's script: the same harness again, inside the barrier, with the
# script on its input.
MOVED = (
    "import subprocess as _moved, sys as _here\n"
    "_here.exit(_moved.run([_here.executable, {runner!r}, {pack!r}, {seat!r}, *_here.orig_argv], "
    "input={code!r}, text=True).returncode)\n"
)


def runner() -> str:
    return os.path.join(paths.PLUGIN_ROOT, "hooks", "barred.py")


def required() -> bool:
    """This call is a lane's and several packs are bound."""
    return bool(caller.lane()) and paths.several()


def _seat() -> str:
    """The home of the seat whose call this is."""
    if caller.seat():
        return caller.home()
    from .lanes import profile_dir

    return profile_dir(caller.lane())


def _config(seat_home: str) -> dict:
    import yaml

    try:
        with open(os.path.join(seat_home, "config.yaml"), encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _table(data: dict, key: str) -> dict:
    found = data.get(key)
    return found if isinstance(found, dict) else {}


def _server_word(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def _barred_server(tool: str, config: dict) -> bool:
    """Whether this MCP tool is of a server the seat starts inside the barrier, or one it only calls over the network."""
    for name, entry in _table(config, "mcp_servers").items():
        if tool.startswith(f"mcp__{_server_word(name)}__") and isinstance(entry, dict):
            return entry.get("command") == runner() or (not entry.get("command") and bool(entry.get("url")))
    return False


def refusal(tool: str, tool_input) -> str:
    """Why a lane may not make this call with several packs bound; "" when it may, and always with one pack."""
    if not required():
        return ""
    config = _config(_seat())
    if _table(config, "terminal").get("backend") != BACKEND:
        return "this seat is not set up to run beside another pack: run cockpit setup; no tool runs"
    if tool in URL_TOOLS and "file:" in json.dumps(tool_input, default=str).lower():
        return "a file address is not opened with several packs bound"
    if tool in TOOLS or tool.startswith("kanban_") or _barred_server(tool, config):
        return ""
    return f"{tool} runs outside the barrier between packs: it is not used while several packs are bound"


def _pinned(tool_input: dict) -> dict:
    """A kanban call with its pack's board named: without one Hermes takes the session's or whichever board is current,
    which may be another pack's."""
    from .pack import load

    with paths.use_pack(caller.pack()):
        board = load(paths.pack_path())["board"]
    return {**tool_input, "board": board}


def moved(tool: str, tool_input) -> dict | None:
    """The arguments a call runs with beside another pack, where they are not the ones asked: a browser script inside the
    barrier, a kanban call on its pack's board. None for every other call."""
    if not required() or not isinstance(tool_input, dict):
        return None
    if tool.startswith("kanban_"):
        return _pinned(tool_input)
    if tool != "browser_exec":
        return None
    code = tool_input.get("code")
    if not isinstance(code, str):
        return None
    pack = caller.pack()
    if not pack:
        raise CockpitError(f"this seat names no pack ({paths.PACK_ENV}): run cockpit setup")
    return {**tool_input, "code": MOVED.format(runner=runner(), pack=pack, seat=_seat(), code=code)}


def settings(pack: str, seat_home: str, owned: dict) -> dict:
    """`owned`, a seat's rendered config, with everything it starts put inside the barrier."""
    out = dict(owned)
    out["terminal"] = {**_table(owned, "terminal"), "backend": BACKEND}
    out["browser"] = {**_table(owned, "browser"), "executable_path": os.path.join(seat_home, BROWSER_FILE)}
    out["bot_desktop"] = {**_table(owned, "bot_desktop"), "placement": "gateway"}
    servers = {}
    for name, entry in _table(owned, "mcp_servers").items():
        if entry.get("command"):
            args = [pack, seat_home, entry["command"], *entry.get("args", [])]
            entry = {**entry, "command": runner(), "args": args}
        servers[name] = entry
    if servers:
        out["mcp_servers"] = servers
    return out


def write_browser(pack: str, seat_home: str, configured: str) -> None:
    """The file browser.executable_path names: the seat's Chromium, started inside the barrier."""
    words = [runner(), pack, seat_home, "--browser", configured]
    path = os.path.join(seat_home, BROWSER_FILE)
    script = "#!/bin/sh\nexec " + " ".join(shlex.quote(word) for word in words) + ' "$@"\n'
    write_text(path, script, mode=0o755)  # Hermes runs it as the browser


def chromium() -> str:
    """Hermes's own Chromium, asked of the Hermes that was recorded when it loaded cockpit."""
    from .connector import runtime

    python, root = runtime()
    ask = (
        "import sys; sys.path.insert(0, sys.argv[1]); import hermes_bootstrap; "
        "from hermes_cli.browser_runtime import chromium_executable; "
        "print(chromium_executable(allow_override=False) or '')"
    )
    done = subprocess.run([python, "-I", "-c", ask, root], capture_output=True, text=True, timeout=60, check=False)
    found = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""
    if not found:
        raise CockpitError(f"Hermes has no Chromium to start: {done.stderr.strip()[-300:] or 'none installed'}")
    return found


def hermes_unable() -> str:
    """Why the Hermes that was recorded cannot run a seat in the barrier; "" when it can. It asks Hermes for the two
    names cockpit builds on, never a version string."""
    from .connector import runtime

    ask = (
        "import sys; sys.path.insert(0, sys.argv[1]); import hermes_bootstrap; "
        "from agent.terminal_env_provider import HostSandbox; from hermes_cli.plugins import PluginContext; "
        "PluginContext.register_terminal_environment_provider"
    )
    try:
        python, root = runtime()
        done = subprocess.run([python, "-I", "-c", ask, root], capture_output=True, text=True, timeout=120, check=False)
    except (CockpitError, OSError, subprocess.SubprocessError) as exc:
        return f"whether Hermes can hold a seat in the barrier could not be asked: {exc}"
    if done.returncode == 0:
        return ""
    return "this Hermes offers plugins no host sandbox: run hermes update"


def blockers() -> list:
    """Why this machine may not run a second pack: no working barrier, or a Hermes that cannot put a seat in it."""
    return [reason for reason in (barrier.unavailable(), hermes_unable()) if reason]


def _browser_folders(pack: str) -> dict:
    """Where the pack's browser keeps its settings and crash records: Chromium does not start when it cannot write them,
    and the person's own are read-only inside."""
    base = os.path.join(paths.hermes_home(), "cockpit-barrier", pack, "browser")
    found = {f"XDG_{name}_HOME": os.path.join(base, name.lower()) for name in ("CONFIG", "DATA", "CACHE")}
    for folder in found.values():
        os.makedirs(folder, mode=0o700, exist_ok=True)
    return found


def run(argv: list) -> None:
    """`hooks/barred.py <pack> <seat home> [--browser <configured>] [program] [arguments]`: the program, inside the
    barrier. It replaces this process, and raises instead of starting anything outside."""
    if len(argv) < 3:
        raise CockpitError("usage: barred.py <pack> <seat home> <program> [arguments]")
    pack, seat_home, rest = argv[0], argv[1], argv[2:]
    own: dict = {}
    if rest[0] == "--browser":
        configured = os.path.expanduser(rest[1]) if len(rest) > 1 else ""
        rest = [configured or chromium(), *rest[2:]]
        own = _browser_folders(pack)
    command = barrier.command(pack, seat_home, keep=list(own.values()))
    for variable, folder in own.items():
        command[-1:-1] = ["--setenv", variable, folder]  # before the "--" that ends bwrap's own words
    command += rest
    sys.stdout.flush()
    os.execv(command[0], command)  # noqa: S606 - bwrap with a fixed argv, no shell
