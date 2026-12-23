# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A publish that is only a dry run sends nothing and saves no earlier step, a step already done is not sent twice, and a
thread that already shows the human's thumbs-up or its resolution is left as it is."""

import json

import pytest

from cockpitlib import publish
from cockpitlib.intents import load as load_intent
from cockpitlib.outbox import create, endorse
from cockpitlib.pack import load
from tests.support import fake_gh
from tests.support.both_packs import PACKS


def _endorsed(pack, ticket, kind, payload):
    row = create(pack, ticket, kind, "c", "summary", payload)
    return endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)


def _forge(pack, monkeypatch, pulls=1):
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    org, repo = pack["forge"]["org"], pack["repos"]["repos"][0]["name"]
    fake_gh.setup(me=pack["forge"]["human_login"], repos=[f"{org}/{repo}"])
    return f"{org}/{repo}", repo


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dry_run_of_a_pr_edit_shows_the_patch_and_changes_nothing_on_the_forge(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    full, repo = _forge(pack, monkeypatch)
    ticket = f"{pack['tracker']['project']}-2101"
    fake_gh.pull(full, 3, f"work/{ticket}", "a" * 40, title="old title")
    edit = _endorsed(pack, ticket, "pr-edit", {"repo": repo, "number": 3, "title": f"{ticket}: new title"})
    receipt = publish.execute(edit, pack=pack, dry_run=True)
    assert receipt["ok"] and receipt["dry_run"] is True
    assert "patched title" in receipt["output"] and "read back" not in receipt["output"]
    assert fake_gh.state()["repos"][full]["pulls"]["3"]["title"] == "old title"
    assert load_intent(edit["id"])["status"] == "endorsed" and "receipt" not in load_intent(edit["id"])


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dry_run_of_a_ci_rerun_starts_nothing_and_does_not_rearm_the_watch(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    _full, repo = _forge(pack, monkeypatch)
    ticket = f"{pack['tracker']['project']}-2102"
    rerun = _endorsed(pack, ticket, "ci-rerun", {"repo": repo, "run_id": 41})
    receipt = publish.execute(rerun, pack=pack, dry_run=True)
    assert receipt["ok"] and receipt["dry_run"] is True and receipt["output"] == "failed jobs started again"
    assert not [call for call in fake_gh.writes() if "rerun" in call["path"]]
    assert load_intent(rerun["id"])["status"] == "endorsed"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dry_run_of_a_step_that_follows_a_push_leaves_the_push_endorsed_and_unsent(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    _full, repo = _forge(pack, monkeypatch)
    ticket = f"{pack['tracker']['project']}-2103"
    branch = f"work/{ticket}"
    fake_gh.commit(repo, branch, name="one.txt")
    push = _endorsed(pack, ticket, "push-branch", {"repo": repo, "branch": branch})
    opened = _endorsed(
        pack,
        ticket,
        "open-pr",
        {"repo": repo, "branch": branch, "title": f"{ticket}: work", "body": "Body", "after": push["id"]},
    )
    receipt = publish.execute(opened, pack=pack, dry_run=True)
    assert receipt["ok"] and receipt["dry_run"] is True
    assert fake_gh.remote(repo, branch) == ""
    assert load_intent(push["id"])["status"] == "endorsed" and "receipt" not in load_intent(push["id"])
    assert load_intent(opened["id"])["status"] == "endorsed"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dry_run_of_a_comment_that_updates_another_reads_the_first_as_unpublished_and_saves_neither(
    env, pack_file, monkeypatch, jira
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-2104"
    jira.issue(ticket)
    source = _endorsed(pack, ticket, "tracker-comment", {"body": "first words"})
    follow = _endorsed(pack, ticket, "tracker-comment", {"body": "second words", "comment_from": source["id"]})
    receipt = publish.execute(follow, pack=pack, dry_run=True)
    assert receipt["ok"] is False and "publish or drop it first" in receipt["error"]
    assert load_intent(source["id"])["status"] == "endorsed" and "receipt" not in load_intent(source["id"])
    assert jira.issues[ticket]["comments"] == {}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_thread_that_already_has_the_humans_thumbs_up_and_is_resolved_gets_neither_again(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    full, repo = _forge(pack, monkeypatch)
    me = pack["forge"]["human_login"]
    ticket = f"{pack['tracker']['project']}-2105"
    fake_gh.pull(full, 5, f"work/{ticket}", "b" * 40)
    fake_gh.thread(full, 5, 4101, f"{pack['name']}-reviewer", "looks fine", resolved=True)
    data = fake_gh.state()
    data["repos"][full]["pulls"]["5"]["review_comments"]["4101"]["reactions"] = [
        {"content": "+1", "user": {"login": me}}
    ]
    fake_gh.save(data)
    reply = _endorsed(
        pack,
        ticket,
        "pr-comment",
        {
            "repo": repo,
            "number": 5,
            "in_reply_to": 4101,
            "thread": "PRRT_4101",
            "body": "Agreed",
            "react": True,
            "resolve": True,
        },
    )
    receipt = publish.execute(reply, pack=pack)
    assert receipt["ok"], receipt
    assert "thumbs-up" in receipt["output"] and "resolved" in receipt["output"]
    sent = [call["path"] for call in fake_gh.writes()]
    assert not [path for path in sent if path.endswith("/reactions")]
    assert not [call for call in fake_gh.writes() if "resolveReviewThread" in json.dumps(call["body"])]
    pull = fake_gh.state()["repos"][full]["pulls"]["5"]
    assert pull["review_comments"]["4101"]["reactions"] == [{"content": "+1", "user": {"login": me}}]
    assert [row["body"] for row in pull["review_comments"].values() if row.get("in_reply_to") == 4101] == ["Agreed"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_append_to_a_pending_review_that_runs_again_patches_each_comment_once(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    full, repo = _forge(pack, monkeypatch)
    ticket = f"{pack['tracker']['project']}-2106"
    head = "7" * 40
    fake_gh.pull(full, 6, f"work/{ticket}", head)
    first = env["workspace"] / "first.json"
    first.write_text(json.dumps([{"path": "a.py", "line": 2, "body": "one"}]), encoding="utf-8")
    posted = _endorsed(
        pack, ticket, "pr-review-submit", {"repo": repo, "number": 6, "sha": head, "threads_file": str(first)}
    )
    assert publish.execute(posted, pack=pack)["stage"] == "pending"
    review = posted["review"]["id"]
    existing = fake_gh.state()["repos"][full]["pulls"]["6"]["reviews"][str(review)]["comments"][0]
    patches = env["workspace"] / "patches.json"
    patches.write_text(json.dumps([{"id": existing, "body": "one, sharper"}]), encoding="utf-8")
    append = _endorsed(
        pack,
        ticket,
        "pr-review-submit",
        {"repo": repo, "number": 6, "sha": head, "review_id": review, "patch_comments": str(patches)},
    )
    assert publish.execute(append, pack=pack)["ok"]
    again = load_intent(append["id"])
    again["status"] = "endorsed"
    receipt = publish.execute(again, pack=pack)
    assert receipt["ok"] and f"pending review {review}: +0 thread(s), 1 patched" in receipt["output"]
    edits = [call for call in fake_gh.writes() if call["method"] == "PATCH" and f"comments/{existing}" in call["path"]]
    assert len(edits) == 1
    assert fake_gh.state()["repos"][full]["pulls"]["6"]["review_comments"][str(existing)]["body"] == "one, sharper"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_publish_checks_without_a_pack_skip_the_skill_check_and_the_check_with_one_refuses(
    env, pack_file, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['tracker']['project']}-2107"
    made = create(
        pack, ticket, "pr-comment", "c", "note", {"repo": repo, "number": 1, "body": "a note"}, created_by="worker-1"
    )
    assert made["created_by"] == "worker-1"
    row = endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    strict = {**pack, "skills": {**(pack.get("skills") or {}), "intent": {"pr-comment": ["a-required-skill"]}}}
    assert publish._refuse(load_intent(row["id"]), None, False) is None
    assert publish._refuse(load_intent(row["id"]), {}, False) is None
    with pytest.raises(Exception, match="missing skill: a-required-skill"):
        publish._refuse(load_intent(row["id"]), strict, False)
