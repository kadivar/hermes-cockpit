# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Settings has a box per plugin and pack. A box ticked turns the plugin on, with the settings the plugin brings when the
pack gives none; a box cleared takes its page, modes and rows away and leaves the cards that run readable; a box nobody
touched changes nothing."""

import json
import os

import pytest
import yaml

from cockpitlib import doctor, inbox, owners, paths, plugin_api, plugin_switch
from cockpitlib.errors import CockpitError, PackError
from cockpitlib.intents import check_ticket
from cockpitlib.pack import load, plugin_block, ticket_keys
from cockpitlib.registry import card_kinds, kickoff_modes, mode_skills, plugin_pages
from tests.support.both_packs import _client

COMPLETE = """
def validate(block, pack_dir):
    if block.get("days") == 0:
        raise ValueError("days is 1 or more")
    return {"days": 7, **block}


def complete(block, pack, pack_dir):
    if block:
        return block
    if pack["name"] in block_list():
        raise ValueError("it needs a repo with a harbour")
    return {
        "repos": sorted(repo["name"] for repo in pack["repos"]["repos"]),
        "ticket_keys": "^RUN-[0-9]+$",
        "page": {"label": "Tides", "path": "/tides"},
        "card_kinds": {"tide": {"title": "{ticket}: tide", "role": "worker", "skills_of": "review"}},
        "kickoff_modes": {"tide": {"lane_kind": "worker", "label": "Tide"}},
    }


def block_list():
    return ()
"""
PLAIN = "def validate(block, pack_dir):\n    return block\n"


def _install(name: str, code: str) -> str:
    folder = os.path.join(paths.hermes_home(), "plugins", name)
    os.makedirs(folder, exist_ok=True)
    for file, text in (("plugin.yaml", f"name: {name}\n"), ("cockpit_pack.py", code)):
        with open(os.path.join(folder, file), "w", encoding="utf-8") as handle:
            handle.write(text)
    return folder


def _pack(name: str) -> dict:
    with paths.use_pack(name):
        return load(paths.pack_path())


def _set(name: str, plugin: str, on) -> dict:
    with paths.use_pack(name):
        return plugin_switch.switch(plugin, on)


def _give(entry: dict, plugin: str, block) -> None:
    with open(entry["pack"], encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    data["plugins"] = {**(data.get("plugins") or {}), plugin: block}
    with open(entry["pack"], "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False)


def _box(plugin: str, pack: str) -> dict:
    return next(row for row in plugin_switch.matrix()["plugins"] if row["plugin"] == plugin)["packs"][pack]


def test_a_ticked_box_turns_a_plugin_on_for_that_pack_alone_and_without_a_restart(two_packs):
    _install("tides", COMPLETE)
    assert "tides" not in (_pack("bravo").get("plugins") or {}) and _box("tides", "bravo")["can"]
    _set("bravo", "tides", True)
    pack = _pack("bravo")
    assert plugin_block(pack, "tides")["repos"] == sorted(repo["name"] for repo in pack["repos"]["repos"])
    assert plugin_block(pack, "tides")["days"] == 7, "the plugin's own check saw the block it brought"
    assert {"plugin": "tides", "label": "Tides", "path": "/tides"} in plugin_pages(pack)
    assert "tide" in kickoff_modes(pack) and "tides" not in (_pack("acme").get("plugins") or {})
    box = _box("tides", "bravo")
    assert box["on"] and box["chosen"] is True and _box("tides", "acme")["chosen"] is None


def test_a_box_nobody_touched_follows_the_pack_file(two_packs):
    _install("tides", COMPLETE)
    _give(two_packs["acme"], "tides", {"days": 3})
    assert plugin_block(_pack("acme"), "tides") == {"days": 3}
    assert _box("tides", "acme")["on"] and not _box("tides", "bravo")["on"]
    _set("acme", "tides", False)
    _set("acme", "tides", None)
    assert plugin_block(_pack("acme"), "tides") == {"days": 3} and _box("tides", "acme")["chosen"] is None


def test_a_cleared_box_leaves_only_what_running_cards_are_read_by(two_packs):
    _install("tides", COMPLETE)
    _set("bravo", "tides", True)
    with paths.use_pack("bravo"):
        plugin_api.inbox_row("tides", {"id": "one", "what": "a tide"})
        assert [row["id"] for row in inbox.rows(_pack("bravo"))] == ["one"]
    _set("bravo", "tides", False)
    pack = _pack("bravo")
    assert plugin_block(pack, "tides").get("days") is None and "tide" not in kickoff_modes(pack)
    assert all(page["plugin"] != "tides" for page in plugin_pages(pack))
    assert card_kinds(pack)["tide"]["owner"] == "tides"
    assert check_ticket("RUN-4", ticket_keys(pack)) == "RUN-4"
    with paths.use_pack("bravo"):
        assert inbox.rows(pack) == []


def test_a_plugin_that_cannot_run_somewhere_says_why_and_stays_off(two_packs):
    _install("tides", COMPLETE.replace("return ()", "return ('bravo',)"))
    _install("bare", PLAIN)
    assert _box("tides", "bravo")["why"] == "it needs a repo with a harbour" and _box("tides", "acme")["can"]
    assert _box("bare", "acme")["why"] == plugin_switch.NO_BLOCK
    for plugin in ("tides", "bare"):
        with pytest.raises(CockpitError, match=f"{plugin} cannot run for bravo"):
            _set("bravo", plugin, True)
        assert _box(plugin, "bravo")["chosen"] is None, "a choice that cannot hold is not kept"


def test_a_ticked_plugin_that_breaks_later_never_stops_its_pack_from_loading(two_packs):
    folder = _install("tides", COMPLETE)
    _set("bravo", "tides", True)
    with open(os.path.join(folder, "cockpit_pack.py"), "w", encoding="utf-8") as handle:
        handle.write(COMPLETE.replace("return ()", "return ('bravo',)"))
    with open(two_packs["bravo"]["pack"], "a", encoding="utf-8") as handle:
        handle.write("\n")
    pack = _pack("bravo")
    assert pack["_plugins_refused"] == {"tides": "it needs a repo with a harbour"}
    with paths.use_pack("bravo"):
        said = [found["message"] for found in doctor.findings(pack) if found["id"] == "plugin.cannot-run"]
    assert said == ["plugin tides is ticked in Settings and cannot run: it needs a repo with a harbour"]


def test_a_block_the_pack_wrote_is_still_refused_as_a_pack_error_until_the_box_is_cleared(two_packs):
    _install("tides", COMPLETE)
    _give(two_packs["acme"], "tides", {"days": 0})
    with pytest.raises(PackError, match="plugins.tides: days is 1 or more"):
        _pack("acme")
    assert plugin_switch.matrix()["unread"]["acme"].endswith("days is 1 or more")
    _set("acme", "tides", False)
    assert plugin_block(_pack("acme"), "tides") == {}


def test_a_box_is_cleared_for_a_plugin_that_cannot_run_or_is_not_installed(two_packs):
    _install("tides", COMPLETE.replace("return ()", "return ('acme',)"))
    kinds = {"ebb": {"title": "{ticket}: ebb"}}
    _give(two_packs["acme"], "tides", {"card_kinds": kinds, "days": 3})
    _give(two_packs["bravo"], "gone", {"card_kinds": kinds, "days": 3})
    for pack, plugin in (("acme", "tides"), ("bravo", "gone")):
        _set(pack, plugin, False)
        assert "ebb" in card_kinds(_pack(pack)) and plugin_block(_pack(pack), plugin) == {}


def test_a_box_does_not_take_when_the_pack_itself_does_not_load(two_packs):
    _install("tides", COMPLETE)
    with open(two_packs["bravo"]["pack"], "a", encoding="utf-8") as handle:
        handle.write("\nno_such_key: 1\n")
    with pytest.raises(CockpitError, match="tides cannot run for bravo: .*no_such_key"):
        _set("bravo", "tides", True)


def test_a_card_kind_borrows_the_packs_own_skills(two_packs):
    _install("tides", COMPLETE)
    _set("bravo", "tides", True)
    pack = _pack("bravo")
    assert mode_skills(pack, "tide") == pack["skills"]["kickoff"]["review"] != []
    assert mode_skills(pack, "intake") == pack["skills"]["kickoff"]["intake"]
    assert mode_skills(pack, "no-such-mode") == []


@pytest.mark.parametrize("pattern", ["RUN-[0-9]+", "^.*$", "^(RUN$", 4])
def test_a_plugins_ticket_keys_are_held_to_a_whole_key(two_packs, pattern):
    _install("tides", PLAIN)
    _give(two_packs["acme"], "tides", {"ticket_keys": pattern})
    with pytest.raises(PackError, match="plugins.tides.ticket_keys"):
        _pack("acme")


def test_the_matrix_and_its_boxes_over_the_routes(two_packs):
    _install("tides", COMPLETE)
    client = _client()
    with paths.use_pack("bravo"):
        owners.own("tides", ["ABC-1"])
    assert client.post("/plugin-switch", json={"pack": "bravo", "plugin": "tides", "on": True}).status_code == 200
    shown = client.get("/plugin-switches").json()
    row = next(row for row in shown["plugins"] if row["plugin"] == "tides")
    assert shown["packs"] == ["acme", "bravo"] and row["packs"]["bravo"]["tickets"] == ["ABC-1"]
    assert row["packs"]["bravo"]["on"] and not row["packs"]["acme"]["on"]
    for body in ({"plugin": "cockpit", "on": True}, {"plugin": "tides", "on": "yes"}, {"plugin": 4, "on": True}):
        assert client.post("/plugin-switch", json={"pack": "bravo", **body}).status_code == 409


def test_one_pack_has_the_same_switch(env):
    _install("tides", COMPLETE)
    client = _client()
    assert client.post("/plugin-switch", json={"plugin": "tides", "on": True}).json()["ok"]
    pack = load(paths.pack_path())
    assert "tides" in pack["plugins"]
    with open(plugin_switch._record_path(), encoding="utf-8") as handle:
        assert json.load(handle)["plugins"] == {"tides": True}
