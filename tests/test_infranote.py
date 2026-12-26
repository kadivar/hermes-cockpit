# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A lane may not write an infrastructure path: it leaves a patch in a note, and the human applies that one diff."""

import os
import subprocess

import pytest

from cockpitlib import infra_note
from cockpitlib.errors import CockpitError


def _git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def note(tmp_path, monkeypatch):
    repo = tmp_path / "wt" / "api"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "bump/x")
    _git(repo, "config", "user.email", "me@example.test")
    _git(repo, "config", "user.name", "Me")
    (repo / ".ci").mkdir()
    (repo / ".ci" / "run.yml").write_text("node: 18\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    patch = tmp_path / "ws" / "records" / "qa" / "BATCH-1" / "node.patch"
    patch.parent.mkdir(parents=True)
    patch.write_text("--- a/.ci/run.yml\n+++ b/.ci/run.yml\n@@ -1 +1 @@\n-node: 18\n+node: 22\n", encoding="utf-8")
    intent = {
        "id": "BATCH-1/009-infra-note",
        "ticket": "BATCH-1",
        "type": "infra-note",
        "status": "pending",
        "created_by": "reviewer-2",
        "card_id": "c-9",
        "agent_summary": "Run the e2e job on Node 22",
        "payload": {"repo": "api", "branch": "bump/x", "patch_file": str(patch), "waits_for": "BATCH-1/002-pr-edit"},
    }
    made = []
    from cockpitlib import outbox, paths, worktree

    monkeypatch.setattr(infra_note, "load", lambda _id: intent)
    monkeypatch.setattr(infra_note, "save", lambda _row: None)
    monkeypatch.setattr(infra_note, "log", lambda _line: None)
    monkeypatch.setattr(paths, "workspace", lambda *_: str(tmp_path / "ws"))
    monkeypatch.setattr(worktree, "_checkout", lambda _ticket, _repo, _pack=None: str(repo))
    monkeypatch.setattr(
        outbox,
        "create",
        lambda _pack, ticket, kind, card, summary, payload, created_by="human", **_more: (
            made.append((ticket, kind, card, payload, created_by)) or {"id": "BATCH-1/010-push-branch"}
        ),
    )
    return {"repo": repo, "intent": intent, "made": made, "patch": patch}


def test_the_human_applies_the_patch_as_their_commit_and_its_push_is_filed(note):
    done = infra_note.apply({}, "BATCH-1/009-infra-note")
    assert done["files"] == [".ci/run.yml"] and done["push"] == "BATCH-1/010-push-branch"
    assert (note["repo"] / ".ci" / "run.yml").read_text(encoding="utf-8") == "node: 22\n"
    assert _git(note["repo"], "log", "-1", "--format=%an|%s") == "Me|Run the e2e job on Node 22"
    assert "reviewer-2 wrote the patch" in _git(note["repo"], "log", "-1", "--format=%b")
    assert note["made"] == [
        (
            "BATCH-1",
            "push-branch",
            "c-9",
            {"repo": "api", "branch": "bump/x", "waits_for": "BATCH-1/002-pr-edit"},
            "human",
        )
    ]
    assert (
        note["intent"]["status"] == "published-manually" and note["intent"]["history"][-1]["commit"] == done["commit"]
    )


def test_what_waited_for_the_note_waits_for_the_push_that_carries_it(note, monkeypatch):
    from cockpitlib import intents

    waiting = {"id": "BATCH-1/011-pr-comment", "status": "pending", "payload": {"waits_for": "BATCH-1/009-infra-note"}}
    elsewhere = {"id": "BATCH-1/012-pr-comment", "status": "pending", "payload": {"waits_for": "BATCH-1/003-pr-edit"}}
    closed = {"id": "BATCH-1/013-pr-comment", "status": "published", "payload": {"waits_for": "BATCH-1/009-infra-note"}}
    push = {"id": "BATCH-1/010-push-branch", "status": "pending", "payload": {"waits_for": "BATCH-1/009-infra-note"}}
    saved = []
    monkeypatch.setattr(intents, "all_intents", lambda _ticket=None: [waiting, elsewhere, closed, push])
    monkeypatch.setattr(infra_note, "save", lambda row: saved.append(row["id"]))

    infra_note.apply({}, "BATCH-1/009-infra-note")

    assert waiting["payload"]["waits_for"] == "BATCH-1/010-push-branch"
    assert waiting["history"][-1]["event"].startswith(
        "waits for BATCH-1/010-push-branch: the note BATCH-1/009-infra-note"
    )
    assert elsewhere["payload"]["waits_for"] == "BATCH-1/003-pr-edit", "what waits for something else is left alone"
    assert closed["payload"]["waits_for"] == "BATCH-1/009-infra-note", "an intent that is no longer open is left alone"
    assert push["payload"]["waits_for"] == "BATCH-1/009-infra-note", "the push itself is never re-pointed at itself"
    assert saved.count("BATCH-1/011-pr-comment") == 1 and "BATCH-1/012-pr-comment" not in saved


def test_a_lane_never_applies_it_and_a_note_without_a_patch_is_not_applied(note, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    with pytest.raises(CockpitError, match="stay with the human"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    monkeypatch.delenv("COCKPIT_LANE")
    note["intent"]["payload"].pop("patch_file")
    with pytest.raises(CockpitError, match="carries no patch"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    assert infra_note.patch_of(note["intent"]) == {}


def test_a_patch_that_does_not_apply_or_a_dirty_checkout_leaves_the_checkout_as_it_was(note):
    head = _git(note["repo"], "rev-parse", "HEAD")
    note["patch"].write_text(
        "--- a/.ci/run.yml\n+++ b/.ci/run.yml\n@@ -1 +1 @@\n-node: 16\n+node: 22\n", encoding="utf-8"
    )
    with pytest.raises(CockpitError, match="does not apply"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    assert (
        _git(note["repo"], "rev-parse", "HEAD") == head
        and _git(note["repo"], "status", "--porcelain") == ""
        and note["made"] == []
    )
    (note["repo"] / "left.txt").write_text("someone's work\n", encoding="utf-8")
    with pytest.raises(CockpitError, match="not committed"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    assert os.path.isfile(note["repo"] / "left.txt")
    note["intent"]["status"] = "dropped"
    os.remove(note["repo"] / "left.txt")
    with pytest.raises(CockpitError, match="only an open note"):
        infra_note.apply({}, "BATCH-1/009-infra-note")


@pytest.fixture
def at_home(note, monkeypatch):
    """The note's repository is the workspace itself: no ticket checkout, and records nobody has committed."""
    from cockpitlib import paths, worktree

    repo = note["repo"]
    monkeypatch.setattr(paths, "workspace", lambda *_: str(repo))
    monkeypatch.setattr(worktree, "dest", lambda _ticket, _repo: str(repo / "no-such-checkout"))
    monkeypatch.setattr(worktree, "repo_source", lambda _pack, _name: str(repo))
    (repo / "record.md").write_text("not committed\n", encoding="utf-8")
    return note


def test_a_note_on_the_workspace_commits_only_the_patch_and_files_no_push(at_home):
    done = infra_note.apply({}, "BATCH-1/009-infra-note")
    assert done["files"] == [".ci/run.yml"] and done["push"] == "" and at_home["made"] == []
    assert _git(at_home["repo"], "show", "--name-only", "--format=%s", "HEAD").split("\n")[-1] == ".ci/run.yml"
    assert _git(at_home["repo"], "status", "--porcelain") == "?? record.md"
    assert at_home["intent"]["status"] == "published-manually"


def test_the_workspace_is_never_switched_and_a_changed_file_is_never_overwritten(at_home):
    at_home["intent"]["payload"]["branch"] = "other"
    with pytest.raises(CockpitError, match="never switched"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    at_home["intent"]["payload"]["branch"] = "bump/x"
    (at_home["repo"] / ".ci" / "run.yml").write_text("node: 20\n", encoding="utf-8")
    with pytest.raises(CockpitError, match="not committed"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    assert (at_home["repo"] / ".ci" / "run.yml").read_text(encoding="utf-8") == "node: 20\n"


def test_a_refused_commit_leaves_the_workspace_as_it_was(at_home):
    hook = at_home["repo"] / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    head = _git(at_home["repo"], "rev-parse", "HEAD")
    with pytest.raises(CockpitError, match="refused"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    assert _git(at_home["repo"], "rev-parse", "HEAD") == head
    assert _git(at_home["repo"], "status", "--porcelain") == "?? record.md"


def test_the_commit_takes_the_packs_git_settings(at_home, monkeypatch):
    # a service cannot reach the person's signing key; the pack says its own commits are unsigned
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    for name, value in (("commit.gpgsign", "true"), ("gpg.format", "ssh"), ("gpg.ssh.program", "false")):
        _git(at_home["repo"], "config", name, value)
    _git(at_home["repo"], "config", "user.signingkey", "key::ssh-ed25519 AAAA")
    with pytest.raises(CockpitError, match="refused"):
        infra_note.apply({}, "BATCH-1/009-infra-note")
    pack = {"agent_credentials": {"git_config": [["commit.gpgsign", "false"]]}}
    assert infra_note.apply(pack, "BATCH-1/009-infra-note")["files"] == [".ci/run.yml"]


def test_a_send_back_that_needs_code_goes_to_a_worker_with_its_own_instruction():
    from cockpitlib import gate

    said = gate.CODE_BODY.format(
        id="BATCH-1/054-pr-review-submit",
        type="pr-review-submit",
        instruction="add the workflow fix",
        evidence="",
        writer="reviewer-2",
    )
    assert (
        "You did not write BATCH-1/054-pr-review-submit" in said
        and "infra-note" in said
        and "reviewer-2 then redoes" in said
    )
