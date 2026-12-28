# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hermes takes the card out of the environment of every process a worker starts, so `cockpit ci`, `cockpit flow` and
`cockpit outbox rework` in a lane's shell learn it from the board: the one card this lane is running. A lane with no
running card, with two of them or with another ticket is refused, as it was. Both fixture packs."""

import pytest

from cockpitlib.cli import main
from cockpitlib.pack import load
from tests.support.boards import put_card
from tests.support.both_packs import PACKS

COMMANDS = {
    "ci real": lambda ticket: ["ci", "real", ticket, "abcdef1234"],
    "ci flaky": lambda ticket: ["ci", "flaky", ticket, "abcdef1234", "--run-id", "7"],
    "outbox chain": lambda ticket: ["outbox", "chain", ticket, "t_work", "--instruction", "fix the row"],
    "ci rework": lambda ticket: ["ci", "rework", ticket, "abcdef1234"],
    "flow reopen": lambda ticket: ["flow", "reopen", ticket, "the scope changed"],
    "outbox rework": lambda ticket: ["outbox", "rework", ticket, "--instruction", "fix the row"],
}


@pytest.fixture(params=PACKS)
def lane(bare, request, monkeypatch):
    """The analyst's shell, told no card. (its pack, a ticket of it, another ticket, what the commands did)."""
    monkeypatch.setenv("COCKPIT_PACK", request.param)
    monkeypatch.setenv("COCKPIT_LANE", "analyst")
    for name in ("COCKPIT_TICKET", "HERMES_KANBAN_TASK", "HERMES_KANBAN_BOARD"):
        monkeypatch.delenv(name, raising=False)
    pack = load(request.param)
    did = []
    monkeypatch.setattr("cockpitlib.acts.mark_ci", lambda _pack, ticket, *_more: did.append(ticket) or {"ok": True})
    monkeypatch.setattr("cockpitlib.acts._diagnosis_of", lambda *_words: "")
    monkeypatch.setattr(
        "cockpitlib.acts.continue_ticket", lambda _pack, ticket, *_more, **_kw: did.append(ticket) or {"ok": True}
    )
    monkeypatch.setattr("cockpitlib.gate._chain", lambda _pack, intent, *_more: did.append(intent["ticket"]) or [])
    project = pack["tracker"]["project"]
    return pack, f"{project}-61", f"{project}-62", did


def _refused(command, ticket, did, capsys, why):
    assert main(COMMANDS[command](ticket)) != 0
    said = capsys.readouterr()
    assert f"{ticket} is not this card's ticket ({why})" in said.out + said.err
    assert did == []


@pytest.mark.parametrize("command", COMMANDS)
def test_a_lane_whose_shell_was_told_no_card_acts_on_the_ticket_it_runs(lane, command, capsys):
    pack, mine, other, did = lane
    put_card(pack["board"], f"{mine}: ci", "analyst", "running")
    put_card(pack["board"], f"{other}: ci", "analyst", "done")
    put_card(pack["board"], f"{other}: work", "worker-1", "running")
    assert main(COMMANDS[command](mine)) == 0, capsys.readouterr()
    assert did == [mine]


@pytest.mark.parametrize("command", COMMANDS)
def test_another_ticket_no_running_card_or_two_of_them_are_refused(lane, command, capsys):
    pack, mine, other, did = lane
    put_card(pack["board"], f"{mine}: ci", "analyst", "blocked")
    put_card(pack["board"], f"{mine}: work", "worker-1", "running")  # another lane's card gives this one nothing
    _refused(command, mine, did, capsys, "no card")
    put_card(pack["board"], f"{mine}: ci", "analyst", "running")
    _refused(command, other, did, capsys, mine)
    put_card(pack["board"], f"{other}: ci", "analyst", "running")
    _refused(command, mine, did, capsys, "no card")
    _refused(command, other, did, capsys, "no card")


def test_a_card_the_environment_names_is_taken_before_the_boards(lane, monkeypatch, capsys):
    pack, mine, other, did = lane
    put_card(pack["board"], f"{mine}: ci", "analyst", "running")
    named = put_card(pack["board"], f"{other}: ci", "analyst", "ready")
    monkeypatch.setenv("HERMES_KANBAN_TASK", named)
    monkeypatch.setenv("HERMES_KANBAN_BOARD", pack["board"])
    _refused("ci real", mine, did, capsys, other)
    assert main(COMMANDS["ci real"](other)) == 0 and did == [other]


def test_a_card_the_environment_names_and_the_board_does_not_know_is_no_card(lane, monkeypatch, capsys):
    pack, mine, _other, did = lane
    put_card(pack["board"], f"{mine}: ci", "analyst", "running")
    monkeypatch.setenv("HERMES_KANBAN_TASK", "t_gone")
    _refused("ci real", mine, did, capsys, "no card")


def test_the_human_acts_on_any_ticket(lane, monkeypatch):
    _pack, mine, _other, did = lane
    monkeypatch.delenv("COCKPIT_LANE")
    assert main(COMMANDS["ci real"](mine)) == 0 and did == [mine]
