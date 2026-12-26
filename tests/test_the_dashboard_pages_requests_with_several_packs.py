# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the dashboard page asks and reads once two packs are bound. Its own test answers these from a stand-in, so the
names it relies on are held here against the routes."""

from cockpitlib import paths
from tests.support.both_packs import _client

ADDED = ("packs", "default_pack", "pack_errors")


def test_the_screen_is_joined_without_a_pack_and_one_packs_with_it(two_packs):
    client = _client()
    joined = client.get("/screen")
    assert joined.status_code == 200, joined.text
    assert joined.json()["packs"] == ["acme", "bravo"] and joined.json()["default_pack"] == "acme"
    assert joined.json()["pack_errors"] == {}
    own = client.get("/screen", params={"pack": "bravo"})
    assert own.status_code == 200 and not set(ADDED) & set(own.json())
    for key in ("board_cards", "platform", "usage", "settings", "capacity", "chat"):
        assert key in own.json()


def test_the_settings_and_the_default_pack_are_read_and_saved_as_the_page_sends_them(two_packs):
    client = _client()
    shown = client.get("/settings", params={"pack": "acme"}).json()
    assert shown["installation"]["packs"] == ["acme", "bravo"] and shown["installation"]["default_pack"] == "acme"
    assert shown["pack_settings"]["name"] == "acme" and shown["pack_settings"]["seats_max"] == {}
    body = {"scope": "installation", "default_pack": "bravo"}
    saved = client.post("/settings", params={"pack": "acme"}, json=body)
    assert saved.status_code == 200, saved.text
    assert paths.default_pack() == "bravo"
    assert client.get("/settings", params={"pack": "acme"}).json()["settings"] == shown["settings"]


def test_the_forms_pack_says_its_kickoff_modes(two_packs):
    answer = _client().get("/kickoff-modes", params={"pack": "bravo"})
    assert answer.status_code == 200 and all({"mode", "owner"} <= set(row) for row in answer.json()["modes"])
