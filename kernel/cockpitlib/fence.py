"""Outside an automated editor session, slots and vaults stay closed."""
import os

from .paths import PLUGIN_ROOT, wt

MARKER_FILE = os.path.join(PLUGIN_ROOT, "kernel", "cockpitlib", "fence_markers.txt")


def markers() -> list:
    found = []
    if not os.path.isfile(MARKER_FILE):
        return found
    for line in open(MARKER_FILE, encoding="utf-8"):
        text = line.strip()
        if text and not text.startswith("#"):
            found.append(text)
    return found


def outside(env=None, cwd=None, worktrees=None) -> bool:
    env = os.environ if env is None else env
    cwd = os.path.realpath(cwd or os.getcwd())
    worktrees = os.path.realpath(worktrees or wt())
    if env.get("COCKPIT_LANE") or env.get("COCKPIT_HUMAN") == "1":
        return False
    if not any(env.get(name) for name in markers()):
        return False
    prefix = worktrees + os.sep
    return not (cwd + os.sep).startswith(prefix) and cwd != worktrees
