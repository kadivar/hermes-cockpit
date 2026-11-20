# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The forge organisation, the tracker's URL and its project have two spellings each (github_org or forge.org, jira_url
or tracker.url, jira_project or tracker.project). A pack that uses one loads and behaves as the same pack using the
other; a pack that gives both keeps what each reader has always read, and the doctor says so when they differ."""

import os
import shutil

import pytest
import yaml

from cockpitlib import pack as packs
from cockpitlib.errors import PackError
from cockpitlib.pack import load
from cockpitlib.pack_effective import effective
from tests.support.both_packs import PACKS, _client

SPELLED = ("github_org", "jira_url", "jira_project", "forge.org", "tracker.url", "tracker.project")


def _copy(pack_file, tmp_path, change, folder="one") -> str:
    """A copy of the fixture whose pack.yaml is rewritten by `change`, under a folder named packs as its @anchors need."""
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / folder / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    change(raw)
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(copied / "pack.yaml")


def _newer(raw) -> None:
    """Only the block spellings: each top-level key moves into its block."""
    for old, block, field in packs.SPELLINGS:
        raw.setdefault(block, {})[field] = raw.pop(old)


def _older(raw) -> None:
    """Only the top-level spellings, which is how both fixtures are written."""
    for old, block, field in packs.SPELLINGS:
        assert old in raw and field not in (raw.get(block) or {})


def _behaviour(pack_file, monkeypatch) -> dict:
    """What the readers of these three values answer for a pack: the fence, the batch key, the page, a dry run's targets."""
    from cockpitlib.egress import forge_hosts
    from cockpitlib.gate import _platform_ticket
    from cockpitlib.kickoff import batch_key
    from cockpitlib.publish import forge_for
    from cockpitlib.sequence import is_batch
    from cockpitlib.tracker import _config, browse

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    forge = forge_for(pack, dry_run=True)
    page = _client().get("/repos").json()
    return {
        "hosts": forge_hosts(pack),
        "batch": batch_key(pack, 0),
        "is_batch": is_batch(pack, batch_key(pack, 0)),
        "platform": _platform_ticket(pack, "PLATFORM"),
        "page": {key: page[key] for key in ("org", "tracker", "project")},
        "pr": forge.url("api", 1),
        "repo": forge.repo("api"),
        "issue": browse(pack, "TASK-100"),
        "tracker": {key: _config(pack)[key] for key in ("url", "project")},
        "both": {old: (pack[old], pack[block][field]) for old, block, field in packs.SPELLINGS},
    }


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_with_only_the_block_spellings_behaves_as_the_same_pack_with_the_top_level_ones(
    env, pack_file, tmp_path, monkeypatch
):
    older = _behaviour(_copy(pack_file, tmp_path, _older, "older"), monkeypatch)
    newer = _behaviour(_copy(pack_file, tmp_path, _newer, "newer"), monkeypatch)
    assert newer == older
    plain = load(pack_file)
    assert (
        older["hosts"] == ["github.com", plain["jira_url"].split("//")[1]]
        and older["page"]["org"] == plain["github_org"]
    )
    assert older["batch"].startswith(plain["jira_project"] + "-") and older["is_batch"] is True
    # every reader finds the value under the spelling it reads, whichever the pack wrote
    assert all(first == second for first, second in older["both"].values())


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_effective_settings_of_the_two_spellings_differ_only_in_the_spelled_keys(env, pack_file, tmp_path):
    older = effective(load(_copy(pack_file, tmp_path, _older, "older")))
    newer = effective(load(_copy(pack_file, tmp_path, _newer, "newer")))
    rest = lambda dump: {key: value for key, value in dump.items() if key not in SPELLED}
    assert rest(newer) == rest(older)
    for old, block, field in packs.SPELLINGS:
        assert newer[f"{block}.{field}"] == older[old] == older[f"{block}.{field}"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_fixture_pack_reads_the_same_values_it_read_before_the_block_spellings_were_filled_in(pack_file):
    raw = yaml.safe_load(open(pack_file, encoding="utf-8"))
    pack = load(pack_file)
    for old, block, field in packs.SPELLINGS:
        assert pack[old] == raw[old] and pack[block][field] == raw[old]
        filled = {name for _, where, name in packs.SPELLINGS if where == block}
        assert {key: value for key, value in pack[block].items() if key not in filled} == raw[
            block
        ]  # nothing else is touched
    assert packs.spelling_conflicts(pack) == []


@pytest.mark.parametrize("old,block,field", packs.SPELLINGS)
def test_a_pack_that_gives_neither_spelling_does_not_load_and_is_told_both_names(tmp_path, old, block, field):
    def change(raw):
        raw.pop(old)

    with pytest.raises(PackError, match=f"missing {block}.{field} \\(or its older spelling {old}\\)"):
        load(_copy(PACKS[0], tmp_path, change))


def test_a_pack_without_a_forge_or_tracker_block_gets_one_holding_only_the_top_level_value(tmp_path):
    def change(raw):
        raw.pop("forge")
        raw.pop("tracker")

    pack = load(_copy(PACKS[1], tmp_path, change))
    assert pack["forge"] == {"org": pack["github_org"]}
    assert pack["tracker"] == {"url": pack["jira_url"], "project": pack["jira_project"]}


def test_a_block_that_is_not_a_mapping_is_refused_by_its_own_validator(tmp_path):
    def change(raw):
        raw["tracker"] = ["not", "a", "block"]

    with pytest.raises(PackError, match="tracker takes"):
        load(_copy(PACKS[0], tmp_path, change))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_that_gives_both_spellings_differently_still_loads_and_each_reader_keeps_its_own(
    env, pack_file, tmp_path, monkeypatch
):
    def change(raw):
        raw["forge"]["org"] = "other-org"
        raw["tracker"]["url"] = "https://other.example.test/"
        raw["tracker"]["project"] = "OTHER"

    plain = load(pack_file)
    found = _behaviour(_copy(pack_file, tmp_path, change), monkeypatch)
    # the block's readers: the forge and the tracker themselves
    assert found["repo"] == "other-org/api" and found["tracker"] == {
        "url": "https://other.example.test",
        "project": "OTHER",
    }
    assert found["issue"] == "https://other.example.test/browse/TASK-100"
    # the top-level readers: the fence, the batch key, the platform ticket and the page
    assert found["hosts"] == ["github.com", plain["jira_url"].split("//")[1]]
    assert (
        found["batch"].startswith(plain["jira_project"] + "-")
        and found["platform"] == f"{plain['jira_project']}-PLATFORM"
    )
    assert found["page"] == {"org": plain["github_org"], "tracker": plain["jira_url"], "project": plain["jira_project"]}


def test_the_doctor_names_each_value_given_twice_with_different_answers(env, tmp_path, monkeypatch):
    from cockpitlib import doctor

    def change(raw):
        raw["forge"]["org"] = "other-org"
        raw["tracker"]["url"] = raw["jira_url"] + "/"  # the same place: a closing slash is no second answer
        raw["tracker"]["project"] = "OTHER"

    pack_file = _copy(PACKS[0], tmp_path, change)
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    lines = [
        "forge.org is given twice with different values (acme as github_org and other-org as forge.org)",
        "tracker.project is given twice with different values (TASK as jira_project and OTHER as tracker.project)",
    ]
    assert packs.spelling_conflicts(pack) == lines
    assert [line for line in doctor.run(pack) if "given twice" in line] == lines
    assert [line for line in doctor.run(load(PACKS[0])) if "given twice" in line] == []


def test_an_empty_forge_org_beside_a_top_level_one_is_no_second_answer():
    assert packs.spelling_conflicts({"github_org": "example-org", "forge": {"org": ""}}) == []
    assert (
        packs.spelling_conflicts(
            {"github_org": "example-org", "forge": {"org": "example-org"}, "jira_url": "https://tracker.example.test"}
        )
        == []
    )
    assert packs.spelling_conflicts(None) == []
    assert packs.spelling_conflicts({"jira_project": "TASK", "tracker": {"project": ""}}) == [
        "tracker.project is given twice with different values (TASK as jira_project and  as tracker.project)"
    ]
