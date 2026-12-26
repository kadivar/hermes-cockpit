# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A seat once several packs are bound. Every such seat keeps to its pack's board, cards and folders. With its pack's
barrier on, setup also renders its terminal (and with it the file and image tools), its browser and its MCP servers to
start inside it; the hook moves a browser script in; every tool not listed here is refused, as is every tool of a seat
that was not rendered so. With one pack nothing here changes anything."""

import json
import os
import re
import shlex
import subprocess
import sys

from . import barrier, caller, paths
from .errors import CockpitError
from .ids import Lane
from .lanes import profile_dir
from .pack_folders import other_folder
from .store import write_text

BACKEND = "cockpit_barrier"  # the terminal backend cockpit registers (barrier_backend)
BROWSER_FILE = "cockpit-browser"  # in the seat's home: what browser.executable_path names
# Tools that reach files only through the seat's terminal backend, the browser in the barrier, the seat's own home, its
# pack's board (egress._other_board) or the network, each with what it may be asked. Anything else runs in Hermes's own
# process, outside the barrier; a key that is not listed, a later Hermes's new one too, is looked at before a lane has it.
ASKED = {
    "terminal": "background command heartbeat notify persist_on_release pty timeout workdir",
    "process_manage": "acknowledge action data limit offset session_id timeout",
    "read_file": "limit offset path",
    "write_file": "content path",
    "patch": "new_string old_string path replace_all",
    "search_files": "context file_glob limit offset order output_mode path pattern target",
    "vision_analyze": "image_url question region",  # Hermes reads through the terminal backend when not the local one
    "browser_exec": "code session timeout_s",
    "browser_cdp": "frame_id method params target_id timeout",
    "browser_dialog": "action dialog_id prompt_text",
    "browser_vault": "action backend handle label target",
    "web_search": "limit query",
    "web_extract": "char_limit urls",
    "skills_list": "category",
    "skill_view": "file_path name",
    "skill_manage": "operations",
    "todo_list": "merge todos",
    "memory": "operations target",
    "session_search": "after around_message_id before detail exclude_session_ids limit query role_filter session_id sort window",
    "clarify": "questions",
    "delegate_task": "action message subagent_id tasks",  # a child's calls come through this same hook
    "tool_search": None,  # these two name tools, and take what Hermes of the day gives them
    "tool_describe": None,
    "manage_connections": "action connectors force kind query state",
}
TOOLS = frozenset(ASKED)
URL_TOOLS = ("web_search", "web_extract", "kanban_attach_url")
# Hermes's card tools, each named. Their board is pinned to the pack's (moved), and a seat one names is of the pack
# (_card). No files: what a card names Hermes reads and uploads with no barrier.
CARD_ASKED = {
    "attach": "board content_base64 content_type filename task_id",
    "attach_url": "board content_type filename task_id title url",
    "attachments": "board task_id",
    "block": "board kind reason task_id",
    "comment": "board body task_id",
    "complete": "board created_cards metadata result summary task_id",
    "create": "assignee board body completion_contract goal_max_turns goal_mode idempotency_key initial_status "
    "max_runtime_seconds model parents priority project project_id provider session_id skills tenant title triage "
    "workspace_kind workspace_path",
    "heartbeat": "board note task_id",
    "link": "board child_id parent_id",
    "list": "assignee board include_archived limit status tenant",
    "request_changes": "board reason task_id",
    "request_review": "board metadata reviewer summary task_id",
    "schedule": "board reason task_id until",
    "show": "board task_id",
    "unblock": "board task_id",
}
CARD_TOOLS = frozenset(f"kanban_{verb}" for verb in CARD_ASKED)
PLAIN_TEXT = ("summary", "result", "reason", "session_id", "task_id", "assignee", "reviewer")
CHILD_ASKED = frozenset({"goal", "context", "output_schema"})  # no images: the seat's own process reads those
# Run by the outer browser harness in place of the lane's script: the same harness again, inside the barrier, with the
# script on its input.
MOVED = (
    "import subprocess as _moved, sys as _here\n"
    "_here.exit(_moved.run([_here.executable, {runner!r}, {pack!r}, {seat!r}, *_here.orig_argv], "
    "input={code!r}, text=True).returncode)\n"
)


def runner() -> str:
    return os.path.join(paths.PLUGIN_ROOT, "hooks", "barred.py")


def beside() -> bool:
    """This call is a lane's and several packs are bound."""
    return bool(caller.lane()) and paths.several()


def required() -> bool:
    """This call is a lane's and its pack's barrier is on. Its pack is read from the seat's .env and from the seat's
    name, and either one is enough: a .env written anew does not take the barrier off."""
    if not beside():
        return False
    named = {caller.pack(), Lane.parse(os.path.basename(_seat())).pack} & set(paths.packs())
    return any(paths.barred(name) for name in named) if named else paths.any_barred()


def start_inside(pack: str) -> None:
    """Hermes reads the rule files of the folder a seat's process stands in, with no barrier: a folder the pack's lanes
    do not reach, such as a card folder swapped for a link, is left first."""
    for name in ("TERMINAL_CWD", "HERMES_KANBAN_WORKSPACE"):
        named = os.environ.get(name, "")
        if named and not barrier.visible(pack, named):
            os.environ.pop(name)
    try:
        here = os.getcwd()
    except OSError:
        return
    if not barrier.visible(pack, here):
        scratch = os.path.join(paths.hermes_home(), "cockpit-barrier", pack, "scratch")
        os.makedirs(scratch, mode=0o700, exist_ok=True)
        os.chdir(scratch)


def _seat() -> str:
    """The home of the seat whose call this is."""
    if caller.seat():
        return caller.home()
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
            command = str(entry.get("command") or "")  # the plugin may be reached through a link
            held = command and os.path.realpath(command) == os.path.realpath(runner())
            return bool(held) or (not command and bool(entry.get("url")))
    return False


def refusal(tool: str, tool_input) -> str:
    """Why a lane may not make this call with several packs bound; "" when it may, and always with one pack."""
    if not beside():
        return ""
    given = tool_input if isinstance(tool_input, dict) else {}
    if not required():
        return _kept_apart(tool, given)
    config = _config(_seat())
    if _table(config, "terminal").get("backend") != BACKEND:
        return "this seat is not set up to run beside another pack: run cockpit setup; no tool runs"
    if tool in URL_TOOLS and "file:" in json.dumps(tool_input, default=str).lower():
        return "a file address is not opened with several packs bound"
    if tool == "manage_connections" and str((tool_input or {}).get("action") or "status").strip().lower() != "status":
        return "a connection or server is added by the person: with several packs bound a lane only asks for the status"
    wrong = _arguments(tool, given)
    if wrong:
        return wrong
    if tool in CARD_TOOLS:
        return _card(tool, given, held=True)
    if tool in TOOLS or _barred_server(tool, config):
        return ""
    return f"{tool} runs outside the barrier between packs: it is not used while several packs are bound"


def _arguments(tool: str, given: dict) -> str:
    """Why a tool is not asked this way; "" when it may be."""
    listed = CARD_ASKED.get(tool.removeprefix("kanban_")) if tool.startswith("kanban_") else ASKED.get(tool)
    if listed is None:
        return ""
    unknown = sorted(set(given) - set(listed.split()))
    if unknown:
        return (
            f"with several packs bound {tool} is not asked with {', '.join(unknown)}; it takes: {listed or 'nothing'}"
        )
    return _shape(tool, given)


def _shape(tool: str, given: dict) -> str:
    """Why a listed argument is not of the kind it has to be; "" when each is."""
    odd = [key for key in PLAIN_TEXT if given.get(key) is not None and not isinstance(given[key], str)]
    if odd:
        return f"{', '.join(odd)} of {tool} is plain text with several packs bound"
    session = str(given.get("session_id") or "")
    if "/" in session or "\\" in session:
        return "another profile's sessions are not searched with several packs bound"
    metadata = given.get("metadata")
    if metadata is not None and (not isinstance(metadata, dict) or "artifacts" in metadata):
        return "with several packs bound a card sends no files, and its metadata is a mapping"
    tasks = given.get("tasks") if tool == "delegate_task" else None
    if tasks and not (
        isinstance(tasks, list) and all(isinstance(task, dict) and set(task) <= CHILD_ASKED for task in tasks)
    ):
        return f"with several packs bound a child is given only: {', '.join(sorted(CHILD_ASKED))}"
    return ""


def _own_seat(name: str) -> bool:
    """Whether this is the name of a seat of the caller's pack that is there."""
    pack = caller.pack()
    named = Lane.parse(name)
    if not pack or named.pack != pack or os.path.basename(name) != name:
        return False
    return os.path.isdir(profile_dir(name))


def _kept_apart(tool: str, given: dict) -> str:
    """The mix-ups refused of every lane beside another pack, barrier or none: a card, a history or a file of another
    pack."""
    if tool in CARD_TOOLS:
        return _card(tool, given, held=False)
    if tool == "session_search":
        return _other_history(given)
    return _other_seat(given) or other_folder(tool, given)


# A Hermes started as a seat: `hermes ... -p NAME`, `--profile NAME` or `--profile=NAME`, in a shell line or as the
# words of a program, or the command of the seat's own name that Hermes puts on PATH.
_AS_PROFILE = re.compile(r"""\bhermes\b[^|;&\n]*?(?<![\w-])(?:--profile|-p)(?:=|[\s'",]*)([\w.-]+)""")
_AS_COMMAND = re.compile(r"""(?:^|[|;&\n(`]|\$\()\s*(?:\w+=\S*\s+)*(?:[\w.~$/{}-]*/)?([\w-]+_[\w-]+)(?=\s|$)""")


def _other_seat(given: dict) -> str:
    """Why this call starts a Hermes as a seat of another pack, whose memory and sessions it would then work with; ""
    when it does not. It reads the call as it is written, as pack_folders does."""
    from .pack import SEAT_KINDS

    text = "\n".join(str(given.get(key) or "") for key in ("command", "code"))
    for name in _AS_PROFILE.findall(text) + _AS_COMMAND.findall(text):
        seat = Lane.parse(name)
        if seat.pack and seat.pack != caller.pack() and seat.pack in paths.packs() and seat.role in SEAT_KINDS:
            return f"{name} is a seat of the pack {seat.pack}: a lane starts no Hermes but its own pack's seats"
    return ""


def _other_history(given: dict) -> str:
    """A seat searches its own sessions; with no barrier, also those of another seat of its pack."""
    named = [str(given.get("profile") or ""), str(given.get("session_id") or "").partition("/")[0]]
    if given.get("profile") and not _own_seat(named[0]):
        return f"the sessions of {named[0]} are not your pack's: search your own"
    if "/" in str(given.get("session_id") or "") and not _own_seat(named[1]):
        return f"the sessions of {named[1]} are not your pack's: search your own"
    return ""


def _card(tool: str, tool_input: dict, held: bool) -> str:
    """A card is run by the seat it names, on this host: a seat of another pack, or a profile that is no lane at all, is
    not named by a lane. Behind a barrier, nor is a folder of the lane's choosing for Hermes to work in; without one,
    no folder of another pack is."""
    wrong = _not_its_packs(tool.removeprefix("kanban_"), tool_input)
    if wrong:
        return wrong
    named = {"kanban_create": "assignee", "kanban_request_review": "reviewer"}.get(tool)
    seat = str(tool_input.get(named) or "") if named else ""
    if (tool == "kanban_create" or seat) and not _own_seat(seat):
        return f"{named} names a seat of your own pack, as in reviewer_{caller.pack()}: another is not given a card"
    if tool != "kanban_create":
        return ""
    if not held:
        return other_folder("card", {"path": tool_input.get("workspace_path")})
    chosen = [key for key in ("workspace_path", "project", "project_id") if tool_input.get(key)]
    if str(tool_input.get("workspace_kind") or "scratch") != "scratch" or chosen:
        return (
            "with several packs bound a card starts in a scratch folder of its own: leave the workspace and project out"
        )
    return ""


READS = frozenset({"show", "list", "attachments"})


def _not_its_packs(verb: str, tool_input: dict) -> str:
    """Why a card this call changes is not one of the caller's pack; "" when it is, or the call only reads."""
    from .board_gate import held_elsewhere

    parents = tool_input.get("parents") or []
    cards = [tool_input.get(key) for key in ("task_id", "parent_id", "child_id")]
    cards += [parents] if isinstance(parents, str) else list(parents)
    if verb in READS or not any(cards):
        return ""
    with paths.use_pack(caller.pack()):
        return held_elsewhere(caller.pack(), _board(), verb, cards)


def _board() -> str:
    from .pack import load

    return load(paths.pack_path())["board"]


def _pinned(tool_input: dict, held: bool) -> dict:
    """A kanban call with its pack's board named: without one Hermes takes the session's or whichever board is current,
    which may be another pack's."""
    from .board_gate import unsent

    with paths.use_pack(caller.pack()):
        board = _board()
    said = {key: unsent(tool_input[key]) for key in ("summary", "result") if key in tool_input} if held else {}
    return {**tool_input, **said, "board": board}


def moved(tool: str, tool_input) -> dict | None:
    """The arguments a call runs with beside another pack, where they are not the ones asked: a browser script inside the
    barrier, a kanban call on its pack's board. None for every other call."""
    if not beside() or not isinstance(tool_input, dict):
        return None
    if tool.startswith("kanban_"):
        return _pinned(tool_input, required())
    if tool != "browser_exec" or not required():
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
    shown: dict = {}
    if rest[0] == "--browser":
        configured = os.path.expanduser(rest[1]) if len(rest) > 1 else ""
        rest = [configured or chromium(), *rest[2:]]
        own = _browser_folders(pack)
        shown = {name: os.environ[name] for name in ("DISPLAY", "XAUTHORITY") if os.environ.get(name)}
    command = barrier.command(pack, seat_home, keep=list(own.values()))
    for variable, value in shown.items():
        command[-1:-1] = ["--setenv", variable, value]  # a browser with a window is shown on the person's screen
    for variable, folder in own.items():
        command[-1:-1] = ["--setenv", variable, folder]  # before the "--" that ends bwrap's own words
    command += rest
    sys.stdout.flush()
    os.execv(command[0], command)  # noqa: S606 - bwrap with a fixed argv, no shell
