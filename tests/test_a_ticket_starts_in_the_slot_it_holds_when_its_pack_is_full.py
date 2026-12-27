# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Beside other packs a pack has a number of slots of its own. A ticket that holds an idle slot is seated by it, also
when its pack holds all of its number; the number itself still refuses everyone else."""

import pytest

from cockpitlib import kickoff, paths, seat_names, settings, slots
from cockpitlib.capacity import caps_for
from cockpitlib.errors import Conflict
from cockpitlib.pack import load
from tests.support.boards import put_card

OWN = {"acme": 3, "bravo": 1}
NAMES = tuple(OWN)


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _own_number(name: str, count: int) -> None:
    with paths.use_pack(name):
        settings.save(_pack(name), {"scope": "pack", "seats_max": dict.fromkeys(settings.KINDS, count)})


def _ticket(name: str, number: int) -> str:
    return f"{_pack(name)['tracker']['project']}-{100 + number}"


def _hold(name: str, count: int) -> None:
    """The pack's slots 1 to `count` are held, each by a ticket no card works for."""
    with paths.use_pack(name):
        for slot in range(1, count + 1):
            slots.write_owner(slot, f"lane:tester-{slot}")
            slots.write_ticket(slot, _ticket(name, slot))


def _start(name: str, number: int) -> dict:
    with paths.use_pack(name):
        return kickoff.start(_pack(name), "rework", ticket=_ticket(name, number), policy="release")


@pytest.fixture
def full(two_packs):
    """A machine of 4 slots, 3 for one pack and 1 for the other, and every one of them held."""
    seat_names.set_form(True)
    with paths.use_pack("acme"):
        settings.save(_pack("acme"), {"scope": "installation", "seats": dict.fromkeys(settings.KINDS, 4)})
    for name, count in OWN.items():
        _own_number(name, count)
        _hold(name, count)
    return two_packs


@pytest.mark.parametrize("name", NAMES)
def test_every_ticket_that_holds_a_slot_starts_its_next_card(full, name):
    for number in range(1, OWN[name] + 1):
        assert _start(name, number)["lane"].startswith("worker")


@pytest.mark.parametrize("name", NAMES)
def test_a_ticket_without_a_slot_is_refused_by_a_full_pack(full, name):
    with pytest.raises(Conflict, match="no free dev seat"):
        _start(name, OWN[name] + 1)


def test_a_full_pack_leaves_the_other_pack_its_own_slot(full):
    with paths.use_pack("bravo"):
        slots.write_owner(1, "free")
        slots.write_ticket(1, "")
    _start("acme", 1)
    with paths.use_pack("bravo"):
        assert slots.free_slots(4) == [1]
    with pytest.raises(Conflict, match="no free dev seat"):
        _start("acme", 4)  # the machine has a slot left, and it is not this pack's


@pytest.mark.parametrize("name", NAMES)
def test_a_held_slot_a_card_works_in_seats_no_second_card(full, name):
    with paths.use_pack(name):
        put_card(_pack(name)["board"], f"{_ticket(name, 1)}: tester", "tester-1", "running")
    with pytest.raises(Conflict, match="no free dev seat"):
        _start(name, 1)


@pytest.mark.parametrize("name, number", [("acme", 2), ("acme", 0), ("bravo", 0)])
def test_a_pack_that_holds_more_than_its_number_starts_nothing(full, name, number):
    _own_number(name, number)
    with pytest.raises(Conflict, match="no free dev seat"):
        _start(name, 1)


@pytest.mark.parametrize("name", NAMES)
def test_the_slot_a_ticket_holds_seats_its_test_as_well(full, name):
    with paths.use_pack(name):
        pack = _pack(name)
        seats = settings.load(pack)["seats"]
        held = caps_for(pack, seats, 1, {}, own_idle=1)
        assert (held["dev"], held["test_local"]) == (1, 1)
        other = caps_for(pack, seats, 0, {})
        assert (other["dev"], other["test_local"]) == (0, 0)
