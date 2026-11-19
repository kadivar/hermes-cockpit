# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One behaviour, every forge: the checks a forge implementation passes to stand behind the protocol in cockpitlib.forges.base.

Each `check_*` takes a World: the forge under test and the few things a test must arrange that the protocol has no
operation for, because on a real forge someone else does them (a pushed branch, a reviewer's thread, a draft, a CI
result). tests/test_every_forge_answers_the_protocol_alike.py runs every check against every built-in forge; a new
implementation adds its World there and nothing here.
"""
import os
import subprocess

from cockpitlib.errors import CockpitError
from cockpitlib.forges import base


class World:
    """What a check may ask for besides the forge itself. `repo` is a repo of the pack with a checkout and a remote."""

    forge = None
    repo = ""

    def dry(self):
        """The same forge in a dry run."""
        raise NotImplementedError

    def branch(self, name: str) -> str:
        """A branch one commit ahead of main, on the forge's remote. Its sha."""
        raise NotImplementedError

    def draft(self, head: str) -> int:
        """A draft pull request of that branch onto main. Its number."""
        raise NotImplementedError

    def their_thread(self, number: int, body: str) -> int:
        """A review thread someone else opened on the pull request. The id of its first comment."""
        raise NotImplementedError

    def check(self, sha: str, name: str, conclusion: str) -> None:
        """A finished check on the commit."""
        raise NotImplementedError

    def main(self) -> str:
        """The sha of main."""
        folder = os.path.join(os.environ["COCKPIT_ROOT"], "repos", self.repo)
        return subprocess.run(["git", "-C", folder, "rev-parse", "main"], check=True, capture_output=True, text=True).stdout.strip()


def _open(world, head="work/one", title="A change", body="What it does."):
    sha = world.branch(head)
    made = world.forge.create_pr(world.repo, title, body, head, "main")
    return made["number"], sha


def check_a_pull_request_is_opened_read_and_found_by_its_head(world):
    forge = world.forge
    number, sha = _open(world)
    found = forge.pr(world.repo, number)
    assert (found["number"], found["title"], found["body"], found["state"]) == (number, "A change", "What it does.", "open")
    assert not found["draft"] and not found["merged"] and found["head"] == {"ref": "work/one", "sha": sha} and found["base"]["ref"] == "main"
    assert found["user"]["login"] == forge.me() and found["html_url"] == forge.url(world.repo, number)
    assert forge.url(world.repo, number).endswith(f"/pull/{number}") and forge.url(world.repo, number).startswith(forge.url(world.repo))
    assert forge.pr_for_head(world.repo, "work/one", "main")["number"] == number
    assert forge.pr_for_head(world.repo, "work/one")["number"] == number
    assert forge.pr_for_head(world.repo, "work/one", "release") == {} and forge.pr_for_head(world.repo, "work/none") == {}
    assert [row["number"] for row in forge.open_prs_for_branch(world.repo, "work/one")] == [number]
    assert forge.open_prs_for_branch(world.repo, "work/none") == []


def check_a_pull_request_is_edited_field_by_field(world):
    forge = world.forge
    number, _sha = _open(world)
    forge.update_pr(world.repo, number, {"title": "A better title"})
    found = forge.pr(world.repo, number)
    assert (found["title"], found["body"], found["base"]["ref"]) == ("A better title", "What it does.", "main")
    forge.update_pr(world.repo, number, {"body": "More words.", "base": "release"})
    found = forge.pr(world.repo, number)
    assert (found["title"], found["body"], found["base"]["ref"]) == ("A better title", "More words.", "release")


def check_labels_are_added_set_and_removed_and_people_assigned(world):
    forge = world.forge
    number, _sha = _open(world)
    assert forge.labels(world.repo, number) == []
    forge.add_labels(world.repo, number, ["review", "bug"])
    assert forge.labels(world.repo, number) == ["bug", "review"]
    forge.add_labels(world.repo, number, ["bug", "urgent"])
    assert forge.labels(world.repo, number) == ["bug", "review", "urgent"]
    forge.remove_label(world.repo, number, "review")
    assert forge.labels(world.repo, number) == ["bug", "urgent"]
    forge.set_labels(world.repo, number, ["done"])
    assert forge.labels(world.repo, number) == ["done"]
    forge.assign(world.repo, number, [forge.me()])
    assert [row["login"] for row in forge.pr(world.repo, number)["assignees"]] == [forge.me()]


def check_a_conversation_comment_is_made_and_listed(world):
    forge = world.forge
    number, _sha = _open(world)
    assert forge.comments(world.repo, number) == []
    made = forge.add_comment(world.repo, number, "Ready for a look.")
    assert made["html_url"]
    rows = forge.comments(world.repo, number)
    assert [(row["id"], row["kind"], row["author"], row["body"], row["url"]) for row in rows] == [
        (f"issue:{made['id']}", "comment", forge.me(), "Ready for a look.", made["html_url"])]


def check_a_review_thread_is_replied_to_thumbed_and_resolved(world):
    forge = world.forge
    number, _sha = _open(world)
    first = world.their_thread(number, "Why this default?")
    thread = next(row for row in forge.threads(world.repo, number) if row["comments"]["nodes"][0]["databaseId"] == first)
    assert not thread["isResolved"] and thread["comments"]["nodes"][0]["author"]["login"] != forge.me()
    made = forge.reply(world.repo, number, first, "Because the old one lost data.")
    after = next(row for row in forge.threads(world.repo, number) if row["id"] == thread["id"])
    assert [row["author"]["login"] == forge.me() for row in after["comments"]["nodes"]] == [False, True]
    assert after["comments"]["nodes"][1]["databaseId"] == made["id"]
    assert forge.reactions(world.repo, first) == []
    forge.react(world.repo, first, "+1")
    assert [(row["content"], row["user"]["login"]) for row in forge.reactions(world.repo, first)] == [("+1", forge.me())]
    forge.resolve_thread(thread["id"])
    assert next(row for row in forge.threads(world.repo, number) if row["id"] == thread["id"])["isResolved"]
    inline = [row for row in forge.comments(world.repo, number) if row["kind"] == "inline"]
    assert {row["id"] for row in inline} == {f"inline:{first}", f"inline:{made['id']}"}


def check_a_review_is_written_pending_amended_and_submitted(world):
    forge = world.forge
    number, sha = _open(world)
    me = forge.me()
    threads = [{"path": "src/a.txt", "line": 1, "side": "RIGHT", "body": "First finding."},
               {"path": "src/b.txt", "line": 2, "side": "RIGHT", "body": "Second finding."}]
    made = forge.create_review(world.repo, number, sha, threads)
    review = made["id"]
    assert forge.review(world.repo, number, review)["state"] == "PENDING"
    pending = [row for row in forge.reviews(world.repo, number) if row["state"] == "PENDING" and row["user"]["login"] == me]
    assert [row["id"] for row in pending] == [review]
    got = forge.review_comments(world.repo, number, review)
    assert sorted(row["path"] for row in got) == ["src/a.txt", "src/b.txt"]
    forge.add_review_thread(world.repo, number, pending[0], {"path": "src/c.txt", "line": 3, "side": "RIGHT", "body": "Third finding."})
    got = forge.review_comments(world.repo, number, review)
    assert sorted(row["path"] for row in got) == ["src/a.txt", "src/b.txt", "src/c.txt"]
    first = next(row for row in got if row["path"] == "src/a.txt")
    forge.edit_review_comment(world.repo, first["id"], "First finding, said better.")
    assert {row["id"]: row["body"] for row in forge.review_comments(world.repo, number, review)}[first["id"]] == "First finding, said better."
    forge.update_review(world.repo, number, review, "Three things.")
    state = forge.review(world.repo, number, review)
    assert (state["state"], state["body"]) == ("PENDING", "Three things.")
    assert [row for row in forge.comments(world.repo, number) if row["kind"] == "review"] == []   # not a comment until it is submitted
    forge.submit_review(world.repo, number, review, "REQUEST_CHANGES", "Three things to change.")
    state = forge.review(world.repo, number, review)
    assert (state["state"], state["body"]) == ("CHANGES_REQUESTED", "Three things to change.")
    said = [row for row in forge.comments(world.repo, number) if row["kind"] == "review"]
    assert [(row["id"], row["author"], row["review_state"], row["body"]) for row in said] == [
        (f"review:{review}", me, "CHANGES_REQUESTED", "Three things to change.")]
    assert len(forge.threads(world.repo, number)) == 3


def check_a_pending_review_is_discarded(world):
    forge = world.forge
    number, sha = _open(world)
    made = forge.create_review(world.repo, number, sha, [{"path": "src/a.txt", "line": 1, "side": "RIGHT", "body": "A finding."}])
    forge.discard_review(world.repo, number, made["id"])
    assert [row for row in forge.reviews(world.repo, number) if row["id"] == made["id"]] == []


def check_what_is_not_green_on_a_commit_is_named(world):
    forge = world.forge
    _number, sha = _open(world)
    assert forge.checks(world.repo, sha) == ["no checks reported"]
    world.check(sha, "unit", "success")
    assert forge.checks(world.repo, sha) == []
    world.check(sha, "lint", "failure")
    assert forge.checks(world.repo, sha) == ["lint: failure"]


def check_a_draft_is_marked_ready_once(world):
    forge = world.forge
    world.branch("work/draft")
    number = world.draft("work/draft")
    assert forge.pr(world.repo, number)["draft"]
    forge.mark_ready(world.repo, number)
    assert not forge.pr(world.repo, number)["draft"]
    before = len(forge.writes)
    forge.mark_ready(world.repo, number)
    assert len(forge.writes) == before and not forge.pr(world.repo, number)["draft"]


def check_two_commits_are_compared(world):
    forge = world.forge
    sha = world.branch("work/one")
    found = forge.compare(world.repo, world.main(), sha)
    assert found["total_commits"] == 1 and len(found["files"]) == 1


def check_a_dry_run_reads_and_journals_and_writes_nothing(world):
    number, _sha = _open(world)
    dry = world.dry()
    assert dry.dry_run and dry.writes == []
    assert dry.pr(world.repo, number)["title"] == "A change"
    assert dry.update_pr(world.repo, number, {"title": "Not sent"}) == {"dry_run": True}
    assert dry.add_comment(world.repo, number, "Not sent") == {"dry_run": True}
    dry.add_labels(world.repo, number, ["not-sent"])
    assert len(dry.writes) == 3
    assert world.forge.pr(world.repo, number)["title"] == "A change" and world.forge.labels(world.repo, number) == []
    assert world.forge.comments(world.repo, number) == []


def check_a_missing_pull_request_is_a_refusal_not_an_empty_answer(world):
    try:
        world.forge.pr(world.repo, 999)
    except CockpitError:
        return
    raise AssertionError("a pull request that is not there was read")


def check_it_says_what_it_is_and_what_it_has(world):
    forge = world.forge
    assert forge.kind and forge.me() and forge.repo(world.repo) == f"{forge.org}/{world.repo}" and forge.repo("other/name") == "other/name"
    assert set(forge.capabilities()) <= set(base.CAPABILITIES)
    assert {base.PULL_REQUESTS, base.DRAFT, base.REVIEW_THREADS, base.PENDING_REVIEWS, base.REACTIONS, base.CHECKS, base.DIFF} <= set(forge.capabilities())
    assert isinstance(forge.hosts(), list) and isinstance(type(forge).cli_deny(), tuple)
    assert forge.branch_url(world.repo, "work/one").startswith(forge.url(world.repo))
    assert forge.review_url(world.repo, 4, 9).startswith(forge.url(world.repo, 4)) and forge.run_url(world.repo, 5).startswith(forge.url(world.repo))


CHECKS = [value for name, value in sorted(globals().items()) if name.startswith("check_")]
