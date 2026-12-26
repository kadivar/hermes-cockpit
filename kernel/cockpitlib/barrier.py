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

from . import docker_gate, paths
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
    os.path.join("cockpit", "records-stamped.json"),
    os.path.join("cockpit", "installation"),
)
# The host's folders that hold sockets and other people's sessions.
EMPTY = ("/run", "/mnt", "/media")
# Under the person's home a lane writes these, each a folder of its pack's own: what build tools and the browser
# harness fill.
CACHES = (".cache", ".npm", ".config/browser-harness")
PRIVATE = ("/tmp", "/var/tmp")  # noqa: S108 - named to be replaced by the pack's own, not to be written here
# Variables that lead to what is hidden.
DROPPED = (
    "TMPDIR",  # where a program writes its temporary files: the pack's own /tmp, never a folder it may only read
    "TMP",
    "TEMP",
    "SSH_AUTH_SOCK",
    "WSL_INTEROP",
    "DBUS_SESSION_BUS_ADDRESS",
    "XDG_RUNTIME_DIR",
    "GPG_AGENT_INFO",
    "DOCKER_CONTEXT",
)


def unavailable() -> str:
    """Why this machine cannot hold a lane in; "" when it can. It runs a sandbox to know, never a version string."""
    if not sys.platform.startswith("linux"):
        return "the separation between packs needs Linux"
    program = shutil.which("bwrap")
    if not program:
        return "bubblewrap is not installed (bwrap)"
    if not os.path.isdir("/etc/opt"):  # where the browser policy goes: a folder cannot be made in a read-only root
        return "there is no /etc/opt to hold the browser policy of a lane"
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


# The variables a forge's command line signs in with: a lane of a pack that signs in by itself inherits none.
FORGE_TOKENS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_CONFIG_DIR")
FORGE_LOGINS = ("~/.config/gh",)
GIT_LOGINS = ("~/.ssh", "~/.netrc", "~/.git-credentials")
GIT_SIGN_IN = ("credential.helper",)  # an ssh command is refused to a pack: the push fence
NEVER_UNSET = ("PATH", "HOME", "SHELL", "TERM", "LANG", "USER")
# The network is shared, so a lane can drive another pack's browser over loopback: no browser a lane starts opens a
# file:// address. {a folder of the host, replaced inside: the folders under it a Chromium reads managed policy from}
POLICY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser-policy.json")
POLICY_FOLDERS = {
    "/etc/opt": ("/etc/opt/chrome_for_testing/policies/managed", "/etc/opt/chrome/policies/managed"),
    "/etc/chromium": ("/etc/chromium/policies/managed",),
}


def _sign_in(pack: dict) -> dict:
    """What a pack signs in with: the files that hold it (an env file, a key), the variables its seats are given, and
    whether it has a forge or git sign-in of its own."""
    blocks = [block for block in (pack.get("seat_config") or {}).values() if isinstance(block, dict)]
    credentials = pack.get("agent_credentials") or {}
    pairs = credentials.get("git_config") or []
    words = [*(credentials.get("forge_command") or []), *(word for _key, value in pairs for word in str(value).split())]
    env_files = [os.path.expanduser(str(path)) for block in blocks for path in block.get("env_files") or []]
    named = [os.path.expanduser(str(word)) for word in words]
    # a program a pack runs is no secret; a file it only reads (a key) is
    files = env_files + [
        path for path in named if os.path.isabs(path) and os.path.isfile(path) and not os.access(path, os.X_OK)
    ]
    variables = {str(name) for block in blocks for name in block.get("env") or {}}
    for path in env_files:
        variables.update(_names_in(path))
    return {
        "files": files,
        "vars": sorted(variables),
        "forge": bool(credentials.get("forge_command")),
        "git": any(str(key).lower() in GIT_SIGN_IN for key, _value in pairs),
    }


def _names_in(path: str) -> list:
    """The variable names an env file sets; never their values."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    names = [line.split("=", 1)[0].removeprefix("export ").strip() for line in lines if "=" in line]
    return [name for name in names if name and not name.startswith("#")]


def places(name: str, entry: dict) -> dict:
    """One pack's folders: {"write": [...], "board": slug}. A pack that cannot be read raises: what is not known cannot
    be hidden from the others."""
    from .pack_binding import read

    found = read(name, entry)
    write = [found["workspace"], found["wt"], found["volumes"], found["scratch"], *found["clones"], *found["folders"]]
    checkouts = [os.path.dirname(common) for common in found["clones"] if os.path.basename(common) == ".git"]
    tokens = [str(name) for name in (found["pack"].get("tracker") or {}).get("auth_env") or []]
    held = {"write": _real(write), "clones": _real(checkouts), "board": found["board"], "env": tokens}
    return {**held, **_sign_in(found["pack"])}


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
    kept = {key: found.get(key) or [] for key in ("env", "files", "vars")}
    return {**kept, "write": found["write"] + _real(declared), "clones": found["clones"], "board": found["board"]}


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
    "write": folders it writes, "private": {where it appears: the pack's own folder behind it}, "unset": the environment
    variables it does not get}."""
    if name not in table:
        raise CockpitError(f"no pack named {name}; known: {', '.join(table) or 'none'}")
    mine = places(name, table[name])
    home = os.path.realpath(paths.hermes_home())
    hide = [home, *EMPTY]
    foreign: set = set()  # variables that another pack signs in with
    needed = [*mine["write"], paths.PLUGIN_ROOT, home]
    for other, entry in table.items():
        if other == name:
            continue
        theirs = _theirs(other, entry)
        hide += theirs["write"] + theirs["clones"] + _their_root(entry, needed)
        foreign.update(theirs["env"], theirs["vars"])
        hide += sorted(set(_real(theirs["files"])) - set(_real(mine["files"])))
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
    if mine["forge"]:
        hide += [os.path.expanduser(path) for path in FORGE_LOGINS]
        foreign.update(FORGE_TOKENS)
    if mine["git"]:
        hide += [os.path.expanduser(path) for path in GIT_LOGINS]
    read += [path for path in mine["files"] if os.path.isfile(path)]
    unset = sorted(foreign - set(mine["env"]) - set(mine["vars"]) - set(NEVER_UNSET))
    seen = {"hide": _real(hide), "read": _real(read), "write": _real(write), "private": private, "unset": unset}
    return {**seen, "docker": docker_gate.socket_path(name)}


def _depth(path: str) -> int:
    return len([part for part in path.split(os.sep) if part])


def mounts(seen: dict) -> list:
    """The bwrap arguments of a layout. A deeper path is mounted after the folder around it, so it wins over it; at one
    path, hidden wins."""
    steps = [(_depth(path), 2, ["--tmpfs", path]) for path in seen["hide"] if os.path.isdir(path)]
    steps += [(_depth(path), 2, ["--ro-bind", os.devnull, path]) for path in seen["hide"] if os.path.isfile(path)]
    steps += [(_depth(path), 0, ["--ro-bind", path, path]) for path in seen["read"] if os.path.exists(path)]
    steps += [(_depth(path), 1, ["--bind", path, path]) for path in seen["write"] if os.path.isdir(path)]
    steps += [(_depth(where), 1, ["--bind", source, where]) for where, source in seen["private"].items()]
    for root, folders in POLICY_FOLDERS.items():
        if os.path.isdir(root):
            steps.append((_depth(root), 2, ["--tmpfs", root]))
            steps += [(_depth(folder) + 1, 1, ["--ro-bind", POLICY, f"{folder}/cockpit.json"]) for folder in folders]
    gate = seen.get("docker") or ""  # in Docker's place: the pack's own, never the real one
    if os.path.exists(gate):
        steps.append((_depth(docker_gate.INSIDE), 1, ["--bind", gate, docker_gate.INSIDE]))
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
    for variable in (*DROPPED, *seen["unset"]):
        argv += ["--unsetenv", variable]
    argv += ["--setenv", "DOCKER_HOST", "unix://" + docker_gate.INSIDE]
    argv += ["--chdir", cwd] if cwd else []
    return [*argv, "--setenv", paths.PACK_ENV, name, "--"]
