# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every environment a pack lists is a place a test can run: the kickoff offers it, the card names it, and the pages
that show a remote environment's addresses take that environment's, not the first one's."""

import os
import shutil

import pytest
import yaml

from cockpitlib.pack import load
from tests.support.both_packs import PACKS, _client

EXTRA = "qa"
ORIGINS = {"app": "https://app.qa.example.test", "portal": "https://portal.qa.example.test"}


def _three(pack_file, tmp_path) -> str:
    """A copy of the fixture pack with one slot environment and two without, the second of them added here."""
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    data = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    slot = next(item for item in data["environments"] if item.get("slot"))
    remote = next(item for item in data["environments"] if not item.get("slot"))
    data["environments"] = [slot, remote, {"name": EXTRA, "slot": False, "origins": ORIGINS}]
    data["capacity"] = {**(data.get("capacity") or {}), "test_needs_slot": False}
    (copied / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return str(copied / "pack.yaml")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_third_environment_is_a_kickoff_tab_and_its_card_names_it_and_needs_no_slot(
    env, pack_file, monkeypatch, tmp_path
):
    from cockpitlib.environments import named_in, of_ticket, remote
    from cockpitlib.housekeeping import _no_slot
    from cockpitlib.kanban import board_cards
    from cockpitlib.plan import init

    path = _three(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    client = _client()
    shown = client.get("/capacity").json()["environments"]
    assert [(item["name"], item["slot"]) for item in shown] == [
        (pack["environments"][0]["name"], True),
        (pack["environments"][1]["name"], False),
        (EXTRA, False),
    ]
    ticket = f"{pack['tracker']['project']}-81"
    init(ticket, "plan", "go")
    started = client.post("/kickoff", json={"ticket": ticket, "mode": "test", "env": EXTRA})
    assert started.status_code == 200, started.text
    card = next(card for card in board_cards(pack["board"]) if card["id"] == started.json()["card_id"])
    assert f"Environment: {EXTRA} (no slot)" in card["body"]
    assert all(f"Origin {key}: {value}" in card["body"] for key, value in ORIGINS.items())
    assert named_in(card["body"]) == EXTRA and _no_slot(card["title"], card["body"])
    assert of_ticket(pack, ticket) == EXTRA
    # the pages of that ticket show its environment's addresses; the first environment without a slot stays the default
    assert remote(pack, EXTRA)["origins"] == ORIGINS and remote(pack)["name"] == pack["environments"][1]["name"]
    assert remote(pack, "moon")["name"] == pack["environments"][1]["name"]
    board = {row["id"]: row for row in client.get("/board").json()["cards"]}
    assert board[started.json()["card_id"]]["environment"] == EXTRA
    demo = client.get("/demo", params={"ticket": ticket}).json()
    assert (demo["env"], demo["remote"], demo["origins"]) == (EXTRA, True, ORIGINS)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_without_environments_still_tests_on_staging_with_its_staging_file(
    env, pack_file, monkeypatch, tmp_path
):
    from cockpitlib.environments import remote

    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    data = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    data.pop("environments")
    (copied / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    pack = load(str(copied / "pack.yaml"))
    staging = yaml.safe_load((copied / "staging.yaml").read_text(encoding="utf-8"))["origins"]
    assert remote(pack) == {"name": "staging", "origins": staging, "slot": False}
    demo = _client().get("/demo").json()
    assert (demo["env"], demo["remote"], demo["origins"]) == ("staging", True, staging)
