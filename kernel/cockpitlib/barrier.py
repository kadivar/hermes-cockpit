# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a lane can reach when several packs are bound: a bubblewrap command put in front of everything it runs.

The host's filesystem is there read-only. A lane writes only its own pack's folders (never its pack file or the programs
it names), two folders of its seat's home, its board and a /tmp and caches of its pack's own. Every other pack's folders and clones, the whole Hermes home but what is named here,
the runtime sockets (/run: Docker, the agents, the desktop) and the mounted drives are empty. The network is the
machine's. Linux only: elsewhere `unavailable` says why, and a second pack is refused."""

import glob
import os
import shutil
import subprocess
import sys

from . import barrier_pins, board_gate, docker_gate, paths
from .errors import CockpitError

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
# Variables that lead to what is hidden, or to the person's session.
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
    "DISPLAY",  # the person's screen and keyboard
    "XAUTHORITY",
    "WAYLAND_DISPLAY",
)
INSIDE_MARK = "COCKPIT_BARRED"  # set inside: what runs there is not put inside again
SEAT_WRITES = ("home", "cache")  # of a seat's own home: a subprocess HOME, and what its tools download and capture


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
NEVER_UNSET = ("PATH", "HOME", "SHELL", "TERM", "LANG", "USER")
# The network is shared, so a lane can drive another pack's browser over loopback: no browser a lane starts opens a
# file:// address. {a folder of the host, replaced inside: the folders under it a Chromium reads managed policy from}
POLICY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser-policy.json")
POLICY_FOLDERS = {
    "/etc/opt": ("/etc/opt/chrome_for_testing/policies/managed", "/etc/opt/chrome/policies/managed"),
    "/etc/chromium": ("/etc/chromium/policies/managed",),
}


def _theirs(name: str, entry: dict, table: dict) -> dict:
    """Another pack's folders, to leave empty: as last read, so that a pack file broken since hides them still and the
    other packs go on. One never read stops every lane, since its folders are not known."""
    declared = [entry.get(key) for key in ("workspace", "wt", "volumes")]
    declared += [os.path.dirname(entry.get("pack") or "")]
    found = barrier_pins.pinned(name, entry, table)
    return {**found, "write": found["write"] + _real(declared) + (found.get("reach") or [])}


def _their_root(entry: dict, mine: list) -> list:
    """The folder another pack's clones sit under, whole, unless one of this pack's folders is inside it: a shared parent
    stays, and only the other pack's own folders in it are left empty."""
    root = entry.get("root") or os.path.dirname(os.path.realpath(entry.get("workspace") or ""))
    root = os.path.realpath(root)
    return [] if any(_within(path, root) for path in mine) else [root]


def _real(folders) -> list:
    return sorted({os.path.realpath(folder) for folder in folders if folder})


def _sockets() -> list:
    """The person's sockets outside /run that would reach around a pack's own: Docker's real one, whatever holds keys."""
    person = os.path.expanduser("~")
    found: list = [os.path.join(person, ".docker", "run"), os.path.join(person, ".docker", "desktop")]
    found.append(os.path.join(person, ".1password"))
    found += glob.glob(os.path.join(person, ".gnupg", "S.*"))
    real = os.path.realpath(docker_gate.upstream())
    if not real.startswith(tuple(folder + os.sep for folder in EMPTY)):
        found.append(real)
    return found


def _whole_folder(path: str, needed: list) -> str:
    """What is hidden so that a file stays hidden when the host writes it anew: its folder, when nothing this lane
    needs is in it and it is one of the person's own below the home folder; else the file."""
    person = os.path.realpath(os.path.expanduser("~"))
    folder = os.path.dirname(os.path.realpath(path))
    mine = any(_within(item, folder) for item in needed)
    return folder if folder != person and _within(folder, person) and not mine else os.path.realpath(path)


def _private(name: str) -> dict:
    """{where a lane sees it: the folder of its pack's own behind it}."""
    own = os.path.join(os.path.realpath(paths.hermes_home()), "cockpit-barrier", name)
    person = os.path.expanduser("~")
    private = {where: os.path.join(own, where.strip("/").replace("/", "-")) for where in PRIVATE}
    return private | {os.path.join(person, cache): os.path.join(own, cache.lstrip(".")) for cache in CACHES}


def lane_writes(name: str, table: dict) -> list:
    """The folders a lane of this pack writes, at their paths on this machine: its checkouts and records, its board's
    folder, what stands behind its private folders, and its seats' own two."""
    mine = barrier_pins.pinned(name, table[name], table)
    home = os.path.realpath(paths.hermes_home())
    seats = glob.glob(os.path.join(home, "profiles", f"*_{name}"))
    return [
        *mine["write"],
        os.path.join(home, "kanban", "boards", mine["board"], "workspaces"),
        *_private(name).values(),
        os.path.join(home, "cockpit-barrier", name, "scratch"),
        *(os.path.join(seat, folder) for seat in seats for folder in SEAT_WRITES),
    ]


def layout(name: str, table: dict) -> dict:
    """What a lane of pack `name` sees: {"hide": folders left empty, "read": paths shown read-only inside a hidden one,
    "write": folders it writes, "protected": what it only reads inside those, "private": {where it appears: the pack's
    own folder behind it}, "unset": the environment variables it does not get}."""
    if name not in table:
        raise CockpitError(f"no pack named {name}; known: {', '.join(table) or 'none'}")
    mine = barrier_pins.pinned(name, table[name], table)
    home = os.path.realpath(paths.hermes_home())
    person = os.path.expanduser("~")
    hide = [home, *EMPTY, *_sockets()]
    foreign: set = set()  # variables that another pack signs in with
    needed = [*mine["write"], paths.PLUGIN_ROOT, home]
    kept = _real([*needed, *mine["files"], *(os.path.join(person, cache) for cache in CACHES)])
    for other, entry in table.items():
        if other == name:
            continue
        theirs = _theirs(other, entry, table)
        hide += theirs["write"] + theirs["clones"] + _their_root(entry, needed)
        foreign.update(theirs["env"], theirs["vars"])
        hide += [_whole_folder(path, kept) for path in set(_real(theirs["files"])) - set(_real(mine["files"]))]
    private = _private(name)
    read = [os.path.join(home, item) for item in HERMES_READS] + [paths.PLUGIN_ROOT]
    resolver = os.path.realpath("/etc/resolv.conf")
    if resolver.startswith(tuple(folder + os.sep for folder in EMPTY)):
        read.append(resolver)  # WSL keeps the resolver's file on a mount that is otherwise hidden
    # a folder that has become a link since it was read is not followed: the lane writes it no more
    write = [path for path in mine["write"] if os.path.realpath(path) == path]
    # the board itself is only read: its card writes go to the board gate, and a card's scratch folder is written
    board = os.path.join(home, "kanban", "boards", mine["board"])
    os.makedirs(os.path.join(board, "workspaces"), exist_ok=True)
    read.append(board)
    # each card folder is a mount of its own: a lane writes in one, and neither swaps one for a link nor makes another
    with os.scandir(os.path.join(board, "workspaces")) as found:
        cards = [card.path for card in found if card.is_dir(follow_symlinks=False)]
    write += cards
    # to start its own Python, Hermes takes a lock and leaves a lease: those two folders, never the dependencies beside them
    for folder in ("locks", "leases"):
        write += glob.glob(os.path.join(home, "installs", "*", folder))
    if mine["forge"]:
        hide += [os.path.expanduser(path) for path in FORGE_LOGINS]
        foreign.update(FORGE_TOKENS)
    if mine["git"]:
        hide += [os.path.expanduser(path) for path in GIT_LOGINS]
    read += [path for path in mine["files"] if os.path.exists(path)]
    read += mine.get("reach") or []
    unset = sorted(foreign - set(mine["env"]) - set(mine["vars"]) - set(NEVER_UNSET))
    seen = {"hide": _real(hide), "read": _real(read), "write": _real(write), "private": private, "unset": unset}
    seen["may_go"] = _real(cards)  # Hermes removes a card's folder when it ends, also while a lane starts
    protected = [path for path in mine["protected"] if os.path.realpath(path) == path]
    gates = {"docker": docker_gate.socket_path(name), "board": board_gate.socket_path(name)}
    return {**seen, "protected": protected, **gates}


def _between(path: str, roots: list) -> list:
    """The folders between a writable one and a path kept read-only in it. Each is made a mount point of its own, which
    a lane can neither rename nor remove: otherwise it would move the folder aside and write a new one."""
    found: list = []
    folder = os.path.dirname(path)
    while folder != os.path.dirname(folder):
        if folder in roots:
            return found
        found.append(folder)
        folder = os.path.dirname(folder)
    return []


def _depth(path: str) -> int:
    return len([part for part in path.split(os.sep) if part])


# The root a lane is given is made of the host's top folders, so it is the lane's own: a program that keeps a private
# folder asks who owns each folder above it, and the host's root shows as nobody inside.
MADE_BY_BWRAP = ("/", "/proc", "/dev")


def _rebuilt(seen: dict) -> list:
    """The person's folders a lane is given as copies made of mounts: their home, and each folder of it that holds a
    file to hide. A file hidden by a mount over itself shows again when the host writes it anew, so what lies under
    every entry there is an empty folder of the sandbox's own, never the real one."""
    person = os.path.realpath(os.path.expanduser("~"))
    files = [path for path in seen["hide"] if not os.path.isdir(path)]
    parents = {person, *(os.path.dirname(path) for path in files if _within(path, person))}
    written = [*seen["write"], *seen["private"]]
    return sorted(
        folder for folder in parents if os.path.isdir(folder) and not any(_within(folder, path) for path in written)
    )


def _entries(folder: str, hidden: set) -> list:
    """The mount steps that give a rebuilt folder what it holds now, but what is hidden and every socket."""
    steps = [] if folder == os.sep else [(_depth(folder), 1, ["--tmpfs", folder])]
    for entry in os.scandir(folder):
        if entry.path in MADE_BY_BWRAP:
            continue
        if entry.is_symlink():
            steps.append((_depth(entry.path), -1, ["--symlink", os.readlink(entry.path), entry.path]))
        elif entry.is_dir() or (entry.is_file() and entry.path not in hidden):
            steps.append((_depth(entry.path), -1, ["--ro-bind-try", entry.path, entry.path]))
    return steps


def _holding(protected: list, write: list) -> list:
    """The folders of protected files that sit inside a writable one, read-only too: a file the person's tools replace
    drops its own mount, and the new file would be the lane's to write."""
    folders = {os.path.dirname(path) for path in protected if os.path.isfile(path)}
    loose = sorted(folders & set(write))
    if loose:
        raise CockpitError(
            f"{loose[0]} holds a file a lane only reads beside files it writes: give it a folder of its own"
        )
    return sorted(folder for folder in folders if any(_within(folder, root) for root in write))


def mounts(seen: dict) -> list:
    """The bwrap arguments of a layout. A deeper path is mounted after the folder around it, so it wins over it; at one
    path, hidden wins."""
    protected = seen.get("protected") or []
    protected = [*protected, *_holding(protected, seen["write"])]
    chain = [folder for path in protected for folder in _between(path, seen["write"])]
    rebuilt = [os.sep, *_rebuilt(seen)]
    hidden = set(seen["hide"])
    steps = [step for folder in rebuilt for step in _entries(folder, hidden)]
    steps += [(_depth(path), 2, ["--tmpfs", path]) for path in seen["hide"] if os.path.isdir(path)]
    steps += [
        (_depth(path), 2, ["--ro-bind", os.devnull, path])
        for path in seen["hide"]
        if os.path.exists(path) and not os.path.isdir(path) and os.path.dirname(path) not in rebuilt
    ]
    steps += [(_depth(path), 0, ["--ro-bind", path, path]) for path in seen["read"] if os.path.exists(path)]
    may_go = set(seen.get("may_go") or [])
    steps += [
        (_depth(path), 1, ["--bind-try" if path in may_go else "--bind", path, path])
        for path in [*seen["write"], *chain]
        if os.path.isdir(path)
    ]
    steps += [(_depth(path), 1, ["--ro-bind", path, path]) for path in protected if os.path.exists(path)]
    steps += [(_depth(where), 1, ["--bind", source, where]) for where, source in seen["private"].items()]
    for root, folders in POLICY_FOLDERS.items():
        if os.path.isdir(root):
            steps.append((_depth(root), 2, ["--tmpfs", root]))
            steps += [(_depth(folder) + 1, 1, ["--ro-bind", POLICY, f"{folder}/cockpit.json"]) for folder in folders]
    # in Docker's place and for card writes: the pack's own gates, never the real socket and never the board itself
    for gate, where in ((seen.get("docker"), docker_gate.INSIDE), (seen.get("board"), board_gate.INSIDE)):
        if gate and os.path.exists(gate):
            steps.append((_depth(where), 1, ["--bind", gate, where]))
    words = [word for _depth_, _rank, step in sorted(steps, key=lambda step: step[:2]) for word in step]
    # a rebuilt folder is read-only again once everything is in it: a write beside its entries fails, never vanishes
    return words + [word for folder in rebuilt for word in ("--remount-ro", folder)]


def _within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def every_pack() -> dict:
    """{name: binding entry} of every pack the binding names, those a closed lock keeps from running too: what is not
    run is hidden all the same."""
    from .pack_binding import table as bound

    return {**paths.configured(), **bound()}


def pin_all(repin: bool = False) -> None:
    """Read every pack's folders for the barrier again: what a person's setup, pack add and pack remove do, and nothing
    a lane runs."""
    docker_gate.record_upstream()
    for line in barrier_pins.pin(every_pack(), repin):
        print(f"cockpit: {line}", file=sys.stderr)


def visible(name: str, folder: str, keep=()) -> bool:
    """Whether a lane of this pack sees this folder as it is: not under one left empty, unless written or read there."""
    seen = layout(name, every_pack())
    path = os.path.realpath(folder)
    shown = [*seen["write"], *seen["read"], *_real(keep), *seen["private"]]
    inside = max((len(item) for item in seen["hide"] if _within(path, item)), default=0)
    return not inside or any(_within(path, item) and len(item) >= inside for item in shown)


def command(name: str, seat_home: str = "", keep=(), table: dict | None = None, cwd: str = "") -> list:
    """The argv put in front of a lane's program: `[*command(...), "bash", "-c", script]`. `keep` are folders the caller
    needs at the same path inside and out (Hermes's scratch), written by the lane. Of its seat's home a lane writes only
    `SEAT_WRITES`: the rest says who it is and what Hermes runs for it outside the barrier."""
    reason = unavailable()
    if reason:
        raise CockpitError(f"{reason}: a lane is not started outside the barrier")
    seen = layout(name, every_pack() if table is None else table)
    if seat_home:
        own = [os.path.join(seat_home, folder) for folder in SEAT_WRITES]
        for folder in own:
            os.makedirs(folder, mode=0o700, exist_ok=True)
        seen["read"] += _real([seat_home])
        seen["write"] += [folder for folder in own if not os.path.islink(folder)]
    if any(os.path.islink(folder) for folder in keep):
        raise CockpitError(f"a folder a lane is given to write has become a link: {', '.join(keep)}")
    seen["write"] += _real(keep)
    for source in seen["private"].values():
        os.makedirs(source, mode=0o700, exist_ok=True)
    for where in seen["private"]:
        os.makedirs(where, exist_ok=True)
    # unset before bwrap starts: inside, its own process is readable and keeps the environment it was started with
    dropped = sorted({*DROPPED, *seen["unset"]})
    argv = [shutil.which("env") or "/usr/bin/env", *(word for variable in dropped for word in ("-u", variable))]
    argv += [shutil.which("bwrap"), "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--unshare-uts"]
    argv += ["--dev", "/dev", "--proc", "/proc"]
    argv += mounts(seen)
    argv += ["--setenv", "DOCKER_HOST", "unix://" + docker_gate.INSIDE, "--setenv", INSIDE_MARK, "1"]
    argv += ["--setenv", board_gate.ENV, board_gate.INSIDE]
    argv += ["--chdir", cwd] if cwd else []
    return [*argv, "--setenv", paths.PACK_ENV, name, "--"]
