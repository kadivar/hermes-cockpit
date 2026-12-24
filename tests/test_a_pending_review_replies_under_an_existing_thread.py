# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A finding that still stands continues its thread: a `threads_file` row with `in_reply_to` becomes a reply inside the
pending review, which nobody else sees before the human submits it."""

import json

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.support import fake_gh
from tests.support.both_packs import PACKS

HEAD = "9" * 40
THEIRS = 500


def _pull(pack_file, monkeypatch):
    """A pull request of the stand-in forge with one thread somebody else opened."""
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['forge']['org']}/{repo}"
    ticket = f"{pack['tracker']['project']}-1123"
    fake_gh.setup(me=pack["forge"]["human_login"], repos=[full])
    fake_gh.pull(full, 6, f"work/{ticket}", HEAD)
    state = fake_gh.state()
    pull = state["repos"][full]["pulls"]["6"]
    pull["review_comments"][str(THEIRS)] = {
        "id": THEIRS,
        "body": "why?",
        "path": "a.py",
        "line": 1,
        "user": {"login": "somebody"},
        "html_url": f"#discussion_r{THEIRS}",
        "reactions": [],
    }
    pull["threads"].append({"id": f"PRRT_{THEIRS}", "isResolved": False, "comments": [THEIRS]})
    fake_gh.save(state)
    return pack, repo, full, ticket


def _intent(env, pack, repo, ticket, rows, **payload):
    from cockpitlib.outbox import create, endorse

    threads = env["workspace"] / "threads.json"
    threads.write_text(json.dumps(rows), encoding="utf-8")
    given = {"repo": repo, "number": 6, "sha": HEAD, "threads_file": str(threads), **payload}
    made = create(pack, ticket, "pr-review-submit", "c", "r", given)
    return endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")


ROWS = [{"path": "a.py", "line": 2, "body": "new finding"}, {"in_reply_to": THEIRS, "body": "still stands"}]


def _held(full) -> dict:
    return fake_gh.state()["repos"][full]["pulls"]["6"]


def _said(full) -> list:
    """(body, the thread's first comment) of every comment that is not somebody's own opening one."""
    pull = _held(full)
    return sorted(
        (row["body"], row.get("in_reply_to_id") or 0) for key, row in pull["review_comments"].items() if key != "500"
    )


@pytest.mark.parametrize("pack_file", PACKS)
def test_one_review_holds_the_new_thread_and_the_reply(env, pack_file, monkeypatch):
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(pack_file, monkeypatch)
    intent = _intent(env, pack, repo, ticket, ROWS)

    receipt = execute(intent, pack=pack)

    assert receipt["ok"] and receipt["stage"] == "pending", receipt
    assert "1 thread(s) and 1 reply" in receipt["output"]
    [review] = _held(full)["reviews"].values()
    assert review["state"] == "PENDING" and len(review["comments"]) == 2
    assert _said(full) == [("new finding", 0), ("still stands", THEIRS)]
    assert len(_held(full)["threads"]) == 2


def test_a_reply_is_appended_to_the_humans_own_pending_review(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    mine = GitHubForge(pack).create_review(repo, 6, HEAD, [])
    intent = _intent(env, pack, repo, ticket, ROWS, review_id=mine["id"])

    receipt = execute(intent, pack=pack)

    assert receipt["ok"], receipt
    assert _said(full) == [("new finding", 0), ("still stands", THEIRS)]


def test_a_second_try_after_a_failed_reply_sends_only_what_is_missing(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    intent = _intent(env, pack, repo, ticket, [*ROWS, {"in_reply_to": THEIRS, "body": "and this"}])
    real, calls = GitHubForge.add_review_reply, []

    def once(self, *args):
        calls.append(args)
        if len(calls) == 2:
            raise CockpitError("the line dropped")
        return real(self, *args)

    with monkeypatch.context() as patched:
        patched.setattr(GitHubForge, "add_review_reply", once)
        assert not execute(intent, pack=pack)["ok"]

    receipt = execute(intent, pack=pack)

    assert receipt["ok"], receipt
    assert _said(full) == [("and this", THEIRS), ("new finding", 0), ("still stands", THEIRS)]


def test_after_the_review_is_discarded_its_replies_are_sent_again(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    intent = _intent(env, pack, repo, ticket, ROWS)
    with monkeypatch.context() as patched:
        patched.setattr(GitHubForge, "review_comments", lambda *_: [])
        assert not execute(intent, pack=pack)["ok"]
    [old] = _held(full)["reviews"].values()
    GitHubForge(pack).discard_review(repo, 6, old["id"])

    receipt = execute(intent, pack=pack)

    assert receipt["ok"], receipt
    assert _said(full) == [("new finding", 0), ("still stands", THEIRS)]


def test_a_reply_to_a_comment_the_pull_request_does_not_have_writes_nothing(env, monkeypatch):
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    intent = _intent(env, pack, repo, ticket, [ROWS[0], {"in_reply_to": 999, "body": "lost"}])

    receipt = execute(intent, pack=pack)

    assert not receipt["ok"] and "999 is in no thread" in receipt["error"], receipt
    assert not _held(full)["reviews"] and _said(full) == []


@pytest.mark.parametrize(
    "row, said",
    [
        ({"in_reply_to": THEIRS, "path": "a.py", "line": 1, "body": "x"}, "one or the other"),
        ({"body": "x"}, "path and line, or in_reply_to"),
        ({"path": "a.py", "body": "x"}, "path and line, or in_reply_to"),
        ({"in_reply_to": "PRRT_x", "body": "x"}, "a review comment's id"),
        ({"in_reply_to": THEIRS}, "no body"),
        ({"in_reply_to": THEIRS, "body": 5}, "no body"),
        ({"path": "a.py", "line": "x", "body": "x"}, "a line is a number"),
        ("x", "not an object"),
    ],
)
def test_a_row_that_is_neither_one_thing_is_refused_when_the_intent_is_made(env, row, said, monkeypatch):
    pack, repo, _full, ticket = _pull(PACKS[0], monkeypatch)

    with pytest.raises(CockpitError, match=said):
        _intent(env, pack, repo, ticket, [row])


def test_the_pane_names_the_thread_each_reply_goes_under(env, monkeypatch):
    from cockpitlib.intent_view import brief_fields

    pack, repo, _full, ticket = _pull(PACKS[0], monkeypatch)
    intent = _intent(env, pack, repo, ticket, ROWS)

    [leaves, *_rest] = brief_fields(intent, pack)

    [item] = leaves["items"]
    link = item.split()[2]  # the link ends before the separator, or its anchor matches no comment
    assert (
        link.startswith("https://") and link.endswith(f"pull/6#discussion_r{THEIRS}") and item.endswith("still stands")
    )


@pytest.mark.parametrize("rows, said", [({"a": 1}, "a list of rows"), ([ROWS[1], ROWS[1]], "twice")])
def test_a_file_that_is_not_one_row_per_finding_is_refused(env, rows, said, monkeypatch):
    pack, repo, _full, ticket = _pull(PACKS[0], monkeypatch)

    with pytest.raises(CockpitError, match=said):
        _intent(env, pack, repo, ticket, rows)


def test_a_null_in_reply_to_beside_path_and_line_opens_a_thread(env, monkeypatch):
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    intent = _intent(env, pack, repo, ticket, [{**ROWS[0], "in_reply_to": None}])

    assert execute(intent, pack=pack)["ok"]
    assert _said(full) == [("new finding", 0)]


def test_a_reply_whose_answer_was_lost_is_not_sent_twice(env, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    intent = _intent(env, pack, repo, ticket, ROWS)
    real = GitHubForge.add_review_reply

    def lost(self, *args):
        real(self, *args)
        raise CockpitError("the line dropped")

    with monkeypatch.context() as patched:
        patched.setattr(GitHubForge, "add_review_reply", lost)
        assert not execute(intent, pack=pack)["ok"]

    receipt = execute(intent, pack=pack)

    assert receipt["ok"], receipt
    assert _said(full) == [("new finding", 0), ("still stands", THEIRS)]


@pytest.mark.parametrize("appended", [False, True])
def test_a_reply_the_forge_does_not_show_fails_the_read_back(env, appended, monkeypatch):
    from cockpitlib.forges.github import GitHubForge
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    extra = {"review_id": GitHubForge(pack).create_review(repo, 6, HEAD, [])["id"]} if appended else {}
    intent = _intent(env, pack, repo, ticket, ROWS, **extra)
    real = GitHubForge.add_review_reply
    monkeypatch.setattr(GitHubForge, "add_review_reply", lambda self, *args: real(self, *args[:-1], "other words"))

    receipt = execute(intent, pack=pack)

    assert not receipt["ok"] and f"no reply under comment {THEIRS}" in receipt["error"], receipt


def test_a_busy_pull_request_and_a_long_review_are_read_in_full(env, monkeypatch):
    from cockpitlib.publish import execute

    pack, repo, full, ticket = _pull(PACKS[0], monkeypatch)
    state = fake_gh.state()
    reviews = state["repos"][full]["pulls"]["6"]["reviews"]
    for made in range(1, 121):
        reviews[str(made)] = {
            "id": made,
            "state": "COMMENTED",
            "body": "",
            "node_id": f"PRR_{made}",
            "user": {"login": "somebody"},
            "comments": [],
        }
    fake_gh.save(state)
    rows = [{"path": "a.py", "line": n, "body": f"finding {n}"} for n in range(1, 111)] + [ROWS[1]]
    intent = _intent(env, pack, repo, ticket, rows)

    receipt = execute(intent, pack=pack)

    assert receipt["ok"], receipt
