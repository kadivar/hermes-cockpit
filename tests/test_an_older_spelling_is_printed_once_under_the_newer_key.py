# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The registry records github_org, jira_url and jira_project as older spellings of forge.org, tracker.url and
tracker.project. The effective dump of a pack that uses the older ones is what it always was; a pack that uses only the
newer ones has each value printed once, under the newer key, which names the spelling it also answers for."""

import json

import pytest

from cockpitlib import pack as packs
from cockpitlib import pack_keys
from cockpitlib.pack import load
from cockpitlib.pack_effective import _Dump, _files, effective, explain, render, render_explain
from tests.support.both_packs import PACKS
from tests.test_a_pack_may_name_its_forge_and_tracker_in_either_spelling import _copy, _newer

PAIRS = tuple((old, f"{block}.{field}") for old, block, field in packs.SPELLINGS)


def test_the_registry_names_each_older_spelling_on_the_key_it_stands_for():
    for old, newer in PAIRS:
        assert pack_keys.find(newer)["aliases"] == (old,) and pack_keys.spelling_of(old) is pack_keys.find(newer)
        assert pack_keys.find(old)["aliases"] == () and pack_keys.spelling_of(newer) is None
        assert (
            pack_keys.find(old)["doc"].startswith(f"An accepted older spelling of {newer}: ")
            and old in pack_keys.find(newer)["doc"]
        )
    assert [pack_keys.label(entry) for entry in pack_keys.ENTRIES if entry["aliases"]] == [
        "tracker.url",
        "tracker.project",
        "forge.org",
    ]
    assert pack_keys.spelling_of("repos.yaml:repos[].base") is None and pack_keys.spelling_of("no.such.key") is None


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_written_with_the_older_spellings_prints_the_rows_it_always_printed(pack_file):
    pack = load(pack_file)
    dump = effective(pack, sources=True)
    for old, newer in PAIRS:
        assert dump[old] == {"value": pack[old], "source": "pack"}
        assert dump[newer] == {"value": pack[old], "source": "default"}
    assert all(set(row) == {"value", "source"} for row in dump.values())
    assert "also read as" not in render(pack, sources=True)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_written_with_the_newer_spellings_prints_each_value_once_and_names_the_older_one(pack_file, tmp_path):
    plain = load(pack_file)
    pack = load(_copy(pack_file, tmp_path, _newer))
    dump = effective(pack, sources=True)
    for old, newer in PAIRS:
        assert old not in dump
        assert dump[newer] == {"value": plain[old], "source": "pack", "aliases": [old]}
        assert (
            f"{newer} = {json.dumps(plain[old])}  [pack; also read as {old}]" in render(pack, sources=True).splitlines()
        )
        assert f"{newer} = {json.dumps(plain[old])}" in render(pack).splitlines()
    assert [key for key, row in dump.items() if "aliases" in row] == sorted(newer for _, newer in PAIRS)
    assert json.loads(render(pack, sources=True, as_json=True)) == dump
    # another key whose default is an older spelling still resolves, from the newer one
    assert (
        _Dump(_files(pack)).lookup("jira_url") == plain["jira_url"]
        and _Dump(_files(pack)).lookup("github_org") == plain["github_org"]
    )


@pytest.mark.parametrize("pack_file", PACKS)
def test_explain_of_either_spelling_answers_whichever_the_pack_used(pack_file, tmp_path):
    plain = load(pack_file)
    pack = load(_copy(pack_file, tmp_path, _newer))
    for old, newer in PAIRS:
        asked_old, asked_new = explain(pack, old), explain(pack, newer)
        assert asked_old["key"] == old and asked_old["values"] == {
            newer: {"value": plain[old], "source": "pack", "aliases": [old]}
        }
        assert (
            asked_new["values"] == asked_old["values"] and asked_new["aliases"] == [old] and "aliases" not in asked_old
        )
        assert f"{newer} = {json.dumps(plain[old])}  [pack]" in render_explain(asked_old)
        assert explain(plain, old)["values"] == {old: {"value": plain[old], "source": "pack"}}
        assert explain(plain, newer)["values"] == {newer: {"value": plain[old], "source": "default"}}
