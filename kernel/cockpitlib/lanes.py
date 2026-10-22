"""Seats and which one receives the next card."""
import os
import re

from .paths import hermes_home


def lanes_of(kind: str, count: int, per_slot: bool) -> list:
    if per_slot:
        return [f"{kind}-{index}" for index in range(1, count + 1)]
    return [kind] + [f"{kind}-{index}" for index in range(2, count + 1)]


def seats_from(pack) -> dict:
    seats = pack["seats"]
    return {
        "intake": lanes_of("intake", seats["intake"], False),
        "reviewer": lanes_of("reviewer", seats["reviewer"], False),
        "analyst": lanes_of("analyst", seats["analyst"], False),
        "worker": lanes_of("worker", seats["slots"], True),
        "tester": lanes_of("tester", seats["slots"], True),
        "gatekeeper": ["gatekeeper"],
        **({"advisor": ["advisor"]} if advisor_seat(pack) else {}),
    }


def advisor_seat(pack) -> bool:
    """The kernel asks the advisor through its own seat: the pack names checkpoints, no command of its own, and the
    advisor does not run inside the coding tool."""
    advisor = (pack or {}).get("advisor") or {}
    return bool(advisor.get("checkpoints")) and not advisor.get("command") and not advisor.get("in_tool")


def free_lane(kind: str, pack, open_cards: dict) -> str:
    from .errors import CockpitError
    from .settings import frozen, load
    per_slot = kind in ("worker", "tester")
    seats = load(pack)["seats"]
    count = seats["slots"] if per_slot else seats[kind]
    blocked = frozen()
    names = [name for name in lanes_of(kind, count, per_slot) if name not in blocked]
    if not names:
        raise CockpitError(f"no seat for {kind}")
    return min(names, key=lambda name: (open_cards.get(name, 0), names.index(name)))


def role_provider(pack, role: str) -> dict:
    return pack["providers"][pack["roles"][role]]


def profile_dir(lane: str) -> str:
    return os.path.join(hermes_home(), "profiles", lane)
