# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""cockpitlib.cleanup with worktree_gc.merged_prs_count_as_pushed: a pull request merged by rebase or squash leaves the
checkout's commits on no remote, and the stale-worktree pass kept such a checkout for good. With the key, those commits
count as pushed when the ticket's pull requests of that repo are all merged or closed, one is merged, and none of the
commits is newer than its last head. Without it, the pass behaves as before."""

import json
import os
import shutil
import subprocess
import time

import pytest

from cockpitlib.cleanup import inventory, merged_prs_count
from cockpitlib.pack import PackError, load
from cockpitlib.paths import qa_of
from tests.support.both_packs import PACKS

OLD = time.time() - 30 * 86400
KEY = "\nworktree_gc: {merged_prs_count_as_pushed: true}\n"


def _git(folder, *args, date="2025-01-01T00:00:00"):
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.test",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.test",
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    return subprocess.run(
        ["git", "-C", str(folder), *args], check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


def _commit(folder, name, date):
    (folder / name).write_text(name + "\n", encoding="utf-8")
    _git(folder, "add", name)
    _git(folder, "commit", "-q", "-m", name, date=date)
    return _git(folder, "rev-parse", "HEAD")


def _age(folder):
    for current, _dirs, files in os.walk(folder):
        for name in [current] + [os.path.join(current, f) for f in files]:
            os.utime(name, (OLD, OLD))


def _pack_with(tmp_path, pack_file, suffix):
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    if copied.exists():
        shutil.rmtree(copied)
    shutil.copytree(os.path.dirname(pack_file), copied)
    (copied / "pack.yaml").write_text((copied / "pack.yaml").read_text(encoding="utf-8") + suffix, encoding="utf-8")
    return str(copied / "pack.yaml")


def _rebased_checkout(env, ticket, local_date):
    """A checkout with one local commit on no remote, and the pull request's last head: the same change committed again
    (as a rebase does) and pushed. Returns the checkout and that head."""
    source = env["root"] / "repos" / "api"
    folder = env["root"] / "wt" / ticket / "api"
    _git(source, "worktree", "add", "-q", str(folder), "-b", f"work/{ticket}")
    _commit(folder, "start.txt", "2025-01-01T00:00:00")
    _git(folder, "push", "-q", "origin", f"work/{ticket}")
    _commit(folder, "change.txt", local_date)
    _git(folder, "checkout", "-q", "-b", f"rebased/{ticket}", "HEAD~1")
    head = _commit(folder, "change.txt", "2025-01-03T00:00:00")
    _git(folder, "push", "-q", "origin", f"rebased/{ticket}")
    _git(folder, "checkout", "-q", f"work/{ticket}")
    return folder, head


def _record(ticket, number, **fields):
    folder = qa_of(ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    row = {"repo": "api", "number": number, "ticket": ticket, "role": "author", **fields}
    with open(os.path.join(folder, f"api-{number}.json"), "w", encoding="utf-8") as handle:
        json.dump(row, handle)


def _keep(pack, ticket):
    return {row["ticket"]: row["keep"] for row in inventory(pack, 14)}[ticket]


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_key_is_off_when_absent_on_both_packs_and_must_be_true_or_false(bare, tmp_path, pack_file):
    assert merged_prs_count(load(pack_file)) is False
    assert merged_prs_count(load(_pack_with(tmp_path, pack_file, KEY))) is True
    with pytest.raises(PackError, match="merged_prs_count_as_pushed is true or false"):
        load(_pack_with(tmp_path, pack_file, "\nworktree_gc: {merged_prs_count_as_pushed: 1}\n"))


def test_without_the_key_a_merged_pull_requests_rebased_commits_keep_the_checkout(env):
    folder, head = _rebased_checkout(env, "TASK-1", "2025-01-02T00:00:00")
    _record("TASK-1", 1, state="merged", merged=True, head_sha=head)
    _age(folder.parent)
    assert _keep(load(os.environ["COCKPIT_PACK"]), "TASK-1") == "api has commits not on a remote"


def test_with_the_key_a_merged_pull_requests_rebased_commits_let_the_checkout_go(env, tmp_path):
    folder, head = _rebased_checkout(env, "TASK-1", "2025-01-02T00:00:00")
    _record("TASK-1", 1, state="merged", merged=True, head_sha=head)
    _age(folder.parent)
    assert _keep(load(_pack_with(tmp_path, os.environ["COCKPIT_PACK"], KEY)), "TASK-1") == ""


def test_with_the_key_a_commit_newer_than_the_merged_head_keeps_the_checkout(env, tmp_path):
    folder, head = _rebased_checkout(env, "TASK-1", "2025-01-05T00:00:00")
    _record("TASK-1", 1, state="merged", merged=True, head_sha=head)
    _age(folder.parent)
    assert (
        _keep(load(_pack_with(tmp_path, os.environ["COCKPIT_PACK"], KEY)), "TASK-1")
        == "api has commits not on a remote"
    )


@pytest.mark.parametrize(
    "rows",
    [
        [],  # no record of a pull request
        [{"state": "open", "merged": False}],
        [{"state": "closed", "merged": False}],  # closed without a merge
        [{"state": "merged", "merged": True, "head_sha": "0" * 40}],  # its last head is not in the checkout
        [{"state": "merged", "merged": True}, {"state": "open", "merged": False, "number": 2}],
    ],
)
def test_with_the_key_the_checkout_stays_unless_a_merged_head_covers_every_pull_request(env, tmp_path, rows):
    folder, head = _rebased_checkout(env, "TASK-1", "2025-01-02T00:00:00")
    for row in rows:
        fields = {"head_sha": head, **row}
        _record("TASK-1", fields.pop("number", 1), **fields)
    _age(folder.parent)
    assert (
        _keep(load(_pack_with(tmp_path, os.environ["COCKPIT_PACK"], KEY)), "TASK-1")
        == "api has commits not on a remote"
    )
