# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With the pack's forge.find_ticket_prs: the open pull requests of the forge's organisation that name a ticket, found
when the human asks, and a watch record for each one the human picks.

The watch follows a PR it opened, one the human opened on a branch it pushed (`forge.discover_prs`) and any open record
under qa/<ticket>/pr/. A PR someone else opened for the ticket had no way in but a record written by hand. Here the human
asks the forge (a read, nothing written), ticks the PRs to follow, and each gets the smallest record `watched()` follows:
{ticket, repo, number, url, state: "open"}. The watch's next pass reads the rest and decides author or reviewer, as for
every record. A PR that has a record keeps it untouched; nothing is deleted; nothing leaves the machine.

Without the key, nothing is asked and nothing is written: both functions refuse, the routes with them.
"""

import os
import re

from .errors import CockpitError, Conflict


def enabled(pack) -> bool:
    """Whether the pack turned the key on."""
    return bool(((pack or {}).get("forge") or {}).get("find_ticket_prs"))


def _refuse_off(pack) -> None:
    if not enabled(pack):
        raise Conflict("finding a ticket's PRs is off: the pack sets forge.find_ticket_prs to turn it on")


def names(ticket: str, text: str) -> bool:
    """Whether the text carries the ticket key as itself: TASK-10 is not in TASK-101, nor in XTASK-10."""
    pattern = rf"(?<![A-Za-z0-9]){re.escape(ticket)}(?![0-9])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _path(ticket: str, repo: str, number) -> str:
    """The record's place, the one the watch reads. A ticket or a repo that is a path is refused: the watch reads the
    records right inside qa/<ticket>/pr/, so a repo is one name too."""
    from .paths import segment
    from .pr_watch import record_path

    return record_path(segment(ticket, "ticket"), segment(repo, "repo"), number)


def _asked(pack, ticket: str, forge) -> list:
    """What the forge's search answers; an unreachable forge or one without search answers nothing."""
    from .forges import seam

    try:
        if forge is None:
            from .publish import forge_for

            forge = forge_for(pack)
        return list(seam(forge).search_prs(ticket) or [])
    except (CockpitError, OSError, ValueError):
        return []


def _candidate(ticket: str, row: dict):
    """One row of the forge's answer as a candidate, or None: it must name the ticket and a repo that is one name."""
    repo, number = str(row.get("repo") or ""), str(row.get("number") or "")
    title, head = str(row.get("title") or ""), str(row.get("head_ref") or "")
    if not number.isdigit() or not (names(ticket, title) or names(ticket, head)):
        return None
    try:
        path = _path(ticket, repo, number)
    except CockpitError:
        return None
    return {
        "repo": repo,
        "number": int(number),
        "title": title,
        "url": str(row.get("url") or ""),
        "author": str(row.get("author") or ""),
        "head_ref": head,
        "watched": os.path.isfile(path),
    }


def find_ticket_prs(pack, ticket: str, forge=None) -> list:
    """The open PRs whose title or head branch names the ticket: {repo, number, title, url, author, head_ref, watched}.
    `watched` says a record is already there. Read only."""
    _refuse_off(pack)
    _path(ticket, "repo", 1)  # a ticket that is a path is refused before the forge is asked
    found: dict = {}
    for row in _asked(pack, ticket, forge):
        made = _candidate(ticket, row) if isinstance(row, dict) else None
        if made:
            found.setdefault((made["repo"], made["number"]), made)
    return sorted(found.values(), key=lambda row: (row["repo"], row["number"]))


def _chosen(ticket: str, prs) -> list:
    """The (repo, number, url) the human picked, each name checked; anything that is not one is refused, whole."""
    if not isinstance(prs, list) or not prs:
        raise CockpitError("pick at least one PR: a list of {repo, number}")
    chosen = []
    for item in prs:
        row = item if isinstance(item, dict) else {}
        if not str(row.get("number") or "").isdigit() or int(row["number"]) < 1:
            raise CockpitError(f"bad PR {item!r}: each is {{repo, number}}")
        _path(ticket, str(row.get("repo") or ""), row["number"])
        chosen.append((row["repo"], int(row["number"]), str(row.get("url") or "")))
    return chosen


def _add_one(ticket: str, repo: str, number: int, url: str) -> bool:
    """The record, when there is none: written whole under its lock, never over one that is there."""
    from .store import locked_file, write_json

    path = _path(ticket, repo, number)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with locked_file(path):
        if os.path.exists(path):
            return False
        write_json(path, {"ticket": ticket, "repo": repo, "number": number, "url": url, "state": "open"})
    return True


def add_ticket_prs(pack, ticket: str, prs) -> dict:
    """A watch record for each PR picked that has none. {ok, ticket, added: [[repo, number]], kept: [[repo, number]]}"""
    _refuse_off(pack)
    chosen = _chosen(ticket, prs)  # every name is checked before anything is written
    added: list = []
    kept: list = []
    for repo, number, url in chosen:
        (added if _add_one(ticket, repo, number, url) else kept).append([repo, number])
    return {"ok": True, "ticket": ticket, "added": added, "kept": kept}
