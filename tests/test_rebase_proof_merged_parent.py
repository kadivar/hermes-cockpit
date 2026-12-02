# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A rebase-only push after a stacked parent landed in the base: the parent leaves the branch, nothing else may change."""

import subprocess

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.git_push import rebase_proof


def _git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


def _commit(folder, name, text, message):
    (folder / name).write_text(text)
    _git(folder, "add", name)
    _git(folder, "commit", "-q", "-m", message)
    return _git(folder, "rev-parse", "HEAD")


@pytest.fixture
def stacked(tmp_path):
    """main: A. Another ticket's branch: A + P. Ours, stacked: A + P + O, pushed. Then main gains X and P' (P squashed)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")
    _commit(repo, "base.txt", "a\n", "A")
    _git(repo, "checkout", "-q", "-b", "ours")
    _commit(repo, "parent.txt", "p\n", "P: the other ticket")
    remote = _commit(repo, "own.txt", "o\n", "O: this ticket")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "other.txt", "x\n", "X: unrelated")
    _commit(repo, "parent.txt", "p\n", "P (squash-merged)")
    return repo, remote


def test_a_parent_that_landed_in_the_base_leaves_the_branch_and_the_rebase_is_still_proven(stacked):
    repo, remote = stacked
    _git(repo, "checkout", "-q", "-b", "rebased", "main")
    _git(repo, "cherry-pick", remote)
    payload = {"remote_sha": remote, "base": "main", "sha": _git(repo, "rev-parse", "HEAD")}

    said = rebase_proof(str(repo), payload)

    assert (
        "rebase of 1 commit(s)" in said
        and "patches identical" in said
        and "1 commit(s) already in the base dropped" in said
    )
    assert len(payload["dropped_in_base"]) == 1


def test_a_content_change_is_still_refused_when_a_parent_landed(stacked):
    repo, remote = stacked
    _git(repo, "checkout", "-q", "-b", "rebased", "main")
    _git(repo, "cherry-pick", remote)
    _commit(repo, "own.txt", "o changed\n", "O: this ticket, changed")
    payload = {"remote_sha": remote, "base": "main", "sha": _git(repo, "rev-parse", "HEAD")}

    with pytest.raises(
        CockpitError,
        match=r"patches differ \(2 on the remote, 2 on the branch, 1 of the remote's already in the base\)",
    ):
        rebase_proof(str(repo), payload)


def test_a_parent_that_did_not_land_cannot_be_dropped_by_a_rebase_only_push(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")
    _commit(repo, "base.txt", "a\n", "A")
    _git(repo, "checkout", "-q", "-b", "ours")
    _commit(repo, "parent.txt", "p\n", "P")
    remote = _commit(repo, "own.txt", "o\n", "O")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "other.txt", "x\n", "X")
    _git(repo, "checkout", "-q", "-b", "rebased", "main")
    _git(repo, "cherry-pick", remote)
    payload = {"remote_sha": remote, "base": "main", "sha": _git(repo, "rev-parse", "HEAD")}

    with pytest.raises(CockpitError, match=r"patches differ \(2 on the remote, 1 on the branch\)"):
        rebase_proof(str(repo), payload)


def _stack(tmp_path):
    """main: A. Ours, stacked on another branch: A + P1 + P2 + O, pushed (remote). Returns the repo and the remote tip."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")
    _commit(repo, "base.txt", "a\n", "A")
    _git(repo, "checkout", "-q", "-b", "parent")
    _commit(repo, "parent.txt", "p1\n", "P1")
    _commit(repo, "parent.txt", "p1\np2\n", "P2")
    _git(repo, "checkout", "-q", "-b", "ours")
    remote = _commit(repo, "own.txt", "o\n", "O")
    return repo, remote


def _rebase_onto_main(repo, remote):
    _git(repo, "checkout", "-q", "-b", "rebased", "main")
    _git(repo, "cherry-pick", remote)
    return {"remote_sha": remote, "base": "main", "sha": _git(repo, "rev-parse", "HEAD")}


def test_a_parent_merged_with_a_merge_commit_leaves_the_branch_through_the_merge_base(tmp_path):
    repo, remote = _stack(tmp_path)
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "other.txt", "x\n", "X")
    _git(repo, "merge", "-q", "--no-ff", "-m", "Merge parent", "parent")
    payload = _rebase_onto_main(repo, remote)

    said = rebase_proof(str(repo), payload)

    # The parent's own commits are in the base now, so the old merge-base already sits past them: nothing to drop.
    assert "rebase of 1 commit(s)" in said and "patches identical" in said and "dropped" not in said
    assert "dropped_in_base" not in payload


def test_a_parent_squashed_from_several_commits_is_not_recognised_and_the_refusal_says_what_to_do(tmp_path):
    repo, remote = _stack(tmp_path)
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "parent.txt", "p1\np2\n", "P (squash of P1 and P2)")
    payload = _rebase_onto_main(repo, remote)

    with pytest.raises(CockpitError, match=r"patches differ \(3 on the remote, 1 on the branch\).*normal push"):
        rebase_proof(str(repo), payload)


def test_a_partly_landed_parent_drops_only_the_commit_whose_patch_is_in_the_base(tmp_path):
    repo, remote = _stack(tmp_path)
    p1 = _git(repo, "rev-parse", "parent~1")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "other.txt", "x\n", "X")
    _git(repo, "cherry-pick", p1)
    payload = _rebase_onto_main(repo, remote)

    with pytest.raises(CockpitError, match=r"3 on the remote, 1 on the branch, 1 of the remote's already in the base"):
        rebase_proof(str(repo), payload)


def test_a_remote_that_moved_on_after_the_intent_is_refused_even_when_a_parent_landed(stacked):
    """The push re-runs the proof on the live remote tip: a commit someone added there is not dropped by the rebase."""
    repo, remote = stacked
    _git(repo, "checkout", "-q", "-b", "racer", remote)
    raced = _commit(repo, "race.txt", "r\n", "R: pushed by someone else")
    _git(repo, "checkout", "-q", "-b", "rebased", "main")
    _git(repo, "cherry-pick", remote)
    payload = {"remote_sha": raced, "base": "main", "sha": _git(repo, "rev-parse", "HEAD")}

    with pytest.raises(CockpitError, match=r"3 on the remote, 1 on the branch, 1 of the remote's already in the base"):
        rebase_proof(str(repo), payload)


def test_a_merge_commit_in_the_base_does_not_stand_for_a_dropped_patch(stacked):
    repo, remote = stacked
    _git(repo, "checkout", "-q", "-b", "side", "main~2")
    _commit(repo, "side.txt", "s\n", "S")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "Merge side", "side")
    payload = _rebase_onto_main(repo, remote)

    said = rebase_proof(str(repo), payload)

    assert "1 commit(s) already in the base dropped" in said and len(payload["dropped_in_base"]) == 1
