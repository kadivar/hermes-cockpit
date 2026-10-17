"""Seats and which one receives the next card."""
import os
import re

from .paths import hermes_home


def kind_of(lane: str) -> str:
    return re.sub(r"-\d+$", "", lane or "")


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
    }


def free_lane(kind: str, pack, open_cards: dict) -> str:
    per_slot = kind in ("worker", "tester")
    count = pack["seats"]["slots"] if per_slot else pack["seats"][kind]
    names = lanes_of(kind, count, per_slot)
    return min(names, key=lambda name: (open_cards.get(name, 0), names.index(name)))


def role_provider(pack, role: str) -> dict:
    return pack["providers"][pack["roles"][role]]


def profile_dir(lane: str) -> str:
    return os.path.join(hermes_home(), "profiles", lane)
