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


def _claim_gate() -> str:
    path = _lock_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        try:
            pid = int(open(path, encoding="utf-8").read().strip() or "0")
        except ValueError:
            pid = 0
        if _alive(pid) and pid != os.getpid():
            return "gate already running"
    open(path, "w", encoding="utf-8").write(str(os.getpid()))
    return ""


def _release_gate() -> None:
    path = _lock_path()
    if os.path.isfile(path):
        os.remove(path)


def _baseline() -> set:
    path = os.path.join(watch_dir(), "gate-baseline.txt")
    if not os.path.isfile(path):
        return set()
    return {line.strip() for line in open(path, encoding="utf-8") if line.strip()}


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
    busy = _claim_gate()
    if busy:
        return 1, [busy]
    try:
        return _run(repos, workspace(), _baseline())
    finally:
        _release_gate()


def _run(repos, folder, known) -> tuple:
    lines = []
    failed = False
    ran = False
    fresh = []
    for repo in repos:
        gates = repo.get("gates") or []
        if not gates:
            continue
        for command in gates:
            ran = True
            done = subprocess.run(
                ["bash", "-o", "pipefail", "-c", command],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )
            detail = (done.stdout or done.stderr or "").strip().splitlines()
            tail = detail[-1] if detail else ""
            fresh.append(tail)
            if done.returncode != 0 and tail in known:
                lines.append(f"{repo.get('name')}: known {command}" + (f" — {tail}" if tail else ""))
                continue
            status = "ok" if done.returncode == 0 else "failed"
            if done.returncode != 0:
                failed = True
            lines.append(f"{repo.get('name')}: {status} {command}" + (f" — {tail}" if tail else ""))
    if not ran:
        return 1, ["no repo gates"]
    if not failed:
        path = os.path.join(watch_dir(), "gate-baseline.txt")
        if not os.path.isfile(path):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(line for line in fresh if line) + ("\n" if any(fresh) else ""))
    if failed:
        return 1, lines
    return 0, lines
