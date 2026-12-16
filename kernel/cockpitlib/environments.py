# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where a test runs. The pack's `environments: [{name, origins, slot}]`, else two neutral ones: `local` (a slot of
this machine) and `staging` (the origins in staging.yaml, no slot)."""

import os
import re

from .errors import CockpitError


def environments(pack) -> list:
    listed = (pack or {}).get("environments")
    if listed:
        return [
            {"name": item["name"], "origins": dict(item.get("origins") or {}), "slot": bool(item.get("slot", False))}
            for item in listed
        ]
    from . import pack_local

    path = os.path.join((pack or {}).get("_dir") or "", "staging.yaml")
    staging = {}
    if os.path.isfile(path):
        staging = (pack_local.read(path) or {}).get("origins") or {}
    return [
        {"name": "local", "origins": {}, "slot": True},
        {"name": "staging", "origins": dict(staging), "slot": False},
    ]


def pick(pack, name: str = "") -> dict:
    """The named environment; the first one when none is named."""
    found = environments(pack)
    if not name:
        return found[0]
    for item in found:
        if item["name"] == name:
            return item
    raise CockpitError(f"no environment {name}: the pack has {', '.join(item['name'] for item in found)}")


def remote(pack, name: str = "") -> dict:
    """Where a test runs with no slot: the named environment when it is one, else the first such environment. The
    first one keeps the origins of staging.yaml under its own, as before a pack named its environments."""
    found = [item for item in environments(pack) if not item["slot"]] or [{"name": "", "origins": {}, "slot": False}]
    chosen = next((item for item in found if item["name"] == name), found[0])
    if chosen is not found[0]:
        return chosen
    from . import pack_local

    path = os.path.join((pack or {}).get("_dir") or "", "staging.yaml")
    staging = ((pack_local.read(path) or {}).get("origins") or {}) if os.path.isfile(path) else {}
    return {**chosen, "origins": {**dict(staging), **chosen["origins"]}}


def named_in(body) -> str:
    """The environment a card's body names on the line `lines` wrote. Empty when it names none."""
    found = re.search(r"^Environment: (\S+)", str(body or ""), re.M)
    return found.group(1) if found else ""


def of_card(pack, card: str) -> str:
    """The environment this card's body names. Empty for a card that names none, or no card."""
    from .kanban import board_cards

    for row in board_cards((pack or {}).get("board") or "") if card else []:
        if str(row.get("id") or "") == str(card):
            return named_in(row.get("body"))
    return ""


def of_ticket(pack, ticket: str) -> str:
    """The environment the newest card of this ticket that names one runs in. Empty when none does."""
    from .kanban import board_cards

    rows = [row for row in board_cards((pack or {}).get("board") or "") if ticket and row.get("ticket") == ticket]
    named = [named_in(row.get("body")) for row in sorted(rows, key=lambda row: str(row.get("created_at") or ""))]
    return next((name for name in reversed(named) if name), "")


def lines(environment: dict) -> str:
    text = (
        f"Environment: {environment['name']}"
        + (" (a slot of this machine)" if environment["slot"] else " (no slot)")
        + "\n"
    )
    for key, value in sorted(environment["origins"].items()):
        text += f"Origin {key}: {value}\n"
    return text
