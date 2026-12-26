# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With two packs bound, a record says which pack it is of, is read only as that pack's, and the same ticket key in
both never mixes them."""

import json
import os

import pytest

from cockpitlib import halt, inbox, paths, record_table
from cockpitlib.errors import CockpitError
from cockpitlib.intents import all_intents, load, path_of
from cockpitlib.store import write_json
from tests.support.two_packs import NAMES, TICKET


def _intent(name: str, **over) -> str:
    """An intent of pack `name`, written the way the outbox writes one. Its id."""
    iid = f"{TICKET}/001-infra-note"
    with paths.use_pack(name):
        record = {"id": iid, "type": "infra-note", "ticket": TICKET, "status": "pending", "payload": {"body": name}}
        os.makedirs(os.path.dirname(path_of(iid)), exist_ok=True)
        write_json(path_of(iid), {**record, **over})
    return iid


def test_the_same_ticket_key_in_both_packs_keeps_two_records(two_packs):
    for name in NAMES:
        _intent(name)
    for name in NAMES:
        with paths.use_pack(name):
            (only,) = all_intents(TICKET)
            assert only["pack"] == name and only["payload"]["body"] == name


def test_a_rewrite_keeps_the_pack_a_record_was_given(two_packs):
    iid = _intent("acme")
    with paths.use_pack("acme"):
        record = load(iid)
        record["status"] = "held"
        write_json(path_of(iid), record)
        assert load(iid)["pack"] == "acme"


def test_a_halt_and_a_row_of_each_pack_name_their_own(two_packs):
    for name in NAMES:
        with paths.use_pack(name):
            halt.write(TICKET, name)
            inbox.put_row("sample", {"id": "row-1", "what": "A row"})
    for name in NAMES:
        with paths.use_pack(name):
            assert halt.halted(TICKET) == {"note": name, "pack": name}
            with open(os.path.join(paths.records(name), "inbox", "sample", "row-1.json"), encoding="utf-8") as handle:
                assert json.load(handle)["pack"] == name


@pytest.mark.parametrize("relative", ["watch/tracker-titles.json", "watch/slot-assign.json", "qa/ABC-1/demo.json"])
def test_a_map_or_a_lanes_own_file_gets_its_pack_from_its_folder_only(two_packs, relative):
    path = os.path.join(paths.records("bravo"), relative)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, {TICKET: "a title"})
    with open(path, encoding="utf-8") as handle:
        assert json.load(handle) == {TICKET: "a title"}


def test_a_record_lying_in_another_packs_folder_is_not_read(two_packs):
    iid = _intent("acme", pack="bravo")
    with paths.use_pack("acme"):
        assert all_intents(TICKET) == []
        with pytest.raises(CockpitError, match="stamped for the pack bravo and lies in acme's records"):
            load(iid)


def test_an_unstamped_record_is_refused_only_once_the_migration_has_run(two_packs):
    iid = f"{TICKET}/001-infra-note"
    with paths.use_pack("acme"):
        path = path_of(iid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"id": iid, "type": "infra-note", "ticket": TICKET, "status": "pending"}, handle)
        assert load(iid)["status"] == "pending"
        write_json(record_table.marker(), {"at": "now"})
        with pytest.raises(CockpitError, match="names no pack"):
            load(iid)
        assert all_intents(TICKET) == []


def test_every_stamped_pattern_is_found_as_its_own_type():
    for name, patterns in record_table.STAMPED.items():
        for pattern in patterns:
            assert record_table.type_of(os.path.join(*pattern.replace("*", "x").split("/"))) == name
