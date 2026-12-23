# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Board page shows when each finished ticket last moved. It asks for all of them at once: read per ticket, the cost
is finished tickets times board size, and finished tickets only grow. The answer is the one a ticket's activity gives."""

import sqlite3

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS


def _finished(pack, numbers) -> list:
    """Tickets with a done card each, events and comments on it at rising times, and an intent on every other one."""
    from cockpitlib.kanban import db_path
    from cockpitlib.outbox import create
    from tests.support.boards import put_card

    tickets = []
    repo = pack["repos"]["repos"][0]["name"]
    for number in numbers:
        ticket = f"{pack['tracker']['project']}-{number}"
        tickets.append(ticket)
        card = put_card(pack["board"], f"{ticket}: work", "analyst-1", "done")
        connection = sqlite3.connect(db_path(pack["board"]))
        connection.execute(
            "insert into task_events (task_id, kind, payload, created_at) values (?, 'completed', '{}', ?)",
            (card, 1_700_000_000 + number),
        )
        # housekeeping is no activity, however late
        connection.execute(
            "insert into task_events (task_id, kind, payload, created_at) values (?, 'heartbeat', '{}', ?)",
            (card, 4_000_000_000),
        )
        if number % 3 == 0:
            connection.execute(
                "insert into task_comments (task_id, author, body, created_at) values (?, 'analyst-1', 'x', ?)",
                (card, 3_000_000_000 + number),
            )
        connection.commit()
        connection.close()
        if number % 2 == 0:
            create(pack, ticket, "push-branch", "c", "s", {"repo": repo, "branch": f"work/{number}", "sha": "a" * 40})
    return tickets


def _one_by_one(pack, tickets) -> dict:
    from cockpitlib.activity import ticket_activity

    found = {ticket: ticket_activity(pack, ticket) for ticket in tickets}
    return {ticket: rows[-1]["ts"] for ticket, rows in found.items() if rows}


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_board_shows_the_time_each_finished_tickets_activity_ends_with(env, pack_file, monkeypatch):
    from cockpitlib.board_view import board

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    tickets = _finished(pack, range(1900, 1907))

    shown = board(pack)["ticket_activity"]

    assert set(shown) == set(tickets)
    assert shown == _one_by_one(pack, tickets)


@pytest.mark.parametrize("broken", ["no events table", "no comments table", "not a database"])
def test_a_board_that_cannot_be_read_whole_gives_what_one_ticket_at_a_time_gives(env, broken, monkeypatch):
    from cockpitlib.activity import last_activity
    from cockpitlib.kanban import db_path

    monkeypatch.setenv("COCKPIT_PACK", PACKS[0])
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(PACKS[0])
    tickets = _finished(pack, range(1900, 1904))
    path = db_path(pack["board"])
    if broken == "not a database":
        with open(path, "wb") as handle:
            handle.write(b"not a database" * 200)
    else:
        connection = sqlite3.connect(path)
        connection.execute(f"drop table {'task_events' if 'events' in broken else 'task_comments'}")
        connection.commit()
        connection.close()

    assert last_activity(pack, tickets) == _one_by_one(pack, tickets)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_board_is_opened_no_more_often_for_more_finished_tickets(env, pack_file, monkeypatch):
    from cockpitlib import activity, kanban
    from cockpitlib.board_view import board

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    opens = []
    for module in (activity, kanban):
        real = module.read_db
        monkeypatch.setattr(module, "read_db", lambda *a, _real=real, **k: opens.append(1) or _real(*a, **k))

    counted = []
    for numbers in (range(1900, 1901), range(1910, 1918)):
        _finished(pack, numbers)
        kanban._READS.clear()
        opens.clear()
        board(pack)
        counted.append(len(opens))

    assert counted[0] == counted[1]
