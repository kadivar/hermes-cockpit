# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A migration only converts what it understands and never overwrites what is already there: an intent of a type
cockpit lacks keeps its own file when the infra-note name is taken, an intent cockpit already understands gains no
`legacy` block, a card no pattern names gets no flow, and a rollback puts back folders the migration removed."""

import json
import os
import shutil
import sqlite3
import time

import pytest

from cockpitlib import pack_migration
from cockpitlib.pack import load
from tests.support.both_packs import PACKS


def _write(folder, name, data) -> str:
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return path


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def test_an_intent_cockpit_already_understands_is_marked_converted_and_gains_no_legacy_block(tmp_path):
    folder = str(tmp_path / "outbox")
    path = _write(
        folder,
        "TASK-1001/001-push-branch.json",
        {
            "id": "TASK-1001/001-push-branch",
            "ticket": "TASK-1001",
            "type": "push-branch",
            "status": "published",
            "payload": {"repo": "api", "branch": "fix-totals"},
        },
    )
    journal = pack_migration.Journal(str(tmp_path))

    assert pack_migration._convert_intents(folder, journal) == 1

    data = _read(path)
    assert "legacy" not in data
    assert data["legacy_converted"] is True and data["payload"] == {"repo": "api", "branch": "fix-totals"}
    assert pack_migration._convert_intents(folder, journal) == 0  # a converted intent is left as it is


def test_an_intent_of_a_type_cockpit_lacks_is_held_and_its_old_type_and_id_are_kept(tmp_path):
    folder = str(tmp_path / "outbox")
    _write(
        folder,
        "TASK-1001/001-mystery.json",
        {"id": "TASK-1001/001-mystery", "type": "mystery", "status": "pending", "payload": {"odd": 1}},
    )
    journal = pack_migration.Journal(str(tmp_path))

    pack_migration._convert_intents(folder, journal)

    assert not os.path.exists(os.path.join(folder, "TASK-1001", "001-mystery.json"))
    data = _read(os.path.join(folder, "TASK-1001", "001-infra-note.json"))
    assert data["type"] == "infra-note" and data["id"] == "TASK-1001/001-infra-note"
    assert data["status"] == "held" and data["hold"]["waits"] == "human"
    assert data["legacy"] == {"type": "mystery", "id": "TASK-1001/001-mystery", "payload.odd": 1}


def test_an_intent_of_an_unknown_type_never_replaces_an_infra_note_that_already_has_its_name(tmp_path):
    folder = str(tmp_path / "outbox")
    taken = _write(
        folder,
        "TASK-1001/002-infra-note.json",
        {"id": "TASK-1001/002-infra-note", "type": "infra-note", "status": "pending", "payload": {"body": "mine"}},
    )
    other = _write(
        folder,
        "TASK-1001/002-mystery.json",
        {"id": "TASK-1001/002-mystery", "type": "mystery", "status": "dropped", "payload": {}},
    )

    pack_migration._convert_intents(folder, pack_migration.Journal(str(tmp_path)))

    assert _read(taken)["payload"] == {"body": "mine"} and "legacy" not in _read(taken)
    kept = _read(other)  # its own file name stays, so neither record is lost
    assert kept["type"] == "infra-note" and kept["status"] == "dropped"
    assert kept["legacy"]["type"] == "mystery"


def test_an_unknown_type_already_named_as_an_infra_note_is_converted_in_place(tmp_path):
    folder = str(tmp_path / "outbox")
    path = _write(
        folder,
        "TASK-1001/003-infra-note.json",
        {"id": "TASK-1001/003-infra-note", "type": "relay-note", "status": "published", "payload": {}},
    )

    pack_migration._convert_intents(folder, pack_migration.Journal(str(tmp_path)))

    data = _read(path)
    assert data["type"] == "infra-note" and data["status"] == "published"  # a closed one keeps its status
    assert data["legacy"]["type"] == "relay-note"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_snapshot_keeps_the_editor_hooks_that_exist_and_skips_the_ones_that_do_not(env, pack_file):
    pack = load(pack_file)
    hooks = env["workspace"] / "editor-hooks"
    hooks.mkdir()
    (hooks / "present.json").write_text('{"hooks": []}', encoding="utf-8")
    spec = {"legacy": {"editor_hooks": ["editor-hooks/missing.json", "editor-hooks/present.json"]}}

    folder = pack_migration._snapshot(pack, spec, "20260101T000000Z")

    assert os.path.isfile(os.path.join(folder, "editor", "editor-hooks", "present.json"))
    assert not os.path.exists(os.path.join(folder, "editor", "editor-hooks", "missing.json"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_rollback_puts_back_a_profiles_folder_the_migration_had_removed(env, pack_file):
    pack = load(pack_file)
    snapshot = os.path.join(pack_migration.snapshots_dir(), "20260101T000000Z")
    os.makedirs(os.path.join(snapshot, "profiles", "worker-1"))
    with open(os.path.join(snapshot, "profiles", "worker-1", "config.yaml"), "w", encoding="utf-8") as handle:
        handle.write("model: example\n")
    live = os.path.join(str(env["home"]), "profiles")
    assert not os.path.exists(live)

    restored = pack_migration.rollback(pack, "20260101T000000Z")

    assert live in restored
    with open(os.path.join(live, "worker-1", "config.yaml"), encoding="utf-8") as handle:
        assert handle.read() == "model: example\n"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_no_flow_pattern_names_gets_no_flow_and_a_later_pattern_still_matches(env, pack_file):
    from cockpitlib.kanban import _index, db_path, place_card

    pack = load(pack_file)
    project = pack["tracker"]["project"]
    place_card(
        pack["board"], f"{project}-1000: seed", "worker-1", "ready", kind="work", ticket=f"{project}-1000", pack=pack
    )
    connection = sqlite3.connect(db_path(pack["board"]))
    for card, title in (
        ("t_named", f"{project}-1001: sweep the ledger"),
        ("t_plain", f"{project}-1002: unrelated chore"),
    ):
        connection.execute(
            "insert into tasks (id, title, body, assignee, status, created_at) values (?, ?, '', 'worker-1', 'ready', ?)",
            (card, title, int(time.time())),
        )
    connection.commit()
    connection.close()
    spec = {
        "board": {
            "flows": [
                {"pattern": ": never matches here", "flow": "intake"},
                {"pattern": ": sweep the ledger", "flow": "test"},
            ]
        }
    }
    journal = pack_migration.Journal(str(env["root"]))

    pack_migration._map_flows(pack, spec, journal)

    assert journal.rows == [{"action": "flow", "card": "t_named", "flow": "test"}]
    mapped = _index()[str(pack["board"])]
    assert "t_named" in mapped and "t_plain" not in mapped


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_with_no_vault_exporter_is_verified_without_the_seat_store_line(env, pack_file, tmp_path):
    folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), folder)
    (folder / "migrate.yaml").unlink()

    lines = pack_migration.verify(load(str(folder / "pack.yaml")))

    names = [line for _ok, line, _evidence in lines]
    assert "no legacy cron is registered" in names
    assert "the seat stores hold every exported login" not in names
