"""One checkout per repo per ticket. Lanes cannot push."""
import os
import subprocess

from .errors import CockpitError
from .paths import root, wt


def dest(ticket: str, repo: str) -> str:
    return os.path.join(wt(), ticket, repo)


def _run(argv) -> None:
    done = subprocess.run(argv, check=False, capture_output=True, text=True)
    if done.returncode == 0:
        return
    detail = (done.stderr or done.stdout or "git failed").strip()
    raise CockpitError(detail)


def checkout_in_place(ticket: str, prefix: str, source: str, base: str = "") -> str:
    """Check the ticket branch out in the repo Helm already mounts. A side directory is invisible to the cluster."""
    if not os.path.isdir(os.path.join(source, ".git")) and not os.path.isfile(os.path.join(source, ".git")):
        raise CockpitError(f"no repo at {source}")
    branch = f"{prefix}/{ticket}"
    exists = subprocess.run(["git", "-C", source, "rev-parse", "--verify", "--quiet", branch], check=False, capture_output=True)
    if exists.returncode == 0:
        _run(["git", "-C", source, "checkout", branch])
        return source
    start = "HEAD"
    if base:
        probe = subprocess.run(["git", "-C", source, "rev-parse", "--verify", "--quiet", base], check=False, capture_output=True)
        if probe.returncode == 0:
            start = base
    _run(["git", "-C", source, "checkout", "-b", branch, start])
    return source


def add(ticket: str, repo: str, prefix: str, source: str, branch_from: str = "", in_place: bool = False, base: str = "") -> str:
    if in_place:
        return checkout_in_place(ticket, prefix, source, base or branch_from)
    target = dest(ticket, repo)
    if os.path.isdir(target):
        return target
    if not os.path.isdir(os.path.join(source, ".git")) and not os.path.isfile(os.path.join(source, ".git")):
        raise CockpitError(f"no repo at {source}")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    branch = f"{prefix}/{ticket}"
    subprocess.run(["git", "-C", source, "worktree", "add", "-b", branch, target], check=False, capture_output=True)
    if not os.path.isdir(target):
        subprocess.run(["git", "-C", source, "worktree", "add", target, branch_from or "HEAD"], check=False, capture_output=True)
    if os.path.isdir(target):
        subprocess.run(["git", "-C", target, "config", "--worktree", "remote.origin.pushurl", "DISABLED"], check=False, capture_output=True)
    return target


def mode(ticket: str, repo: str, human: bool) -> str:
    target = dest(ticket, repo)
    if not os.path.isdir(target):
        raise CockpitError(f"no worktree {target}")
    push = "ALLOWED" if human else "DISABLED"
    subprocess.run(["git", "-C", target, "config", "--worktree", "remote.origin.pushurl", push], check=False, capture_output=True)
    return push


def list_worktrees(ticket: str = "") -> list:
    base = wt()
    found = []
    if not os.path.isdir(base):
        return found
    tickets = [ticket] if ticket else sorted(os.listdir(base))
    for name in tickets:
        folder = os.path.join(base, name)
        if not os.path.isdir(folder):
            continue
        for repo in sorted(os.listdir(folder)):
            path = os.path.join(folder, repo)
            if os.path.isdir(path):
                found.append(path)
    return found


def repo_source(pack, name: str) -> str:
    for repo in pack["repos"]["repos"]:
        if repo["name"] == name:
            path = repo["path"]
            if not os.path.isabs(path):
                path = os.path.join(root(), path)
            return path
    raise CockpitError(f"unknown repo {name}")
