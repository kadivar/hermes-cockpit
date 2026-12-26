# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit migrate seats`: every seat gets its pack's name, or loses it again once one pack is left. All of them or
none: a step that fails puts every seat back under the name it had, with the files it had."""

import os
import re
import shutil
import subprocess
import time
from functools import partial

from . import paths
from .errors import CockpitError
from .ids import Lane
from .seat_names import set_form, suffixed
from .store import read_db


def _profiles() -> list:
    folder = os.path.join(paths.hermes_home(), "profiles")
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder) if os.path.isdir(os.path.join(folder, name)))


def _is_seat(lane: str, folder: str, counted: dict) -> bool:
    """A lane of cockpit's: `<kind>` or `<kind>-<n>`, counted by the pack or carrying cockpit's plugin."""
    from .pack import SEAT_KINDS

    name = Lane.parse(lane)
    if name.pack or name.role not in SEAT_KINDS or lane not in (name.role, f"{name.role}-{name.slot}"):
        return False
    plugin = os.path.join(paths.hermes_home(), "profiles", folder, "plugins", "cockpit")
    return lane in counted or os.path.lexists(plugin)


def _counted(pack) -> dict:
    """{lane: kind} of the seats in force."""
    from .lanes import seats_from
    from .settings import load

    return {lane: kind for kind, names in seats_from(pack, load(pack)["seats"]).items() for lane in names}


def seats_of_unbound_packs() -> list:
    """The profiles that are cockpit's seats under the name of a pack that is not bound: what `pack remove` leaves."""
    bound = set(paths.packs())
    found = []
    for folder in _profiles():
        lane = Lane.parse(folder)
        if lane.pack and lane.pack not in bound and _is_seat(str(lane.bare), folder, {}):
            found.append(folder)
    return found


def plan(pack, carry: bool) -> list:
    """(the profile's name now, the name it gets, the lane) for every seat that changes its name."""
    end = f"_{pack.get('name')}"
    counted = _counted(pack)
    if carry:
        return [(name, name + end, name) for name in _profiles() if _is_seat(name, name, counted)]
    named = [(name, name[: -len(end)]) for name in _profiles() if name.endswith(end)]
    return [(name, lane, lane) for name, lane in named if _is_seat(lane, name, counted)]


def _open_cards() -> list:
    """ "<pack>: <n> open card(s)" for every bound pack that has any."""
    from .kanban import OPEN, db_path
    from .pack import load

    found = []
    for name in paths.packs():
        try:
            with paths.use_pack(name):
                path = db_path(str(load(paths.pack_path()).get("board") or ""))
        except (CockpitError, OSError) as exc:
            found.append(f"{name}: its pack does not load, so its board cannot be checked: {exc}")
            continue
        if not os.path.isfile(path):
            continue
        connection = read_db(path)
        try:
            marks = ",".join("?" * len(OPEN))
            query = f"select count(*) from main.tasks where status in ({marks})"  # noqa: S608 - marks only
            count = connection.execute(query, OPEN).fetchone()[0]
        finally:
            connection.close()
        if count:
            found.append(f"{name}: {count} open card(s) on its board: finish, halt or archive them")
    return found


def _environment(pid: str) -> tuple:
    """(HERMES_HOME, the arguments) of a process of this user; empty where it may not be read."""
    try:
        with open(f"/proc/{pid}/environ", "rb") as handle:
            environ = handle.read().split(b"\0")
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            words = [word.decode("utf-8", "replace") for word in handle.read().split(b"\0") if word]
    except OSError:
        return "", []
    home = next((entry[12:] for entry in environ if entry.startswith(b"HERMES_HOME=")), b"")
    return home.decode("utf-8", "replace"), words


def _in_use(renames: list) -> list:
    """The seats a running process works as: a lane, or a chat opened on the seat."""
    if not os.path.isdir("/proc"):
        return []
    folders = {os.path.join(paths.hermes_home(), "profiles", old): old for old, _new, _lane in renames}
    names = set(folders.values())
    busy = set()
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        home, words = _environment(pid)
        busy.update([folders[home.rstrip("/")]] if home.rstrip("/") in folders else [])
        flags = zip(words, words[1:], strict=False)
        busy.update(value for flag, value in flags if flag in ("-p", "--profile") and value in names)
    return [f"{name} is in use: close its chat or let its lane finish" for name in sorted(busy)]


def blockers(pack, carry: bool) -> list:
    """Why the seats cannot be renamed now."""
    from .pack_migration import _gateway_running

    if not carry and len(paths.packs()) > 1:
        return ["several packs are bound: remove all but one first, then rename the seats back"]
    renames = plan(pack, carry)
    wrong = ["the Hermes gateway is running: stop it first"] if _gateway_running() else []
    present = set(_profiles())
    wrong += [
        f"{new} is a profile already: rename or delete it first" for _old, new, _lane in renames if new in present
    ]
    wrong += _open_cards() + _in_use(renames)
    if renames and not shutil.which("hermes"):
        wrong.append("hermes not found: it renames the profiles")
    return wrong


def _hermes_rename(old: str, new: str) -> None:
    hermes = shutil.which("hermes") or "hermes"
    env = {**os.environ, "HERMES_HOME": paths.hermes_home()}
    done = subprocess.run(  # noqa: S603 - fixed words and two seat names
        [hermes, "profile", "rename", old, new], env=env, check=False, capture_output=True, text=True, timeout=600
    )
    if done.returncode != 0:
        lines = (done.stderr or done.stdout or "").strip().splitlines()
        raise CockpitError(f"hermes profile rename {old} {new}: {lines[-1] if lines else 'it failed'}")


def _written() -> tuple:
    """What of a profile a rename writes: the rendered files and the jobs Hermes keeps there."""
    from .setup import SEAT_FILES

    return (*SEAT_FILES, os.path.join("cron", "jobs.json"))


def _folder_of(name: str) -> str:
    return os.path.join(paths.hermes_home(), "profiles", name)


def _files_of(name: str) -> dict:
    """{path below the profile: (mode, bytes)} of those files, to put back exactly."""
    found = {}
    for part in _written():
        path = os.path.join(_folder_of(name), part)
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                found[part] = (os.stat(path).st_mode & 0o777, handle.read())
    return found


def _put_back(name: str, files: dict) -> None:
    from .store import write_bytes

    for part in _written():
        path = os.path.join(_folder_of(name), part)
        if part in files:
            write_bytes(path, files[part][1], files[part][0])
        elif os.path.isfile(path):
            os.remove(path)


def _repoint(old: str, new: str) -> None:
    """Every path into the old profile folder, in the files of the renamed one, names the new folder. A render keeps
    lines it did not write, so a path left behind would stay for good."""
    from .store import write_bytes

    homes = {paths.hermes_home(), os.path.realpath(paths.hermes_home())}
    for part in _written():
        path = os.path.join(_folder_of(new), part)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as handle:
            data = handle.read()
        changed = data
        for home in homes:
            before = os.path.join(home, "profiles", old).encode("utf-8")
            after = os.path.join(home, "profiles", new).encode("utf-8")
            changed = re.sub(re.escape(before) + rb"(?![A-Za-z0-9_-])", lambda _found: after, changed)
        if changed != data:
            write_bytes(path, changed, os.stat(path).st_mode & 0o777)


def _render(pack, renames: list) -> None:
    """The seats in force written again: their files name the profile's own folder."""
    from .setup import _profile, _seat_plugin

    counted = _counted(pack)
    for _old, _new, lane in renames:
        if lane in counted:
            _profile(pack, lane, counted[lane])
            _seat_plugin(lane, pack, counted[lane])


def render_again(pack) -> None:
    """The seats that are there written again, each backed up first, as this installation now runs them: a seat written
    while one pack was bound has no barrier settings, and beside a second pack every call of its lane is refused."""
    from .seat_names import seat
    from .setup import _back_up_seat

    there = [lane for lane in _counted(pack) if os.path.isdir(_folder_of(seat(lane)))]
    stamp = time.strftime("%Y%m%dT%H%M%S")
    for lane in there:
        _back_up_seat(lane, stamp)
    _render(pack, [("", "", lane) for lane in there])


def _rename_back(old: str, new: str, files: dict) -> None:
    """Whatever state the step left this seat in: its old name again, and its files as they were."""
    if os.path.isdir(_folder_of(new)) and not os.path.isdir(_folder_of(old)):
        _hermes_rename(new, old)
    if os.path.isdir(_folder_of(old)):
        _put_back(old, files)


def _undo(renames: list, kept: dict, was: bool, moved: list) -> list:
    """Put everything back, each step by itself. Returns what could not be."""
    from .vault import move_back

    steps = [("the naming", partial(set_form, was)), ("the vault", partial(move_back, moved))]
    steps += [(old, partial(_rename_back, old, new, kept[old])) for old, new, _ in reversed(renames)]
    left = []
    for name, step in steps:
        try:
            step()
        except BaseException as exc:  # noqa: BLE001 - one seat that cannot go back keeps no other from going
            left.append(f"{name}: {exc}")
    return left


def run(pack, carry: bool) -> str:
    """Rename every seat of `pack`'s installation and switch the form. Returns a line saying what was done."""
    from .setup import _back_up_seat
    from .vault import move_records

    if carry == suffixed():
        return "the seats are named that way already"
    wrong = blockers(pack, carry)
    if wrong:
        raise CockpitError("the seats are not renamed:\n  " + "\n  ".join(wrong))
    renames = plan(pack, carry)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    kept = {}
    for old, _new, _lane in renames:
        _back_up_seat(old, stamp)  # for a person; a failure below is put back from memory
        kept[old] = _files_of(old)
    backup = os.path.join(paths.hermes_home(), "backups", "profiles", stamp)
    moved: list = []
    try:
        for old, new, _lane in renames:
            _hermes_rename(old, new)
            _repoint(old, new)
        moved = move_records(str(pack.get("name")), carry)  # the vault: each pack's logins in a folder of its own
        set_form(carry)  # the commit point: every name in cockpit follows from it
        _render(pack, renames)
    except BaseException as exc:  # an interrupt too: half renamed is the one state nothing can work in
        left = _undo(renames, kept, not carry, moved)
        if left:
            raise CockpitError(
                f"the rename failed ({exc!r}) and not everything could be put back: {'; '.join(left)}. "
                f"The files as they were are in {backup}"
            ) from exc
        if not isinstance(exc, Exception):
            raise
        raise CockpitError(f"the seats are not renamed, each is back under its old name: {exc}") from exc
    saved = f"; their files as they were are in {backup}" if renames else ""
    return f"{len(renames)} seat(s) renamed{saved}. Start the gateway again."
