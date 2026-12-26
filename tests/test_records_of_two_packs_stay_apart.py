# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two packs may use the same ticket key: each has its own records of it, stamped with its name, and a record of one
that turns up in the other's folder is not acted on."""

import json
import os
import shutil

import pytest

from cockpitlib import halt, intents, lane_feed, paths, record_table, seat_names
from cockpitlib.errors import CockpitError

NAMES = ("acme", "bravo")
IID = "ABC-7/001-ticket-done"
INTENT = {"id": IID, "status": "staged", "kind": "ticket-done", "ticket": "ABC-7"}


@pytest.fixture
def both(two_packs):
    seat_names.set_form(True)
    for name in NAMES:
        with paths.use_pack(name):
            os.makedirs(paths.records(), exist_ok=True)


@pytest.mark.parametrize("own, other", [NAMES, NAMES[::-1]])
def test_an_intent_and_a_halt_are_one_packs(both, own, other):
    with paths.use_pack(own):
        os.makedirs(os.path.dirname(intents.path_of(IID)), exist_ok=True)
        intents.save(dict(INTENT))
        halt.write("ABC-7", "stop")
        assert intents.load(IID)["pack"] == own
        assert [row["id"] for row in intents.all_intents()] == [IID]
    with paths.use_pack(other):
        assert intents.all_intents() == [] and halt.halted("ABC-7") is None
        with pytest.raises(FileNotFoundError):
            intents.load(IID)


def test_a_list_finds_where_the_packs_keep_records_once_for_all_its_rows(both, monkeypatch):
    with paths.use_pack("acme"):
        for number in range(1, 6):
            iid = f"ABC-{number}/001-ticket-done"
            os.makedirs(os.path.dirname(intents.path_of(iid)), exist_ok=True)
            intents.save({**INTENT, "id": iid, "ticket": f"ABC-{number}"})
        looked, real = [], record_table.record_roots
        monkeypatch.setattr(record_table, "record_roots", lambda: looked.append(1) or real())
        assert len(intents.all_intents()) == 5 and len(looked) == 1


def test_a_record_carried_into_the_other_packs_folder_is_refused(both):
    with paths.use_pack("acme"):
        os.makedirs(os.path.dirname(intents.path_of(IID)), exist_ok=True)
        intents.save(dict(INTENT))
        source = intents.path_of(IID)
    with paths.use_pack("bravo"):
        os.makedirs(os.path.dirname(intents.path_of(IID)), exist_ok=True)
        shutil.copyfile(source, intents.path_of(IID))
        assert intents.all_intents() == []
        with pytest.raises(CockpitError, match="stamped for the pack acme"):
            intents.load(IID)


def test_a_plugins_profile_that_names_a_pack_is_in_that_packs_live_only(two_packs, env):
    folder = env["home"] / "cockpit" / "live"
    folder.mkdir(parents=True)
    (folder / "both.json").write_text(json.dumps({"profile": "helper"}), encoding="utf-8")
    (folder / "brain_acme.json").write_text(json.dumps({"profile": "brain_acme", "pack": "acme"}), encoding="utf-8")
    for name, shown in (("acme", ["both", "brain_acme"]), ("bravo", ["both"])):
        with paths.use_pack(name):
            assert [item["plugin"] for item in lane_feed.live_sources()] == shown
