# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The vault sealed with the key `agent_credentials.vault_key` gives, in place of a public key: `cockpit vault rekey
--to-keyring-key` moves it once, the records keep their names and values, a locked key opens nothing, and nothing
seals it back by itself. The cipher is Hermes's (hermes_bridge/seal.py); tests run it with a stand-in package."""

import os
import pathlib
import shutil

import pytest

from cockpitlib import hermes_runtime, key_seal, vault, vault_key
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from cockpitlib.vault_book import VaultBook
from cockpitlib.vault_key import VaultLocked
from tests.support.agent_credentials import Switch, copied
from tests.support.both_packs import PACKS
from tests.test_vault import seal_ephemeral

ORIGIN = "https://mail.example.test"


@pytest.fixture(params=PACKS)
def sealed(env, request, tmp_path, monkeypatch):
    """A GPG-sealed vault with records, on a pack that names a vault key, unlocked, at a terminal."""
    switch = Switch(tmp_path / "machine")
    path = copied(request.param, tmp_path, switch.block())
    monkeypatch.setenv("COCKPIT_PACK", path)
    switch.unlock()
    seal_ephemeral(monkeypatch, str(env["home"]))
    book = VaultBook(pack=load(path))
    login = book.save("human", {"kind": "login", "origin": ORIGIN, "email": "me@example.test", "secret": "pw-first-1"})
    book.save(
        "human",
        {"id": login["id"], "kind": "login", "origin": ORIGIN, "email": "me@example.test", "secret": "pw-second-2"},
    )
    book.save("human", {"kind": "key", "title": "CI token", "secret": "tok-abcdef-9"})
    with open(os.path.join(vault.vault_dir(), "vault.key"), "wb") as handle:
        handle.write(b"hermes-vault-key-bytes")
    monkeypatch.setattr(vault_key, "at_terminal", lambda: True)
    return switch, book


def files() -> list:
    return vault._sealed_paths()


def heads() -> set:
    return {open(path, "rb").read(len(key_seal.MAGIC)) for path in files()}


def secrets_of(book) -> dict:
    scope = book.scope("human")
    return {row["title"]: scope.load(row).secret for row in scope.rows()}


def test_the_files_are_no_longer_gpg_and_read_back_the_same_without_the_private_key(sealed, monkeypatch, capsys):
    switch, book = sealed
    before, times = secrets_of(book), {path: os.stat(path).st_mtime_ns for path in files()}
    assert main(["vault", "rekey", "--to-keyring-key"]) == 0
    said = capsys.readouterr().out
    assert "vault sealed with the pack's key" in said and "open only with the old private key" in said
    assert heads() == {key_seal.MAGIC}
    assert vault.sealed_to() == key_seal.key_id(b"vault-key-" + b"k" * 30)
    assert {path: os.stat(path).st_mtime_ns for path in times} == times, "a record keeps its date"
    assert not os.path.exists(os.path.join(vault.vault_dir(), "probe.gpg"))
    monkeypatch.setenv("GNUPGHOME", str(switch.folder))  # the old private key is gone from this machine
    assert secrets_of(book) == before
    assert not any(word in open(path, "rb").read() for path in files() for word in (b"pw-second-2", b"tok-abcdef-9"))
    assert vault._previous(ORIGIN, "me@example.test", "human")["secret"] == "pw-second-2"


def test_the_copy_kept_from_before_still_opens_with_the_old_key(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    copies = vault._backup_root()
    stamp = vault._backups()[0]  # the newest is the copy taken after the move
    entries = [
        os.path.join(folder, name)
        for folder, _d, names in os.walk(os.path.join(copies, stamp, "scopes"))
        for name in names
        if name.endswith(".gpg")
    ]
    assert entries and not any(key_seal.sealed_file(path) for path in entries)
    assert b"pw-second-2" in b"".join(vault._decrypt(path) for path in entries)


def test_a_new_record_is_sealed_with_the_key_and_setup_keeps_it_that_way(sealed, monkeypatch):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    book.save("human", {"kind": "note", "title": "Wifi", "secret": "hunter2-wifi"})
    assert heads() == {key_seal.MAGIC} and secrets_of(book)["Wifi"] == "hunter2-wifi"
    assert vault.init_vault() == "vault already sealed with a key"
    assert key_seal.is_key(vault.sealed_to()) and not vault.needs_seal()
    os.utime(os.path.join(vault.vault_dir(), "vault.key"))
    assert vault.needs_seal()
    assert vault.init_vault() == "vault already sealed with a key" and not vault.needs_seal()
    assert key_seal.sealed_file(vault._wrapped_key())
    switch.lock()
    with open(os.path.join(vault.vault_dir(), "vault.key"), "wb") as handle:
        handle.write(b"another-hermes-key")
    os.utime(os.path.join(vault.vault_dir(), "vault.key"), (2_000_000_000, 2_000_000_000))
    assert vault.init_vault().startswith("vault init pending: the agent credentials are locked")


def test_the_command_doctor_names_for_an_unwrapped_key_keeps_the_vault_on_the_key(sealed, capsys):
    from cockpitlib import doctor

    switch, book = sealed
    pack = load(os.environ["COCKPIT_PACK"])
    vault.rekey_to_key(pack)
    os.utime(os.path.join(vault.vault_dir(), "vault.key"), (2_000_000_000, 2_000_000_000))
    [found] = [item for item in doctor.findings(pack) if item["id"].startswith("vault.key-unsealed")]
    assert found["fix"] == "cockpit vault init"
    assert main(found["fix"].split()[1:]) == 0
    assert key_seal.is_key(vault.sealed_to()) and key_seal.sealed_file(vault._wrapped_key())
    capsys.readouterr()


def test_a_second_run_changes_nothing_and_an_interrupted_one_is_finished(sealed, monkeypatch):
    switch, book = sealed
    pack = load(os.environ["COCKPIT_PACK"])
    real, done = vault.write_bytes, []

    def stops_after_one(path, payload, **kwargs):
        if done:
            raise OSError("the machine stopped")
        done.append(path)
        real(path, payload, **kwargs)

    monkeypatch.setattr(vault, "write_bytes", stops_after_one)
    with pytest.raises(OSError):
        vault.rekey_to_key(pack)
    assert len({head == key_seal.MAGIC for head in heads()}) == 2, "one file moved, the rest as they were"
    assert secrets_of(book)["CI token"] == "tok-abcdef-9", "a half-moved vault still reads"
    monkeypatch.setattr(vault, "write_bytes", real)
    assert "files re-sealed" in vault.rekey_to_key(pack)
    assert heads() == {key_seal.MAGIC} and secrets_of(book)["CI token"] == "tok-abcdef-9"
    assert vault.rekey_to_key(pack) == "vault already sealed with this key"


def test_files_that_do_not_read_back_change_nothing(sealed, monkeypatch):
    switch, book = sealed
    before = {path: open(path, "rb").read() for path in files()}
    monkeypatch.setattr(key_seal, "open_many", lambda blobs, material: [None for _ in blobs])
    with pytest.raises(CockpitError, match="do not read back. Nothing was changed"):
        vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    assert {path: open(path, "rb").read() for path in before} == before
    assert not key_seal.is_key(vault.sealed_to())


def test_a_locked_key_opens_and_writes_nothing_and_says_why(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    switch.lock()
    state = book.state()
    assert state["locked"] and state["key"]["secret"] == "key" and state["key"]["needs"] == "locked"
    assert state["reason"] == "the agent credentials are locked: unlock them, then the vault opens"
    with pytest.raises(VaultLocked, match="secrets_locked"):
        book.sealer.check_human()
    with pytest.raises(VaultLocked, match="locked"):
        vault._items()
    with pytest.raises(VaultLocked):
        book.save("human", {"kind": "note", "title": "no", "secret": "nothing-1"})
    assert [row["title"] for row in book.scope("human").rows()], "the list needs no key"


def test_the_vault_pages_unlock_and_lock_belong_to_the_credentials(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    state = book.state()
    assert not state["locked"] and state["reason"] == "" and state["key"]["ttl"] == {}
    book.sealer.check_human()
    with pytest.raises(VaultLocked, match="opens with the agent credentials"):
        book.unlock("a-passphrase")
    assert book.lock().startswith("nothing to lock here")


def test_another_key_is_refused_and_changes_nothing(sealed):
    switch, book = sealed
    pack = load(os.environ["COCKPIT_PACK"])
    vault.rekey_to_key(pack)
    with open(switch.key, "w", encoding="utf-8") as handle:
        handle.write("another-key-" + "z" * 30)
    state = book.state()
    assert state["locked"] and state["key"]["needs"] == "elsewhere"
    with pytest.raises(CockpitError, match="another key"):
        book.save("human", {"kind": "note", "title": "no", "secret": "nothing-1"})
    with pytest.raises(CockpitError, match="does not open this file"):
        vault._items()
    with pytest.raises(CockpitError, match="sealed with another key.*Nothing was changed"):
        vault.rekey_to_key(pack)


def test_a_public_key_named_for_a_key_sealed_vault_is_refused_and_changes_nothing(sealed, capsys):
    switch, book = sealed
    fingerprint = vault.sealed_to()
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    before = {path: open(path, "rb").read() for path in files()}
    with pytest.raises(CockpitError, match="not sealed back to a public key"):
        vault.init_vault(fingerprint)
    assert main(["vault", "init", "--key", fingerprint]) != 0
    assert {path: open(path, "rb").read() for path in files()} == before
    assert key_seal.is_key(vault.sealed_to()) and secrets_of(book)["CI token"] == "tok-abcdef-9"
    capsys.readouterr()


def test_a_backup_and_a_restore_of_a_key_sealed_vault(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    assert vault.backup_vault(100).startswith("vault backup")
    newest = sorted(os.listdir(vault._backup_root()))[-1]
    note = open(os.path.join(vault._backup_root(), newest, "RESTORE.txt"), encoding="utf-8").read()
    assert "agent_credentials.vault_key" in note
    shutil.rmtree(os.path.join(vault.vault_dir(), "scopes"))
    os.remove(os.path.join(vault.vault_dir(), "vault.key"))
    assert vault.restore_vault(newest).startswith("vault restored")
    assert open(os.path.join(vault.vault_dir(), "vault.key"), "rb").read() == b"hermes-vault-key-bytes"
    assert secrets_of(book)["CI token"] == "tok-abcdef-9"


def test_many_records_are_opened_in_one_helper_process(sealed, monkeypatch):
    switch, book = sealed
    for number in range(4):
        book.save("human", {"kind": "note", "title": f"n{number}", "secret": f"value-{number}-x"})
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    calls, real = [], hermes_runtime.run_helper
    monkeypatch.setattr(
        hermes_runtime, "run_helper", lambda name, request: calls.append(len(request["ops"])) or real(name, request)
    )
    assert len(vault.entry_records()) >= 6
    assert len(calls) == 1
    calls.clear()
    book.scope("human").reindex()
    assert len(calls) == 1


def test_a_vault_never_sealed_before_starts_sealed_with_the_key(env, tmp_path, monkeypatch):
    switch = Switch(tmp_path / "machine")
    monkeypatch.setenv("COCKPIT_PACK", copied(PACKS[0], tmp_path, switch.block()))
    switch.unlock()
    monkeypatch.setattr(vault_key, "at_terminal", lambda: True)
    assert "0 files re-sealed" in vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    assert key_seal.is_key(vault.sealed_to()) and vault._items() == []


def test_rekey_is_the_humans_at_a_terminal_and_needs_an_unlocked_key(sealed, monkeypatch, capsys):
    switch, book = sealed
    pack = load(os.environ["COCKPIT_PACK"])
    switch.lock()
    with pytest.raises(VaultLocked, match="secrets_locked"):
        vault.rekey_to_key(pack)
    switch.unlock()
    monkeypatch.setattr(vault_key, "at_terminal", lambda: False)
    with pytest.raises(CockpitError, match="your own terminal"):
        vault.rekey_to_key(pack)
    assert not key_seal.is_key(vault.sealed_to())
    assert main(["vault", "rekey"]) == 2 and main(["vault", "rekey", "--to-keyring-key", "x"]) == 2
    capsys.readouterr()


@pytest.mark.parametrize(
    "body, message",
    [("exit 9", "exit 9"), ("echo short", "gave no key"), (None, "did not start or did not answer")],
)
def test_a_key_command_that_gives_no_key_is_refused(env, tmp_path, monkeypatch, body, message):
    from cockpitlib import agent_credentials
    from tests.support.agent_credentials import program

    command = str(tmp_path / "absent") if body is None else program(tmp_path, "bad-key", body)
    with pytest.raises(CockpitError, match=message):
        agent_credentials.vault_key({"agent_credentials": {"vault_key": [command]}})


def test_a_pack_that_lost_its_vault_key_says_so(sealed, monkeypatch):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    monkeypatch.setenv("COCKPIT_PACK", PACKS[0])
    with pytest.raises(VaultLocked, match="names no agent_credentials.vault_key"):
        vault._items()


# --- backups and restore -------------------------------------------------------------------------------------------


def newest_backup() -> str:
    return vault._backups()[-1]


def test_the_restore_after_a_rekey_brings_back_the_key_sealed_vault(sealed, monkeypatch):
    switch, book = sealed
    pack = load(os.environ["COCKPIT_PACK"])
    vault.rekey_to_key(pack)
    assert vault._backup_recipient(newest_backup()) == vault.sealed_to(), "the newest copy is of the moved vault"
    before, after = vault._backups()
    assert not key_seal.is_key(vault._backup_recipient(before)), "the copy from before is kept"
    monkeypatch.setenv("GNUPGHOME", switch.folder)  # the old private key is gone
    shutil.rmtree(os.path.join(vault.vault_dir(), "scopes"))
    assert vault.restore_vault().startswith("vault restored")
    assert key_seal.is_key(vault.sealed_to()) and secrets_of(book)["CI token"] == "tok-abcdef-9"


def test_an_unnamed_restore_never_puts_back_a_copy_sealed_another_way(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    before, after = vault._backups()
    kept = vault.sealed_to()
    shutil.rmtree(os.path.join(vault._backup_root(), after))
    with pytest.raises(CockpitError, match=f"sealed differently.*name it: cockpit vault restore {before}"):
        vault.restore_vault()
    assert vault.sealed_to() == kept and secrets_of(book)["CI token"] == "tok-abcdef-9", "nothing was restored"
    assert vault.restore_vault(before).startswith("vault restore"), "a named copy is the human's choice"
    assert not key_seal.is_key(vault.sealed_to())


def test_the_refusal_names_the_newest_copy_that_matches(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    before, matching = vault._backups()
    newer = "99990101T000000Z-1"
    shutil.copytree(os.path.join(vault._backup_root(), before), os.path.join(vault._backup_root(), newer))
    with pytest.raises(CockpitError, match=f"The newest sealed as this vault is: cockpit vault restore {matching}\\."):
        vault.restore_vault()


def test_a_run_that_finds_the_vault_moved_still_leaves_a_matching_copy(sealed):
    switch, book = sealed
    pack = load(os.environ["COCKPIT_PACK"])
    vault.rekey_to_key(pack)
    shutil.rmtree(os.path.join(vault._backup_root(), newest_backup()))
    assert vault.rekey_to_key(pack) == "vault already sealed with this key"
    assert vault._backup_recipient(newest_backup()) == vault.sealed_to()
    count = len(vault._backups())
    vault.rekey_to_key(pack)
    assert len(vault._backups()) == count


def test_a_locked_backup_leaves_no_copy_behind(sealed):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    before = sorted(os.listdir(vault._backup_root()))
    switch.lock()
    with pytest.raises(VaultLocked, match="secrets_locked"):
        vault.backup_vault(100)
    assert sorted(os.listdir(vault._backup_root())) == before


def test_a_backup_that_stops_half_way_is_removed_and_an_unfinished_one_is_never_used(sealed, monkeypatch):
    switch, book = sealed
    vault.rekey_to_key(load(os.environ["COCKPIT_PACK"]))
    before = sorted(os.listdir(vault._backup_root()))
    real = vault._back_up_seats

    def stops(fingerprint, dest):
        raise OSError("the disk is full")

    monkeypatch.setattr(vault, "_back_up_seats", stops)
    with pytest.raises(OSError):
        vault.backup_vault(100)
    assert sorted(os.listdir(vault._backup_root())) == before
    monkeypatch.setattr(vault, "_back_up_seats", real)
    leftover = os.path.join(vault._backup_root(), ".99990101T000000Z-1.partial")
    os.makedirs(leftover)  # a process killed while it wrote
    assert vault.restore_vault().startswith("vault restored")
    vault.backup_vault(1)
    assert len(vault._backups()) == 1 and os.path.isdir(leftover)
    with pytest.raises(CockpitError, match="no vault backup"):
        vault.restore_vault(os.path.basename(leftover))


# --- the helper -------------------------------------------------------------------------------------------------------


def test_the_helper_answers_each_file_on_its_own_and_names_no_input(bare):
    material = b"material-of-a-test"
    first, second = key_seal.seal_many([b"alpha-value", b""], material)
    assert first.startswith(key_seal.MAGIC) and b"alpha-value" not in first and first != second
    changed = first[:-1] + bytes([first[-1] ^ 1])
    assert key_seal.open_many([first, changed, b"not sealed", second], material) == [b"alpha-value", None, None, b""]
    assert key_seal.open_many([first], b"another-material-here") == [None]
    assert not key_seal.sealed_file("/nonexistent/file")


def test_a_helper_with_no_cipher_package_or_a_failed_seal_is_a_refusal(monkeypatch):
    monkeypatch.setattr(hermes_runtime, "run_helper", lambda name, request: {"error": "no cryptography package"})
    with pytest.raises(CockpitError, match="vault: no cryptography package"):
        key_seal.open_many([b"x"], b"material-of-a-test")
    monkeypatch.setattr(hermes_runtime, "run_helper", lambda name, request: {"results": [{"error": "ValueError"}]})
    with pytest.raises(CockpitError, match="could not be sealed"):
        key_seal.seal_many([b"x"], b"material-of-a-test")


@pytest.mark.parametrize("fingerprint", ["", "A" * 40])
def test_an_interrupted_rekey_is_never_sealed_back_to_a_public_key(sealed, fingerprint):
    assert main(["vault", "rekey", "--to-keyring-key"]) == 0
    recipient = pathlib.Path(vault._recipient_path())
    recipient.write_text("B" * 40 + "\n")  # as a run stopped before the recipient was written would leave it
    before = {path: pathlib.Path(path).read_bytes() for path in vault._sealed_paths()}
    with pytest.raises(CockpitError, match="finish with"):
        vault.init_vault(fingerprint)
    assert {path: pathlib.Path(path).read_bytes() for path in vault._sealed_paths()} == before


def test_a_locked_restore_overwrites_nothing(sealed):
    switch, _ = sealed
    assert main(["vault", "rekey", "--to-keyring-key"]) == 0
    before = {path: pathlib.Path(path).read_bytes() for path in vault._sealed_paths()}
    pathlib.Path(vault._sealed_paths()[0]).write_bytes(b"changed since the copy")
    switch.lock()
    with pytest.raises(CockpitError):
        vault.restore_vault()
    assert pathlib.Path(vault._sealed_paths()[0]).read_bytes() == b"changed since the copy"
    assert {path: pathlib.Path(path).read_bytes() for path in list(before)[1:]} == {
        p: before[p] for p in list(before)[1:]
    }
