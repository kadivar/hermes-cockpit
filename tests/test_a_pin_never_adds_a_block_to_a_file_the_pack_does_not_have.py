# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit pack pin --every` lists a key taken from a default only where writing it adds nothing else: a key of a file
the pack does not have is listed but not offered as a line to paste, and a key whose default is another key's value is
never listed, since the pack decides it under that other key."""

import os
import shutil

import pytest
import yaml

from cockpitlib import pack_pin
from cockpitlib.pack import load
from cockpitlib.pack_effective import rows_of
from tests.support.both_packs import PACKS


@pytest.fixture
def copied(env, tmp_path):
    def copy(pack_file):
        folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
        shutil.copytree(os.path.dirname(pack_file), folder)
        return folder

    return copy


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_default_of_a_file_the_pack_does_not_have_is_listed_and_never_offered_as_a_line(copied, pack_file):
    folder = copied(pack_file)
    os.remove(folder / "migrate.yaml")
    found = {(one["file"], one["key"]): one for one in pack_pin.lines(load(str(folder / "pack.yaml")), every=True)}
    one = found[("migrate.yaml", "records.watch_id_prefixes")]
    assert one["as_yaml"] is False and one["pending"] is False


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_key_that_takes_another_keys_value_is_never_listed_as_a_default_to_write(copied, pack_file):
    folder = copied(pack_file)
    raw = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    del raw["hours"]["standup_window"]
    (folder / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    pack = load(str(folder / "pack.yaml"))
    row = rows_of(pack)["hours.standup_window"]
    assert row["source"] != "pack" and pack_pin._taken(row)  # taken from its default, which is `hours.standup`
    listed = {(one["file"], one["key"]) for one in pack_pin.lines(pack, every=True)}
    assert ("pack.yaml", "hours.standup_window") not in listed
    assert listed  # other defaults are still listed
