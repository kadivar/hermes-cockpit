# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A plugin that moves a ticket along asks cockpit where its code is, what its gates said and of which commit, and what
waits to be published, instead of looking for any of it itself."""

import subprocess

import pytest

from cockpitlib import plugin_api, repo_gates
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from cockpitlib.paths import pack_path, worktree_of

TICKET = "ABC-7"


def _git(folder, *args) -> str:
    done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def _checkout(env, repo: str) -> str:
    folder = worktree_of(TICKET, repo)
    _git(env["root"] / "repos" / repo, "worktree", "add", "-q", "-b", "abc-7-work", folder)
    return folder


def _with_gates(commands: list) -> tuple:
    pack = load(pack_path())
    repo = pack["repos"]["repos"][0]
    repo["gates"], repo["failures"] = commands, [r"^FAILED (\S+)"]
    return pack, repo["name"]


def test_a_gate_run_keeps_the_commit_it_judged(env):
    pack, repo = _with_gates(["true"])
    folder = _checkout(env, repo)
    assert plugin_api.ticket_gate(TICKET, repo, pack=pack) == {
        **{"gates": True, "status": "", "commit": "", "clean": True, "code": 0, "failures": [], "new": [], "log": ""}
    }
    repo_gates.run_gates(pack, repo, ticket=TICKET)
    said = plugin_api.ticket_gate(TICKET, repo, pack=pack)
    where = plugin_api.ticket_checkout(TICKET, repo, pack=pack)
    assert (said["status"], said["code"], said["commit"]) == ("done", 0, _git(folder, "rev-parse", "HEAD"))
    assert said["clean"] and where["path"] == folder and where["commit"] == said["commit"]
    assert where["branch"] == "abc-7-work" and where["base"]


def test_a_red_gate_names_what_is_new_and_a_moving_checkout_is_judged_at_no_commit(env):
    pack, repo = _with_gates(["echo FAILED one; exit 3"])
    folder = _checkout(env, repo)
    repo_gates.run_gates(pack, repo, ticket=TICKET)
    said = plugin_api.ticket_gate(TICKET, repo, pack=pack)
    assert (said["code"], said["failures"], said["new"]) == (3, ["one"], ["one"])
    pack, _ = _with_gates(["echo x > left-behind"])
    repo_gates.run_gates(pack, repo, ticket=TICKET, run_id="later")
    said = plugin_api.ticket_gate(TICKET, repo, pack=pack)
    assert (said["commit"], said["clean"]) == ("", False)
    assert not plugin_api.ticket_checkout(TICKET, repo, pack=pack)["clean"] and folder


def test_a_ticket_without_a_checkout_or_a_repo_of_no_pack_is_said_plainly(env):
    pack, repo = _with_gates([])
    where = plugin_api.ticket_checkout("ABC-9", repo, pack=pack)
    assert (where["path"], where["commit"]) == ("", "")
    assert plugin_api.ticket_gate("ABC-9", repo, pack=pack)["gates"] is False
    with pytest.raises(CockpitError, match="not a repo of this pack"):
        plugin_api.ticket_gate(TICKET, "no-such-repo", pack=pack)


def test_a_tickets_drafts_are_listed_in_the_order_they_publish(env, monkeypatch):
    from cockpitlib import intents

    row = {"ticket": TICKET, "status": "endorsed", "agent_summary": "s", "created_by": "worker-1"}
    rows = [
        {**row, "id": f"{TICKET}/1-open-pr", "type": "open-pr", "payload": {"repo": "r", "head": "b", "base": "main"}},
        {
            **row,
            "id": f"{TICKET}/2-push-branch",
            "type": "push-branch",
            "payload": {"repo": "r", "branch": "b", "sha": "c0"},
        },
    ]
    monkeypatch.setattr(intents, "all_intents", lambda ticket=None: rows)
    drafts = plugin_api.ticket_drafts(TICKET)
    assert [item["type"] for item in drafts] == ["push-branch", "open-pr"]
    assert drafts[0]["commit"] == "c0" and drafts[1]["branch"] == "b" and drafts[1]["base"] == "main"


def test_an_inbox_row_names_the_drafts_it_stands_for(env):
    from cockpitlib.inbox import rows

    plugin_api.inbox_row("tides", {"id": "r", "what": "two drafts", "intents": [f"{TICKET}/1-push-branch"]})
    assert rows()[0]["intents"] == [f"{TICKET}/1-push-branch"]
    with pytest.raises(CockpitError, match="intents is a list"):
        plugin_api.inbox_row("tides", {"id": "r", "what": "two drafts", "intents": "all"})
