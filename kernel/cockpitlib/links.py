# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A link a lane made is followed no further than that lane reaches.

With several packs the person's own processes read and write in folders lanes write. A lane that puts a link there, for
a record or for a folder on the way to it, would have them write, send or run whatever it names. So a link that sits
where a pack's lanes write is followed only to a place those lanes reach themselves. `place` walks a path one folder
handle at a time, so a folder swapped for a link while it is walked opens nothing; `guard` holds every other open of
this process to the same rule. With one pack, and inside a barrier, everything opens as it always did."""

import contextlib
import errno
import os
import stat
import sys
import threading
from typing import NamedTuple

from . import paths
from .errors import CockpitError

_HOPS = 40  # the links followed on one path before it is taken for a loop
_FOLDER = getattr(os, "O_PATH", os.O_RDONLY) | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
_BUSY = threading.local()  # set while this module looks things up: what it opens then is not checked again
_KNOWN: dict = {}


class LaneLink(CockpitError, PermissionError):
    """A link a lane could have made leads where that lane does not reach."""


class At(NamedTuple):
    fd: int | None  # the folder's handle; None where nothing is to be guarded
    name: str  # the file's name in it, or the whole path where nothing is guarded


@contextlib.contextmanager
def _quietly():
    was = getattr(_BUSY, "on", False)
    _BUSY.on = True
    try:
        yield
    finally:
        _BUSY.on = was


def _marks() -> tuple:
    """What changes when the folders the lanes write do."""
    home = paths.hermes_home()
    found: list = [home]
    for path in (
        paths.binding_file(),
        os.path.join(home, "cockpit-barrier", "places.json"),
        os.path.join(home, "profiles"),
    ):
        try:
            found.append(os.stat(path).st_mtime_ns)
        except OSError:
            found.append(0)
    return tuple(found)


def territory() -> dict:
    """{pack: the folders its lanes write}; {} where nothing is guarded. When they cannot be told, each pack's whole
    workspace and root stand for them."""
    if getattr(_BUSY, "on", False):
        return {}
    with _quietly():  # an import and a binding read open files too
        from .barrier import INSIDE_MARK

        if os.environ.get(INSIDE_MARK) or not paths.any_barred():
            return {}
        marks = _marks()
        if _KNOWN.get("marks") != marks:
            from .host_git import writes

            try:
                found = writes()
            except ImportError:  # a module it needs is half imported under this very open: told at the next one
                return _declared()
            except Exception:  # noqa: BLE001 - a pack that cannot be read must not stop every open of the process
                found = _declared()
            _KNOWN.update(marks=_marks(), found=found)
        return _KNOWN["found"]


def _declared() -> dict:
    """Each pack's whole workspace and root, as the binding names them."""
    return {
        name: [os.path.realpath(str(entry[key])) for key in ("workspace", "root") if entry.get(key)]
        for name, entry in paths.configured().items()
        if paths.barred(name)
    }


def _within(path: str, folders) -> bool:
    return any(path == folder or path.startswith(folder.rstrip(os.sep) + os.sep) for folder in folders)


def _reaches(pack: str, lanes: dict, path: str, write: bool) -> bool:
    if _within(path, lanes[pack]):
        return True
    if write:
        return False
    from .barrier import visible

    try:
        return visible(pack, path)
    except (CockpitError, OSError, ValueError):
        return False


def _found(fd: int, part: str):
    """What `part` is in this folder, a link as itself; None when there is nothing."""
    try:
        return os.stat(part, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _back(held: list, to: int) -> None:
    """Close the folders entered last, down to the first `to`: the way out is the way the walk came in."""
    while len(held) > to:
        os.close(held.pop()[0])


def _walk(path: str, lanes: dict, write: bool, make: bool) -> At:
    """The folder handle and name `path` comes to. Raises LaneLink where a lane's link leads past the lane's reach.

    `..` is never opened: a folder moved while it is walked would have a parent other than the one it was entered
    from, so the way back is the handles held since."""
    todo = [part for part in os.path.abspath(path).split(os.sep) if part]
    hops = 0
    followed: set = set()
    held = [(os.open(os.sep, _FOLDER), os.sep)]  # each folder entered and where it is, the root first
    try:
        while todo:
            part = todo.pop(0)
            fd, at = held[-1]
            if part == "..":
                _back(held, max(1, len(held) - 1))
                continue
            full = os.path.join(at, part)
            info = _found(fd, part)
            if info is not None and stat.S_ISLNK(info.st_mode):
                hops += 1
                if hops > _HOPS:
                    raise LaneLink(f"{path}: too many links")
                followed.update(name for name, folders in lanes.items() if _within(full, folders))
                target = os.readlink(part, dir_fd=fd)
                todo = [word for word in target.split(os.sep) if word and word != "."] + todo
                if os.path.isabs(target):
                    _back(held, 1)
                continue
            if not todo:
                _held(path, lanes, full, followed, write)
                return At(held.pop()[0], part)
            if info is None:
                _make(path, lanes, fd, part, full, followed, make)
            held.append((os.open(part, _FOLDER, dir_fd=fd), full))  # a link put here since it was looked at is refused
        _held(path, lanes, held[-1][1], followed, write)
        return At(held.pop()[0], ".")
    finally:
        _back(held, 0)


def _make(path: str, lanes: dict, fd: int, part: str, full: str, followed: set, make: bool) -> None:
    """Make a folder that is missing on the way, when asked to."""
    if not make:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), path)
    _held(path, lanes, full, followed, True)  # before anything is made beyond a link
    with contextlib.suppress(FileExistsError):
        os.mkdir(part, dir_fd=fd)


def _held(path: str, lanes: dict, came_to: str, followed: set, write: bool) -> None:
    for pack in followed:
        if not _reaches(pack, lanes, came_to, write):
            raise LaneLink(f"{path}: a link a lane of {pack} could have made leads to {came_to}; it is not followed")


@contextlib.contextmanager
def place(path, write: bool = True, make: bool = False):
    """Where to open `path`: `os.open(at.name, flags | own_flags(at), dir_fd=at.fd)`. `make` makes missing folders."""
    path = os.fspath(path)
    lanes = territory()
    if not lanes:
        if make:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        yield At(None, path)
        return
    with _quietly():
        at = _walk(path, lanes, write, make)
    try:
        yield at
    finally:
        os.close(int(at.fd or 0))


def own_flags(at: At) -> int:
    """What a guarded open adds: no link put there since it was looked at, and no pipe that would hang."""
    return 0 if at.fd is None else os.O_NOFOLLOW | os.O_NONBLOCK


def descriptor(at: At, flags: int, mode: int = 0o666) -> int:
    """An open file at `at`; guarded, it must be a plain file with one name."""
    with _quietly():
        fd = os.open(at.name, flags | own_flags(at), mode, dir_fd=at.fd)
    if at.fd is not None:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            os.close(fd)
            raise LaneLink(f"{at.name}: not a plain file of its own; it is not opened")
    return fd


def read_bytes(path) -> bytes:
    """The bytes at `path`, never of a file a lane's link leads to beyond its reach: for what is sent or acted on."""
    with place(path, write=False) as at:
        with os.fdopen(descriptor(at, os.O_RDONLY), "rb") as handle:
            return handle.read()


def read_text(path, encoding="utf-8", errors=None) -> str:
    return read_bytes(path).decode(encoding, errors or "strict")


def opened(path, mode: str = "a", encoding="utf-8"):
    """open() for a log or a record in a folder lanes write: "a" adds to it, "w" empties it first."""
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if "a" in mode else os.O_TRUNC)
    with place(path, make=True) as at:
        fd = descriptor(at, flags)
    return os.fdopen(fd, mode, encoding=None if "b" in mode else encoding)


_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT


def _check(path, write: bool) -> None:
    if not isinstance(path, str | bytes | os.PathLike):
        return
    path = os.fsdecode(path)
    if not os.path.isabs(path):  # opened beside a folder handle, which an audit event does not name
        return
    lanes = territory()
    if not lanes or not _within(os.path.normpath(path), [folder for held in lanes.values() for folder in held]):
        return
    with _quietly():
        try:
            os.close(int(_walk(path, lanes, write, make=False).fd or 0))
        except (FileNotFoundError, NotADirectoryError):
            return


def _audit(event: str, args: tuple) -> None:
    if getattr(_BUSY, "on", False):
        return
    if event == "open":
        path, mode, flags = args
        _check(path, bool((flags or 0) & _WRITES) or any(letter in str(mode or "") for letter in "wax+"))
    elif event in ("os.remove", "os.rmdir") and args[1] in (None, -1):
        _check(os.path.dirname(os.fsdecode(args[0])), True)
    elif event == "os.rename" and args[2] in (None, -1) and args[3] in (None, -1):
        for path in args[:2]:
            _check(os.path.dirname(os.fsdecode(path)), True)


def guard() -> None:
    """Hold every open, removal and rename of this process to the rule, from now on. Cockpit's own processes call it;
    with one pack it does nothing."""
    if _KNOWN.get("guarded") or sys.platform != "linux":
        return
    try:
        with _quietly():
            if not paths.any_barred():
                return
        territory()  # imports and reads what the hook needs while there is no hook yet
    except Exception:  # noqa: BLE001 - a binding that cannot be read is the caller's to judge and refuse, not a crash
        return
    _KNOWN["guarded"] = True
    sys.addaudithook(_audit)
