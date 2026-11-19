# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The update pre-flight refuses a kernel that prints a pack value the installed one does not, unless the release
declares the key (UPDATE-CHANGES.json). A key this release adds is declared there, and is nothing but a new row: a
registry key with a default, which neither fixture pack sets."""

import json
import os

import pytest

from cockpitlib import packkeys, selfupdate
from cockpitlib.pack import load
from cockpitlib.packeffective import rows_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (os.path.join(ROOT, "packs", "acme", "pack.yaml"), os.path.join(ROOT, "packs", "bravo", "pack.yaml"))


def test_the_declared_keys_are_read_as_the_pre_flight_reads_them():
    declared = selfupdate._declared(ROOT)
    assert declared == sorted(set(declared)) != []
    assert json.load(open(os.path.join(ROOT, selfupdate.CHANGES_FILE), encoding="utf-8")) == {
        "effective_changes": declared
    }


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_declared_key_is_a_new_row_that_a_default_fills(pack_file):
    rows = rows_of(load(pack_file))
    for name in selfupdate._declared(ROOT):
        assert packkeys.find(name) is not None, f"{name} is no registry key"
        under = {key: row for key, row in rows.items() if key == name or key.startswith(name + ".")}
        assert under, name
        for key, row in under.items():
            entry = packkeys.find(key)
            assert row["source"] == "default" and row["registered"], (
                f"{key}: a fixture pack sets it, so it is no new row"
            )
            assert row["value"] == (packkeys.default_of(entry) if "default" in entry else None), key
