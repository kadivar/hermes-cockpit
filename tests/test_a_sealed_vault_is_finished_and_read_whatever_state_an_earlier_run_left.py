# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A vault keeps working whatever an earlier run left behind: a move to the pack's key that stopped before it named its
recipient is finished by the next run (the key wrapped, the old probe gone, a copy sealed the way the vault is), a
removed record and a file with nothing in it are never read as logins, and the login list reads the records when no
index was written."""

import json
import os

import pytest

from cockpitlib import key_seal, vault, vault_key
from cockpitlib.pack import load
from cockpitlib.vault_book import VaultBook
from tests.support.agent_credentials import Switch, copied
from tests.support.both_packs import PACKS
from tests.test_vault import seal_ephemeral

ORIGIN = "https://mail.example.test"
OTHER = "https://files.example.test"


@pytest.fixture
def book(env, monkeypatch):
    seal_ephemeral(monkeypatch, str(env["home"]))
    return VaultBook(pack=load(os.environ["COCKPIT_PACK"]))


@pytest.fixture(params=PACKS)
def keyed(env, request, tmp_path, monkeypatch):
    """A GPG-sealed vault with a login, on a pack that names a vault key, unlocked, at a terminal."""
    switch = Switch(tmp_path / "machine")
    path = copied(request.param, tmp_path, switch.block())
    monkeypatch.setenv("COCKPIT_PACK", path)
    switch.unlock()
    seal_ephemeral(monkeypatch, str(env["home"]))
    VaultBook(pack=load(path)).save(
        "human", {"kind": "login", "origin": ORIGIN, "email": "me@example.test", "secret": "pw-first-1"}
    )
    with open(os.path.join(vault.vault_dir(), "vault.key"), "wb") as handle:
        handle.write(b"hermes-vault-key-bytes")
    monkeypatch.setattr(vault_key, "at_terminal", lambda: True)
    return load(path)


def test_a_move_to_the_packs_key_that_stopped_before_naming_its_recipient_is_finished_by_the_next_run(keyed):
    vault.rekey_to_key(keyed)
    target = vault.sealed_to()
    assert key_seal.is_key(target)
    newest = os.path.join(vault._backup_root(), vault._backups()[-1])
    assert open(os.path.join(newest, "recipient"), encoding="utf-8").read().strip() == target
    # what a run that stopped after sealing every file leaves: no recipient named, an older copy without its recipient
    # file, a newer Hermes key than the wrapped one, and the public key's old unlock probe
    os.remove(vault._recipient_path())
    os.remove(os.path.join(newest, "recipient"))
    assert vault._backup_recipient(os.path.basename(newest)) == ""
    os.utime(os.path.join(vault.vault_dir(), "vault.key"))
    probe = os.path.join(vault.vault_dir(), "probe.gpg")
    open(probe, "wb").write(b"old probe")
    copies = len(vault._backups())
    assert vault.key_needs_wrap()
    assert vault.rekey_to_key(keyed) != "vault already sealed with this key"
    assert vault.sealed_to() == target
    assert not os.path.exists(probe)
    assert key_seal.sealed_file(vault._wrapped_key()) and not vault.key_needs_wrap()
    assert len(vault._backups()) == copies + 1  # a copy sealed the way the vault now is
    assert vault._backup_recipient(vault._backups()[-1]) == target


def test_a_removed_record_and_an_empty_file_are_never_read_as_a_login(book):
    from cockpitlib.vault_book import Scope

    kept = book.save("human", {"kind": "login", "origin": ORIGIN, "email": "me@example.test", "secret": "pw-kept-1"})
    gone = book.save("human", {"kind": "login", "origin": OTHER, "email": "me@example.test", "secret": "pw-gone-1"})
    book.create_vault("ops")
    assert vault._custom_scopes()  # a vault of the human's own: the logins are read from the built-in ones only
    book.scope("human").remove(gone["id"])
    assert vault._previous(OTHER, "me@example.test") is None
    assert vault._previous(ORIGIN, "me@example.test")["secret"] == "pw-kept-1"
    assert kept["id"] != gone["id"]
    ops = Scope("ops", book.sealer)
    os.makedirs(ops.folder, mode=0o700, exist_ok=True)
    book.sealer.seal(b"null", os.path.join(ops.folder, "0000.gpg"))
    book.sealer.seal(
        json.dumps({"origin": OTHER, "email": "me@example.test", "secret": "pw-ops-1"}).encode(),
        os.path.join(ops.folder, "0001.gpg"),
    )
    assert vault._previous(OTHER, "me@example.test", "ops")["secret"] == "pw-ops-1"
    assert vault._previous("https://nothing.example.test", "me@example.test", "ops") is None


def test_the_login_list_is_read_from_the_records_when_its_index_is_lost(book):
    book.save("lane", {"kind": "login", "origin": ORIGIN, "email": "me@example.test", "secret": "pw-one-1"})
    book.save("lane", {"kind": "key", "title": "CI token", "secret": "tok-abcdef-9"})
    assert vault.login_metadata()[0]["origin"] == ORIGIN  # the index a lane login writes
    os.remove(vault._index_path())  # lost: the list is read from the records themselves
    assert vault.login_metadata() == [{"origin": ORIGIN, "email": "me@example.test", "two_factor": False, "lane": ""}]
