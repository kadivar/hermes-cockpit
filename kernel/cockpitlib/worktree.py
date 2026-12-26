# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One checkout per repo per ticket. Lanes cannot push."""

import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import host_git, store
from .agent_credentials import git_env
from .errors import CockpitError
from .paths import in_context, root, worktree_of, wt


def dest(ticket: str, repo: str) -> str:
    return worktree_of(ticket, repo)


def _run(argv) -> None:
    done = subprocess.run(argv, check=False, capture_output=True, text=True)
    if done.returncode == 0:
        return
    detail = (done.stderr or done.stdout or "git failed").strip()
    raise CockpitError(detail)


def _worktree_config(target: str) -> None:
    subprocess.run(
        host_git.argv(target, "config", "extensions.worktreeConfig", "true"),
        check=False,
        capture_output=True,
        text=True,
    )


def _push(target: str, value: str) -> str:
    """The push URL lives on this checkout. A linked worktree does not change the source repo."""
    _worktree_config(target)
    subprocess.run(
        host_git.argv(target, "config", "--worktree", "remote.origin.pushurl", value),
        check=False,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        host_git.argv(target, "config", "--worktree", "cockpit.push", "disabled"),
        check=False,
        capture_output=True,
        text=True,
    )
    return value


def _clear_push(target: str) -> str:
    """Human mode uses the real origin. The blocking push URL is removed."""
    _worktree_config(target)
    subprocess.run(
        host_git.argv(target, "config", "--worktree", "--unset", "remote.origin.pushurl"),
        check=False,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        host_git.argv(target, "config", "--worktree", "cockpit.push", "allowed"),
        check=False,
        capture_output=True,
        text=True,
    )
    return "ALLOWED"


def _checkout(ticket: str, repo: str, pack=None) -> str:
    """The ticket's checkout of the repo: its worktree wt/<ticket>/<repo>."""
    side = dest(ticket, repo)
    if os.path.isdir(side):
        return side
    raise CockpitError(f"no worktree {side}")


def _git(source, *args) -> subprocess.CompletedProcess:
    return subprocess.run(host_git.argv(source, *args), check=False, capture_output=True, text=True)


def _fetch(folder: str, *refs) -> None:
    """A fetch from origin, with the pack's git settings; one that fails leaves what is already here."""
    subprocess.run(
        host_git.argv(folder, "fetch", "--quiet", "origin", *refs),
        check=False,
        capture_output=True,
        text=True,
        env=git_env(),
    )


def _held_branches(source: str) -> set:
    """Branches some checkout of this repo has checked out (the main one included)."""
    listed = _git(source, "worktree", "list", "--porcelain").stdout
    return {
        line.split(" ", 1)[1].removeprefix("refs/heads/") for line in listed.splitlines() if line.startswith("branch ")
    }


def _start_point(source: str, base: str, branch_from: str) -> str:
    """--from, else origin/<base> after a fetch, else <base>. No start point is a refusal, never a detached checkout."""
    if branch_from:
        if _git(source, "rev-parse", "--verify", "--quiet", branch_from).returncode != 0:
            raise CockpitError(f"no ref {branch_from} in {source}")
        return branch_from
    if base:
        _fetch(source, base)
        for ref in (f"origin/{base}", base):
            if _git(source, "rev-parse", "--verify", "--quiet", ref).returncode == 0:
                return ref
        raise CockpitError(f"no {base} to branch from in {source}")
    return "HEAD"


def _refresh(target: str, branch_from: str) -> None:
    """--from on a checkout that is already there: fetch, then move it to the ref when it is clean and holds no commit of
    its own (its branch keeps its name; a checkout on no branch stays on none). A checkout with changes or unpushed
    commits is left as it is and the caller is told where it stands: never a silent answer at the old head."""
    _fetch(target)
    want = _git(target, "rev-parse", "--verify", "--quiet", f"{branch_from}^{{commit}}").stdout.strip()
    if not want:
        raise CockpitError(f"no ref {branch_from} in {target}")
    head = _git(target, "rev-parse", "HEAD").stdout.strip()
    if head == want:
        return
    branch = _git(target, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    changed = len(
        [
            line
            for line in _git(target, "status", "--porcelain", "--untracked-files=no").stdout.splitlines()
            if line.strip()
        ]
    )
    ahead = _git(target, "rev-list", "--count", "HEAD", "--not", "--remotes").stdout.strip()
    held = [
        text
        for text in (
            f"{changed} changed file(s)" if changed else "",
            f"{ahead} unpushed commit(s)" if ahead not in ("", "0") else "",
        )
        if text
    ]
    if held:
        raise CockpitError(
            f"{target} is at {head[:10]} ({branch or 'no branch'}) with {' and '.join(held)}: --from {branch_from} "
            f"was not applied (it is at {want[:10]}). Commit and push, or set the work aside, then run it again"
        )
    if branch in ("", "HEAD"):
        _run(host_git.argv(target, "checkout", "--quiet", "--detach", want))
        return
    _run(host_git.argv(target, "checkout", "--quiet", "-B", branch, want))


def add(ticket: str, repo: str, prefix: str, source: str, branch_from: str = "", base: str = "", setup=None) -> str:
    """One checkout for this ticket and repo, on its own branch. A branch the human's checkout holds is used under
    the repo's branch_suffix_when_held name; then the repo's copy, hooks_path, worktree_files, and after_add apply.
    --from on a checkout that is already there moves it to that ref, or refuses and says why (_refresh)."""
    target = dest(ticket, repo)
    if os.path.isdir(target):
        if branch_from:
            _refresh(target, branch_from)
        return _prepared(target, source, setup or {}, ticket)
    if not os.path.isdir(os.path.join(source, ".git")) and not os.path.isfile(os.path.join(source, ".git")):
        raise CockpitError(f"no repo at {source}")
    setup = setup or {}
    os.makedirs(os.path.dirname(target), exist_ok=True)
    branch = f"{prefix}/{ticket}"
    if branch in _held_branches(source):
        suffix = str(setup.get("branch_suffix_when_held") or "")
        if not suffix:
            raise CockpitError(
                f"{branch} is checked out in another checkout of {repo}; set branch_suffix_when_held in repos.yaml"
            )
        branch = branch + suffix
    if _git(source, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        done = _git(source, "worktree", "add", target, branch)
    else:
        done = _git(source, "worktree", "add", "-b", branch, target, _start_point(source, base, branch_from))
    if done.returncode != 0 or not os.path.isdir(target):
        raise CockpitError((done.stderr or done.stdout or "git worktree add failed").strip())
    _push(target, "DISABLED")
    _prepare(target, source, setup, ticket)
    return target


def _place(origin: str, copied: str, target: str) -> None:
    """One file or folder into a ticket's checkout. The checkout holds what was committed to the branch, a link where a
    file is expected too: beside another pack the copy is made behind the barrier, where a link leads nowhere else."""
    import shutil

    folder = os.path.isdir(origin)
    into = copied if folder else os.path.dirname(copied)
    if host_git.owner(target):
        script = 'mkdir -p -- "$1" && cp -RPp --remove-destination -- "$2" "$3"'
        _run(host_git.held(target, ["sh", "-c", script, "sh", into, origin + ("/." if folder else ""), copied]))
    elif folder:
        shutil.copytree(origin, copied, dirs_exist_ok=True, symlinks=True)
    else:
        os.makedirs(into, exist_ok=True)
        shutil.copy2(origin, copied)


def _unprepared(target: str) -> str:
    """The mark beside a checkout whose setup has not come to its end."""
    return os.path.join(os.path.dirname(target), f".{os.path.basename(target)}.unprepared")


def _prepared(target: str, source: str, setup: dict, ticket: str) -> str:
    """The checkout that is there, set up again first when the last add failed halfway."""
    if os.path.exists(_unprepared(target)):
        _prepare(target, source, setup, ticket)
    return target


def _prepare(target: str, source: str, setup: dict, ticket: str) -> None:
    """The repo's setup in a checkout. The mark stays when a step fails, and the next add does it again."""
    mark = _unprepared(target)
    store.write_text(mark, "")
    _set_up(target, source, setup, ticket)
    os.remove(mark)


def _set_up(target: str, source: str, setup: dict, ticket: str) -> None:
    for item in setup.get("copy") or []:
        origin = os.path.join(source, item)
        if os.path.exists(origin):
            _place(origin, os.path.join(target, item), target)
    if setup.get("hooks_path"):
        hooks = setup["hooks_path"] if os.path.isabs(setup["hooks_path"]) else os.path.join(source, setup["hooks_path"])
        _worktree_config(target)
        _run(host_git.argv(target, "config", "--worktree", "core.hooksPath", hooks))
    for item in setup.get("worktree_files") or []:
        _place(item["source"], os.path.join(target, item["target"]), target)
    for argv in setup.get("after_add") or []:
        try:
            done = subprocess.run(
                host_git.held(target, argv, cwd=target),
                cwd=target,
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "COCKPIT_TICKET": ticket, "COCKPIT_WORKTREE": target},
            )
        except OSError as exc:  # no such program, or one that may not run
            raise CockpitError(f"after_add {' '.join(argv)}: {exc.strerror or exc}") from exc
        if done.returncode != 0:
            raise CockpitError(f"after_add {' '.join(argv)}: {(done.stderr or done.stdout).strip()[-200:]}")


def head_of(ticket: str, repo: str, pack=None) -> str:
    """The checkout HEAD, or empty when this ticket has no checkout."""
    try:
        folder = _checkout(ticket, repo, pack)
    except CockpitError:
        return ""
    done = subprocess.run(host_git.argv(folder, "rev-parse", "HEAD"), check=False, capture_output=True, text=True)
    if done.returncode != 0:
        return ""
    return (done.stdout or "").strip()


def mode(ticket: str, repo: str, human: bool, pack=None) -> str:
    """Lane mode cannot push. Human mode can."""
    target = _checkout(ticket, repo, pack)
    if human:
        return _clear_push(target)
    return _push(target, "DISABLED")


def list_worktrees(ticket: str = "") -> list:
    """The folders under wt/<ticket>: the ticket's own worktrees and whatever else was put beside them. A name that
    starts with a dot is neither a ticket nor a checkout."""
    base = wt()
    found = []
    if not os.path.isdir(base):
        return found
    tickets = [ticket] if ticket else sorted(os.listdir(base))
    for name in tickets:
        folder = worktree_of(name)
        if name.startswith(".") or not os.path.isdir(folder):
            continue
        for repo in sorted(os.listdir(folder)):
            path = os.path.join(folder, repo)
            if not repo.startswith(".") and os.path.isdir(path):
                found.append(path)
    return found


def _ticket_repos(ticket: str, pack=None) -> dict:
    """{repo: the ticket's worktree of it} for the checkouts under wt/<ticket>."""
    return (
        {os.path.basename(path): path for path in list_worktrees(ticket) if os.path.exists(os.path.join(path, ".git"))}
        if ticket
        else {}
    )


def ticket_checkouts(ticket: str, pack=None) -> list:
    """The folders of a ticket (list_worktrees)."""
    return list_worktrees(ticket)


def _git_read(folder: str, *args):
    """git's output in a checkout, or None when git fails or is slow (one stuck checkout never fails the Tickets page).
    It takes no optional lock: a `status` that rewrote the index would be a write to a checkout a lane works in."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        done = subprocess.run(
            host_git.argv(folder, *args), check=False, capture_output=True, text=True, timeout=20, env=env
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _git_out(folder: str, *args) -> str:
    """git's output in a checkout; empty when it gave none."""
    return _git_read(folder, *args) or ""


def _git_dirs(checkout: str) -> tuple:
    """(the checkout's git folder, the one its refs are in): a linked worktree names both in files."""
    found = os.path.join(checkout, ".git")
    if os.path.isfile(found):
        with open(found, encoding="utf-8") as handle:
            found = os.path.join(checkout, handle.read().partition("gitdir:")[2].strip())
    try:
        with open(os.path.join(found, "commondir"), encoding="utf-8") as handle:
            return found, os.path.normpath(os.path.join(found, handle.read().strip()))
    except FileNotFoundError:
        return found, found


def _mark(path: str):
    try:
        found = os.stat(path)
    except FileNotFoundError:
        return None
    return found.st_ino, found.st_mtime_ns, found.st_size


def _branch_file(own: str, shared: str) -> list:
    """The file of the branch HEAD names, in a list; empty on a detached HEAD."""
    with open(os.path.join(own, "HEAD"), encoding="utf-8") as handle:
        kind, _, ref = handle.read().partition(" ")
    return [os.path.join(shared, ref.strip())] if kind == "ref:" else []


def _signature(checkout: str):
    """What a commit, a branch switch, a push or a fetch leaves changed on disk, read without git; None when it cannot be
    read. A commit writes the reflog, not HEAD; a remote branch is renamed into its folder, however deep, which changes
    that folder's time. Another checkout's branch is not looked at: its commits change nothing here."""
    try:
        own, shared = _git_dirs(checkout)
        paths = [os.path.join(own, name) for name in ("HEAD", "index", os.path.join("logs", "HEAD"))]
        paths += _branch_file(own, shared)
        paths += [os.path.join(shared, name) for name in ("packed-refs", os.path.join("reftable", "tables.list"))]
        paths += [folder for folder, _, _ in os.walk(os.path.join(shared, "refs", "remotes"))]
        return own, tuple((path, _mark(path)) for path in paths)
    except (OSError, ValueError):
        return None


_KEPT: dict = {}  # a checkout -> its last read, oldest first
_KEPT_LOCK = threading.Lock()
_KEPT_MOST = 2048
_DIRTY_SECONDS = 60  # an edit to a file is recorded nowhere git's own files show
_ROW_SECONDS = 600  # and whatever the signature does not see shows after this long
_now = time.monotonic


def _dirty(path: str):
    changed = _git_read(path, "status", "--porcelain", "--untracked-files=all")
    return None if changed is None else len([line for line in changed.splitlines() if line.strip()])


def _refs_of(path: str):
    """(branch, unpushed), or None when git gave no answer to keep."""
    branch = _git_read(path, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is None:
        return None
    ahead = "0" if branch in ("", "HEAD") else _git_read(path, "rev-list", "--count", "HEAD", "--not", "--remotes")
    return None if ahead is None else (branch, int(ahead) if ahead.isdigit() else 0)


def _look(path: str) -> tuple:
    """(signature, now, the last read): what says whether git must be asked, itself asking none."""
    signature, now = _signature(path), _now()  # before git reads: a change made meanwhile is seen next time
    with _KEPT_LOCK:
        return signature, now, _KEPT.get(path)


def _unchanged(signature, now: float, kept) -> bool:
    return (
        kept is not None
        and signature is not None
        and kept["signature"] == signature
        and now - kept["read"] < _ROW_SECONDS
    )


def _checkout_state(path: str, signature, now: float, kept) -> dict:
    """{branch, unpushed, dirty} of a checkout, from the last read while nothing git records has changed."""
    if not _unchanged(signature, now, kept):
        refs, dirty = _refs_of(path), _dirty(path)
        read = counted = now
    elif now - kept["counted"] >= _DIRTY_SECONDS:
        refs, dirty = kept["refs"], _dirty(path)
        read, counted = kept["read"], now
    else:
        refs, dirty, read, counted = kept["refs"], kept["dirty"], kept["read"], kept["counted"]
    with _KEPT_LOCK:
        _KEPT.pop(path, None)
        if signature is not None and refs is not None and dirty is not None:
            _KEPT[path] = {"signature": signature, "refs": refs, "dirty": dirty, "read": read, "counted": counted}
            while len(_KEPT) > _KEPT_MOST:
                _KEPT.pop(next(iter(_KEPT)))
    branch, unpushed = refs or ("", 0)
    return {"branch": branch, "unpushed": unpushed, "dirty": dirty or 0}


def _checkout_states(paths: list) -> dict:
    """{path: its state}. Every checkout is looked at on this thread: that is a walk over file times, which threads only
    slow down. Only those git must be asked about are read side by side."""
    looked = {path: _look(path) for path in paths}
    stale = [
        path
        for path, (signature, now, kept) in looked.items()
        if not _unchanged(signature, now, kept) or now - kept["counted"] >= _DIRTY_SECONDS
    ]
    with ThreadPoolExecutor(max_workers=8) as pool:
        states = dict(zip(stale, pool.map(in_context(lambda path: _checkout_state(path, *looked[path])), stale)))
    return {path: states.get(path) or _checkout_state(path, *looked[path]) for path in looked}


def worktree_statuses(tickets: list, pack=None) -> dict:
    """{ticket: its checkouts}, each {repo, dir, branch, unpushed, dirty}. `unpushed` counts the commits no remote branch
    has (a detached checkout, a pull request read at its author's head, has nothing of ours to push); `dirty` the changed
    files, which may be up to a minute old."""
    found = {ticket: _ticket_repos(ticket, pack) for ticket in tickets}
    states = _checkout_states([path for repos in found.values() for path in repos.values()])
    return {
        ticket: [{"repo": repo, "dir": path, **states[path]} for repo, path in repos.items()]
        for ticket, repos in found.items()
    }


def worktree_status(ticket: str, pack=None) -> list:
    """One ticket's checkouts (worktree_statuses)."""
    return worktree_statuses([ticket], pack)[ticket]


def card_checkout(ticket: str, workspace: str = "", repos=(), body: str = "") -> dict:
    """{ticket, repo} of the checkout a card works in, or {}: its workspace when that is one checkout
    (wt/<ticket>/<repo>), else the first of its repos that is checked out (its pull
    requests', then a `Repo:` line of its body), else the ticket's only checkout. The card shows that checkout's diff,
    the patch left for the human's review included."""
    if not ticket:
        return {}
    base = os.path.realpath(worktree_of(ticket))
    checkouts = _ticket_repos(ticket)
    if workspace:
        real = os.path.realpath(workspace)
        parts = os.path.relpath(real, base).split(os.sep)
        if len(parts) == 1 and parts[0] not in (".", "..") and os.path.exists(os.path.join(base, parts[0], ".git")):
            return {"ticket": ticket, "repo": parts[0]}
    import re

    named = [str(repo) for repo in repos or () if repo] + re.findall(r"(?m)^\s*Repo:\s*([A-Za-z0-9_.-]+)", body or "")
    for repo in named:
        if repo in checkouts:
            return {"ticket": ticket, "repo": repo}
    if len(checkouts) == 1:
        return {"ticket": ticket, "repo": next(iter(checkouts))}
    return {}


def repo_source(pack, name: str) -> str:
    for repo in pack["repos"]["repos"]:
        if repo["name"] == name:
            path = repo["path"]
            if not os.path.isabs(path):
                path = os.path.join(root(pack), path)
            return path
    raise CockpitError(f"unknown repo {name}")
