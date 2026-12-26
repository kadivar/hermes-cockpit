# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An infrastructure change a lane may not write: the lane leaves it as a patch, the human applies it.

The pack's egress keeps the infrastructure paths (CI workflows, Dockerfiles, deploy files) closed to every lane. A lane
whose work needs such a change files an `infra-note` with the patch (`--repo`, `--branch`, `--patch-file`). Applying it
is the human's act on that one diff: the patch is committed on the ticket's checkout as the human's commit and its
push is filed like any other, so it passes the gatekeeper and the human's Publish. No lane gains a path it lacked.

A note on the workspace's own repository has no ticket checkout: the patch is committed on the workspace itself. That
folder holds records nobody has committed yet, so only the patch's files are touched, no branch is switched and nothing
is reset; no push is filed, the commit is the human's to push.
"""

import os
import subprocess

from . import host_git
from .agent_credentials import git_env
from .errors import CockpitError
from .intents import OPEN_STATUSES, advance, load, save
from .store import log
from .time_util import iso


def _git(folder: str, *args, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(host_git.argv(folder, *args), capture_output=True, text=True, check=False, env=env)


def _said(done) -> str:
    return (done.stderr or done.stdout or "git failed").strip()[-300:]


def patch_of(intent) -> dict:
    """{repo, branch, patch} of a note that carries a patch to apply, else {}."""
    payload = intent.get("payload") or {}
    if intent.get("type") != "infra-note" or not all(payload.get(key) for key in ("repo", "branch", "patch_file")):
        return {}
    return {"repo": payload["repo"], "branch": payload["branch"], "patch": payload["patch_file"]}


def _commit(pack, folder: str, intent, files=()) -> str:
    """The note's patch as the human's commit (of `files` only, where given). Its title."""
    summary = str(
        intent.get("agent_summary") or (intent.get("payload") or {}).get("summary") or "infrastructure change"
    ).strip()
    title = summary.splitlines()[0][:100]
    by = f"Applied by the human from the note {intent['id']} ({intent.get('created_by') or 'a lane'} wrote the patch)."
    only = ["--", *files] if files else []
    # the Apply runs in a service: the commit takes the pack's git settings (no signature it cannot make, say)
    done = _git(folder, "commit", "--quiet", "-m", title, "-m", by, *only, env=git_env(pack))
    if done.returncode != 0:
        raise CockpitError(f"the commit was refused: {_said(done)}")
    return title


def _is_workspace(pack, ticket: str, repo: str) -> bool:
    """The repository is the workspace itself and the ticket has no checkout of it."""
    from .paths import workspace
    from .worktree import dest, repo_source

    if os.path.isdir(dest(ticket, repo)):
        return False
    try:
        return os.path.realpath(repo_source(pack, repo)) == workspace(pack)
    except (CockpitError, KeyError):  # a repository the pack does not list has no folder to compare
        return False


def _patched_files(folder: str, patch: str) -> list:
    with open(patch, encoding="utf-8", errors="replace") as handle:
        if any(line.startswith(("rename from ", "copy from ")) for line in handle):
            raise CockpitError("a patch that renames or copies a file is applied by hand on the workspace")
    listed = _git(folder, "apply", "--numstat", "-z", patch)
    if listed.returncode != 0:
        raise CockpitError(f"the patch cannot be read: {_said(listed)}")
    return [row.split("\t", 2)[2] for row in listed.stdout.split("\0") if row]


def _apply_on_workspace(pack, intent, branch: str, patch: str) -> dict:
    from .paths import workspace

    folder, iid = workspace(pack), intent["id"]
    on = _git(folder, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if on != branch:
        raise CockpitError(f"the workspace is on {on}, the note is for {branch}: it is never switched")
    files = _patched_files(folder, patch)
    if _git(folder, "status", "--porcelain", "--", *files).stdout.strip():
        raise CockpitError(f"{', '.join(files)}: changes that are not committed; the patch is applied on clean files")
    applied = _git(folder, "apply", patch)
    if applied.returncode != 0:
        raise CockpitError(f"the patch does not apply on {branch}: {_said(applied)}")
    try:
        _git(folder, "add", "--", *files)
        _commit(pack, folder, intent, files)
    except CockpitError:
        _git(folder, "reset", "--quiet", "--", *files)
        _git(folder, "apply", "--reverse", patch)
        raise
    commit = _git(folder, "rev-parse", "HEAD").stdout.strip()
    intent.setdefault("history", []).append(
        {"time": iso(), "event": "patch applied on the workspace by the human", "commit": commit}
    )
    advance(intent, "published-manually", "human")
    save(intent)
    log(f"APPLY-NOTE {iid} {commit[:9]} on the workspace")
    return {"commit": commit, "files": files, "push": ""}


def said(done: dict) -> str:
    """What an applied note did, in one line."""
    push = f"its push is {done['push']}" if done["push"] else "on the workspace, not pushed"
    return f"{done['commit'][:9]} committed ({len(done['files'])} file(s)); {push}"


def apply(pack, iid: str) -> dict:
    """Commit the note's patch as the human: on the ticket's checkout, filing its push, or on the workspace
    itself, filing none. {commit, files, push}."""
    from .outbox import create, human_gate
    from .paths import workspace
    from .worktree import _checkout

    human_gate("applying an infrastructure patch")
    intent = load(iid)
    found = patch_of(intent)
    if not found:
        raise CockpitError(f"{iid} carries no patch to apply: an infra-note names --repo, --branch and --patch-file")
    if intent.get("status") not in OPEN_STATUSES:
        raise CockpitError(f"{iid} is {intent.get('status')}: only an open note is applied")
    patch = found["patch"] if os.path.isabs(found["patch"]) else os.path.join(workspace(pack), found["patch"])
    if not os.path.isfile(patch):
        raise CockpitError(f"no patch file {found['patch']}")
    if _is_workspace(pack, intent["ticket"], found["repo"]):
        return _apply_on_workspace(pack, intent, found["branch"], patch)
    folder = _checkout(intent["ticket"], found["repo"], pack)
    if _git(folder, "status", "--porcelain").stdout.strip():
        raise CockpitError(f"{folder} has changes that are not committed: the patch is applied on a clean checkout")
    before = _git(folder, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if before != found["branch"]:
        moved = _git(folder, "switch", "--quiet", found["branch"])
        if moved.returncode != 0:
            raise CockpitError(f"{found['branch']} cannot be checked out in {folder}: {_said(moved)}")
    try:
        checked = _git(folder, "apply", "--check", "--index", patch)
        if checked.returncode != 0:
            raise CockpitError(f"the patch does not apply on {found['branch']}: {_said(checked)}")
        _git(folder, "apply", "--index", patch)
        files = [line for line in _git(folder, "diff", "--cached", "--name-only").stdout.splitlines() if line]
        title = _commit(pack, folder, intent)
    except CockpitError:
        _git(folder, "reset", "--quiet", "--hard", "HEAD")  # the checkout was clean before: nothing of anyone's is lost
        if before != found["branch"]:
            _git(folder, "switch", "--quiet", before)
        raise
    commit = _git(folder, "rev-parse", "HEAD").stdout.strip()
    payload = {"repo": found["repo"], "branch": found["branch"]}
    if (intent.get("payload") or {}).get("waits_for"):
        payload["waits_for"] = intent["payload"]["waits_for"]
    push = create(
        pack,
        intent["ticket"],
        "push-branch",
        intent.get("card_id") or "",
        f"Push the applied note {iid}: {title}",
        payload,
        created_by="human",
    )
    intent.setdefault("history", []).append(
        {"time": iso(), "event": "patch applied by the human", "commit": commit, "push": push["id"]}
    )
    advance(intent, "published-manually", "human")
    save(intent)
    _repoint(intent, push["id"])
    log(f"APPLY-NOTE {iid} {commit[:9]} → {push['id']}")
    return {"commit": commit, "files": files, "push": push["id"]}


def _repoint(intent, push_id: str) -> None:
    # what waited for the note now waits for the push that carries it: the note is done, its commit is not out yet
    from .intents import OPEN_STATUSES as still_open
    from .intents import all_intents as every

    for other in every(intent["ticket"]):
        if (
            other["id"] != push_id
            and other.get("status") in still_open
            and (other.get("payload") or {}).get("waits_for") == intent["id"]
        ):
            other["payload"]["waits_for"] = push_id
            other.setdefault("history", []).append(
                {
                    "time": iso(),
                    "event": f"waits for {push_id}: the note {intent['id']} was applied and that push carries it",
                }
            )
            save(other)
