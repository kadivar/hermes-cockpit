# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With one pack bound, nothing the code for several brought in loosens a guard or moves a setting."""

import json
import os
import time

import pytest
import yaml

from cockpitlib import egress, fence, links, paths, quota, settings
from cockpitlib.cli import _named_pack
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load


@pytest.fixture
def bound(env, tmp_path, monkeypatch):
    """One pack bound by the binding file, and a second workspace a lane could name in a command of its own."""
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        yaml.safe_dump({"workspace": os.environ["COCKPIT_WORKSPACE"], "pack": os.environ["COCKPIT_PACK"]}, handle)
    other = tmp_path / "planted"
    os.makedirs(other / "hermes" / "watch")
    (other / "hermes" / "watch" / "settings.json").write_text(json.dumps({"budget": 100000}), encoding="utf-8")
    return other


def test_a_command_pointed_elsewhere_neither_reads_into_nor_writes_the_installations_files(bound, monkeypatch):
    own = paths.installation("settings.json")
    os.makedirs(os.path.dirname(own), exist_ok=True)
    with open(own, "w", encoding="utf-8") as handle:
        json.dump({"budget": 10}, handle)
    with monkeypatch.context() as pointed:
        pointed.setenv("COCKPIT_WORKSPACE", str(bound))
        assert paths.installation("settings.json").startswith(str(bound))
        assert all(place.startswith(str(bound)) for place in paths.machine_places("settings.json"))
    assert paths.installation("settings.json") == own
    with open(own, encoding="utf-8") as handle:
        assert json.load(handle) == {"budget": 10}


@pytest.mark.parametrize(
    "line",
    [
        "cockpit outbox --pack acme endorse TASK-1-1 low",
        'cockpit outbox "--pack" acme drop TASK-1-1',
        "cockpit update --pack 'acme' rollback",
        "cockpit vault --pack acme rekey",
        "cockpit --pack acme publish TASK-1-1",
    ],
)
def test_a_pack_flag_between_two_words_passes_no_deny(line):
    assert egress.kernel_refusal(line) or fence.guard_reason(line)


def test_the_command_line_takes_the_pack_flag_only_after_the_commands_words():
    for argv in (["--pack", "acme", "publish"], ["outbox", "--pack", "acme", "endorse"]):
        with pytest.raises(CockpitError, match="after the command"):
            _named_pack(argv)
    assert _named_pack(["outbox", "list", "--pack", "acme"]) == ("acme", ["outbox", "list"])
    assert _named_pack(["publish", "--pack", "acme", "TASK-1-1"]) == ("acme", ["publish", "TASK-1-1"])


def test_a_binding_that_cannot_be_read_leaves_the_guard_quiet_for_the_hook_to_refuse(env, monkeypatch):
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        handle.write("packs: [unclosed\n")
    monkeypatch.delitem(links._KNOWN, "guarded", raising=False)
    links.guard()
    assert not links._KNOWN.get("guarded")


def test_a_name_left_in_a_seats_environment_stops_nothing_of_the_only_pack(env, monkeypatch):
    monkeypatch.setenv(paths.PACK_ENV, "renamed-since")
    assert paths.records() and paths.pack_path()
    with pytest.raises(CockpitError), paths.use_pack("renamed-since"):
        pass


def test_a_plugin_that_names_a_pack_that_is_not_bound_is_refused(bound):
    from cockpitlib import plugin_api

    with pytest.raises(CockpitError), plugin_api.using("bravo"):
        pass
    with plugin_api.using(paths.packs()[0]):
        assert paths.records()


def test_a_long_run_of_blanks_does_not_stall_the_guard():
    started = time.monotonic()
    assert egress.denied_by(["git push origin main"], "git push origin main" + " " * 200_000)
    assert time.monotonic() - started < 2  # tried from every blank, this took minutes


@pytest.mark.parametrize("scope", ["", "installation", "pack"])
def test_a_save_in_a_process_pointed_elsewhere_loses_none_of_its_own_fields(bound, monkeypatch, scope):
    pack = load(paths.pack_path())
    monkeypatch.setenv("COCKPIT_ROOT", str(bound))
    settings.save(pack, {"worktree_gc": {"days": 9}, **({"scope": "pack"} if scope == "pack" else {})})
    if scope != "pack":
        settings.save(pack, {"budget": {"monthly_usd": 50}, **({"scope": scope} if scope else {})})
    kept = settings.load(pack)
    assert kept["worktree_gc"]["days"] == 9
    assert scope == "pack" or kept["budget"]["monthly_usd"] == 50


def test_a_hold_saved_in_a_process_pointed_elsewhere_keeps_what_it_parked(bound, monkeypatch):
    monkeypatch.setenv("COCKPIT_ROOT", str(bound))
    hold = {"until": time.time() + 600, "last": time.time(), "note": "why"}
    quota._save(quota.HOLDS_FILE, {"holds": {"p": hold}, "cleared": {}, "parked": ["c1", "c2"]})
    kept = quota._load(quota.HOLDS_FILE)
    assert kept["parked"] == ["c1", "c2"] and kept["holds"]["p"]["note"] == "why"
