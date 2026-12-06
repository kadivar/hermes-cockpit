# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pushed branch whose PR has merged is not asked about again by PR discovery.

Discovery asks the forge, once per pass, for an open PR on each branch the pipeline pushed, unless the ticket already has
an open record of a PR from that branch. A merged record did not count, and an intent is kept forever: every branch whose
PR merged (every bump branch, every finished ticket's branch) was asked about on every pass for good, one forge call each,
with nothing left to find.
"""

import json
import os


def _push(branch):
    return {
        "type": "push-branch",
        "status": "published",
        "ticket": "TASK-100",
        "payload": {"repo": "api", "branch": branch},
    }


def _record(number, head, state):
    from cockpitlib.pr_watch import record_path

    path = record_path("TASK-100", "api", number)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "repo": "api",
                "number": number,
                "head": head,
                "state": state,
                "merged": state == "merged",
                "role": "author",
            },
            handle,
        )


class Forge:
    def __init__(self):
        self.asked = []

    def repo(self, name):
        return f"org/{name}"

    def get(self, path):  # the seam asks for a branch's open PRs as `pulls?state=open&head=<owner>:<branch>`
        self.asked.append(path.split("&head=", 1)[1].split(":", 1)[1])
        return []


def _asked(monkeypatch, rows):
    from cockpitlib import pr_watch

    monkeypatch.setattr(pr_watch, "all_intents", lambda *_a: rows)
    forge = Forge()
    pr_watch.discover({"forge": {"discover_prs": True}}, forge)
    return forge.asked


def test_a_branch_whose_pr_merged_is_not_asked_about_again(bare, monkeypatch):
    _record(7, "work/TASK-100", "merged")
    assert _asked(monkeypatch, [_push("work/TASK-100")]) == [], "its PR merged: nothing is left to find on that branch"


def test_a_branch_whose_pr_was_closed_unmerged_is_still_asked_about(bare, monkeypatch):
    _record(7, "work/TASK-100", "closed")
    # closed is not merged: the work goes on, and a new PR from the same branch must still be found
    assert _asked(monkeypatch, [_push("work/TASK-100")]) == ["work/TASK-100"]


def test_a_branch_with_an_open_pr_is_not_asked_about_as_before(bare, monkeypatch):
    _record(7, "work/TASK-100", "open")
    assert _asked(monkeypatch, [_push("work/TASK-100")]) == []


def test_only_the_branch_whose_pr_merged_leaves(bare, monkeypatch):
    _record(7, "work/TASK-100", "merged")
    rows = [_push("work/TASK-100"), _push("work/TASK-100-part-2")]
    assert _asked(monkeypatch, rows) == ["work/TASK-100-part-2"], "a merged PR on one branch says nothing of another"
