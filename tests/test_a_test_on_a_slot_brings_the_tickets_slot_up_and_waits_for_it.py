# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tester_slot_up preflight step: a test on this machine's slot for a ticket that holds none claims a free slot,
warms it, and seats the tester on that slot's seat, the card waiting until the slot is ready. A ticket already on a
slot keeps it; a card of the ticket still open on a worker or tester seat refuses the test (it holds the slot and the
records the test would use). A pack that does not name the step keeps tester_slot's checks."""

import os

import pytest

from cockpitlib.errors import Conflict, PackError
from cockpitlib.pack import load
from tests.support.boards import raw
from tests.support.both_packs import PACKS


def _stepped(pack) -> dict:
    """A copy of the pack whose test kickoff runs tester_slot_up alone."""
    kickoff = dict(pack.get("kickoff") or {})
    kickoff["preflight"] = {**(kickoff.get("preflight") or {}), "test": ["tester_slot_up"]}
    return {**pack, "kickoff": kickoff}


def _places(pack) -> tuple:
    from cockpitlib.environments import environments

    places = environments(pack)
    return (
        next(item["name"] for item in places if item["slot"]),
        next(item["name"] for item in places if not item["slot"]),
    )


def _card(pack, card: str) -> dict:
    from cockpitlib.kanban import board_cards

    return next(row for row in board_cards(pack["board"]) if row["id"] == card)


def _comments(pack, card: str) -> list:
    connection = raw(pack["board"])
    try:
        return [row[0] for row in connection.execute("select body from task_comments where task_id = ?", (card,))]
    finally:
        connection.close()


def _state(slot: int, text: str) -> None:
    from cockpitlib.slots import state_dir

    os.makedirs(state_dir(slot), exist_ok=True)
    open(os.path.join(state_dir(slot), "state"), "w", encoding="utf-8").write(text + "\n")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_test_on_a_slot_brings_the_tickets_slot_up_and_waits_for_it(env, pack_file, monkeypatch):
    from cockpitlib.acts import WAITING_FOR_SLOT
    from cockpitlib.housekeeping import release_slot_waiters
    from cockpitlib.kanban import block_reason, place_card
    from cockpitlib.kickoff import start
    from cockpitlib.registry import check_kickoff
    from cockpitlib.settings import load as load_settings
    from cockpitlib.settings import save as save_settings
    from cockpitlib.slots import read_owner, read_ticket, state_dir, write_owner, write_ticket

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    stepped = _stepped(pack)
    check_kickoff(stepped)  # the step is one a pack may name
    with pytest.raises(PackError, match="tester_slot_up"):
        check_kickoff({**pack, "kickoff": {"preflight": {"test": ["tester_slot_upp"]}}})
    slotted, remote = _places(pack)
    project = pack["tracker"]["project"]
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 3}})
    write_owner(1, "lane:worker-1")
    write_ticket(1, f"{project}-91")

    # no slot of its own: the first free one is claimed and warmed, the tester sits on its seat, the card waits
    ticket = f"{project}-81"
    made = start(stepped, "test", ticket=ticket, environment=slotted)
    assert made["lane"] == "tester-2"
    assert (read_ticket(2), read_owner(2)) == (ticket, "lane:tester-2")
    assert open(os.path.join(state_dir(2), "state"), encoding="utf-8").read().strip() == "warming"
    card = made["card_id"]
    assert _card(pack, card)["status"] == "blocked"
    connection = raw(pack["board"])
    assert block_reason(connection, card) == WAITING_FOR_SLOT
    connection.close()

    # still warming: it keeps waiting, and nothing is said
    assert release_slot_waiters(pack) == "0"
    assert _card(pack, card)["status"] == "blocked" and _comments(pack, card) == []

    # a failed bring-up is said on the card once, with the log's tail; the card keeps waiting for the human's fix
    # (the slot's own ready command still answers that a dependency is down)
    broken = env["root"] / f"{'acme-slot' if pack['name'] == 'acme' else 'north'}-2.dependency"
    broken.write_text("", encoding="utf-8")
    _state(2, "failed")
    open(os.path.join(state_dir(2), "bringup.log"), "w", encoding="utf-8").write(f"broke on {pack['name']}\n")
    assert release_slot_waiters(pack) == "0"
    release_slot_waiters(pack)
    said = [body for body in _comments(pack, card) if f"broke on {pack['name']}" in body]
    assert len(said) == 1 and "slot 2" in said[0]
    assert _card(pack, card)["status"] == "blocked"

    # the human fixes the slot by hand (no new bring-up): its ready command answers ok, the sweep clears the stored
    # failure, and the card starts
    os.remove(broken)
    assert release_slot_waiters(pack) == "1"
    assert _card(pack, card)["status"] == "ready"
    assert open(os.path.join(state_dir(2), "state"), encoding="utf-8").read().strip() == "ready"

    # a remote environment needs nothing of this machine: the step is not run
    away = f"{project}-85"
    elsewhere = start(stepped, "test", ticket=away, environment=remote)
    assert _card(pack, elsewhere["card_id"])["status"] == "ready"
    assert all(read_ticket(number) != away for number in (1, 2, 3))

    # a ticket already on a slot keeps it: nothing is warmed, the card starts at once on that slot's seat
    held = f"{project}-82"
    write_owner(3, "lane:worker-3")
    write_ticket(3, held)
    on_held = start(stepped, "test", ticket=held, environment=slotted)
    assert on_held["lane"] == "tester-3" and _card(pack, on_held["card_id"])["status"] == "ready"
    assert not os.path.isfile(os.path.join(state_dir(3), "state"))

    # every slot taken: refused, and nothing is claimed
    with pytest.raises(Conflict, match="no free slot"):
        start(stepped, "test", ticket=f"{project}-83", environment=slotted)

    # a card of the ticket still open on a worker seat: refused, before any slot is looked at
    busy = f"{project}-84"
    place_card(pack["board"], f"{busy}: rework", "worker-1", "ready", ticket=busy)
    with pytest.raises(Conflict, match="open on worker-1"):
        start(stepped, "test", ticket=busy, environment=slotted)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_without_tester_slot_up_keeps_the_test_kickoffs_own_checks(env, pack_file, monkeypatch):
    from cockpitlib.registry import kickoff_modes

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert "tester_slot_up" not in kickoff_modes(pack)["test"]["preflight"]
    assert "tester_slot" in kickoff_modes(pack)["test"]["preflight"]
