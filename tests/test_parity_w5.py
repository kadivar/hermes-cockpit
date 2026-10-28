"""The aggregate fix set of 2026-10-28, item by item. Both fixture packs; every new behaviour sits under a setting or fires only
where the kernel contradicted its own documented intent."""
import json
import os
import shutil
import sqlite3

import pytest
import yaml

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.boards import put_card, raw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (os.path.join(ROOT, "packs", "acme", "pack.yaml"), os.path.join(ROOT, "packs", "bravo", "pack.yaml"))


def _copy_pack(pack_file, tmp_path, change) -> str:
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    data = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    change(data, copied)
    (copied / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return str(copied / "pack.yaml")


def _wide(data, _dir):
    data.update(seats={**data["seats"], "slots": 3})


def _by_slot(data, _dir):
    _wide(data, _dir)
    data.update(lanes={"by_slot": True})


def _age(slug, card, when):
    connection = raw(slug)
    connection.execute("update tasks set created_at = ? where id = ?", (when, card))
    connection.commit()
    connection.close()


# 1. one lane set per ticket

@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ticket_whose_slot_was_released_goes_back_to_the_seat_that_last_worked_it(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.lanes import free_lane
    from cockpitlib.settings import frozen_path
    from cockpitlib.slots import write_owner, write_ticket
    base = load(_copy_pack(pack_file, tmp_path / "plain", _wide))
    pack_path = _copy_pack(pack_file, tmp_path, _by_slot)
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    ticket = "TASK-71"
    older = put_card(pack["board"], f"{ticket}: work", "worker-2", "done")
    newer = put_card(pack["board"], f"{ticket}: rework", "worker-3", "done")
    _age(pack["board"], older, 100)
    _age(pack["board"], newer, 200)
    put_card(pack["board"], f"{ticket}: tester", "tester-3", "done")
    write_owner(3, "free")                  # the slot is released: slot_of finds nothing
    write_ticket(3, ticket)
    busy = {"worker-1": 0, "worker-3": 4, "tester-1": 0, "tester-3": 4}
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-3"      # the newest card of the kind, not the least loaded
    assert free_lane("tester", pack, busy, ticket=ticket) == "tester-3"
    assert free_lane("reviewer", pack, {}, ticket=ticket) == "reviewer"      # pooled kinds are unchanged
    assert free_lane("worker", pack, busy, ticket="TASK-72") == "worker-1"   # a ticket without cards: the least loaded
    assert free_lane("worker", base, busy, ticket=ticket) == "worker-1"      # without the setting: the least loaded
    write_owner(1, "lane:worker-1")                                          # a live slot still wins over the history
    write_ticket(1, ticket)
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-1"
    write_owner(1, "free")
    os.makedirs(os.path.dirname(frozen_path()), exist_ok=True)
    json.dump(["worker-3"], open(frozen_path(), "w", encoding="utf-8"))
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-2"      # frozen: the next newest seat of the ticket
    json.dump(["worker-3", "worker-2"], open(frozen_path(), "w", encoding="utf-8"))
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-1"      # none left: the least loaded


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_tester_fallback_is_the_least_loaded_seat_not_the_first(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.housekeeping import _tester_lane
    from cockpitlib.kanban import db_path
    pack_path = _copy_pack(pack_file, tmp_path, _wide)
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    put_card(pack["board"], "TASK-73: test", "tester-1", "ready")
    put_card(pack["board"], "TASK-74: test", "tester-1", "running")
    connection = sqlite3.connect(f"file:{db_path(pack['board'])}?mode=ro", uri=True)
    try:
        assert _tester_lane(connection, "TASK-75", pack) == "tester-2"
        assert _tester_lane(connection, "TASK-73", pack) == "tester-1"   # the tester already on the ticket
    finally:
        connection.close()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_handoff_under_by_slot_keeps_the_chain_on_the_slots_seats(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.acts import session_handoff
    from cockpitlib.kanban import board_cards
    from cockpitlib.slots import write_owner, write_ticket
    pack_path = _copy_pack(pack_file, tmp_path, _by_slot)
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    write_owner(2, "human")
    write_ticket(2, "TASK-76")
    put_card(pack["board"], "TASK-77: work", "worker-1", "ready")   # worker-2 is not the least loaded by accident
    assert session_handoff(pack, 2, "").endswith("lane:worker-2")
    seats = {card["assignee"] for card in board_cards(pack["board"]) if card["ticket"] == "TASK-76"}
    assert {"worker-2", "tester-2"} <= seats
