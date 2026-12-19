# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Jira tracker reads past rows that are not the one it looks for (an attachment without a name, a comment under
another title, a sprint that is not active), and a dry run records its writes without making them or linking a file
it did not upload."""

import pytest

from cockpitlib import trackers
from cockpitlib.errors import CockpitError
from cockpitlib.tracker import ConnectorTracker
from tests.support.fake_jira import Jira, serve

AUTH = ["TRACKER_EMAIL", "TRACKER_AUTH"]


@pytest.fixture
def rest(jira, monkeypatch):
    """The REST tracker over the local Jira stand-in, with credentials from this shell."""
    monkeypatch.setenv("TRACKER_EMAIL", "alice@example.test")
    monkeypatch.setenv("TRACKER_AUTH", "token-1")

    def make(dry_run=False):
        return trackers.make({"kind": "jira", "url": jira.url, "auth_env": AUTH, "project": "TASK"}, dry_run)

    return make


def test_an_attachment_row_without_a_name_or_an_id_is_not_listed_as_a_file_the_issue_has(rest, jira):
    jira.issue("TASK-100")["attachments"] = [
        {"id": 1, "filename": "", "size": 5},
        {"id": None, "filename": "lost.png", "size": 5},
        {"id": 7, "filename": "shot.png", "size": 3},
    ]

    assert rest()._attachments("TASK-100") == {"shot.png": ("7", 3)}


def test_a_comment_is_found_by_the_title_it_starts_with_whatever_comes_before_it(rest, jira):
    comments = jira.issue("TASK-100")["comments"]
    comments["1"] = {"id": "1", "body": "Unrelated note"}
    comments["2"] = {
        "id": "2",
        "body": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Other"}]}]},
    }
    comments["3"] = {"id": "3", "body": "  progress: day two"}

    assert rest().find_comment("TASK-100", "Progress") == "3"
    assert rest().find_comment("TASK-100", "Release notes") == ""


def test_a_dry_run_comment_with_a_file_records_the_upload_and_links_nothing_it_did_not_make(rest, jira, bare):
    (bare["workspace"] / "shot.png").write_bytes(b"png-bytes")
    jira.issue("TASK-100")
    tracker = rest(dry_run=True)
    steps = {}

    url, out, made = tracker.comment(
        {"ticket": "TASK-100", "payload": {"issue": "TASK-100", "body": "See shot.png", "attach": ["shot.png"]}},
        steps,
    )

    assert out == "would be posted on TASK-100" and made == {}
    assert steps == {"attach:shot.png": "shot.png"}
    assert [write["path"] for write in tracker.writes] == [
        "/rest/api/3/issue/TASK-100/attachments",
        "/rest/api/2/issue/TASK-100/comment",
    ]
    assert jira.issues["TASK-100"]["attachments"] == [] and jira.issues["TASK-100"]["comments"] == {}


def test_a_comment_whose_file_was_uploaded_before_but_is_gone_is_posted_without_a_link_to_it(rest, jira, bare):
    (bare["workspace"] / "shot.png").write_bytes(b"png-bytes")
    jira.issue("TASK-100")
    workspace_file = {"ticket": "TASK-100", "payload": {"issue": "TASK-100", "body": "x", "attach": ["shot.png"]}}
    steps = {"attach:shot.png": "shot.png"}

    _url, out, made = rest().comment(workspace_file, steps)

    # the step says it was uploaded, the issue does not have it: it is not uploaded again and not linked
    assert jira.issues["TASK-100"]["attachments"] == []
    assert "attached shot.png" in out and made["comment"] in jira.issues["TASK-100"]["comments"]


def test_a_dry_run_assignment_is_recorded_and_not_read_back(rest, jira):
    jira.issue("TASK-100", "In Progress")
    tracker = rest(dry_run=True)

    _url, out, _made = tracker.transition({"payload": {"to": "In Review", "assignee": "acct-9"}}, {}, "TASK-100")

    assert out == "would move TASK-100 → Ask for review; assigned acct-9"
    assert [write["path"] for write in tracker.writes] == [
        "/rest/api/3/issue/TASK-100/transitions",
        "/rest/api/3/issue/TASK-100/assignee",
    ]
    assert jira.issues["TASK-100"]["status"] == "In Progress"
    assert "assignee" not in jira.issues["TASK-100"]["fields"]
    assert not [row for row in jira.requests if row["method"] == "GET" and "fields=assignee" in row["path"]]


class _Sprints(Jira):
    """A tracker whose open-sprint search answers the sprints it was given, one list per issue."""

    def __init__(self, per_issue):
        super().__init__()
        self.per_issue = per_issue

    def handle(self, method, path, body, raw):
        if path.startswith("/rest/api/3/search/jql"):
            return 200, {"issues": [{"fields": {"customfield_200": sprints}} for sprints in self.per_issue]}
        return super().handle(method, path, body, raw)


def _sprint_tracker(monkeypatch, per_issue):
    monkeypatch.setenv("TRACKER_EMAIL", "alice@example.test")
    monkeypatch.setenv("TRACKER_AUTH", "token-1")
    stand_in = _Sprints(per_issue)
    url, stop = serve(stand_in)
    return trackers.make({"kind": "jira", "url": url, "auth_env": AUTH}), stop


def test_the_active_sprint_is_the_one_in_state_active_among_closed_and_future_ones(monkeypatch):
    tracker, stop = _sprint_tracker(
        monkeypatch,
        [
            [{"id": 5, "state": "closed"}],
            [{"id": 6, "state": "future"}, {"id": 7, "state": "active"}],
        ],
    )
    try:
        assert tracker._active_sprint("TASK", "customfield_200") == 7
    finally:
        stop()


def test_no_active_sprint_among_the_open_search_rows_is_an_error_naming_the_project(monkeypatch):
    tracker, stop = _sprint_tracker(monkeypatch, [[{"id": 5, "state": "closed"}], [{"id": 6, "state": "future"}], None])
    try:
        with pytest.raises(CockpitError, match="^no active sprint in TASK$"):
            tracker._active_sprint("TASK", "customfield_200")
    finally:
        stop()


def test_the_connector_reads_an_issue_with_no_field_list_when_the_call_names_none():
    calls = []

    def call(connector, tool, arguments):
        calls.append((connector, tool, arguments))
        return {"key": arguments["issue_id_or_key"]}

    tracker = ConnectorTracker({"url": "https://tracker.example.test", "project": "TASK"}, call=call)

    assert tracker._request("GET", "/rest/api/3/issue/TASK-1") == {"key": "TASK-1"}
    assert calls == [("jira", "GET_ISSUE", {"issue_id_or_key": "TASK-1"})]
