"""Cockpit updating itself from its own repository, from the Settings page or the shell: what is installed, whether the
repository is ahead (checked on demand and hourly), and the update: a fast-forward pull, the kernel's dependencies when
they changed, no stale bytecode, the Desktop bundle time, Hermes's install record, and a gateway restart. Hermes's own
updater runs a security scan that calls a kernel built on subprocess "caution" and has no way to accept it; this path
does the same work without it, for a plugin whose repository is the human's own."""
import json
import os
import shutil
import subprocess
import time

from .errors import CockpitError

CHECK_EVERY = 3600
PYCACHE_ROOTS = ("kernel/cockpitlib", "kernel/cockpitlib/advisories", "dashboard/cockpit", "hooks", "hermes_side")


def _root(root: str = "") -> str:
    """The checkout to update: the one named, else COCKPIT_PLUGIN_ROOT (tests point it at a stand-in), else this plugin."""
    from .paths import PLUGIN_ROOT
    return root or os.environ.get("COCKPIT_PLUGIN_ROOT") or PLUGIN_ROOT


def _git(root: str, *args, timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise CockpitError(f"git {args[0]} timed out") from exc


def _out(root: str, *args) -> str:
    done = _git(root, *args)
    if done.returncode != 0:
        raise CockpitError((done.stderr or done.stdout or f"git {args[0]} failed").strip()[-300:])
    return done.stdout.strip()


def _check_path() -> str:
    from .paths import watch_dir
    return os.path.join(watch_dir(), "plugin-update.json")


def _read_check() -> dict:
    try:
        data = json.load(open(_check_path(), encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_check(data: dict) -> None:
    path = _check_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def branch_of(root: str) -> str:
    name = _out(root, "rev-parse", "--abbrev-ref", "HEAD")
    return name if name and name != "HEAD" else "master"


def remote_branch(root: str) -> str:
    """The branch on origin the checkout follows: its upstream, else origin's default branch, else master. A local
    branch with no counterpart on origin (a fix branch checked out in place) still updates from the default branch."""
    done = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    name = done.stdout.strip() if done.returncode == 0 else ""
    if name.startswith("origin/"):
        return name[len("origin/"):]
    done = _git(root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    name = done.stdout.strip() if done.returncode == 0 else ""
    if name.startswith("refs/remotes/origin/"):
        return name[len("refs/remotes/origin/"):]
    done = _git(root, "ls-remote", "--symref", "origin", "HEAD")
    for line in (done.stdout or "").splitlines() if done.returncode == 0 else []:
        if line.startswith("ref: refs/heads/"):
            return line.split()[1][len("refs/heads/"):]   # "ref: refs/heads/<branch>\tHEAD"
    return "master"


def status(root: str = "") -> dict:
    """What is installed and what the last check saw: {installed: {sha, short, subject, date, branch}, dirty, remote:
    {sha, short, behind, checked_at, error}, desktop_stale}."""
    root = _root(root)
    if not os.path.isdir(os.path.join(root, ".git")) and not os.path.isfile(os.path.join(root, ".git")):
        return {"installed": None, "dirty": False, "remote": {}, "desktop_stale": "", "error": f"{root} is not a git checkout"}
    sha = _out(root, "rev-parse", "HEAD")
    subject = _out(root, "log", "-1", "--format=%s")
    date = _out(root, "log", "-1", "--format=%cI")
    dirty = bool(_out(root, "status", "--porcelain", "--untracked-files=no"))
    check = _read_check()
    remote = {key: check.get(key) for key in ("sha", "short", "behind", "checked_at", "error", "branch") if key in check}
    if check.get("local") and check.get("local") != sha:
        remote["behind"] = None   # the checkout moved since the check: the count no longer means anything
    from .setup import desktop_copy_stale
    return {"installed": {"sha": sha, "short": sha[:7], "subject": subject, "date": date, "branch": branch_of(root)},
            "dirty": dirty, "remote": remote, "desktop_stale": desktop_copy_stale(root), "error": ""}


def check(root: str = "", now=None) -> dict:
    """Fetch the branch from origin (a read) and count the commits the checkout is behind; recorded for the page and
    the Inbox row. A forge that does not answer is recorded as an error, not raised: the check runs from housekeeping."""
    root = _root(root)
    moment = time.time() if now is None else now
    branch = remote_branch(root)
    local = _out(root, "rev-parse", "HEAD")
    done = _git(root, "fetch", "-q", "origin", branch)
    record = {"local": local, "branch": branch, "checked_at": moment}
    if done.returncode != 0:
        record.update(error=(done.stderr or done.stdout or "fetch failed").strip()[-200:], behind=None, sha="", short="")
        _write_check(record)
        return status(root)
    remote = _out(root, "rev-parse", f"origin/{branch}")
    behind = int(_out(root, "rev-list", "--count", f"HEAD..origin/{branch}") or 0)
    record.update(sha=remote, short=remote[:7], behind=behind, error="")
    _write_check(record)
    return status(root)


def check_if_due(root: str = "", now=None) -> str:
    """The hourly check for housekeeping: a line, never a failure."""
    moment = time.time() if now is None else now
    last = _read_check()
    if last.get("checked_at") and moment - float(last["checked_at"]) < CHECK_EVERY:
        return f"{last.get('behind') or 0} behind" if last.get("behind") else "up to date"
    try:
        seen = check(root, now=moment)
    except CockpitError as exc:
        return f"check skipped: {exc}"
    remote = seen.get("remote") or {}
    if remote.get("error"):
        return f"check skipped: {remote['error'][:80]}"
    return f"{remote.get('behind') or 0} behind" if remote.get("behind") else "up to date"


def inbox_row() -> dict:
    """An Inbox row while the repository is ahead of the checkout; else an empty dict."""
    check_ = _read_check()
    behind = check_.get("behind")
    if not behind:
        return {}
    try:
        current = _out(_root(), "rev-parse", "HEAD")
    except CockpitError:
        return {}
    if check_.get("local") and check_.get("local") != current:
        return {}
    from .afterupdate import launcher
    text = (f"cockpit is {behind} commit(s) behind its repository ({str(check_.get('short') or '')}): Settings → Update, "
            f"or `{launcher('cockpit', _root())} update apply`")
    return {"name": "update", "update": True, "ok": False, "reason": text, "summary": text, "fails": 0, "last_ok": None, "last_error": None,
            "error": ""}   # `update`: an update to apply, not a watcher that failed (the Inbox offers the update, not a run)


def _spawn(argv: list) -> None:
    """Start a command detached from this process (the gateway restart drains running jobs for minutes)."""
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _clear_bytecode(root: str) -> int:
    cleared = 0
    for folder in PYCACHE_ROOTS:
        cache = os.path.join(root, folder, "__pycache__")
        if os.path.isdir(cache):
            shutil.rmtree(cache, ignore_errors=True)
            cleared += 1
    return cleared


def _record_hermes_revision(name: str, revision: str) -> str:
    """Hermes's install record of the plugin, so `hermes plugins check-updates` agrees with the checkout. Best effort."""
    try:
        from .hermesrt import run_helper
        results = run_helper("plugins", {"ops": [{"op": "record_revision", "name": name, "revision": revision}]}).get("results") or []
        first = results[0] if results else {}
        return "" if first is True else str((first or {}).get("error") or "not recorded") if isinstance(first, dict) else ""
    except Exception as exc:  # noqa: BLE001 - the update stands whether or not Hermes's record follows
        return str(exc)[:160]


def apply(root: str = "", restart: bool = True, now=None) -> dict:
    """Fast-forward the checkout to origin, refresh the kernel's dependencies when they changed, drop stale bytecode,
    bump the Desktop bundle time when the UI changed, record the revision with Hermes, restart the gateway (detached:
    it drains running jobs). Refuses a checkout with local edits."""
    root = _root(root)
    seen = status(root)
    if seen.get("error"):
        raise CockpitError(seen["error"])
    if seen["dirty"]:
        raise CockpitError("the plugin checkout has local changes: commit or stash them before updating")
    branch = remote_branch(root)
    before = seen["installed"]["sha"]
    fetched = _git(root, "fetch", "-q", "origin", branch)
    if fetched.returncode != 0:
        raise CockpitError((fetched.stderr or fetched.stdout or "fetch failed").strip()[-200:])
    pulled = _git(root, "merge", "--ff-only", f"origin/{branch}")
    if pulled.returncode != 0:
        raise CockpitError("not a fast-forward: " + (pulled.stderr or pulled.stdout or "").strip()[-200:])
    after = _out(root, "rev-parse", "HEAD")
    changed = _out(root, "diff", "--name-only", f"{before}..{after}").splitlines() if after != before else []
    commits = _out(root, "log", "--no-decorate", "--format=%h %s", f"{before}..{after}").splitlines() if after != before else []
    pip = ""
    if "pyproject.toml" in changed and os.path.exists(os.path.join(root, ".venv", "bin", "pip")):
        done = subprocess.run([os.path.join(root, ".venv", "bin", "pip"), "install", "-q", "-e", "."], cwd=root, capture_output=True, text=True, check=False)
        pip = "dependencies refreshed" if done.returncode == 0 else f"pip failed: {(done.stderr or done.stdout).strip()[-200:]}"
    cleared = _clear_bytecode(root) if after != before else 0
    from .setup import desktop_refresh
    desktop = desktop_refresh(root) or any(name.startswith("desktop/") for name in changed)
    recorded = _record_hermes_revision(os.path.basename(root), after) if after != before else ""
    _write_check({"local": after, "branch": branch, "checked_at": time.time() if now is None else now, "sha": after, "short": after[:7], "behind": 0, "error": ""})
    restarted = "skipped"
    if restart and after != before:
        hermes = shutil.which("hermes")
        if hermes:
            _spawn([hermes, "gateway", "restart"])
            restarted = "requested"
        else:
            restarted = "hermes not found"
    result = {"ok": True, "from": before[:7], "to": after[:7], "changed": after != before, "commits": commits, "files": len(changed), "pip": pip,
              "bytecode_cleared": cleared, "desktop": bool(desktop), "hermes_record": recorded, "restart": restarted,
              "out": (f"updated {before[:7]} → {after[:7]}: {len(commits)} commit(s)" if after != before else "already up to date")
              + (f"; {pip}" if pip else "") + ("; gateway restart requested" if restarted == "requested" else "")
              + ("; restart the Desktop to load the new UI" if desktop else "")}
    # what is left to the human, as one line for this machine's shell: the launcher resolved, the seats, doctor, the Desktop
    from .afterupdate import after as next_steps
    result["next"] = next_steps(result, root)
    return result
