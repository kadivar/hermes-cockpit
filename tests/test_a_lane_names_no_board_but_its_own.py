# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs a lane works its own pack's board and no other: neither the board its session was handed nor one a
board argument of a kanban tool names."""

import os

import pytest

from cockpitlib import barrier_seat, paths, seat_names
from cockpitlib.egress import check_tool, explained
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load

NAMES = ("acme", "bravo")
TOOLS = ("kanban_show", "kanban_complete", "kanban_comment", "kanban_block", "kanban_create")


@pytest.fixture
def boards(two_packs, monkeypatch):
    """Both packs' worker seat as setup renders it beside another pack; {pack: its board}."""
    seat_names.set_form(True)
    found = {}
    for name in NAMES:
        with paths.use_pack(name):
            found[name] = load(paths.pack_path())["board"]
            home = profile_dir("worker-1")
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as handle:
            handle.write("terminal:\n  backend: cockpit_barrier\n")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    return found


@pytest.mark.parametrize("own, other", [NAMES, NAMES[::-1]])
@pytest.mark.parametrize("tool", TOOLS)
def test_a_board_argument_of_another_pack_is_refused(boards, monkeypatch, own, other, tool):
    monkeypatch.setenv("COCKPIT_PACK_NAME", own)
    monkeypatch.setenv("HERMES_KANBAN_BOARD", boards[own])
    asked = {"task_id": "t_1", "summary": "done", "body": "text", "title": "one", "assignee": "worker-1"}
    assert "another pack" in explained(check_tool(tool, {**asked, "board": boards[other]}))
    assert "another pack" not in explained(check_tool(tool, {**asked, "board": boards[own]}))


@pytest.mark.parametrize("own, other", [NAMES, NAMES[::-1]])
def test_a_lane_handed_another_packs_board_calls_nothing(boards, monkeypatch, own, other):
    monkeypatch.setenv("COCKPIT_PACK_NAME", own)
    monkeypatch.setenv("HERMES_KANBAN_BOARD", boards[other])
    for tool, asked in (("terminal", {"command": "ls"}), ("read_file", {"path": "a"}), ("kanban_show", {})):
        assert "another pack" in explained(check_tool(tool, asked)), tool


def test_the_lanes_own_board_and_no_board_are_both_its_own(boards, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    monkeypatch.delenv("HERMES_KANBAN_BOARD", raising=False)
    assert check_tool("kanban_show", {"task_id": "t_1"}) == ""
    monkeypatch.setenv("HERMES_KANBAN_BOARD", boards["acme"])
    assert check_tool("kanban_show", {"task_id": "t_1"}) == ""


@pytest.mark.parametrize("own, other", [NAMES, NAMES[::-1]])
def test_a_call_that_names_no_board_runs_on_its_packs(boards, monkeypatch, own, other):
    monkeypatch.setenv("COCKPIT_PACK_NAME", own)
    monkeypatch.delenv("HERMES_KANBAN_BOARD", raising=False)  # as in a session no card was handed to
    for tool in TOOLS:
        assert barrier_seat.moved(tool, {"task_id": "t_1"}) == {"task_id": "t_1", "board": boards[own]}
    assert barrier_seat.moved("read_file", {"path": "a"}) is None


def test_with_one_pack_a_call_is_run_as_asked(env, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert barrier_seat.moved("kanban_show", {"task_id": "t_1"}) is None
