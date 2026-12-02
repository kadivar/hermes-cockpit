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
