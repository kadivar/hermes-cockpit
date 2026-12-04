# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A PR the human only reviews leaves the watch once it is merged, with no ticket-done intent.

The ticket-done intent covers the human's own PRs: `_ticket_done` reads the author records only, so a ticket that only
reviews never gets one. The watch waited for it all the same, and an intent is kept forever: every reviewed PR stayed in
the watch for good, read from the forge on every pass long after its merge.
"""

import json
import os


def _intent(name, data):
    from cockpitlib.paths import outbox

    folder = os.path.join(outbox(), "TASK-100")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
        json.dump({"ticket": "TASK-100", **data}, handle)


def _record(number, state, role):
    from cockpitlib.pr_watch import record_path

    path = record_path("TASK-100", "api", number)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"repo": "api", "number": number, "state": state, "merged": state == "merged", "role": role}, handle)


def test_a_merged_pr_the_human_only_reviews_leaves_the_watch_without_a_ticket_done(bare):
    from cockpitlib.pr_watch import watched

    _intent("004-pr-review-submit.json", {"type": "pr-review-submit", "payload": {"repo": "api", "number": 4}})
    _record(4, "open", "reviewer")
    assert ("TASK-100", "api", 4) in watched(), "an open PR under review is watched"

    _record(4, "merged", "reviewer")
    assert ("TASK-100", "api", 4) not in watched(), "merged: no ticket-done will ever come for a PR the human reviews"


def test_a_closed_pr_the_human_only_reviews_stays_in_the_watch(bare):
    from cockpitlib.pr_watch import watched

    _intent("004-pr-review-submit.json", {"type": "pr-review-submit", "payload": {"repo": "api", "number": 4}})
    _record(4, "closed", "reviewer")
    # closed is not merged: GitHub reopens a closed PR, and nothing re-reads a record once its PR has left the watch
    assert ("TASK-100", "api", 4) in watched()


def test_a_merged_pr_of_the_humans_own_still_waits_for_the_ticket_done(bare):
    from cockpitlib.pr_watch import watched

    _intent("004-open-pr.json", {"type": "open-pr", "payload": {"repo": "api", "number": 5}})
    _record(5, "merged", "author")
    assert ("TASK-100", "api", 5) in watched(), "the human's own PR leaves only with its ticket-done intent"

    _intent("010-ticket-done.json", {"type": "ticket-done", "payload": {}})
    assert ("TASK-100", "api", 5) not in watched()


def test_a_merged_pr_with_no_role_written_is_the_humans_own(bare):
    from cockpitlib.pr_watch import record_path, watched

    _intent("004-open-pr.json", {"type": "open-pr", "payload": {"repo": "api", "number": 6}})
    path = record_path("TASK-100", "api", 6)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"repo": "api", "number": 6, "state": "merged", "merged": True}, handle)
    # an older record carries no role: it reads as the author's, as `_ticket_done` reads it, and waits as before
    assert ("TASK-100", "api", 6) in watched()
