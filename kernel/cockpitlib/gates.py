"""Run the test commands a pack lists on each repo. The kernel does not invent them."""
import subprocess

from .paths import workspace


def run_gates(pack, repo_name: str = "") -> tuple:
    repos = (pack.get("repos") or {}).get("repos") or []
    if repo_name:
        repos = [repo for repo in repos if repo.get("name") == repo_name]
    if repo_name and not repos:
        return 2, [f"unknown repo {repo_name}"]
    lines = []
    failed = False
    ran = False
    folder = workspace()
    for repo in repos:
        gates = repo.get("gates") or []
        if not gates:
            continue
        for command in gates:
            ran = True
            done = subprocess.run(command, shell=True, cwd=folder, capture_output=True, text=True)
            status = "ok" if done.returncode == 0 else "failed"
            if done.returncode != 0:
                failed = True
            detail = (done.stdout or done.stderr or "").strip().splitlines()
            tail = detail[-1] if detail else ""
            lines.append(f"{repo.get('name')}: {status} {command}" + (f" — {tail}" if tail else ""))
    if not ran:
        return 1, ["no repo gates"]
    if failed:
        return 1, lines
    return 0, lines
