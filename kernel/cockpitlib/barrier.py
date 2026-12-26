# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a lane can reach when several packs are bound: a bubblewrap command put in front of everything it runs.

The host's filesystem is there read-only. A lane writes only its own pack's folders, its seat's home, its board and a
/tmp and caches of its pack's own. Every other pack's folders and clones, the whole Hermes home but what is named here,
the runtime sockets (/run: Docker, the agents, the desktop) and the mounted drives are empty. The network is the
machine's. Linux only: elsewhere `unavailable` says why, and a second pack is refused."""

import glob
import json
import os
import shutil
import subprocess
import sys

from . import paths
from .errors import CockpitError
from .store import dump_json

# Under the Hermes home a lane reads these and nothing else: the plugins, the program with its tools and dependencies,
# the binding, and the record of which interpreter is Hermes's (cockpit's card writes run on it). Credentials, sessions,
# other seats and other boards stay out.
HERMES_READS = (
    "plugins",
    "hermes-agent",
    "bin",
    "tools",
    "node",
    "vendor",
    "installs",
    "cockpit.yaml",
    "known-providers",
    os.path.join("cockpit", "hermes-runtime.json"),
)
# The host's folders that hold sockets and other people's sessions.
EMPTY = ("/run", "/mnt", "/media")
# Under the person's home a lane writes these, each a folder of its pack's own: what build tools fill.
CACHES = (".cache", ".npm")
PRIVATE = ("/tmp", "/var/tmp")  # noqa: S108 - named to be replaced by the pack's own, not to be written here
# Variables that lead to what is hidden.
DROPPED = ("SSH_AUTH_SOCK", "WSL_INTEROP", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "GPG_AGENT_INFO")


def unavailable() -> str:
    """Why this machine cannot hold a lane in; "" when it can. It runs a sandbox to know, never a version string."""
    if not sys.platform.startswith("linux"):
        return "the separation between packs needs Linux"
    program = shutil.which("bwrap")
    if not program:
        return "bubblewrap is not installed (bwrap)"
    try:
        ran = subprocess.run(
            [program, "--ro-bind", "/", "/", "--unshare-pid", "--proc", "/proc", "--dev", "/dev", "true"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"bubblewrap does not run: {exc}"
    return "" if ran.returncode == 0 else f"bubblewrap does not run: {ran.stderr.strip()[:200]}"


def places(name: str, entry: dict) -> dict:
    """One pack's folders: {"write": [...], "board": slug}. A pack that cannot be read raises: what is not known cannot
    be hidden from the others."""
    from .pack_binding import read

    found = read(name, entry)
    write = [found["workspace"], found["wt"], found["volumes"], found["scratch"], *found["clones"], *found["folders"]]
    checkouts = [os.path.dirname(common) for common in found["clones"] if os.path.basename(common) == ".git"]
    return {"write": _real(write), "clones": _real(checkouts), "board": found["board"]}


def _known_path() -> str:
    return os.path.join(paths.hermes_home(), "cockpit-barrier", "places.json")


def _theirs(name: str, entry: dict) -> dict:
    """Another pack's folders, to leave empty. One that cannot be read now (a broken pack file) keeps those last seen, so
    it stays hidden and the other packs go on; one never read stops every lane, since its folders are not known."""
    try:
        with open(_known_path(), encoding="utf-8") as handle:
            known = json.load(handle)
    except (OSError, ValueError):
        known = {}
    declared = [entry.get(key) for key in ("workspace", "wt", "volumes")]
    declared += [os.path.dirname(entry.get("pack") or "")]
    try:
        found = places(name, entry)
    except Exception:
        if name not in known:
            raise
        found = known[name]
    else:
        if known.get(name) != found:
            os.makedirs(os.path.dirname(_known_path()), mode=0o700, exist_ok=True)
            dump_json(_known_path(), {**known, name: found})
    return {"write": found["write"] + _real(declared), "clones": found["clones"], "board": found["board"]}


def _their_root(entry: dict, mine: list) -> list:
    """The folder another pack's clones sit under, whole, unless one of this pack's folders is inside it: a shared parent
    stays, and only the other pack's own folders in it are left empty."""
    root = entry.get("root") or os.path.dirname(os.path.realpath(entry.get("workspace") or ""))
    root = os.path.realpath(root)
    return [] if any(_within(path, root) for path in mine) else [root]


def _real(folders) -> list:
    return sorted({os.path.realpath(folder) for folder in folders if folder})


def layout(name: str, table: dict) -> dict:
    """What a lane of pack `name` sees: {"hide": folders left empty, "read": paths shown read-only inside a hidden one,
    "write": folders it writes, "private": {where it appears: the pack's own folder behind it}}."""
    if name not in table:
        raise CockpitError(f"no pack named {name}; known: {', '.join(table) or 'none'}")
    mine = places(name, table[name])
    home = os.path.realpath(paths.hermes_home())
    hide = [home, *EMPTY]
    needed = [*mine["write"], paths.PLUGIN_ROOT, home]
    for other, entry in table.items():
        if other == name:
            continue
        theirs = _theirs(other, entry)
        hide += theirs["write"] + theirs["clones"] + _their_root(entry, needed)
    own = os.path.join(home, "cockpit-barrier", name)
    private = {where: os.path.join(own, where.strip("/").replace("/", "-")) for where in PRIVATE}
    person = os.path.expanduser("~")
    private |= {os.path.join(person, cache): os.path.join(own, cache.lstrip(".")) for cache in CACHES}
    read = [os.path.join(home, item) for item in HERMES_READS] + [paths.PLUGIN_ROOT]
    resolver = os.path.realpath("/etc/resolv.conf")
    if resolver.startswith(tuple(folder + os.sep for folder in EMPTY)):
        read.append(resolver)  # WSL keeps the resolver's file on a mount that is otherwise hidden
    write = mine["write"] + [os.path.join(home, "kanban", "boards", mine["board"])]
    # to start its own Python, Hermes takes a lock and leaves a lease: those two folders, never the dependencies beside them
    for folder in ("locks", "leases"):
        write += glob.glob(os.path.join(home, "installs", "*", folder))
    return {"hide": _real(hide), "read": _real(read), "write": _real(write), "private": private}


def _depth(path: str) -> int:
    return len([part for part in path.split(os.sep) if part])


def mounts(seen: dict) -> list:
    """The bwrap arguments of a layout. A deeper path is mounted after the folder around it, so it wins over it; at one
    path, hidden wins."""
    steps = [(_depth(path), 2, ["--tmpfs", path]) for path in seen["hide"] if os.path.isdir(path)]
    steps += [(_depth(path), 0, ["--ro-bind", path, path]) for path in seen["read"] if os.path.exists(path)]
    steps += [(_depth(path), 1, ["--bind", path, path]) for path in seen["write"] if os.path.isdir(path)]
    steps += [(_depth(where), 1, ["--bind", source, where]) for where, source in seen["private"].items()]
    return [word for _depth_, _rank, words in sorted(steps, key=lambda step: step[:2]) for word in words]


def _within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def every_pack() -> dict:
    """{name: binding entry} of every pack the binding names, those a closed lock keeps from running too: what is not
    run is hidden all the same."""
    from .pack_binding import table as bound

    return {**paths.configured(), **bound()}


def visible(name: str, folder: str, keep=()) -> bool:
    """Whether a lane of this pack sees this folder as it is: not under one left empty, unless written or read there."""
    seen = layout(name, every_pack())
    path = os.path.realpath(folder)
    shown = [*seen["write"], *seen["read"], *_real(keep), *seen["private"]]
    inside = max((len(item) for item in seen["hide"] if _within(path, item)), default=0)
    return not inside or any(_within(path, item) and len(item) >= inside for item in shown)


def command(name: str, seat_home: str = "", keep=(), table: dict | None = None, cwd: str = "") -> list:
    """The argv put in front of a lane's program: `[*command(...), "bash", "-c", script]`. `keep` are folders the caller
    needs at the same path inside and out (Hermes's scratch), written by the lane."""
    reason = unavailable()
    if reason:
        raise CockpitError(f"{reason}: a lane is not started outside the barrier")
    seen = layout(name, every_pack() if table is None else table)
    seen["write"] += _real([seat_home, *keep])
    for source in seen["private"].values():
        os.makedirs(source, mode=0o700, exist_ok=True)
    for where in seen["private"]:
        os.makedirs(where, exist_ok=True)
    argv = [shutil.which("bwrap"), "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--unshare-uts"]
    argv += ["--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    argv += mounts(seen)
    for variable in DROPPED:
        argv += ["--unsetenv", variable]
    argv += ["--chdir", cwd] if cwd else []
    return [*argv, "--setenv", paths.PACK_ENV, name, "--"]
