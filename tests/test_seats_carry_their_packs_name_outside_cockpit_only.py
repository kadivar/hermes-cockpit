# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Once the seats are renamed, a lane's Hermes profile and the assignee of its cards are `<lane>_<pack>`. Everything
cockpit reads and compares stays the lane's own name, so no other place has to know the longer form."""

import os
import sqlite3

import pytest

from cockpitlib import paths, seat_names
from cockpitlib.kanban import board_cards, db_path, open_cards, place_card
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load
from cockpitlib.store import read_db
from tests.support.boards import put_card
from tests.support.two_packs import NAMES


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _raw(slug: str, card: str) -> str:
    connection = sqlite3.connect(db_path(slug))
    try:
        return connection.execute("select assignee from tasks where id = ?", (card,)).fetchone()[0]
    finally:
        connection.close()


@pytest.fixture
def renamed(two_packs):
    seat_names.set_form(True)
    return {name: _pack(name) for name in NAMES}


@pytest.mark.parametrize("name", NAMES)
def test_a_card_names_the_packs_seat_and_reads_back_as_the_lane(renamed, name):
    board = renamed[name]["board"]
    with paths.use_pack(name):
        card = place_card(board, "ABC-1 build", "worker-1", "ready")
        assert _raw(board, card) == f"worker-1_{name}"
        (found,) = [row for row in board_cards(board) if row["id"] == card]
        assert found["assignee"] == "worker-1" and open_cards(board) == {"worker-1": 1}
        connection = read_db(db_path(board))
        assert connection.execute("select assignee from tasks").fetchall() == [("worker-1",)]
        connection.close()
        assert profile_dir("worker-1") == os.path.join(paths.hermes_home(), "profiles", f"worker-1_{name}")
        assert profile_dir(f"worker-1_{name}") == profile_dir("worker-1")


@pytest.mark.parametrize("name", NAMES)
def test_a_lanes_command_finds_the_card_its_renamed_seat_runs(renamed, name, monkeypatch):
    from cockpitlib.cli import _own_ticket
    from cockpitlib.errors import CockpitError

    board = renamed[name]["board"]
    for variable in ("COCKPIT_TICKET", "HERMES_KANBAN_TASK", "HERMES_KANBAN_BOARD"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("COCKPIT_LANE", "analyst")
    monkeypatch.setenv("COCKPIT_PACK_NAME", name)
    with paths.use_pack(name):
        card = put_card(board, "TASK-1: ci", "analyst", "running")
        assert _raw(board, card) == f"analyst_{name}"
        _own_ticket("TASK-1")
        with pytest.raises(CockpitError, match=r"TASK-2 is not this card's ticket \(TASK-1\)"):
            _own_ticket("TASK-2")


def test_a_profile_of_the_persons_own_keeps_its_name(renamed):
    board = renamed["acme"]["board"]
    with paths.use_pack("acme"):
        card = place_card(board, "ABC-1 other", "my_helper", "ready")
        assert _raw(board, card) == "my_helper" and seat_names.bare("my_helper") == "my_helper"
        assert profile_dir("my_helper").endswith(os.sep + "my_helper")


def test_before_the_rename_two_bound_packs_keep_the_bare_names(two_packs):
    board = _pack("acme")["board"]
    with paths.use_pack("acme"):
        card = place_card(board, "ABC-1 build", "worker-1", "ready")
        assert not seat_names.suffixed() and _raw(board, card) == "worker-1"
        assert profile_dir("worker-1").endswith(os.sep + "worker-1")


def test_the_suffix_stays_while_one_pack_is_left(renamed, capsys):
    from cockpitlib.cli import main

    assert main(["pack", "remove", "bravo", "--write"]) == 0, capsys.readouterr().err
    assert profile_dir("worker-1").endswith(os.sep + "worker-1_acme")
