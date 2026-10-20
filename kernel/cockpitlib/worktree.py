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


def _worktree_config(target: str) -> None:
    subprocess.run(
        ["git", "-C", target, "config", "extensions.worktreeConfig", "true"],
        check=False,
        capture_output=True,
        text=True,
    )


def _push(target: str, value: str) -> str:
    """The push URL lives on this checkout. A linked worktree does not change the source repo."""
    _worktree_config(target)
    subprocess.run(
        ["git", "-C", target, "config", "--worktree", "remote.origin.pushurl", value],
        check=False,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "-C", target, "config", "--worktree", "cockpit.push", "disabled"],
        check=False,
        capture_output=True,
        text=True,
    )
    return value


def _clear_push(target: str) -> str:
    """Human mode uses the real origin. The blocking push URL is removed."""
    _worktree_config(target)
    subprocess.run(
        ["git", "-C", target, "config", "--worktree", "--unset", "remote.origin.pushurl"],
        check=False,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "-C", target, "config", "--worktree", "cockpit.push", "allowed"],
        check=False,
        capture_output=True,
        text=True,
    )
    return "ALLOWED"


def _lane_push(target: str) -> None:
    """A new checkout cannot push. A later human mode is left as it was set."""
    allowed = subprocess.run(
        ["git", "-C", target, "config", "--worktree", "--get", "cockpit.push"],
        check=False,
        capture_output=True,
        text=True,
    )
    if allowed.returncode == 0 and allowed.stdout.strip() == "allowed":
        return
    current = subprocess.run(
        ["git", "-C", target, "config", "--get", "remote.origin.pushurl"],
        check=False,
        capture_output=True,
        text=True,
    )
    if current.returncode == 0 and current.stdout.strip():
        return
    _push(target, "DISABLED")


def _marker(ticket: str, repo: str) -> str:
    return dest(ticket, repo) + ".mounted"


def _remember(ticket: str, repo: str, source: str) -> None:
    path = _marker(ticket, repo)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)


def _checkout(ticket: str, repo: str) -> str:
    side = dest(ticket, repo)
    if os.path.isdir(side):
        return side
    marker = _marker(ticket, repo)
    if os.path.isfile(marker):
        recorded = open(marker, encoding="utf-8").read().strip()
        if recorded and os.path.isdir(recorded):
            return recorded
    raise CockpitError(f"no worktree {side}")


def checkout_in_place(ticket: str, prefix: str, source: str, base: str = "") -> str:
    """Check the ticket branch out in the repo Helm already mounts. A side directory is invisible to the cluster."""
    if not os.path.isdir(os.path.join(source, ".git")) and not os.path.isfile(os.path.join(source, ".git")):
        raise CockpitError(f"no repo at {source}")
    branch = f"{prefix}/{ticket}"
    exists = subprocess.run(["git", "-C", source, "rev-parse", "--verify", "--quiet", branch], check=False, capture_output=True)
    if exists.returncode == 0:
        _run(["git", "-C", source, "checkout", branch])
        _lane_push(source)
        return source
    start = "HEAD"
    if base:
        probe = subprocess.run(["git", "-C", source, "rev-parse", "--verify", "--quiet", base], check=False, capture_output=True)
        if probe.returncode == 0:
            start = base
    _run(["git", "-C", source, "checkout", "-b", branch, start])
    _lane_push(source)
    return source


def add(ticket: str, repo: str, prefix: str, source: str, branch_from: str = "", in_place: bool = False, base: str = "") -> str:
    if in_place:
        checked = checkout_in_place(ticket, prefix, source, base or branch_from)
        _remember(ticket, repo, checked)
        return checked
    target = dest(ticket, repo)
    if os.path.isdir(target):
        return target
    if not os.path.isdir(os.path.join(source, ".git")) and not os.path.isfile(os.path.join(source, ".git")):
        raise CockpitError(f"no repo at {source}")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    branch = f"{prefix}/{ticket}"
    subprocess.run(["git", "-C", source, "worktree", "add", "-b", branch, target], check=False, capture_output=True)
    if not os.path.isdir(target):
        subprocess.run(["git", "-C", source, "worktree", "add", target, branch], check=False, capture_output=True)
    if not os.path.isdir(target):
        subprocess.run(["git", "-C", source, "worktree", "add", target, branch_from or "HEAD"], check=False, capture_output=True)
    if os.path.isdir(target):
        _push(target, "DISABLED")
    return target


def head_of(ticket: str, repo: str) -> str:
    """The checkout HEAD, or empty when this ticket has no checkout."""
    try:
        folder = _checkout(ticket, repo)
    except CockpitError:
        return ""
    done = subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], check=False, capture_output=True, text=True)
    if done.returncode != 0:
        return ""
    return (done.stdout or "").strip()


def mode(ticket: str, repo: str, human: bool) -> str:
    """Lane mode cannot push. Human mode can. The mounted checkout is found from the ticket record."""
    target = _checkout(ticket, repo)
    if human:
        return _clear_push(target)
    return _push(target, "DISABLED")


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
