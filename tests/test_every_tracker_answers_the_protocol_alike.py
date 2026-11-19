# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every built-in tracker passes the one conformance suite (tests/tracker_conformance.py): Jira's REST API through the
stand-in on a local port, the pack's command through the starter pack's example, and the local tracker over its files."""
import json
import os

import pytest

from cockpitlib import trackers
from tests.conftest import ROOT
from tests.tracker_conformance import CHECKS, World


class JiraWorld(World):
    first, then = "Backlog", "In Progress"

    def __init__(self, tmp_path, monkeypatch, request):
        from tests.fakejira import Jira, serve
        self.jira = Jira()
        self.jira.stamps = True
        url, stop = serve(self.jira)
        request.addfinalizer(stop)
        monkeypatch.setenv("TRACKER_EMAIL", "human@example.test")
        monkeypatch.setenv("TRACKER_AUTH", "token-1")
        self.config = {"kind": "jira", "url": url, "project": self.project, "auth_env": ["TRACKER_EMAIL", "TRACKER_AUTH"]}
        self.tracker = trackers.make(self.config)

    def dry(self):
        return trackers.make(self.config, dry_run=True)

    def attached(self, key):
        return [row["filename"] for row in self.jira.issues[key]["attachments"]]


class CommandWorld(World):
    first, then = "To Do", "In Review"

    def __init__(self, tmp_path, monkeypatch, request):
        self.state = tmp_path / "starter-state"
        monkeypatch.setenv("COCKPIT_STARTER_STATE", str(self.state))
        self.config = {"kind": "command", "command": [os.path.join(ROOT, "starter", "bin", "tracker")], "reads": ["comments", "me", "status"],
                       "url": "https://tracker.example.test", "project": self.project}
        self.tracker = trackers.make(self.config)

    def dry(self):
        return trackers.make(self.config, dry_run=True)

    def attached(self, key):
        kept = json.loads((self.state / "tracker.json").read_text(encoding="utf-8"))
        return [os.path.basename(path) for row in kept[key]["comments"] for path in row["attach"]]


class LocalWorld(World):
    first, then = "To Do", "In Progress"

    def __init__(self, tmp_path, monkeypatch, request):
        self.config = {"kind": "local", "url": "", "project": self.project, "local": {"root": str(tmp_path / "tickets")}}
        self.tracker = trackers.make(self.config)

    def dry(self):
        return trackers.make(self.config, dry_run=True)

    def attached(self, key):
        return [row["name"] for row in self.tracker.attachments(key)]


WORLDS = {"jira": JiraWorld, "command": CommandWorld, "local": LocalWorld}


def test_every_built_in_tracker_has_a_world_here_or_is_jira_by_another_road():
    # the connector tracker is the REST tracker's own logic with each call made as a connector operation: its tests are
    # tests/test_tracker_connector.py, over the connector's operations
    assert set(WORLDS) | {"connector"} == set(trackers.KINDS)
    assert len(CHECKS) >= 8 and all(check.__name__.startswith("check_") for check in CHECKS)


@pytest.mark.parametrize("check", CHECKS, ids=lambda check: check.__name__[len("check_"):])
@pytest.mark.parametrize("kind", sorted(WORLDS))
def test_a_tracker_passes_the_conformance_check(bare, kind, check, tmp_path, monkeypatch, request):
    world = WORLDS[kind](tmp_path, monkeypatch, request)
    assert world.tracker.kind == kind
    check(world)
