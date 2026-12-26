# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the machine has once is kept once: the seat and slot totals, the budget, the quota and the provider holds. One
pack sees the same values as before; with two, what one uses the other does not have."""

import json
import os
import shutil

import pytest

from cockpitlib import paths, quota, settings, slots
from cockpitlib.capacity import caps_for
from cockpitlib.errors import CockpitError
from cockpitlib.kanban import open_cards
from cockpitlib.machine import kind_of, reserve, taken_elsewhere
from cockpitlib.pack import load
from tests.support.boards import put_card
from tests.support.two_packs import NAMES


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _write(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def test_the_first_read_copies_what_the_pack_kept_and_leaves_it_there(env):
    old = os.path.join(paths.watch_dir(), "settings.json")
    _write(old, {"seats": {"slots": 1}, "budget": {"monthly_usd": 40}})
    pack = load(os.environ["COCKPIT_PACK"])
    assert settings.load(pack)["budget"]["monthly_usd"] == 40 and settings.load(pack)["seats"]["slots"] == 1
    kept = paths.installation("settings.json")
    assert kept.startswith(os.path.join(paths.hermes_home(), "cockpit", "installation"))
    with open(old, encoding="utf-8") as first, open(kept, encoding="utf-8") as second:
        assert first.read() == second.read()


def test_one_budget_and_one_set_of_totals_serve_both_packs(two_packs):
    with paths.use_pack("acme"):
        settings.save(_pack("acme"), {"budget": {"monthly_usd": 75, "plan_window_max_pct": 60}, "seats": {"slots": 2}})
    for name in NAMES:
        with paths.use_pack(name):
            found = settings.load(_pack(name))
            assert found["budget"] == {"monthly_usd": 75.0, "plan_window_max_pct": 60} and found["seats"]["slots"] == 2


def test_a_packs_own_setting_stays_its_own(two_packs):
    with paths.use_pack("acme"):
        settings.save(_pack("acme"), {"worktree_gc": {"enabled": True, "days": 9}})
    with paths.use_pack("bravo"):
        assert settings.load(_pack("bravo"))["worktree_gc"]["days"] != 9


def test_a_second_pack_shares_the_totals_that_were_in_force(two_packs):
    acme = _pack("acme")
    with paths.use_pack("acme"):
        wanted = settings.load(acme)["budget"]
        settings.seed_installation(acme)
    with paths.use_pack("bravo"):
        assert settings.load(_pack("bravo"))["budget"] == wanted


def test_a_hold_one_pack_found_holds_the_other_and_its_cards_stay_its_own(two_packs):
    with paths.use_pack("acme"):
        hold = {"since": 1, "until": 4_000_000_000, "last": 10, "cards": ["a1"]}
        quota._save(quota.HOLDS_FILE, {"holds": {"sample": hold}, "waiting": {"a1": {"provider": "sample"}}})
    with paths.use_pack("bravo"):
        assert "sample" in quota.holds(now=100)
        assert "waiting" not in quota._load(quota.HOLDS_FILE)
    with paths.use_pack("acme"):
        assert list(quota._load(quota.HOLDS_FILE)["waiting"]) == ["a1"]


def test_an_older_pass_does_not_bring_back_a_hold_that_was_ended(two_packs):
    hold = {"since": 1, "until": 4_000_000_000, "last": 10}
    with paths.use_pack("acme"):
        quota._save(quota.HOLDS_FILE, {"holds": {"sample": hold}})
        stale = quota._load(quota.HOLDS_FILE)
        quota.clear_hold("sample", now=100)
    with paths.use_pack("bravo"):
        quota._save(quota.HOLDS_FILE, stale)
        assert quota.holds(now=100) == {}


def test_a_slot_one_pack_holds_is_not_free_in_the_other(two_packs):
    with paths.use_pack("acme"):
        assert slots.free_slots(2) == [1, 2]
    with paths.use_pack("bravo"):
        slots.claim(1)
    with paths.use_pack("acme"):
        assert slots.free_slots(2) == [1]
    with paths.use_pack("bravo"):
        slots.claim(2)
    with paths.use_pack("acme"):
        assert slots.free_slots(2) == []


def test_a_seat_one_pack_works_on_is_taken_for_the_other(two_packs):
    put_card(_pack("bravo")["board"], "ABC-1 look", "intake", "running")
    acme = _pack("acme")
    seats = {"intake": 1, "reviewer": 1, "analyst": 1, "slots": 1}
    with paths.use_pack("acme"):
        assert taken_elsewhere(("running",)) == {"intake": 1}
        assert caps_for(acme, seats, 1, {})["dev"] == 0
    with paths.use_pack("bravo"):
        assert taken_elsewhere(("running",)) == {}


def test_the_last_slot_of_the_machine_is_taken_once(two_packs):
    with paths.use_pack("acme"):
        settings.save(_pack("acme"), {"seats": {"slots": 1}})
        slots.warm_slot(1, "ABC-1", "lane:worker-1", _pack("acme"))
    with paths.use_pack("bravo"), pytest.raises(CockpitError, match="its 1 are held"):
        slots.warm_slot(1, "ABC-1", "lane:worker-1", _pack("bravo"))


@pytest.mark.parametrize("holder, taker", [NAMES, NAMES[::-1]])
def test_a_lane_that_takes_a_slot_counts_what_the_other_pack_holds(two_packs, monkeypatch, holder, taker):
    with paths.use_pack(holder):
        settings.save(_pack(holder), {"seats": {"slots": 1}})
        slots.write_owner(1, "worker-1")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", taker)
    with pytest.raises(CockpitError, match="no slot of this machine is free"):
        reserve(1)


def test_a_hold_one_pack_found_parks_the_other_packs_ready_card(two_packs):
    bravo = _pack("bravo")
    with paths.use_pack("bravo"):
        card = put_card(bravo["board"], "ABC-1 build", "worker-1", "ready")
        provider = quota.lane_providers(bravo)["worker-1"]
    with paths.use_pack("acme"):
        hold = {"since": 1, "until": 4_000_000_000, "last": 10, "cards": ["a1"], "said": "acme's own log line"}
        quota._save(quota.HOLDS_FILE, {"holds": {provider: hold}})
    with paths.use_pack("bravo"):
        quota.step(bravo)
        assert open_cards(bravo["board"], ("scheduled",)) == {"worker-1": 1} and card
        assert "cards" not in quota.holds()[provider] or quota.holds()[provider]["cards"] == []
    with open(os.path.join(paths.hermes_home(), "cockpit", "installation", quota.HOLDS_FILE), encoding="utf-8") as kept:
        assert "acme's own log line" not in kept.read()


def test_what_an_older_cockpit_saved_after_a_rollback_is_in_force_again(env):
    pack = load(os.environ["COCKPIT_PACK"])
    settings.save(pack, {"budget": {"monthly_usd": 90}})
    old = os.path.join(paths.watch_dir(), "settings.json")
    with open(old, encoding="utf-8") as handle:
        assert json.load(handle)["budget"]["monthly_usd"] == 90  # an older cockpit reads what is in force
    _write(old, {"budget": {"monthly_usd": 10}})
    later = os.stat(paths.installation("settings.json")).st_mtime_ns + 1_000_000_000
    os.utime(old, ns=(later, later))
    assert settings.load(pack)["budget"]["monthly_usd"] == 10


def test_an_older_cockpit_is_handed_what_two_packs_saved(two_packs):
    with paths.use_pack("bravo"):
        settings.save(_pack("bravo"), {"budget": {"monthly_usd": 33}})
    paths.hand_back()
    with paths.use_pack("acme"), open(os.path.join(paths.watch_dir(), "settings.json"), encoding="utf-8") as handle:
        assert json.load(handle)["budget"]["monthly_usd"] == 33


def test_a_lane_name_is_read_as_its_kind():
    assert [kind_of(name) for name in ("worker-2", "intake", "reviewer-3_acme", "a-person")] == [
        "worker",
        "intake",
        "reviewer",
        "",
    ]


def test_an_unreadable_pack_counts_as_using_nothing(two_packs):
    shutil.rmtree(os.path.dirname(two_packs["bravo"]["pack"]))
    with paths.use_pack("acme"):
        assert taken_elsewhere(("running",)) == {} and slots.free_slots(1) == [1]
