# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The machine has a total of each kind of seat, and a pack beside others has a number of its own under it: the lanes
it has a profile for, the slots it may take and what its pages count are that number, whatever the total is."""

import os

import pytest

from cockpitlib import kickoff, paths, seat_names, settings, slots
from cockpitlib.capacity import caps_for
from cockpitlib.lanes import free_lane, live_order, profile_dir
from cockpitlib.pack import load
from cockpitlib.pack_binding import _slot_count
from tests.support.both_packs import _client
from tests.test_settings_of_several_packs import _rewrite


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _numbers(total: int, **own) -> None:
    """The machine's total of every kind, and each named pack's own number."""
    everything = dict.fromkeys(settings.KINDS, total)
    with paths.use_pack("acme"):
        settings.save(_pack("acme"), {"scope": "installation", "seats": everything})
    for name, count in own.items():
        with paths.use_pack(name):
            settings.save(_pack(name), {"scope": "pack", "seats_max": dict.fromkeys(settings.KINDS, count)})


@pytest.fixture
def three_and_one(two_packs):
    seat_names.set_form(True)
    _numbers(4, acme=3, bravo=1)
    return two_packs


def test_a_pack_has_the_lanes_of_its_own_number_and_no_more(three_and_one):
    for name, count in (("acme", 3), ("bravo", 1)):
        with paths.use_pack(name):
            pack = _pack(name)
            assert settings.pack_seats(pack) == dict.fromkeys(settings.KINDS, count)
            assert settings.load(pack)["seats"]["slots"] == 4  # the machine's total is read as before
            assert [lane for lane in live_order(pack) if lane.startswith("worker")] == [
                f"worker-{number}" for number in range(1, count + 1)
            ]
            busy = {f"worker-{number}": 1 for number in range(1, count + 1)}
            assert free_lane("worker", pack, busy) == "worker-1"  # and not the idle worker-4 of the machine's total


def test_profiles_are_made_for_a_packs_own_number_only(three_and_one):
    with paths.use_pack("acme"):
        missing = settings.missing_lanes(_pack("acme"))
    assert "worker-3" in missing and "worker-4" not in missing and "intake-4" not in missing


def test_a_pack_takes_only_the_slots_of_its_own_number(three_and_one):
    with paths.use_pack("acme"):
        assert slots.free_slots(4) == [1, 2, 3]
    with paths.use_pack("bravo"):
        assert slots.free_slots(4) == [1]


@pytest.mark.parametrize("asked", [3, 4])
def test_both_packs_work_at_once_to_their_own_numbers(three_and_one, asked):
    """`asked`: a caller counts by its pack's own number or by the machine's total, and finds the same room."""
    with paths.use_pack("bravo"):
        slots.claim(1)
        assert slots.free_slots(1) == []
    with paths.use_pack("acme"):
        assert slots.free_slots(asked) == [1, 2, 3]
        pack = _pack("acme")
        assert caps_for(pack, settings.load(pack)["seats"], len(slots.free_slots(4)), {})["dev"] == 3


def test_a_slot_held_in_one_pack_does_not_hide_the_only_slot_of_the_other(three_and_one):
    with paths.use_pack("acme"):
        slots.claim(1)
    with paths.use_pack("bravo"):
        assert slots.free_slots(1) == [1]


def test_the_total_still_bounds_what_the_packs_have_together(two_packs):
    _numbers(3, acme=3, bravo=1)
    with paths.use_pack("bravo"):
        slots.claim(1)
    with paths.use_pack("acme"):
        assert len(slots.free_slots(3)) == 2


def test_lowering_one_packs_number_leaves_the_others_lanes(three_and_one):
    _numbers(4, bravo=2, acme=2)
    assert settings.frozen() == set()
    _numbers(4, bravo=3)
    with paths.use_pack("bravo"):
        busy = {"worker-1": 1, "worker-2": 1}
        assert free_lane("worker", _pack("bravo"), busy) == "worker-3"


def test_a_number_that_goes_up_has_its_seats_at_once(three_and_one, monkeypatch):
    made = []
    monkeypatch.setattr("cockpitlib.setup._profile", lambda _pack, lane, _kind: made.append(profile_dir(lane)))
    monkeypatch.setattr("cockpitlib.setup._seat_plugin", lambda *_: None)
    body = {"scope": "pack", "pack": "bravo", "seats_max": {"reviewer": 2}}
    answer = _client().post("/settings", json=body).json()
    assert "reviewer-2" in answer["created"] and "reviewer-3" not in answer["created"]
    assert os.path.basename(made[0]).endswith("_bravo")


def test_a_kind_capped_at_none_keeps_a_lane_for_a_card_handed_on(two_packs):
    _numbers(3, bravo=0)
    with paths.use_pack("bravo"):
        assert free_lane("reviewer", _pack("bravo"), {}) == "reviewer"
        assert free_lane("worker", _pack("bravo"), {}) == "worker-1"


def test_a_pack_without_slots_works_beside_one_that_has_them(two_packs):
    _rewrite(two_packs["bravo"], lambda data: data["seats"].update(slots=0))
    _numbers(3)
    with paths.use_pack("bravo"):
        pack = _pack("bravo")
        seats = settings.load(pack)["seats"]
        assert settings.pack_seats(pack)["slots"] == 0 and slots.free_slots(3) == []
        assert caps_for(pack, seats, 0, {})["dev"] == 3  # its cards need no slot
        assert kickoff.start(pack, "intake", ticket="ABC-7")["lane"].startswith("intake")
    with paths.use_pack("acme"):
        assert slots.free_slots(3) == [1, 2, 3]


def test_the_ports_checked_between_packs_are_those_of_a_packs_own_slots(three_and_one):
    for name, count in (("acme", 3), ("bravo", 1)):
        with paths.use_pack(name):
            assert _slot_count(_pack(name)) == max(count, int(_pack(name)["seats"]["slots"]))


def test_the_pages_count_out_of_a_packs_own_number(three_and_one):
    client = _client()
    for name, count in (("acme", 3), ("bravo", 1)):
        flows = client.get("/capacity", params={"pack": name}).json()["flows"]
        assert {flow["of"] for flow in flows} == {count}
        shown = client.get("/settings", params={"pack": name}).json()
        assert shown["pack_settings"]["seats"]["slots"] == count and shown["settings"]["seats"]["slots"] == 4


def test_one_pack_has_all_of_the_machines_seats(env):
    pack = load(os.environ["COCKPIT_PACK"])
    settings.save(pack, {"seats": {"slots": 2, "reviewer": 3}})
    pack["seats"]["max"] = {"reviewer": 1}
    assert settings.pack_seats(pack) == settings.load(pack)["seats"]
