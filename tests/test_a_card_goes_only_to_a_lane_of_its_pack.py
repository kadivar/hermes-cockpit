# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A card is worked with the tools, logins and reach of the lane that holds it, so a card of one pack assigned to a lane
of another is blocked and said so, and the lane it reached works nothing of that board."""

import os
import sqlite3

import pytest

from cockpitlib import machine, paths, seat_names
from cockpitlib.egress import check_tool, explained
from cockpitlib.inbox import rows
from cockpitlib.kanban import db_path, place_card
from cockpitlib.pack import load
from tests.support.two_packs import NAMES


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _status(slug: str, card: str) -> str:
    connection = sqlite3.connect(db_path(slug))
    try:
        return connection.execute("select status from tasks where id = ?", (card,)).fetchone()[0]
    finally:
        connection.close()


def _assign(slug: str, card: str, lane: str) -> None:
    """As a person does it in Hermes, past everything of cockpit's."""
    connection = sqlite3.connect(db_path(slug))
    try:
        connection.execute("update tasks set assignee = ? where id = ?", (lane, card))
        connection.commit()
    finally:
        connection.close()


def _row() -> dict:
    return {row["id"]: row for row in rows() if row["plugin"] == "cockpit"}.get("foreign-lane") or {}


@pytest.fixture
def renamed(two_packs):
    seat_names.set_form(True)
    return {name: _pack(name) for name in NAMES}


def test_a_card_on_another_packs_lane_is_blocked_and_reported_until_it_is_moved(renamed):
    acme = renamed["acme"]
    with paths.use_pack("acme"):
        card = place_card(acme["board"], "ABC-1 build", "worker-1", "ready")
        kept = place_card(acme["board"], "ABC-2 build", "worker-2", "ready")
        assert machine.refuse_foreign(acme) == "none" and not _row()
        _assign(acme["board"], card, "worker-1_bravo")
        assert machine.refuse_foreign(acme) == "1 card(s) assigned to another pack's lane"
        assert _status(acme["board"], card) == "blocked" and _status(acme["board"], kept) == "ready"
        assert f"{card} → worker-1_bravo" in _row()["detail"]["fields"][0]["items"]
        _assign(acme["board"], card, "worker-1_acme")
        assert machine.refuse_foreign(acme) == "none" and not _row()


def test_one_pack_refuses_no_card(env):
    acme = load(paths.pack_path())
    card = place_card(acme["board"], "ABC-1 build", "worker-1_elsewhere", "ready")
    assert machine.refuse_foreign(acme) == "none" and _status(acme["board"], card) == "ready"


def test_a_lane_names_no_board_but_its_own(renamed, monkeypatch):
    own, other = renamed["acme"]["board"], renamed["bravo"]["board"]
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    monkeypatch.setenv("HERMES_KANBAN_BOARD", own)
    assert check_tool("kanban_show", {"task_id": "t_1"}) == ""
    assert check_tool("kanban_show", {"task_id": "t_1", "board": own}) == ""
    assert "another pack" in explained(check_tool("kanban_show", {"task_id": "t_1", "board": other}))
    monkeypatch.setenv("HERMES_KANBAN_BOARD", other)  # handed a card of another pack
    assert "another pack" in explained(check_tool("terminal", {"command": "ls"}))
    assert "another pack" in explained(check_tool("kanban_complete", {"task_id": "t_1"}))


def test_a_card_given_a_bare_lane_after_the_rename_gets_the_seat_that_is_there(renamed):
    acme = renamed["acme"]
    os.makedirs(os.path.join(paths.hermes_home(), "profiles", "worker-1_acme"))
    with paths.use_pack("acme"):
        card = place_card(acme["board"], "ABC-1 build", "worker-1", "ready")
        _assign(acme["board"], card, "worker-1")  # as Hermes's own page or a tool does it
        assert machine.refuse_foreign(acme) == "none"
        connection = sqlite3.connect(db_path(acme["board"]))
        assert connection.execute("select assignee from tasks where id = ?", (card,)).fetchone()[0] == "worker-1_acme"
        connection.close()


def test_a_lane_still_reads_locally_when_its_pack_file_breaks_after_the_rename(renamed, two_packs, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    with open(two_packs["acme"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("name: [broken\n")
    assert check_tool("read_file", {"path": "README"}) == ""
    assert check_tool("terminal", {"command": "git status"}).startswith("pack unreadable")
