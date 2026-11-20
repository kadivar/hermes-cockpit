# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The diff pane's mode against the base branch is named `base`; `rc` is its older name and answers the same. The
commits a rebase brings under a branch are served as commits_base and, for a page built before that name, commits_rc."""

import json
import re

import pytest

from cockpitlib import diffs
from tests.support.both_packs import _client
from tests.test_read_only_view_edges import rebased, rebased_repo  # noqa: F401 - the fixtures: a pushed branch, rebased, then extended


def _steady(out) -> str:
    """A pane as text without the age git words each commit with ("3 seconds ago"), which moves between two reads."""
    return re.sub(r"\d+ \w+ ago", "ago", json.dumps(out, sort_keys=True, default=str))


@pytest.mark.parametrize("row", ("step_row", "content_row"))
def test_an_intent_reads_the_same_against_the_base_under_either_name(rebased, row):  # noqa: F811
    by_base = diffs.intent_diff({}, rebased[row], rebased["rows"], mode="base")
    by_rc = diffs.intent_diff({}, rebased[row], rebased["rows"], mode="rc")
    unnamed = diffs.intent_diff({}, rebased[row], rebased["rows"])
    assert _steady(by_base) == _steady(by_rc) == _steady(unnamed)
    assert by_base["head"] == rebased[row]["payload"]["sha"] and by_base["commits"] and "feature.txt" in by_base["stat"]
    assert "remote" not in by_base  # the base diff, not what the push changes on origin


def test_a_checkout_reads_the_same_against_the_base_under_either_name(env, rebased):  # noqa: F811
    client = _client()
    answers = [
        client.get("/diff", params={"ticket": "TASK-100", "repo": "api", **mode})
        for mode in ({"mode": "base"}, {"mode": "rc"}, {})
    ]
    assert [answer.status_code for answer in answers] == [200, 200, 200]
    assert _steady(answers[0].json()) == _steady(answers[1].json()) == _steady(answers[2].json())
    assert answers[0].json()["head"] == "HEAD" and "Extend the feature" in answers[0].json()["commits"][0]
    origin = client.get("/diff", params={"ticket": "TASK-100", "repo": "api", "mode": "origin"}).json()
    assert origin["mode"] == "origin" and _steady(origin) != _steady(answers[0].json())


def test_a_pane_with_no_checkout_names_the_mode_it_was_asked_for(env):
    client = _client()
    panes = {
        mode: client.get("/diff", params={"ticket": "TASK-missing", "repo": "api", "mode": mode}).json()
        for mode in ("base", "rc")
    }
    assert panes["base"]["mode"] == "base" and panes["rc"]["mode"] == "rc"
    assert {**panes["base"], "mode": ""} == {**panes["rc"], "mode": ""} and panes["base"]["note"].startswith(
        "no worktree"
    )
    assert (
        client.get("/diff", params={"ticket": "TASK-missing", "repo": "api"}).json()["mode"] == "rc"
    )  # no mode named: answered as before


def test_the_commits_a_rebase_brings_are_served_under_both_names(rebased):  # noqa: F811
    rebase = diffs.intent_diff({}, rebased["content_row"], rebased["rows"], mode="rebase")
    assert len(rebase["commits_base"]) == 1 and "Move the base" in rebase["commits_base"][0]
    assert rebase["commits_rc"] == rebase["commits_base"]
    change = diffs.intent_diff({}, rebased["content_row"], rebased["rows"], mode="change")
    assert change["commits_base"] == change["commits_rc"] == []
    origin = diffs.intent_diff({}, rebased["content_row"], rebased["rows"], mode="origin")
    assert origin["commits_base"] == origin["commits_rc"] and len(origin["commits_base"]) == 1


def test_a_branch_origin_does_not_know_has_no_such_commits_under_either_name(rebased):  # noqa: F811
    out = diffs.origin_diff_payload(str(rebased["repo"]), "HEAD", "never-pushed", "main", include_uncommitted=False)
    assert out["remote_exists"] is False and out["commits_base"] == out["commits_rc"] == []
