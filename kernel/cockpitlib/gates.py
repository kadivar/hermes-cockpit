"""Run the test commands a pack lists on each repo. The kernel does not invent them."""
import os
import subprocess

from .paths import watch_dir, workspace


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _lock_path() -> str:
    return os.path.join(watch_dir(), "gate.lock")


def _is_gate(argv, command: str) -> bool:
    """The process is that gate command, not a process that merely mentions it."""
    if not argv:
        return False
    program = os.path.basename(argv[0])
    if program in ("bash", "sh") and "-c" in argv:
        index = argv.index("-c") + 1
        if index < len(argv) and argv[index] == command:
            return True
    if argv[0] == command:
        return True
    parts = command.split()
    if parts and argv[:len(parts)] == parts:
        return True
    return False


def _outside(command: str) -> bool:
    """A gate command already running, including one that did not go through this runner."""
    if not command or not os.path.isdir("/proc"):
        return False
    me = os.getpid()
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) == me:
            continue
        try:
            raw = open(os.path.join("/proc", name, "cmdline"), "rb").read()
        except OSError:
            continue
        argv = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
        if _is_gate(argv, command):
            return True
    return False


def _read_lock() -> int:
    path = _lock_path()
    if not os.path.isfile(path):
        return 0
    try:
        return int(open(path, encoding="utf-8").read().strip() or "0")
    except ValueError:
        return 0


def _note(pid: int) -> None:
    path = _lock_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(str(pid))


def _ticket_path() -> str:
    return os.path.join(watch_dir(), "gate.ticket")


def _folder_ticket(folder: str) -> str:
    """The ticket that owns this checkout. A mounted source uses the lane's ticket."""
    from .paths import wt
    base = os.path.realpath(wt())
    real = os.path.realpath(folder or "")
    prefix = base + os.sep
    if real.startswith(prefix):
        return real[len(prefix):].split(os.sep, 1)[0]
    return os.environ.get("COCKPIT_TICKET") or ""


def _remember_ticket(ticket: str) -> None:
    path = _ticket_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(ticket or "")


def _gate_ticket() -> str:
    path = _ticket_path()
    if not os.path.isfile(path):
        return ""
    return open(path, encoding="utf-8").read().strip()


def stop_gate(ticket: str) -> str:
    """Stop the gate recorded for this ticket. Another ticket's gate stays running."""
    if _gate_ticket() != ticket:
        return ""
    pid = _read_lock()
    if pid <= 0:
        return ""
    from .slots import _stop_pid
    _stop_pid(pid)
    _release_gate()
    path = _ticket_path()
    if os.path.isfile(path):
        os.remove(path)
    return str(pid)


def _spawn(command: str, folder: str) -> subprocess.Popen:
    """Start the gate in its own session and return the process the runner waits on."""
    return subprocess.Popen(
        ["bash", "-o", "pipefail", "-c", command],
        cwd=folder,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )


def _release_gate() -> None:
    path = _lock_path()
    if os.path.isfile(path):
        os.remove(path)


def _baseline() -> set:
    path = os.path.join(watch_dir(), "gate-baseline.txt")
    if not os.path.isfile(path):
        return set()
    return {line.strip() for line in open(path, encoding="utf-8") if line.strip()}


def _gate_folder(pack, repo) -> str:
    """The lane's ticket checkout when that slot has one. Otherwise another ticket checkout, then the workspace."""
    name = str((repo or {}).get("name") or "")
    from .paths import wt
    from .slots import read_owner, read_ticket
    count = int(((pack or {}).get("seats") or {}).get("slots") or 0)
    lane = os.environ.get("COCKPIT_LANE") or ""
    wanted = os.environ.get("COCKPIT_TICKET") or ""
    found = []
    for slot in range(1, count + 1):
        ticket = read_ticket(slot)
        if not ticket:
            continue
        folder = os.path.join(wt(), ticket, name)
        if not (name and os.path.isdir(folder)):
            continue
        owner = read_owner(slot)
        if wanted and ticket == wanted:
            return folder
        if lane and owner in (lane, f"lane:{lane}"):
            return folder
        if folder not in found:
            found.append(folder)
    if found:
        return found[0]
    source = str((repo or {}).get("path") or "")
    base = os.environ.get("COCKPIT_ROOT") or ""
    if source and not os.path.isabs(source) and base:
        source = os.path.join(base, source)
    if source and os.path.isdir(source):
        prefix = str((pack or {}).get("branch_prefix") or "work") + "/"
        try:
            done = subprocess.run(["git", "-C", source, "branch", "--show-current"], capture_output=True, text=True, check=False)
        except OSError:
            done = None
        if done is not None and (done.stdout or "").strip().startswith(prefix):
            return source
    return workspace()


def run_gates(pack, repo_name: str = "") -> tuple:
    repos = (pack.get("repos") or {}).get("repos") or []
    if repo_name:
        repos = [repo for repo in repos if repo.get("name") == repo_name]
    if repo_name and not repos:
        return 2, [f"unknown repo {repo_name}"]
    for repo in repos:
        for command in repo.get("gates") or []:
            if _outside(command):
                return 1, ["gate already running"]
    held = _read_lock()
    if _alive(held) and held != os.getpid():
        return 1, ["gate already running"]
    from .skilllog import current_ticket
    from .slots import touch_ticket
    touch_ticket(current_ticket())
    try:
        return _run(pack, repos, _baseline())
    finally:
        _release_gate()


def _run(pack, repos, known) -> tuple:
    lines = []
    failed = False
    ran = False
    fresh = []
    status_code = 0
    for repo in repos:
        gates = repo.get("gates") or []
        if not gates:
            continue
        folder = _gate_folder(pack, repo)
        for command in gates:
            ran = True
            proc = _spawn(command, folder)
            _note(proc.pid)
            _remember_ticket(_folder_ticket(folder))
            stdout, stderr = proc.communicate()
            detail = (stdout or stderr or "").strip().splitlines()
            code = proc.returncode if proc.returncode is not None else 1
            tail = detail[-1] if detail else ""
            fresh.append(tail)
            if code != 0 and tail in known:
                continue
            status = "ok" if code == 0 else "failed"
            if code != 0:
                failed = True
                if not status_code:
                    status_code = code
            lines.append(f"{repo.get('name')}: {status} {command}" + (f" — {tail}" if tail else ""))
    if not ran:
        return 1, ["no repo gates"]
    if not failed:
        path = os.path.join(watch_dir(), "gate-baseline.txt")
        if not os.path.isfile(path):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(line for line in fresh if line) + ("\n" if any(fresh) else ""))
    if failed:
        return status_code, lines
    return 0, lines
