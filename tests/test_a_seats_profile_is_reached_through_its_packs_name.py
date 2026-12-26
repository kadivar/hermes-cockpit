# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inside cockpit a lane has its own name; its Hermes profile and its cards may carry the pack's as well. That holds only
while a profile is reached through lanes.profile_dir or seat_names, and a board is read through store.read_db: a new
place that joins the profiles folder by hand, or opens a board itself, would miss a renamed seat."""

import ast
import pathlib
import re

import pytest

pytestmark = pytest.mark.structure

ROOT = pathlib.Path(__file__).resolve().parent.parent

# module.function: why a name joined here is right
PROFILES = {
    "lanes.profile_dir": "puts the pack's name on",
    "machine._unnamed": "asks for both forms by name",
    "lane_feed._profile_db": "puts the pack's name on",
    "record._profiles": "takes the pack's name off what it lists",
    "usage._databases": "every profile; the reader takes the name off",
    "vault._seat_stores": "every profile, kept under its folder's name",
    "links._marks": "the folder's own time: whether a seat was added",
    "barrier.lane_writes": "one pack's seats, found by the pack's name they end in",
    "vault._restore_seats": "puts the pack's name on",
    "scrub.seat_homes": "every home, whoever it is",
    "pack_stamp.seats_without_pack": "every home, whoever it is",
    "seat_rename._profiles": "the rename itself",
    "seat_rename._folder_of": "the rename itself",
    "seat_rename._repoint": "the rename itself",
    "seat_rename.run": "the backups' folder, not the seats'",
    "seat_rename._is_seat": "the rename itself",
    "seat_rename._in_use": "the rename itself",
    "setup._back_up_seat": "the backups' folder, not the seats'",
    "migrate.rollback": "puts an earlier installation's homes back as they were",
    "pack_migration.scan": "the profiles an earlier installation names",
    "pack_migration._snapshot": "the profiles an earlier installation names",
    "pack_folders._of": "every seat of a pack, found by the pack its name ends with",
    "pack_migration.apply": "the profiles an earlier installation names",
    "pack_migration.rollback": "the profiles an earlier installation names",
}
CONNECTS = {"store.read_db", "pack_migration._snapshot"}
CONNECTS |= {"docker_gate.answering", "docker_gate.connect", "docker_gate._stream"}  # Docker's socket, no database
CONNECTS |= {"board_gate.ask"}  # the board gate's socket, no database


def _functions():
    for path in [*(ROOT / "kernel" / "cockpitlib").rglob("*.py"), *(ROOT / "dashboard" / "cockpit").rglob("*.py")]:
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                yield f"{path.stem}.{function.name}", [n for n in ast.walk(function) if isinstance(n, ast.Call)]


def _named(call) -> str:
    return getattr(call.func, "attr", getattr(call.func, "id", ""))


def _joins_profiles(calls) -> bool:
    return any(
        _named(call) == "join" and any(getattr(arg, "value", None) == "profiles" for arg in call.args) for call in calls
    )


def test_only_the_listed_places_join_the_profiles_folder():
    found = {name for name, calls in _functions() if _joins_profiles(calls)}
    assert sorted(found - set(PROFILES)) == [], "use lanes.profile_dir, or say here how the name is right"
    assert sorted(set(PROFILES) - found) == [], "rows for places that no longer join it"


def test_only_store_opens_a_database():
    found = {name for name, calls in _functions() if any(_named(call) == "connect" for call in calls)}
    assert sorted(found - CONNECTS) == [], "read a board with store.read_db"


ROLES = {"intake", "reviewer", "analyst", "tester", "worker", "gatekeeper", "advisor"}
LANE_PATTERN = re.compile(r"(intake|reviewer|analyst|tester|worker|gatekeeper|advisor)[^\n]*(\\d|-\\?)|^-\\d\+\$$")


def _hand_matched(call) -> bool:
    """`x.startswith("tester")`, or a regular expression that spells a lane's name."""
    words = [arg for arg in call.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
    if _named(call) == "startswith":
        return any(word.value.rstrip("-") in ROLES for word in words)
    owner = getattr(getattr(call.func, "value", None), "id", "")
    return owner in ("re", "_re") and any(LANE_PATTERN.search(word.value) for word in words[:1])


def test_a_lanes_name_is_read_by_ids_lane_alone():
    found = {name for name, calls in _functions() if any(_hand_matched(call) for call in calls)}
    assert sorted(found) == [], "ask ids.Lane.parse(name) for its role, slot or pack"
