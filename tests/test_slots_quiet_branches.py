# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A slot that is asked for less than the packs usually give it still answers: a bring-up with no commands is ready, a
copy record that is not a list is rebuilt from the pack, a store with no capacity probe has no capacity, and a status
that is not a record adds no fields."""

import json
import os

import pytest

from cockpitlib import slots
from cockpitlib.pack import load
from tests.support.both_packs import PACKS


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_bringup_of_a_pack_with_no_provider_commands_browser_or_servers_is_ready_at_once(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = {**load(pack_file), "slots": None, "slot_provider": "none", "slot_browser": [], "dev_servers": []}
    assert isinstance(slots.provider_for(pack["slot_provider"], pack), slots.NoneProvider)
    assert slots.bringup(1, pack) == "ready"
    assert open(os.path.join(slots.state_dir(1), "state"), encoding="utf-8").read().strip() == "ready"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_copy_record_that_is_not_a_list_is_replaced_by_the_packs_stores(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    os.makedirs(slots.state_dir(1), exist_ok=True)
    open(slots._stores_path(1), "w", encoding="utf-8").write('{"name": "db"}')
    written = slots.apply_capacity(pack, 1)
    assert [row["name"] for row in written] == [store["name"] for store in pack["stores"]]
    assert json.load(open(slots._stores_path(1), encoding="utf-8")) == written
    assert all(row["present"] is bool(store.get("present")) for row, store in zip(written, pack["stores"], strict=True))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_store_with_no_capacity_probe_reports_no_capacity_and_is_ready_when_present(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    words = {
        "acme": ["bin/slot", "probe", "{slot}"],
        "bravo": ["bin/runtime", "--slot", "{slot}", "--do", "probe"],
    }[pack["name"]]
    store = {"name": "data", "probe": words, "minimum": 0}
    probed = {**pack, "slots": {**pack["slots"], "stores": [store]}}
    rows = slots._probed(probed, 1)
    assert [(row["name"], row["present"], row["capacity"]) for row in rows] == [("data", True, None)]
    assert slots.data_ready(probed, 1) == "ready"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_status_command_that_prints_words_adds_no_fields_to_the_slot_row(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    plain = {
        **pack,
        "slots": {**pack["slots"], "commands": {**pack["slots"]["commands"], "status": {"argv": ["echo", "all fine"]}}},
    }
    bare_row = slots.NoneProvider(plain).status(count=1)[0]
    row = slots.CommandProvider(plain).status(count=1)[0]
    assert row["runtime"] == "ok"
    assert set(row) == set(bare_row) | {"runtime"}
