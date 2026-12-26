# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit pack remove` takes one pack out of the binding and changes nothing of the others: their worktree and volumes
folders stay where they are, the machine's totals and budget stay in force, and a broken pack file stops only itself."""

import json
import os
import time

import pytest
import yaml

from cockpitlib import cleanup, pack_binding, paths, self_update, settings
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from cockpitlib.store import write_json
from tests.support.two_packs import bind

LATER = 90 * 86400


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _places(name: str) -> tuple:
    return paths.wt(name), paths.volumes(name)


def _one_root(two_packs) -> None:
    """Both packs with acme's root, so each has its folders under the pack's name."""
    two_packs["bravo"]["root"] = two_packs["acme"]["root"]
    bind(two_packs)


def _checkout(folder: str) -> str:
    """A folder that reads as a git checkout with a file nobody committed."""
    os.makedirs(os.path.join(folder, ".git"))
    with open(os.path.join(folder, "work.txt"), "w", encoding="utf-8") as handle:
        handle.write("not committed\n")
    return os.path.join(folder, "work.txt")


def test_the_one_entry_left_without_a_pack_file_finds_it_in_its_workspace(env, monkeypatch):
    for variable in paths.OVERRIDES:
        monkeypatch.delenv(variable, raising=False)
    bind({"acme": {"workspace": str(env["workspace"]), "root": str(env["root"])}})
    assert paths.pack_path() == os.path.join(str(env["workspace"]), "cockpit-pack", "pack.yaml")


def test_removing_a_pack_moves_no_folder_of_the_one_left(two_packs):
    _one_root(two_packs)
    before = _places("acme")
    theirs = _places("bravo")
    assert before[0] == os.path.join(two_packs["acme"]["root"], "wt", "acme")
    assert main(["pack", "remove", "bravo", "--write"]) == 0
    assert _places("acme") == before
    entries, wrong = pack_binding.plan_add(
        "bravo", two_packs["bravo"]["workspace"], two_packs["bravo"]["pack"], two_packs["acme"]["root"]
    )
    assert wrong == []
    with paths.with_table(entries):
        assert _places("acme") == before and _places("bravo") == theirs


def test_the_worktree_pass_keeps_a_folder_with_a_checkout_deeper_down(env):
    pack = load(os.environ["COCKPIT_PACK"])
    work = _checkout(os.path.join(paths.wt(), "acme", "ABC-1", "api"))
    nested = _checkout(os.path.join(paths.wt(), "ABC-2", "group", "name"))
    result = cleanup.gc(pack, 1, now=time.time() + LATER)
    assert os.path.isfile(work) and os.path.isfile(nested)
    assert result["removed"] == []
    assert all("checkout" in row["why"] for row in result["kept"])


@pytest.mark.parametrize("pinned", [True, False], ids=["a named folder", "a root elsewhere"])
def test_a_rollback_is_refused_while_an_older_cockpit_would_look_elsewhere(two_packs, tmp_path, monkeypatch, pinned):
    for variable in paths.OVERRIDES:
        monkeypatch.delenv(variable, raising=False)
    if pinned:
        _one_root(two_packs)
        assert main(["pack", "remove", "bravo", "--write"]) == 0
    else:
        bind({"acme": two_packs["acme"]})
    there = paths.wt("acme")
    _checkout(os.path.join(there, "ABC-1", "api"))
    usual = os.path.join(os.path.dirname(two_packs["acme"]["workspace"]), "wt")
    assert there != usual
    with pytest.raises(CockpitError, match="reads no `wt`") as refused:
        self_update._older_binding(str(tmp_path), "HEAD")
    assert f"would look in {usual}: move what is in {there} there" in str(refused.value)


def test_the_machines_totals_and_budget_stay_after_a_pack_is_removed(two_packs):
    with paths.use_pack("acme"):
        record = os.path.join(paths.watch_dir(), "settings.json")
        os.makedirs(os.path.dirname(record), exist_ok=True)
        write_json(record, {"budget": {"monthly_usd": 500, "plan_window_max_pct": 90}})
        settings.save(
            _pack("acme"), {"scope": "installation", "budget": {"monthly_usd": 50, "plan_window_max_pct": 90}}
        )
        settings.save(_pack("acme"), {"scope": "pack", "worktree_gc": {"enabled": True, "days": 9}})
    os.utime(record, (time.time() + 60, time.time() + 60))
    assert main(["pack", "remove", "bravo", "--write"]) == 0
    assert settings.load(load(paths.pack_path()))["budget"]["monthly_usd"] == 50
    assert settings.load(load(paths.pack_path()))["worktree_gc"]["days"] == 9


def _break(entry: dict) -> None:
    with open(entry["pack"], "w", encoding="utf-8") as handle:
        handle.write("name: [\n")


def test_a_broken_pack_file_stops_no_record_of_another_pack_and_can_be_removed(two_packs, capsys):
    _break(two_packs["bravo"])
    path = os.path.join(paths.outbox("acme"), "ABC-1", "001-tracker-comment.json")
    os.makedirs(os.path.dirname(path))
    write_json(path, {"id": "ABC-1/001-tracker-comment", "status": "published"})
    with open(path, encoding="utf-8") as handle:
        assert json.load(handle)["pack"] == "acme"
    assert main(["pack", "remove", "bravo", "--write"]) == 0
    assert "could not be checked" in capsys.readouterr().err
    assert paths.packs() == ["acme"]


def test_a_broken_pack_file_stops_no_write_of_a_file_that_is_no_record(env, monkeypatch, tmp_path):
    broken = str(tmp_path / "broken.yaml")
    _break({"pack": broken})
    monkeypatch.delenv("COCKPIT_PACK")
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        yaml.safe_dump({"workspace": str(env["workspace"]), "pack": broken}, handle)
    write_json(str(tmp_path / "other.json"), {"a": 1})


def test_the_root_home_is_cleared_while_two_packs_stay(two_packs):
    from cockpitlib.setup import pack_removed

    pack_removed(None)
    with open(os.path.join(paths.hermes_home(), "SOUL.md"), encoding="utf-8") as handle:
        assert handle.read().strip()


def _open_intent(name: str) -> None:
    path = os.path.join(paths.outbox(name), "ABC-1", "001-tracker-comment.json")
    os.makedirs(os.path.dirname(path))
    write_json(path, {"id": "ABC-1/001-tracker-comment", "status": "pending"})


def test_a_pack_that_parses_and_does_not_load_keeps_its_open_intents(two_packs, capsys):
    _open_intent("bravo")
    with open(two_packs["bravo"]["pack"], encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    data["seats"]["slots"] = "many"
    with open(two_packs["bravo"]["pack"], "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle)
    assert main(["pack", "remove", "bravo", "--write"]) != 0
    assert "open intents" in capsys.readouterr().err
    assert paths.packs() == ["acme", "bravo"]


def test_nothing_is_unbound_while_the_pack_that_would_stay_cannot_be_read(two_packs, capsys):
    _break(two_packs["acme"])
    assert main(["pack", "remove", "bravo", "--write"]) != 0
    assert "nothing is unbound: acme stays" in capsys.readouterr().err
    assert paths.packs() == ["acme", "bravo"]


@pytest.mark.parametrize("kind", ["wt", "volumes"])
def test_a_second_pack_joins_no_root_whose_folder_is_in_use(two_packs, kind):
    bind({"acme": two_packs["acme"]})
    place = getattr(paths, kind)("acme")
    os.makedirs(os.path.join(place, "ABC-1"))
    root = two_packs["acme"]["root"]
    _entries, wrong = pack_binding.plan_add("bravo", two_packs["bravo"]["workspace"], two_packs["bravo"]["pack"], root)
    assert any(f"would move its {kind} folder from {place}" in line for line in wrong)
    assert getattr(paths, kind)("acme") == place


@pytest.mark.parametrize("kind", ["wt", "volumes"])
def test_a_third_pack_on_a_shared_root_moves_no_folder(two_packs, tmp_path, kind):
    _one_root(two_packs)
    before = {name: getattr(paths, kind)(name) for name in two_packs}
    for place in before.values():
        os.makedirs(os.path.join(place, "ABC-1"))
    third = pack_binding.entry_for(str(tmp_path / "third"), two_packs["bravo"]["pack"], two_packs["acme"]["root"])
    entries = {**pack_binding.table(), "third": third}
    assert pack_binding._moved(entries, "third") == []
    with paths.with_table(entries):
        assert {name: getattr(paths, kind)(name) for name in before} == before
