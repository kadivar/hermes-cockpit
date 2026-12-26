# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Once the seats carry their pack's name, each pack's logins are in a folder of its own: the other pack's vault page,
command line and backups do not see them, a copy is asked for by name, and output scrubbing still masks them all."""

import os

import pytest

from cockpitlib import barrier, doctor, paths, seat_names, seat_rename, vault
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from cockpitlib.scrub import scrub
from cockpitlib.vault_book import VaultBook
from tests.support.two_packs import NAMES
from tests.test_vault import seal_ephemeral

ORIGIN, EMAIL, SECRET = "https://mail.example.test", "me@example.test", "pw-of-the-first-pack"


def _book() -> VaultBook:
    return VaultBook(pack=load(paths.pack_path()))


def _keep(secret: str = SECRET) -> None:
    _book().save("human", {"kind": "login", "origin": ORIGIN, "email": EMAIL, "secret": secret})


@pytest.fixture
def apart(two_packs, env, monkeypatch):
    seal_ephemeral(monkeypatch, str(env["home"]))
    seat_names.set_form(True)
    with paths.use_pack("acme"):
        _keep()


def test_a_login_of_one_pack_is_in_no_other_packs_vault(apart):
    with paths.use_pack("acme"):
        assert vault._previous(ORIGIN, EMAIL)["secret"] == SECRET
    with paths.use_pack("bravo"):
        assert vault._previous(ORIGIN, EMAIL) is None and vault.login_metadata() == []
        assert [row["count"] for row in _book().vaults()] == [0, 0]
        assert vault.records_dir().endswith(os.path.join("packs", "bravo"))
        with pytest.raises(CockpitError, match="no vault backup"):
            vault.restore_vault()


def test_its_secret_is_still_masked_in_the_other_packs_output(apart):
    for name in NAMES:
        with paths.use_pack(name):
            assert SECRET not in scrub(f"the site said {SECRET} is wrong")


def test_a_copy_between_packs_is_asked_for_by_name(apart, capsys, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    assert main(["vault", "copy", ORIGIN, "nobody@example.test", "--to", "bravo"]) != 0
    assert "no login" in capsys.readouterr().err
    assert main(["vault", "copy", ORIGIN, EMAIL, "--to", "acme"]) != 0
    assert "another bound pack" in capsys.readouterr().err
    assert main(["vault", "copy", ORIGIN, EMAIL, "--to", "bravo"]) == 0, capsys.readouterr().err
    with paths.use_pack("bravo"):
        assert vault._previous(ORIGIN, EMAIL)["secret"] == SECRET
        assert sorted(row["count"] for row in _book().vaults()) == [0, 1]


def test_a_lane_copies_nothing(apart, capsys, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert main(["vault", "copy", ORIGIN, EMAIL, "--to", "bravo"]) != 0
    monkeypatch.delenv("COCKPIT_LANE")
    with paths.use_pack("bravo"):
        assert vault._entry_paths() == []


def test_each_pack_backs_up_to_a_folder_of_its_own(apart):
    with paths.use_pack("bravo"):
        _keep("pw-of-the-second")
        vault.backup_vault()
    with paths.use_pack("acme"):
        vault.backup_vault()
        for path in vault._entry_paths():
            os.remove(path)
        assert vault.restore_vault().startswith("vault restore")
        assert vault._previous(ORIGIN, EMAIL)["secret"] == SECRET
    with paths.use_pack("bravo"):
        assert vault._previous(ORIGIN, EMAIL)["secret"] == "pw-of-the-second"
    root = os.path.join(paths.hermes_home(), "backups", "vault")
    assert sorted(os.listdir(root)) == ["acme", "bravo"]


def test_the_rename_moves_the_logins_that_were_there_and_back(env, monkeypatch):
    seal_ephemeral(monkeypatch, str(env["home"]))
    _keep()
    vault.backup_vault()
    pack = load(paths.pack_path())
    seat_rename.run(pack, True)
    assert vault.records_dir().endswith(os.path.join("packs", "acme")) and len(vault._backups()) == 1
    assert vault._previous(ORIGIN, EMAIL)["secret"] == SECRET
    assert not os.path.isdir(os.path.join(vault.vault_dir(), "scopes"))
    seat_rename.run(pack, False)
    assert vault.records_dir() == vault.vault_dir() and len(vault._backups()) == 1
    assert vault._previous(ORIGIN, EMAIL)["secret"] == SECRET


def test_doctor_names_a_pack_that_signs_in_to_a_shared_forge_as_nobody_of_its_own(two_packs, monkeypatch):
    found = doctor._several_pack_problems()
    named = {line.split()[0] for check, line, _ in found if check == "packs.identity"}
    assert named == set(NAMES)
    for name in NAMES:
        with open(two_packs[name]["pack"], "a", encoding="utf-8") as handle:
            handle.write("\nagent_credentials:\n  forge_command: [env]\n")
    assert not [line for check, line, _ in doctor._several_pack_problems() if check == "packs.identity"]


def test_a_lane_gets_no_variable_that_holds_another_packs_tracker_sign_in(two_packs, monkeypatch):
    variables = {}
    for name in NAMES:
        with paths.use_pack(name):
            variables[name] = load(paths.pack_path())["tracker"]["auth_env"]
    assert not set(variables["acme"]) & set(variables["bravo"])
    for own, other in (NAMES, NAMES[::-1]):
        unset = barrier.layout(own, barrier.every_pack())["unset"]
        assert set(variables[other]) <= set(unset) and not set(variables[own]) & set(unset)


def test_one_packs_restore_keeps_the_masking_index_and_a_broken_record_is_one_error(apart):
    from cockpitlib import scrub as scrubbing

    with paths.use_pack("acme"):
        vault.backup_vault()
    with paths.use_pack("bravo"):
        _keep("pw-kept-after-the-backup")
    with open(scrubbing.index_path(), "rb") as handle:
        index = handle.read()
    with paths.use_pack("acme"):
        for path in vault._entry_paths():
            os.remove(path)
        vault.restore_vault()
        assert "pw-kept-after-the-backup" not in scrubbing.scrub("x pw-kept-after-the-backup x")
    assert len(scrubbing.load()["sources"]) >= 1 and index
    with paths.use_pack("bravo"):
        broken = vault._entry_paths()[0]
    vault._encrypt(vault.sealed_to(), b"{not json", broken)
    with paths.use_pack("acme"), pytest.raises(CockpitError, match="vault is unreadable"):
        vault.every_item()


def test_a_copy_onto_a_login_that_is_there_stays_one_record(apart):
    with paths.use_pack("bravo"):
        _keep("pw-old-in-the-second")
    with paths.use_pack("acme"):
        vault.copy_login(ORIGIN, EMAIL, "bravo")
    with paths.use_pack("bravo"):
        assert len(vault._entry_paths()) == 1 and vault._previous(ORIGIN, EMAIL)["secret"] == SECRET


def test_a_pack_that_does_not_load_stops_neither_doctor_nor_names_the_wrong_blocker(two_packs):
    with open(two_packs["bravo"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("name: [")
    assert [line.split()[0] for check, line, _ in doctor._several_pack_problems() if check == "packs.identity"] == []
    with paths.use_pack("acme"):
        assert any("bravo: its pack does not load" in line for line in seat_rename._open_cards())
