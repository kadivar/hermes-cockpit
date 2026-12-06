# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pre-push hook: it reads what is going out, and with `cockpit.requirePushGrant` it moves nothing until a
person has approved exactly that commit once, in a terminal."""

import json
import os
import pty
import subprocess
import time

from tests.support.git_rules import ROOT, checkout, git

GOOD = "An empty day still gives a standup note."


def _with_remote(tmp_path, **kwargs):
    root = checkout(tmp_path, **kwargs)
    remote = str(tmp_path / "remote.git")
    git(tmp_path, "init", "-q", "--bare", remote)
    git(root, "remote", "add", "origin", remote)
    return root


def _commit(root, message=GOOD, name="notes.txt"):
    with open(os.path.join(root, name), "w", encoding="utf-8") as out:
        out.write(message + "\n")
    git(root, "add", name)
    return git(root, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", message)


def _approve(root, typed):
    """`scripts/git-rules approve origin` in a terminal of its own, with `typed` as the person's answer."""
    parent, child = pty.openpty()
    proc = subprocess.Popen(
        [os.path.join(root, "scripts", "git-rules"), "approve", "origin"],
        cwd=root,
        stdin=child,
        stdout=child,
        stderr=child,
        close_fds=True,
    )
    os.close(child)
    os.write(parent, (typed + "\n").encode())
    code = proc.wait(timeout=30)
    os.close(parent)
    return code


def test_a_push_of_clean_commits_goes_through_when_no_approval_is_asked(tmp_path):
    root = _with_remote(tmp_path)
    _commit(root)
    done = git(root, "push", "origin", "topic")
    assert done.returncode == 0, done.stderr


def test_a_fixup_commit_is_refused_at_the_push(tmp_path):
    root = _with_remote(tmp_path)
    _commit(root, "fixup! " + GOOD)
    done = git(root, "push", "origin", "topic")
    assert done.returncode != 0 and "folded into its commit" in done.stderr


def test_a_commit_made_with_the_hooks_off_is_still_read_at_the_push(tmp_path):
    root = _with_remote(tmp_path)
    _commit(root, "feat: stuff")
    done = git(root, "push", "origin", "topic")
    assert done.returncode != 0 and "full stop" in done.stderr


def test_a_push_to_the_default_branch_is_refused(tmp_path):
    root = _with_remote(tmp_path)
    done = git(root, "push", "origin", "topic:master")
    assert done.returncode != 0 and "takes no direct" in done.stderr


def test_a_failing_quick_check_refuses_the_push(tmp_path):
    root = _with_remote(tmp_path, check="echo the check says no; exit 1")
    _commit(root)
    done = git(root, "push", "origin", "topic")
    assert done.returncode != 0 and "the check says no" in done.stderr


def test_with_approval_required_a_push_without_one_is_refused(tmp_path):
    root = _with_remote(tmp_path)
    git(root, "config", "cockpit.requirePushGrant", "true")
    _commit(root)
    done = git(root, "push", "origin", "topic")
    assert done.returncode != 0 and "no approval for this push" in done.stderr


def test_an_approval_lets_exactly_one_push_of_exactly_that_commit_through(tmp_path):
    root = _with_remote(tmp_path)
    git(root, "config", "cockpit.requirePushGrant", "true")
    _commit(root)
    assert _approve(root, "topic") == 0
    assert git(root, "push", "origin", "topic").returncode == 0
    _commit(root, "Another sentence about behaviour.", "more.txt")
    again = git(root, "push", "origin", "topic")
    assert again.returncode != 0 and "no approval for this push" in again.stderr


def test_an_approval_does_not_cover_a_later_commit(tmp_path):
    root = _with_remote(tmp_path)
    git(root, "config", "cockpit.requirePushGrant", "true")
    _commit(root)
    assert _approve(root, "topic") == 0
    _commit(root, "Another sentence about behaviour.", "more.txt")
    done = git(root, "push", "origin", "topic")
    assert done.returncode != 0 and "the approval is for" in done.stderr


def test_an_approval_runs_out_after_ten_minutes(tmp_path):
    root = _with_remote(tmp_path)
    git(root, "config", "cockpit.requirePushGrant", "true")
    _commit(root)
    assert _approve(root, "topic") == 0
    path = os.path.join(root, ".git", "cockpit-push-grant.json")
    grant = json.load(open(path, encoding="utf-8"))
    grant["expires"] = time.time() - 1
    json.dump(grant, open(path, "w", encoding="utf-8"))
    done = git(root, "push", "origin", "topic")
    assert done.returncode != 0 and "no approval for this push" in done.stderr


def test_an_approval_needs_the_branch_name_typed_and_a_terminal(tmp_path):
    root = _with_remote(tmp_path)
    _commit(root)
    assert _approve(root, "yes") == 1
    assert not os.path.exists(os.path.join(root, ".git", "cockpit-push-grant.json"))
    piped = subprocess.run(
        [os.path.join(root, "scripts", "git-rules"), "approve", "origin"],
        cwd=root,
        input="topic\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert piped.returncode == 1 and "terminal" in piped.stderr
    assert not os.path.exists(os.path.join(root, ".git", "cockpit-push-grant.json"))


def test_an_approval_is_not_given_for_commits_the_rules_refuse(tmp_path):
    root = _with_remote(tmp_path)
    _commit(root, "feat: stuff")
    assert _approve(root, "topic") == 1


def test_install_sets_the_hooks_path_the_private_list_and_the_approval_switch(tmp_path):
    root = _with_remote(tmp_path)
    git(root, "config", "--unset", "core.hooksPath")
    names = tmp_path / "names.txt"
    names.write_text("zzprivate\n", encoding="utf-8")
    done = subprocess.run(
        [os.path.join(root, "scripts", "git-rules"), "install", "--private-list", str(names), "--require-push-grant"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert git(root, "config", "core.hooksPath").stdout.strip() == ".githooks"
    assert git(root, "config", "cockpit.extraTokens").stdout.strip() == str(names)
    assert git(root, "config", "--bool", "cockpit.requirePushGrant").stdout.strip() == "true"


def test_the_hooks_of_this_checkout_are_the_ones_the_tests_exercise():
    for name in ("commit-msg", "pre-commit", "pre-push"):
        path = os.path.join(ROOT, ".githooks", name)
        assert os.access(path, os.X_OK)
        assert "scripts/git-rules" in open(path, encoding="utf-8").read()


def test_a_rebased_branch_is_pushed_without_rereading_the_commits_it_now_sits_on(tmp_path):
    """The old tip of a rebased branch is no ancestor of the new one: only what no remote ref holds is read."""
    root = _with_remote(tmp_path)
    git(root, "checkout", "-q", "-b", "feature")
    _commit(root, GOOD, "a.txt")
    assert git(root, "push", "origin", "feature").returncode == 0
    git(root, "checkout", "-q", "topic")
    _commit(root, "feat: someone else's work already public", "b.txt")
    assert git(root, "push", "--no-verify", "origin", "topic:base").returncode == 0
    git(root, "checkout", "-q", "feature")
    assert git(root, "-c", "core.hooksPath=/dev/null", "rebase", "topic").returncode == 0
    done = git(root, "push", "--force-with-lease", "origin", "feature")
    assert done.returncode == 0, done.stderr
    assert git(root, "ls-remote", "origin", "refs/heads/feature").stdout.split()[0] == (
        git(root, "rev-parse", "HEAD").stdout.strip()
    )


def test_a_rebased_branch_that_carries_a_bad_commit_of_its_own_is_still_refused(tmp_path):
    root = _with_remote(tmp_path)
    git(root, "checkout", "-q", "-b", "feature")
    _commit(root, GOOD, "a.txt")
    assert git(root, "push", "origin", "feature").returncode == 0
    git(root, "checkout", "-q", "topic")
    _commit(root, "Work that is already public.", "b.txt")
    assert git(root, "push", "origin", "topic:base").returncode == 0
    git(root, "checkout", "-q", "feature")
    git(root, "-c", "core.hooksPath=/dev/null", "rebase", "topic")
    _commit(root, "feat: stuff", "c.txt")
    done = git(root, "push", "--force-with-lease", "origin", "feature")
    assert done.returncode != 0 and "full stop" in done.stderr
    assert "Work that is already public" not in done.stderr
