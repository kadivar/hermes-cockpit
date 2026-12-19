# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A kickoff that needs a slot refuses a test with no ticket, refuses to seat a tester on a slot another bring-up took
meanwhile, and makes a release worker card wait only for a worker card that works its own slot: cards of tickets that
hold no slot, however many, never hold it back."""

import os

import pytest

from cockpitlib import kickoff
from cockpitlib.errors import Conflict
from cockpitlib.kanban import place_card
from cockpitlib.pack import load
from cockpitlib.slots import read_ticket, state_dir, write_owner, write_ticket
from tests.support.both_packs import PACKS

WORKER = {"lane_kind": "worker", "capacity_bucket": "dev"}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_test_on_a_slot_with_no_ticket_is_refused(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)

    with pytest.raises(Conflict, match="^a test on a slot names its ticket$"):
        kickoff._slot_up(load(pack_file), "")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_tester_is_not_seated_on_a_slot_another_bringup_holds_for_another_ticket(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    project = pack["tracker"]["project"]
    # a bring-up of another process holds slot 2 and has written its own ticket there
    os.makedirs(state_dir(2), exist_ok=True)
    with open(os.path.join(state_dir(2), "lock"), "w", encoding="utf-8") as handle:
        handle.write(f"{os.getppid()}:0")
    write_ticket(2, f"{project}-2002")

    with pytest.raises(Conflict, match="slot 2 was taken meanwhile"):
        kickoff._seat_up(pack, f"{project}-2001", {"slot": 2, "warm": True}, "tester-1")

    assert read_ticket(2) == f"{project}-2002"  # the other bring-up's claim is untouched


def _worker_card(pack, ticket, lane) -> None:
    place_card(pack["board"], f"{ticket}: work", lane, "ready", ticket=ticket, pack=pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_cards_of_tickets_that_hold_no_slot_never_hold_a_release_worker_card_back(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    project = pack["tracker"]["project"]
    held, other = f"{project}-3001", f"{project}-3002"
    write_owner(1, "lane:worker-1")
    write_ticket(1, held)
    _worker_card(pack, other, "worker-2")  # two cards of one ticket that holds no slot
    _worker_card(pack, other, "worker-3")

    assert kickoff._slot_worked(pack, held, 3, {}, "release", WORKER) is False


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_worker_card_waits_for_a_worker_card_on_its_slot_and_not_for_one_on_another(
    env, pack_file, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    project = pack["tracker"]["project"]
    held, other, third = f"{project}-3001", f"{project}-3002", f"{project}-3003"
    write_owner(1, "lane:worker-1")
    write_ticket(1, held)
    write_owner(2, "lane:worker-2")
    write_ticket(2, other)
    _worker_card(pack, other, "worker-2")
    assert kickoff._slot_worked(pack, held, 3, {}, "release", WORKER) is False  # another slot's card
    _worker_card(pack, held, "worker-1")

    assert kickoff._slot_worked(pack, held, 3, {}, "release", WORKER) is True
    assert kickoff._slot_worked(pack, held, 3, {"slot": 1}, "release", WORKER) is False  # a mode with its own slot step
    assert kickoff._slot_worked(pack, third, 3, {}, "release", WORKER) is False  # a ticket with no slot claims its own
