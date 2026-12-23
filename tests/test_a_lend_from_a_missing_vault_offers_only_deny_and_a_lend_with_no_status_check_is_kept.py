# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A request for a privileged login is never lent from a vault that is not there: its Inbox row offers only Deny and
says how to store the login. A lend that is taken back without a way to ask for its card's status is kept, never
returned on a guess."""

import json
import os
import time

import pytest

from cockpitlib import lend
from cockpitlib.pack import load
from cockpitlib.paths import watch_dir
from tests.support.both_packs import PACKS


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_whose_privileged_vault_does_not_exist_stores_no_login_and_the_request_offers_only_deny(
    env, pack_file, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    environment = next(rule["environment"] for rule in lend.rules(pack))
    elsewhere = {**pack, "privileged": {**pack["privileged"], "scope": "never-made"}}

    assert lend._stored(elsewhere) == []
    offer = lend._offer(elsewhere, environment)

    assert offer["options"] == ["Deny"]
    assert f"no privileged login for {environment} in the vault" in offer["unavailable"]
    assert "cockpit vault human-add" in offer["unavailable"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lend_is_kept_when_nobody_can_say_what_became_of_its_card(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    rows = [{"card": "t_abc123", "lane": "tester-1", "item": "login-1", "at": int(time.time()) - 10**6}]
    os.makedirs(watch_dir(), exist_ok=True)
    path = os.path.join(watch_dir(), "admin-lends.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle)

    assert lend.take_back() == []  # an hour past its time, but no status to judge it by: it stays

    with open(path, encoding="utf-8") as handle:
        assert json.load(handle) == rows
