# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Looking whether a checkout changed is a walk over file times, which threads only slow down. The Tickets page looks on
the thread that asked, and runs side by side only the git of the checkouts that need it."""

import os
import subprocess
import threading

from cockpitlib import worktree
from cockpitlib.pack import load
from cockpitlib.paths import wt
from tests.support.both_packs import PACKS


def test_the_page_looks_on_one_thread_and_asks_git_only_where_something_changed(bare, monkeypatch):
    from dashboard.cockpit.routes import pages as routes

    for ticket in ("TASK-1", "TASK-2"):
        for repo in ("api", "web"):
            path = os.path.join(wt(), ticket, repo)
            subprocess.run(["git", "init", "-q", "-b", "main", path], check=True, capture_output=True)
            who = ["-c", "user.email=t@example.test", "-c", "user.name=t"]
            commit = ["git", "-C", path, *who, "commit", "-q", "--allow-empty", "-m", "one"]
            subprocess.run(commit, check=True, capture_output=True)
    monkeypatch.setenv("COCKPIT_PACK", PACKS[0])
    monkeypatch.setattr(
        "cockpitlib.intents.all_intents",
        lambda *_a: [{"id": f"{key}/1", "ticket": key} for key in ("TASK-1", "TASK-2")],
    )
    monkeypatch.setattr("cockpitlib.kanban.board_cards", lambda *_a, **_k: [])
    monkeypatch.setattr("cockpitlib.tracker.titles", lambda _p, keys: {key: "" for key in keys})
    looked, asked = [], []
    signature, refs = worktree._signature, worktree._refs_of
    monkeypatch.setattr(worktree, "_signature", lambda p: looked.append(threading.current_thread()) or signature(p))
    monkeypatch.setattr(worktree, "_refs_of", lambda p: asked.append(p) or refs(p))

    first = routes._ticket_index(load(PACKS[0]))

    assert set(looked) == {threading.current_thread()}
    assert len(looked) == 4 and len(asked) == 4
    assert [row["repo"] for row in first["TASK-2"]["worktrees"]] == ["api", "web"]

    del looked[:], asked[:]
    assert routes._ticket_index(load(PACKS[0])) == first
    assert len(looked) == 4 and asked == []
