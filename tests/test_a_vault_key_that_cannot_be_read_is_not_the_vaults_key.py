# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The vault page never calls a key quiet that it could not read: a vault sealed with the pack's key whose command
fails, or gives another key, needs a key from elsewhere and opens nothing; gpg-agent's cache times that are not
numbers leave the defaults."""

import os
import subprocess

import pytest

from cockpitlib import vault, vault_key
from cockpitlib.pack import load
from cockpitlib.vault_book import VaultBook
from cockpitlib.vault_key import VaultKey
from tests.support.agent_credentials import Switch, copied, program
from tests.support.both_packs import PACKS
from tests.test_vault import seal_ephemeral


@pytest.fixture(params=PACKS)
def keyed(env, request, tmp_path, monkeypatch):
    """A vault sealed with the pack's key, unlocked, and the stand-in program that gives that key."""
    switch = Switch(tmp_path / "machine")
    path = copied(request.param, tmp_path, switch.block())
    monkeypatch.setenv("COCKPIT_PACK", path)
    switch.unlock()
    seal_ephemeral(monkeypatch, str(env["home"]))
    book = VaultBook(pack=load(path))
    book.save("human", {"kind": "note", "title": "Wifi", "secret": "hunter2-wifi"})
    monkeypatch.setattr(vault_key, "at_terminal", lambda: True)
    vault.rekey_to_key(load(path))
    return switch, book


def test_a_key_command_that_fails_leaves_the_vault_needing_a_key_from_elsewhere(keyed):
    switch, book = keyed
    assert book.state()["key"]["quiet"] is True
    program(os.path.dirname(switch.vault_key), os.path.basename(switch.vault_key), "echo broken >&2; exit 1")
    state = book.state()
    assert state["key"]["secret"] == "key" and state["key"]["quiet"] is False
    assert state["key"]["needs"] == "elsewhere"
    assert state["locked"]


def test_another_key_than_the_one_the_vault_is_sealed_with_is_no_key_for_it(keyed):
    switch, book = keyed
    with open(switch.key, "w", encoding="utf-8") as handle:
        handle.write("another-key-" + "z" * 30 + "\n")
    state = book.state()
    assert state["key"]["quiet"] is False and state["key"]["needs"] == "elsewhere"


def test_cache_times_that_are_not_numbers_leave_the_defaults():
    def runner(args, data=b"", timeout=20):
        assert args[0] == "gpgconf"
        listing = (
            b"default-cache-ttl:24:0:x:3:3:N:soon::later\n"
            b"max-cache-ttl:24:2:x:3:3:N:7200::\n"
            b"default-cache-ttl-ssh:24:0:x:3:3:N:30::\n"
        )
        return subprocess.CompletedProcess(args, 0, listing, b"")

    assert VaultKey(runner).ttl() == {"idle": 600, "max": 7200}
