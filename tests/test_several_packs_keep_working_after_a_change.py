# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What an installation with several packs still does as it did with one: add a pack whose records name none yet, update
itself from a shell that names no pack, restore its logins, warm a slot within a pack's cap, and set up from the page."""

import json
import os

import pytest
import yaml

from cockpitlib import pack_binding, pack_stamp, paths, record_table, seat_names, self_update, settings, vault
from cockpitlib.cli import main
from cockpitlib.pack import load
from tests.support import update_kit
from tests.support.both_packs import _client


def _raw(path: str, data: dict) -> str:
    """A record as an older cockpit left it: written beside the store, so it names no pack."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return path


def _pack_of(path: str):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle).get("pack")


@pytest.mark.parametrize("unstamped", [("acme", "bravo"), ("bravo",)])
def test_a_pack_is_added_while_records_name_no_pack(two_packs, unstamped):
    records = {
        name: _raw(
            os.path.join(paths.outbox(name), "ABC-1", "001-tracker-comment.json"),
            {"id": "ABC-1/001-tracker-comment", "status": "published"},
        )
        for name in unstamped
    }
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        yaml.safe_dump({"workspace": two_packs["acme"]["workspace"], "pack": two_packs["acme"]["pack"]}, handle)
    _raw(record_table.marker(), {})
    entries, wrong = pack_binding.plan_add("bravo", two_packs["bravo"]["workspace"], two_packs["bravo"]["pack"])
    assert wrong == []
    pack_stamp.before_another_pack(entries)
    assert {name: _pack_of(path) for name, path in records.items()} == {name: name for name in unstamped}


def test_an_update_from_a_shell_that_names_no_pack_keeps_its_record(two_packs, tmp_path, monkeypatch):
    kit = update_kit.install(tmp_path)
    monkeypatch.setenv("COCKPIT_PLUGIN_ROOT", str(kit["plugin"]))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    restarts = []
    monkeypatch.setattr(self_update.shutil, "which", lambda name: f"/stand-in/{name}")
    spawn = self_update._spawn
    monkeypatch.setattr(
        self_update,
        "_spawn",
        lambda argv, wait=0.0: restarts.append(argv) or "" if argv[0] == "/stand-in/hermes" else spawn(argv, wait),
    )
    newer = kit["commit"]("second", {"kernel/cockpitlib/a.py": "x = 1\n"})
    assert main(["update", "check"]) == 0
    assert main(["update", "apply"]) == 0
    assert update_kit.git(kit["plugin"], "rev-parse", "HEAD") == newer
    with open(paths.installation("plugin-update.json"), encoding="utf-8") as handle:
        assert json.load(handle)["previous"] == kit["first"]
    assert restarts == [["/stand-in/hermes", "gateway", "restart"]]


def _backed_up(tmp_path, lane: str) -> str:
    folder = tmp_path / "backup"
    _raw(str(folder / "seats" / lane / "vault.json.enc"), {})
    return str(folder)


@pytest.mark.parametrize(
    ("suffixed", "lane", "profile"),
    [(False, "worker-1_acme", "worker-1"), (True, "worker-1_bravo", "worker-1_bravo")],
)
def test_a_seats_logins_are_restored_into_the_seat_that_is_there(two_packs, tmp_path, suffixed, lane, profile):
    seat_names.set_form(suffixed)
    with paths.use_pack("acme"):
        vault._restore_seats(_backed_up(tmp_path, lane))
    found = os.listdir(os.path.join(paths.hermes_home(), "profiles"))
    assert profile in found and (profile == lane or lane not in found)


def test_a_pack_at_its_cap_warms_no_slot_and_says_nothing_failed(two_packs):
    from cockpitlib.housekeeping import warm_waiting
    from cockpitlib.kanban import place_card

    with paths.use_pack("acme"):
        pack = load(paths.pack_path())
        pack["stores"] = []
        settings.save(pack, {"scope": "pack", "seats_max": {"slots": 0}})
        place_card(pack["board"], "ABC-1: work", "worker-1", "ready")
        assert warm_waiting(pack) == "0"


def test_the_pages_set_up_is_for_every_bound_pack(two_packs, monkeypatch):
    from cockpitlib import setup

    seen = []
    monkeypatch.setattr(setup, "setup", lambda pack, **_more: seen.append((pack["name"], paths.current_pack())))
    assert _client().post("/setup").status_code == 200
    assert seen == [("acme", "acme"), ("bravo", "bravo")]
    with open(two_packs["acme"]["pack"], "w", encoding="utf-8") as handle:  # the default pack, broken
        handle.write("name: acme\n")
    seen.clear()
    assert _client().post("/setup").status_code == 409
    assert seen == [("bravo", "bravo")]
