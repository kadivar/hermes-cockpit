# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pending review the human checks on the forge carries the summary the lane drafted, read back. A code host refuses
to add a summary to a pending review that has none, so it is sent when the review is made."""

import json

import pytest

from cockpitlib.pack import load
from tests.support import fake_gh
from tests.support.both_packs import PACKS

HEAD = "9" * 40


def _ready(env, pack_file, monkeypatch, **payload):
    """An endorsed review intent with one finding, on a pull request of the stand-in forge."""
    from cockpitlib.outbox import create, endorse

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['forge']['org']}/{repo}"
    ticket = f"{pack['tracker']['project']}-1122"
    fake_gh.setup(me=pack["forge"]["human_login"], repos=[full])
    fake_gh.pull(full, 6, f"work/{ticket}", HEAD)
    threads = env["workspace"] / "threads.json"
    threads.write_text(json.dumps([{"path": "a.py", "line": 2, "body": "one"}]), encoding="utf-8")
    made = create(
        pack,
        ticket,
        "pr-review-submit",
        "c",
        "r",
        {"repo": repo, "number": 6, "sha": HEAD, "threads_file": str(threads), **payload},
    )
    return pack, full, endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")


def _reviews(full) -> list:
    return list(fake_gh.state()["repos"][full]["pulls"]["6"]["reviews"].values())


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize("field", ["body", "body_file"])
def test_the_pending_review_carries_the_drafted_summary(env, pack_file, field, monkeypatch):
    from cockpitlib.publish import execute

    text = "Two things to look at.\n\n- the first\n"
    draft = env["workspace"] / "summary.md"
    draft.write_text(text, encoding="utf-8")
    pack, full, intent = _ready(env, pack_file, monkeypatch, **{field: text if field == "body" else str(draft)})

    receipt = execute(intent, pack=pack)

    assert receipt["ok"] and receipt["stage"] == "pending", receipt
    [review] = _reviews(full)
    assert (review["state"], review["body"]) == ("PENDING", text)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_review_with_no_drafted_summary_is_made_without_one(env, pack_file, monkeypatch):
    from cockpitlib.publish import execute

    pack, full, intent = _ready(env, pack_file, monkeypatch)

    assert execute(intent, pack=pack)["ok"]
    assert [review["body"] for review in _reviews(full)] == [""]


def test_a_forge_that_changes_only_line_endings_and_outer_space_is_read_back_as_the_same(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, _full, intent = _ready(env, PACKS[0], monkeypatch, body="one\ntwo\n")
    real = GitHubForge.review
    monkeypatch.setattr(GitHubForge, "review", lambda *a: {**real(*a), "body": "one\r\ntwo"})

    assert execute(intent, pack=pack)["ok"]


def test_a_summary_the_forge_does_not_show_fails_and_a_retry_goes_on_with_the_same_review(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.intents import load as read
    from cockpitlib.publish import execute

    pack, full, intent = _ready(env, PACKS[0], monkeypatch, body="the summary")
    with monkeypatch.context() as patched:
        real = GitHubForge.review
        patched.setattr(GitHubForge, "review", lambda *a: {**real(*a), "body": ""})
        failed = execute(intent, pack=pack)
    assert not failed["ok"] and "read-back: the review summary" in failed["error"]
    kept = read(intent["id"])
    [review] = _reviews(full)
    assert kept["status"] == "endorsed" and kept["review"]["id"] == review["id"]

    receipt = execute(kept, pack=pack)

    assert receipt["ok"] and receipt["stage"] == "pending", receipt
    assert [row["id"] for row in _reviews(full)] == [review["id"]]


def test_a_new_summary_for_a_pending_review_without_one_is_refused_before_anything_is_added(env, monkeypatch):
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute

    pack, full, intent = _ready(env, PACKS[0], monkeypatch)
    assert execute(intent, pack=pack)["ok"]
    review = intent["review"]["id"]
    more = env["workspace"] / "more.json"
    more.write_text(json.dumps([{"path": "b.py", "line": 3, "body": "two"}]), encoding="utf-8")
    summary = env["workspace"] / "new-summary.md"
    summary.write_text("late summary\n", encoding="utf-8")
    again = create(
        pack,
        intent["ticket"],
        "pr-review-submit",
        "c",
        "r",
        {
            "repo": intent["payload"]["repo"],
            "number": 6,
            "sha": HEAD,
            "review_id": review,
            "threads_file": str(more),
            "review_body_update": str(summary),
        },
    )

    receipt = execute(endorse(again["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large"), pack=pack)

    assert not receipt["ok"] and "set the summary when you submit it" in receipt["error"], receipt
    [shown] = _reviews(full)
    assert len(shown["comments"]) == 1


def test_the_stand_in_forges_refuse_a_new_summary_on_a_review_without_one(env, monkeypatch):
    from cockpitlib.errors import CockpitError
    from cockpitlib.publish import execute

    pack, full, intent = _ready(env, PACKS[0], monkeypatch)
    assert execute(intent, pack=pack)["ok"]
    from cockpitlib.forges.github import GitHubForge

    with pytest.raises(CockpitError, match="Could not edit a review with a missing body"):
        GitHubForge(pack).update_review(intent["payload"]["repo"], 6, intent["review"]["id"], "late")


def _failed_read_back(env, monkeypatch, **payload):
    """A published intent whose review was made and then failed its read-back."""
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, full, intent = _ready(env, PACKS[0], monkeypatch, **payload)
    with monkeypatch.context() as patched:
        real = GitHubForge.review_comments
        patched.setattr(GitHubForge, "review_comments", lambda *a: real(*a)[:0])
        assert not execute(intent, pack=pack)["ok"]
    return pack, full, intent


def _again(intent, pack, changes: dict):
    """The intent amended, endorsed again and published again."""
    from cockpitlib.outbox import amend, endorse
    from cockpitlib.publish import execute

    if changes:
        amend(intent["id"], payload=changes, pack=pack)
    endorsed = endorse(intent["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    return execute(endorsed, pack=pack)


@pytest.mark.parametrize("changed", ["event", "body", "threads"])
def test_an_amended_intent_does_not_take_over_the_review_made_before_the_change(env, changed, monkeypatch):
    pack, full, intent = _failed_read_back(env, monkeypatch, body="the summary", event="REQUEST_CHANGES")
    other = env["workspace"] / "other.json"
    other.write_text(json.dumps([{"path": "a.py", "line": 2, "body": "said differently"}]), encoding="utf-8")
    changes = {
        "event": {"event": "COMMENT"},
        "body": {"body": "a new summary"},
        "threads": {"threads_file": str(other)},
    }

    receipt = _again(intent, pack, changes[changed])

    assert not receipt["ok"] and "discard it on the forge and publish again" in receipt["error"], receipt
    [review] = _reviews(full)
    assert review["body"] == "the summary"


def test_once_the_old_review_is_discarded_the_amended_intent_makes_a_new_one(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge

    pack, full, intent = _failed_read_back(env, monkeypatch, body="the summary", event="REQUEST_CHANGES")
    [old] = _reviews(full)
    GitHubForge(pack).discard_review(intent["payload"]["repo"], 6, old["id"])

    receipt = _again(intent, pack, {"event": "COMMENT"})

    assert receipt["ok"] and receipt["stage"] == "pending", receipt
    from cockpitlib.intents import load as read

    assert read(intent["id"])["review"]["proposed_event"] == "COMMENT"


def test_a_review_submitted_on_the_forge_meanwhile_is_not_written_a_second_time(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, full, intent = _failed_read_back(env, monkeypatch, body="the summary")
    [made] = _reviews(full)
    GitHubForge(pack).submit_review(intent["payload"]["repo"], 6, made["id"], "COMMENT", "")

    receipt = execute(intent, pack=pack)

    assert not receipt["ok"] and "was already submitted" in receipt["error"], receipt
    assert len(_reviews(full)) == 1


def test_a_dry_run_of_a_retry_reads_nothing_back(env, monkeypatch):
    from cockpitlib.publish import execute

    pack, _full, intent = _failed_read_back(env, monkeypatch, body="the summary")

    receipt = execute(intent, pack=pack, dry_run=True)

    assert receipt["ok"] and "would check pending review" in receipt["output"], receipt
