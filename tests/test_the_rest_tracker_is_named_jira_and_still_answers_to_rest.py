# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""tracker.kind jira is the documented name of Jira's REST API; rest is accepted as another name for it. A pack that
says either gets the same tracker, and the fixture packs keep saying rest."""

import os
import shutil

import pytest
import yaml

from cockpitlib import pack_keys, tracker
from cockpitlib.pack import TRACKER_KINDS, load
from cockpitlib.pack_effective import effective
from tests.support.both_packs import PACKS


def _with_kind(pack_file, tmp_path, kind) -> str:
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / kind / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["tracker"]["kind"] = kind
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(copied / "pack.yaml")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_that_says_jira_gets_the_tracker_a_pack_that_says_rest_gets(pack_file, tmp_path):
    assert (
        yaml.safe_load(open(pack_file, encoding="utf-8"))["tracker"]["kind"] == "rest"
    )  # the fixtures are left as they were
    found = {}
    for kind in ("jira", "rest"):
        pack = load(_with_kind(pack_file, tmp_path, kind))
        made = tracker.tracker_for(pack, dry_run=True)
        found[kind] = (type(made), tracker.tracker_kind(tracker._config(pack)), {**made.config, "kind": ""})
        assert (
            pack["tracker"]["kind"] == kind and effective(pack)["tracker.kind"] == kind
        )  # what the pack wrote is kept and shown
    assert found["jira"] == found["rest"] and found["jira"][0] is tracker.JiraTracker and found["jira"][1] == "rest"
    assert type(tracker.tracker_for(load(pack_file), dry_run=True)) is tracker.JiraTracker


def test_the_registry_documents_jira_and_lists_rest_as_accepted():
    entry = pack_keys.find("tracker.kind")
    assert (
        entry["example"] == "jira"
        and set(entry["enum"]) == set(TRACKER_KINDS)
        and {"jira", "rest"} <= set(TRACKER_KINDS)
    )
    assert "jira; rest is accepted as another name" in entry["doc"]
    assert tracker.REST_KINDS == ("rest", "jira")
