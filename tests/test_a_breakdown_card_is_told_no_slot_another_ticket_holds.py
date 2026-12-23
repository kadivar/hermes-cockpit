# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A card's slot line is told to a lane as the stack to work against. The ticket's own slot wins; a number a breakdown
asks for is passed on only while that slot exists and nobody holds it."""

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS


def _slot_lines(env, pack_file, monkeypatch, asked: str, holder: str = "") -> set:
    """The slot lines on the cards of a breakdown that asks for `asked`, after `holder` ("own" or a ticket) took slot 1."""
    from cockpitlib.decompose import decompose
    from cockpitlib.kanban import board_cards
    from cockpitlib.plan import init
    from cockpitlib.slots import write_owner, write_ticket

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    project = pack["tracker"]["project"]
    ticket = f"{project}-1301"
    init(ticket, "plan", "go")
    if holder:
        write_owner(1, "lane:worker-1")
        write_ticket(1, ticket if holder == "own" else f"{project}-{holder}")
    repo = pack["repos"]["repos"][0]["name"]
    made = decompose(pack, ticket, {"repos": [{"repo": repo, "slot": asked, "plan_gate": "auto"}]})["cards"]
    bodies = {card["id"]: card["body"] for card in board_cards(pack["board"])}
    return {line for row in made for line in bodies[row["card"]].splitlines() if line.startswith("Slot:")}


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_slot_the_ticket_holds_is_told_whatever_the_breakdown_asks(env, pack_file, monkeypatch):
    assert _slot_lines(env, pack_file, monkeypatch, "2", holder="own") == {"Slot: 1"}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_slot_another_ticket_holds_is_told_as_auto(env, pack_file, monkeypatch):
    assert _slot_lines(env, pack_file, monkeypatch, "1", holder="1302") == {"Slot: auto"}


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize("asked", ["2", "0", "main"])
def test_a_slot_the_pack_does_not_have_is_told_as_auto(env, pack_file, asked, monkeypatch):
    assert _slot_lines(env, pack_file, monkeypatch, asked) == {"Slot: auto"}


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize("asked", ["1", "auto"])
def test_a_free_slot_and_auto_are_told_as_asked(env, pack_file, asked, monkeypatch):
    assert _slot_lines(env, pack_file, monkeypatch, asked) == {f"Slot: {asked}"}
