# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the person's own processes run on a pack's checkouts. A lane writes those folders, so their git config, hooks,
filters and code are the lane's: with a pack's barrier on they run behind it, never with the person's reach. With no
barrier on, and inside one already, everything runs as it is.

The question asked of a folder is not whose it is but whether a lane could have written anything that is read there: the
folder itself, any link on the way to it, or the git folder behind it. Only a folder no lane can touch runs unheld."""

import os

from . import paths

_HOPS = 40  # the links followed on one path before it is taken for a loop


def _held_apart() -> bool:
    from .barrier import INSIDE_MARK

    return bool(os.environ.get(INSIDE_MARK)) or not paths.any_barred()


def reached_through(path: str, writes: dict) -> str:
    """The first pack whose lanes can write this path or a link on the way to it; "" when none can. A path under a
    folder a lane writes is that pack's whatever it points at now: the lane can point it elsewhere."""
    todo = [part for part in os.path.abspath(path).split(os.sep) if part]
    at, hops = os.sep, 0
    while todo:
        part = todo.pop(0)
        if part == "..":
            at = os.path.dirname(at)
            continue
        at = os.path.join(at, part)
        for name, roots in writes.items():
            if any(at == root or at.startswith(root.rstrip(os.sep) + os.sep) for root in roots):
                return name
        if os.path.islink(at):
            hops += 1
            if hops > _HOPS:
                return next(iter(writes), "")
            target = os.readlink(at)
            todo = [word for word in target.split(os.sep) if word and word != "."] + todo
            at = os.sep if os.path.isabs(target) else os.path.dirname(at)
    return ""


def _first_line(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.readline().strip()
    except OSError:
        return ""


def _git_reads(folder: str) -> list:
    """The folders git takes its configuration from when it runs in `folder`."""
    at = os.path.realpath(folder)
    while at != os.path.dirname(at) and not os.path.lexists(os.path.join(at, ".git")):
        at = os.path.dirname(at)
    dot = os.path.join(at, ".git")
    if not os.path.lexists(dot):
        return []
    found, git_dir = [dot], dot
    if os.path.isfile(dot):
        named = _first_line(dot).removeprefix("gitdir:").strip()
        git_dir = os.path.join(at, named)
        found.append(git_dir)
    common = _first_line(os.path.join(git_dir, "commondir"))
    if common:
        found.append(os.path.join(git_dir, common))
    return found


def writes() -> dict:
    """{pack: the folders its lanes write, as they are on this machine}."""
    from .barrier import every_pack, lane_writes

    table = every_pack()
    return {name: lane_writes(name, table) for name in table if paths.barred(name)}


def owner(folder: str) -> str:
    """The pack whose barrier holds what runs in this folder; "" when it runs as it is."""
    if not folder or _held_apart():
        return ""
    seen = writes()
    for path in (folder, *_git_reads(folder)):
        name = reached_through(path, seen)
        if name:
            return name
    return ""


def keepable(folder: str) -> list:
    """`folder` as a further folder a held program writes: only one no lane could turn into another, since what is
    named there is shown at its real path."""
    return [] if not _held_apart() and reached_through(folder, writes()) else [folder]


def held(folder: str, words, keep=(), cwd: str = "") -> list:
    """`words` as they are run for this folder: behind its pack's barrier when a lane can write what is read there.
    `keep` are further folders the program writes; `cwd` is where it starts inside."""
    name = owner(folder)
    if not name:
        return list(words)
    from .barrier import command

    return [*command(name, keep=list(keep), cwd=cwd), *words]


def argv(folder: str, *args, keep=()) -> list:
    """`git -C <folder> <args>`, held."""
    return held(folder, ["git", "-C", folder, *args], keep)
