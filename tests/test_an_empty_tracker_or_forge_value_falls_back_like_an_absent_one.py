# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A key written with no value (`tracker: {url: null}`, `url: ""`) is read as an absent key is: the other spelling
answers, and the text "None" is never a URL, a project or an organisation."""

import pytest

from cockpitlib import pack as packs
from cockpitlib import tracker
from cockpitlib.pack import load
from tests.support.both_packs import PACKS


@pytest.mark.parametrize("empty", (None, ""))
def test_an_empty_tracker_url_or_project_falls_back_to_the_older_spelling(empty):
    pack = {
        "jira_url": "https://tracker.example.test/",
        "jira_project": "TASK",
        "tracker": {"kind": "jira", "url": empty, "project": empty},
    }
    config = tracker._config(pack)
    assert config["url"] == "https://tracker.example.test" and config["project"] == "TASK" and config["kind"] == "jira"


@pytest.mark.parametrize("empty", (None, ""))
def test_an_empty_value_with_no_other_spelling_is_empty_and_never_the_text_none(empty):
    config = tracker._config({"tracker": {"url": empty, "project": empty}})
    assert config["url"] == "" and config["project"] == ""
    assert tracker._config({"jira_url": None, "jira_project": None, "tracker": {}}) == {"url": "", "project": ""}
    assert tracker._config({}) == {"url": "", "project": ""} and tracker._config(None) == {"url": "", "project": ""}


def test_a_value_the_pack_gives_is_kept_as_it_was():
    config = tracker._config(
        {
            "jira_url": "https://old.example.test",
            "tracker": {"url": "https://new.example.test/", "project": "NEW", "kind": "rest"},
        }
    )
    assert config == {"url": "https://new.example.test", "project": "NEW", "kind": "rest"}, (
        "the tracker block's own value answers first, as before"
    )
    assert tracker._config({"tracker": {"url": "https://new.example.test//", "project": "NEW"}}) == {
        "url": "https://new.example.test",
        "project": "NEW",
    }


@pytest.mark.parametrize("pack_file", PACKS)
def test_both_fixture_packs_read_their_tracker_as_before(bare, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    config = tracker._config(pack)
    assert config["url"] == str(packs.tracker_url(pack)).rstrip("/") and config["project"] == packs.tracker_project(
        pack
    )
    assert "None" not in (config["url"], config["project"])


@pytest.mark.parametrize("empty", (None, ""))
def test_the_accessors_read_an_empty_older_key_as_absent(empty):
    assert packs.forge_org({"github_org": empty, "forge": {"org": "example"}}) == "example"
    assert (
        packs.tracker_url({"jira_url": empty, "tracker": {"url": "https://tracker.example.test"}})
        == "https://tracker.example.test"
    )
    assert packs.tracker_project({"jira_project": empty, "tracker": {"project": "TASK"}}) == "TASK"
    assert packs.forge_org({"github_org": empty}) == "" and packs.forge_org({"forge": {"org": empty}}) == ""
    assert packs.forge_org({"github_org": "old", "forge": {"org": "new"}}) == "old", (
        "a value under the older key still answers first"
    )
