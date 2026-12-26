# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Outside an automated editor session, slots and vaults stay closed."""

import os

from .agent_credentials import denies
from .paths import PLUGIN_ROOT, several, use_pack, wt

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
    if env.get("COCKPIT_LANE") or env.get("COCKPIT_HUMAN") == "1":
        return False
    if not any(env.get(name) for name in markers()):
        return False
    folders = [worktrees] if worktrees else _worktree_folders()
    return not any(
        cwd == folder or (cwd + os.sep).startswith(folder + os.sep) for folder in map(os.path.realpath, folders)
    )


def _worktree_folders() -> list:
    """The ticket checkouts of every bound pack: a session in any of them is a lane's."""
    if not several():
        return [wt()]
    from .pack_binding import table

    return [wt(name) for name in table()]


# What an editor agent outside the lanes may not run: the slots, the vaults, and the pipeline's own writes.
GUARDED = (
    r"\bcockpit\s+(slot|vault|session|publish|apply|setup|outbox\s+(endorse|hold|drop))\b",
    r"\bhermes\b[^|;&]*\bvault\b",
)


def _lane_accounts(pack) -> list:
    """The identifiers the lanes log in with: shared logins and the accounts manifest."""
    from .accounts import manifest

    found = [
        str(row.get("email") or "")
        for row in ((pack or {}).get("logins") or {}).get("shared") or []
        if isinstance(row, dict)
    ]
    found += [row["identifier"] for row in manifest(pack)["accounts"]]
    return [item for item in found if item]


def _refused_outside(text: str, patterns) -> str:
    import re

    if any(re.search(pattern, text) for pattern in patterns):
        return "outside the lanes: slots, vaults, and publishing belong to the lanes and the human"
    return ""


def guard_reason_of_every_pack(command: str, pack=None) -> str:
    """guard_reason under every bound pack's rules, paths and accounts; `pack` is the one bound when there is one."""
    if not several():
        return guard_reason(command, pack)
    from .errors import CockpitError
    from .pack import load
    from .pack_binding import table
    from .paths import pack_path

    for name in table():
        try:
            with use_pack(name):
                reason = guard_reason(command, load(pack_path()))
        except (CockpitError, OSError):
            continue  # a pack that does not load has no rules to read; the others' still hold
        if reason:
            return reason
    return _refused_outside(str(command or ""), GUARDED)  # holds whatever any pack file says


def guard_reason(command: str, pack=None) -> str:
    """Why an editor agent outside the lanes may not run this, or ''."""
    from .egress import _secret_read
    from .paths import volumes

    text = str(command or "")
    if not text.strip():
        return ""
    refused = _refused_outside(text, (*GUARDED, *denies(pack)))
    if refused:
        return refused
    if _secret_read(text) or os.path.realpath(volumes(pack)) in text:
        return "outside the lanes: the slots and the vaults stay closed"
    for account in _lane_accounts(pack):
        if account in text:
            return f"outside the lanes: {account} is a lane's account"
    return ""


def refuse_outside() -> None:
    """The vault's entry points refuse an editor session outside the lanes."""
    from .errors import CockpitError

    if outside():
        raise CockpitError("outside the lanes: the vaults stay closed")
