# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The name of a seat outside cockpit. Inside, a lane is `worker-1`; once the seats are renamed for several packs its
Hermes profile and the assignee of its cards are `worker-1_<pack>`. The pack is put on where a name leaves (the profile
folder, a card write) and taken off where one is read, so nothing else matches the longer form.

Which form is in force is recorded, not counted: the rename step sets it, and unbinding the second pack does not
rename anything back by itself."""

import json
import os

from . import paths
from .ids import Lane
from .store import dump_json

FILE = "seat-names.json"
# The boards' columns that hold a seat's name.
NAMED = (("tasks", "assignee"), ("task_runs", "profile"), ("task_comments", "author"))


def _form_file() -> str:
    """Never from a pack's folder, so it reads the same when a pack file is broken."""
    return os.path.join(paths.hermes_home(), "cockpit", "installation", FILE)


def suffixed() -> bool:
    """Whether the seats carry their pack's name."""
    try:
        with open(_form_file(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("form") == "pack"


def set_form(carries_pack: bool) -> None:
    """The one switch of the naming: the last step of a rename."""
    path = _form_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dump_json(path, {"form": "pack" if carries_pack else "bare"})


def _bound(pack: str) -> bool:
    return bool(pack) and (pack in paths.configured() or pack in paths.packs())


def seat(lane: str, pack: str = "") -> str:
    """The Hermes profile and card assignee of this lane, for `pack` or the pack acting. A name that is no seat of
    cockpit's, or carries a pack already, stays."""
    from .pack import SEAT_KINDS

    name = Lane.parse(lane or "")
    if not suffixed() or name.role not in SEAT_KINDS or _bound(name.pack):
        return str(name)
    return f"{name}_{pack or paths.current_pack()}"


def bare(name: str) -> str:
    """The lane's own name, from a profile or a card: a bound pack's suffix off."""
    lane = Lane.parse(name or "")
    return str(lane.bare) if _bound(lane.pack) else str(lane)


def read_bare(connection) -> None:
    """A board connection that shows lane names without their pack, to every query cockpit makes of it."""
    connection.create_function("cockpit_lane", 1, lambda name: bare(name) if name else name, deterministic=True)
    for table, column in NAMED:
        columns = [row[1] for row in connection.execute(f"pragma main.table_info({table})")]
        if column not in columns:
            continue
        fields = [f'cockpit_lane("{name}") as "{name}"' if name == column else f'"{name}"' for name in columns]
        if "created_at" not in columns:
            fields.append("rowid as rowid")  # an older board is ordered by it
        connection.execute(f"create temp view {table} as select {', '.join(fields)} from main.{table}")
