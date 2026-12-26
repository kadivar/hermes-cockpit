# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the packs of this installation take of each other. The machine first: The seat and slot totals are one for all of them: a card
running or a slot held in one pack leaves less for the rest. A process that cannot see another pack (a lane held to its
own) counts it as using nothing: the lanes of a pack start no cards, the host does."""

import os

from . import paths
from .errors import CockpitError, NeedMigrate
from .ids import Lane

KINDS = ("intake", "reviewer", "analyst", "tester", "worker")


def _others() -> list:
    if not paths.several():
        return []
    current = paths.current_pack()
    return [name for name in paths.packs() if name != current]


def _of(name: str, count):
    """count() of what pack `name` holds; None where it cannot be read. Read from its binding, not acted for: a lane may
    act for no pack but its own, and the slot or seat it takes still counts against the machine's total."""
    try:
        with paths.using_entry(name, paths.binding_for(name)):
            return count()
    except (CockpitError, NeedMigrate, OSError):
        return None


def kind_of(lane: str) -> str:
    """The kind of seat a lane name is; "" for a name that is no seat of cockpit's."""
    role = Lane.parse(lane or "").role
    return role if role in KINDS else ""


def taken_elsewhere(statuses: tuple) -> dict:
    """{kind: seats of the other packs that hold a card in one of these statuses}."""
    from .kanban import open_cards
    from .pack import load

    taken: dict = {}
    for name in _others():
        cards = _of(name, lambda: open_cards(load(paths.pack_path())["board"], statuses))
        for lane, count in (cards or {}).items():
            kind = kind_of(lane)
            if kind and count > 0:
                taken[kind] = taken.get(kind, 0) + 1
    return taken


def _held(count: int) -> int:
    from .slots import claimed_recently, read_owner

    return sum(1 for slot in range(1, count + 1) if read_owner(slot) != "free" or claimed_recently(slot))


def held_here(count: int) -> int:
    """How many of the slots 1 to count the acting pack holds."""
    return _held(count)


def reserve(slot: int, pack=None) -> None:
    """Take a slot of this pack against the machine's total, so that two packs never take its last one at once, and
    against the pack's own cap (seats.max)."""
    if not paths.several():
        return
    from .pack import load
    from .settings import load as saved
    from .settings import seat_caps
    from .slots import claim
    from .store import locked_file

    pack = pack or load(paths.pack_path())
    total = int(saved(pack)["seats"]["slots"])
    most = seat_caps(pack).get("slots")
    with locked_file(paths.installation("slots.json")):
        here = _held(total) - _holds(slot, total)
        if most is not None and here >= most:
            raise CockpitError(f"this pack may hold {most} of the machine's slots (seats.max), and it does")
        if here + sum(_of(name, lambda: _held(total)) or 0 for name in _others()) >= total:
            raise CockpitError(f"no slot of this machine is free: its {total} are held")
        claim(slot)


def _holds(slot: int, count: int) -> int:
    from .slots import claimed_recently, read_owner

    return int(slot <= count and (read_owner(slot) != "free" or claimed_recently(slot)))


def within_caps(free: list, pack) -> list:
    """Of these free slots, those `reserve` would give this pack: its own cap (seats.max) and the machine's total."""
    if not paths.several():
        return free
    from .settings import load as saved
    from .settings import seat_caps

    total = int(saved(pack)["seats"]["slots"])
    here = _held(total)
    room = total - here - sum(_of(name, lambda: _held(total)) or 0 for name in _others())
    most = seat_caps(pack).get("slots")
    return free[: max(0, room if most is None else min(room, most - here))]


def slots_left(free: list, count: int) -> list:
    """Of this pack's free slots 1 to `count`, those it may take: none above its own number (seats.max),
    and no more than the machine has room for, whose total counts the slots the other packs hold."""
    if not paths.several():
        return free
    own, total = _own_slots(count)
    elsewhere = sum(_of(name, lambda: _held(total)) or 0 for name in _others())
    return [slot for slot in free if slot <= own][: max(0, total - _held(total) - elsewhere)]


def _own_slots(count: int) -> tuple:
    """(the acting pack's slots, the machine's), never fewer of the machine's than the `count` that was asked about: a
    caller may name its pack's number or the machine's."""
    from .pack import load
    from .settings import load as saved
    from .settings import seat_caps, without_slots

    try:
        pack = load(paths.pack_path())
        own = without_slots(pack, {"slots": seat_caps(pack).get("slots", count)})["slots"]
        return own, max(count, int(saved(pack)["seats"]["slots"]))
    except (CockpitError, OSError):
        return count, count


def refuse_foreign(pack) -> str:
    """Block a card assigned to another pack's lane, and say so in the Inbox: it would be worked with that pack's tools,
    logins and reach."""
    from .inbox import drop_row, put_row
    from .kanban import BoardWrites

    found = _foreign(str(pack.get("board") or ""), str(pack.get("name") or ""))
    writes = BoardWrites(pack["board"])
    for card, lane, _status in _unnamed(str(pack.get("board") or "")):
        writes.assign(card, lane)  # written as Hermes knows the seat
    for card, lane, status in found:
        if status != "blocked":
            writes.block(card, f"assigned to {lane}, a lane of another pack: assign it to one of this pack's")
    writes.flush()
    if not found:
        drop_row("cockpit", "foreign-lane")
        return "none"
    put_row("cockpit", _foreign_row(found))
    return f"{len(found)} card(s) assigned to another pack's lane"


def _unnamed(slug: str) -> list:
    """(card, lane, status) of the waiting cards assigned to a lane's bare name after the seats were renamed: made past
    cockpit's writers, no profile of that name is there to work them."""
    from .seat_names import seat, suffixed

    if not suffixed():
        return []
    profiles = os.path.join(paths.hermes_home(), "profiles")
    return [
        (card, lane, status)
        for card, lane, status in _waiting(slug)
        if status != "running"
        and seat(lane) != lane
        and os.path.isdir(os.path.join(profiles, seat(lane)))
        and not os.path.isdir(os.path.join(profiles, lane))
    ]


def _waiting(slug: str) -> list:
    """(card, assignee, status) of this board's open cards, read as Hermes wrote them."""
    from .kanban import OPEN, db_path
    from .store import read_db

    path = db_path(slug)
    if not os.path.isfile(path):
        return []
    connection = read_db(path)
    try:
        marks = ",".join("?" * len(OPEN))
        rows = connection.execute(f"select id, assignee, status from main.tasks where status in ({marks})", OPEN)
        return [(str(card), str(lane or ""), str(status)) for card, lane, status in rows]
    finally:
        connection.close()


def _foreign(slug: str, own: str) -> list:
    """The waiting cards another pack's seat holds."""
    if not paths.several():
        return []
    others = set(paths.packs()) - {own}
    return [row for row in _waiting(slug) if Lane.parse(row[1]).pack in others]


def _foreign_row(found: list) -> dict:
    cards = [f"{card} → {lane}" for card, lane, _status in found]
    what = f"{len(found)} card(s) are assigned to a lane of another pack and are blocked"
    return {
        "id": "foreign-lane",
        "icon": "⛔",
        "what": what,
        "tone": "warn",
        "detail": {
            "title": "Cards of this pack on another pack's lane",
            "status": {"text": "blocked", "color": "warn"},
            "fields": [{"label": "cards", "items": cards}],
            "actions": [],
        },
    }
