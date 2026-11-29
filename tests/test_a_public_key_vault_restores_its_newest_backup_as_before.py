# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A vault sealed to a public key, on a pack without `agent_credentials`: `vault restore` takes the newest backup as it
always did, also one sealed to another public key. Over both fixture packs."""

import os

import pytest

from cockpitlib import vault
from cockpitlib.errors import CockpitError
from tests.support.both_packs import PACKS
from tests.test_vault import seal_ephemeral


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_backup_sealed_to_another_public_key_is_still_restored_unnamed(env, monkeypatch, pack_file):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    current = seal_ephemeral(monkeypatch, str(env["home"]))
    assert vault.backup_vault(10).startswith("vault backup")
    [stamp] = vault._backups()
    recipient = os.path.join(vault._backup_root(), stamp, "recipient")
    with open(recipient, "w", encoding="utf-8") as handle:
        handle.write("0123456789ABCDEF0123456789ABCDEF01234567\n")
    assert vault.sealed_to() == current
    assert vault.restore_vault().startswith("vault restore")
    assert vault.sealed_to() == "0123456789ABCDEF0123456789ABCDEF01234567"


def test_there_is_nothing_to_restore_before_the_first_backup(env):
    with pytest.raises(CockpitError, match="no vault backup"):
        vault.restore_vault()
    os.makedirs(os.path.join(vault._backup_root(), ".half.partial"))
    with pytest.raises(CockpitError, match="no vault backup"):
        vault.restore_vault()
