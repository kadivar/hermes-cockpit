# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Tickets page asks git about every checkout of every ticket each time the Desktop asks for it. A checkout nothing
happened in is answered from the last read; a commit, a branch switch, a push or a fetch shows at once, and an edit
that git records nowhere within a minute."""

import os
import shutil
import subprocess

import pytest

from cockpitlib import worktree
from cockpitlib.paths import wt


def _git(folder, *args) -> str:
    who = ("-c", "user.email=t@example.test", "-c", "user.name=t")
    done = subprocess.run(["git", "-C", str(folder), *who, *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _write(folder, name: str, text: str = "x\n") -> None:
    with open(os.path.join(str(folder), name), "w", encoding="utf-8") as handle:
        handle.write(text)


def _commit(folder, name: str) -> None:
    _write(folder, name)
    _git(folder, "add", name)
    _git(folder, "commit", "-q", "-m", name)


@pytest.fixture(params=["clone", "linked worktree"])
def checkout(request, bare, tmp_path):
    """The checkout of TASK-7, a clone of its own or a linked worktree, over a remote."""
    origin, source = tmp_path / "origin.git", tmp_path / "source"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(source)], check=True, capture_output=True)
    _commit(source, "one.txt")
    _git(source, "push", "-q", "origin", "HEAD:main")
    path = os.path.join(wt(), "TASK-7", "api")
    if request.param == "clone":
        subprocess.run(["git", "clone", "-q", str(origin), path], check=True, capture_output=True)
        _git(path, "checkout", "-q", "-b", "dev/TASK-7")
    else:
        _git(source, "worktree", "add", "-q", "-b", "dev/TASK-7", path)
    return path


@pytest.fixture
def runs(monkeypatch):
    """Every git the status runs."""
    seen = []
    real = subprocess.run
    monkeypatch.setattr(worktree.subprocess, "run", lambda argv, *a, **k: seen.append(argv) or real(argv, *a, **k))
    return seen


def _shown() -> dict:
    [row] = worktree.worktree_status("TASK-7")
    return {key: row[key] for key in ("branch", "unpushed", "dirty")}


def test_a_checkout_nothing_happened_in_is_not_read_again(checkout, runs):
    first = worktree.worktree_status("TASK-7")
    del runs[:]

    assert worktree.worktree_status("TASK-7") == first
    assert runs == []


def test_what_git_records_shows_at_once(checkout, tmp_path):
    assert _shown() == {"branch": "dev/TASK-7", "unpushed": 0, "dirty": 0}
    _commit(checkout, "two.txt")
    assert _shown() == {"branch": "dev/TASK-7", "unpushed": 1, "dirty": 0}
    _git(checkout, "commit", "-q", "--amend", "-m", "two again")
    assert _shown() == {"branch": "dev/TASK-7", "unpushed": 1, "dirty": 0}
    _git(checkout, "push", "-q", "origin", "HEAD:refs/heads/team/TASK-7")  # a remote branch a folder deep
    assert _shown() == {"branch": "dev/TASK-7", "unpushed": 0, "dirty": 0}
    _commit(checkout, "three.txt")
    _git(checkout, "push", "-q", "origin", "HEAD:refs/heads/team/TASK-7")  # and again, into the folder it made
    assert _shown() == {"branch": "dev/TASK-7", "unpushed": 0, "dirty": 0}
    _git(checkout, "checkout", "-q", "-b", "other/name")
    assert _shown() == {"branch": "other/name", "unpushed": 0, "dirty": 0}
    _git(checkout, "checkout", "-q", "--detach")
    assert _shown() == {"branch": "HEAD", "unpushed": 0, "dirty": 0}


def test_a_commit_in_another_checkout_of_the_same_repo_reads_nothing_here(bare, tmp_path, runs):
    source = tmp_path / "source"
    subprocess.run(["git", "init", "-q", "-b", "main", str(source)], check=True, capture_output=True)
    _commit(source, "one.txt")
    mine, theirs = os.path.join(wt(), "TASK-7", "api"), os.path.join(wt(), "TASK-8", "api")
    _git(source, "worktree", "add", "-q", "-b", "dev/TASK-7", mine)
    _git(source, "worktree", "add", "-q", "-b", "dev/TASK-8", theirs)
    worktree.worktree_status("TASK-7")
    _commit(theirs, "two.txt")
    del runs[:]

    worktree.worktree_status("TASK-7")

    assert runs == []


def test_the_checked_out_branch_moved_from_elsewhere_shows_at_once(checkout):
    _commit(checkout, "two.txt")
    assert _shown()["unpushed"] == 1

    _git(checkout, "update-ref", "refs/heads/dev/TASK-7", "HEAD~1")

    assert _shown()["unpushed"] == 0


def test_a_fetch_and_packed_refs_show_at_once(checkout, tmp_path):
    _commit(checkout, "two.txt")
    head = _git(checkout, "rev-parse", "HEAD")
    assert _shown()["unpushed"] == 1
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "origin.git"), str(other)], check=True, capture_output=True)
    _git(other, "fetch", "-q", checkout, head)
    _git(other, "push", "-q", "origin", f"{head}:refs/heads/team/taken")  # somebody else publishes the commit
    assert _shown()["unpushed"] == 1
    _git(checkout, "fetch", "-q", "origin")
    assert _shown()["unpushed"] == 0
    _git(checkout, "pack-refs", "--all")
    assert _shown()["unpushed"] == 0
    _git(checkout, "update-ref", "-d", "refs/remotes/origin/team/taken")
    assert _shown()["unpushed"] == 1


def test_an_edit_shows_within_a_minute_and_the_whole_row_is_read_again_after_ten(checkout, runs, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(worktree, "_now", lambda: clock[0])
    assert _shown()["dirty"] == 0
    _write(checkout, "loose.txt")
    clock[0] += 59
    assert _shown()["dirty"] == 0
    clock[0] += 2
    del runs[:]
    assert _shown()["dirty"] == 1
    assert [argv[3] for argv in runs] == ["status"]
    clock[0] += 600
    del runs[:]
    _shown()
    assert [argv[3] for argv in runs] == ["rev-parse", "rev-list", "status"]


def test_reading_a_checkout_does_not_write_to_it(checkout):
    _write(checkout, "one.txt", "x\n")  # the same text, a new time: git would refresh its index for it
    index = _git(checkout, "rev-parse", "--path-format=absolute", "--git-path", "index")
    before = os.stat(index).st_mtime_ns

    _shown()

    assert os.stat(index).st_mtime_ns == before


def test_a_checkout_that_is_gone_is_not_shown(checkout):
    assert _shown()["branch"] == "dev/TASK-7"
    shutil.rmtree(checkout)

    assert worktree.worktree_status("TASK-7") == []


def test_a_read_that_failed_is_tried_again(checkout, monkeypatch):
    def slow(argv, *args, **kwargs):
        raise subprocess.TimeoutExpired(argv, 20)

    with monkeypatch.context() as patched:
        patched.setattr(worktree.subprocess, "run", slow)
        assert _shown() == {"branch": "", "unpushed": 0, "dirty": 0}

    assert _shown()["branch"] == "dev/TASK-7"


def test_the_kept_reads_are_bounded(checkout, monkeypatch):
    monkeypatch.setattr(worktree, "_KEPT_MOST", 1)
    for name in ("web", "docs"):
        shutil.copytree(checkout, os.path.join(wt(), "TASK-7", name), symlinks=True)

    worktree.worktree_status("TASK-7")

    assert len(worktree._KEPT) == 1
