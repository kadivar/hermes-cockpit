# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs, `cockpit doctor` also says what two of them may not share, a seat that names no pack, a main
profile without a pack's root soul, and a seat left behind by a removed pack. With one pack it says none of it."""

import os

import yaml

from cockpitlib import doctor, paths, setup
from cockpitlib.pack import load


def _found(check: str) -> list:
    return [(line, subject) for found, line, subject in doctor._several_pack_problems() if found == check]


def _profile(name: str, env: str, plugin: bool = True) -> None:
    folder = os.path.join(paths.hermes_home(), "profiles", name)
    os.makedirs(os.path.join(folder, "plugins", "cockpit") if plugin else folder, exist_ok=True)
    with open(os.path.join(folder, ".env"), "w", encoding="utf-8") as handle:
        handle.write(env)


def test_two_packs_on_one_board_are_a_clash(two_packs):
    assert _found("packs.clash") == []
    with open(two_packs["bravo"]["pack"], encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    data["board"] = load(two_packs["acme"]["pack"])["board"]
    with open(two_packs["bravo"]["pack"], "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle)
    assert any("board" in line for line, _ in _found("packs.clash"))


def test_a_seat_that_names_no_pack_is_said(two_packs):
    _profile("worker-1_acme", "COCKPIT_LANE=worker-1\nCOCKPIT_PACK_NAME=acme\n")
    _profile("intake_bravo", "COCKPIT_LANE=intake\n")
    assert _found("seat.env-pack") == [("intake_bravo env lacks COCKPIT_PACK_NAME", "intake_bravo")]


def test_a_seat_of_a_removed_pack_is_said_and_kept(two_packs):
    _profile("worker-1_gone", "")
    _profile("my_helper", "", plugin=False)  # a person's own profile with an underscore
    _profile("worker-1_acme", "")
    assert _found("seat.of-removed-pack") == [("worker-1_gone is a seat of a pack that is not bound", "worker-1_gone")]
    assert os.path.isdir(os.path.join(paths.hermes_home(), "profiles", "worker-1_gone"))


def test_the_main_profile_lacking_a_packs_root_soul_is_said(two_packs, tmp_path):
    soul = tmp_path / "soul.md"
    soul.write_text("Look after the shop.\n", encoding="utf-8")
    with open(two_packs["bravo"]["pack"], encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    data.setdefault("seat_config", {}).setdefault("root", {})["soul"] = str(soul)
    with open(two_packs["bravo"]["pack"], "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle)
    with paths.use_pack("acme"):
        acme = load(paths.pack_path())
    assert "bravo" in [name for _, name in _found("packs.soul")]
    with paths.use_pack("acme"):
        setup._root_soul(acme)
    assert _found("packs.soul") == []


def test_with_one_pack_none_of_it_is_said(env):
    _profile("worker-1", "COCKPIT_LANE=worker-1\n")
    assert not [check for check, _, _ in doctor._several_pack_problems() if check.startswith(("packs.", "seat."))]
