# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The board readers say what is true of the cards they can read and fall back to "nothing" on a board they cannot.

A release scope lasts only while its card is young, a card waiting for a push waits only for pushes not yet out, a
board of an older shape answers with what it has, and a block with a long reason keeps its first paragraph as the ask.
"""

import os
import sqlite3
import time

from cockpitlib import intents, kanban
from cockpitlib.kanban import place_card, remember_card, ticket_scope
from tests.support.boards import init_db, insert_card, put_card, raw

PUBLISH_REASON = "Waiting for the human to publish the push before mine."


def _age(slug, card, days):
    """Move a card's creation `days` into the past, the way a card made long ago has it."""
    connection = raw(slug)
    connection.execute("update tasks set created_at = ? where id = ?", (time.time() - days * 86400, card))
    connection.commit()
    connection.close()


def _released(slug, title, ticket):
    card = place_card(slug, title, "worker", "ready")
    remember_card(slug, card, "dev", ticket, scope="release")
    return card


def test_a_ticket_with_cards_of_other_tickets_beside_its_release_card_still_has_the_release_scope(bare):
    place_card("acme", "TASK-1001: dev", "worker", "ready")
    _released("acme", "TASK-1002: dev", "TASK-1002")
    assert ticket_scope("acme", "TASK-1002") == "release"
    assert ticket_scope("acme", "TASK-1001") == ""


def test_a_release_card_older_than_the_window_no_longer_gives_its_ticket_the_release_scope(bare):
    card = _released("acme", "TASK-1003: dev", "TASK-1003")
    _age("acme", card, 30)
    assert ticket_scope("acme", "TASK-1003") == "", "a month-old release card is no release in progress"
    assert ticket_scope("acme", "TASK-1003", days=60) == "release", "the window is the caller's to widen"


def test_an_archived_release_card_gives_its_ticket_no_release_scope(bare):
    card = _released("acme", "TASK-1004: dev", "TASK-1004")
    assert ticket_scope("acme", "TASK-1004") == "release"
    connection = raw("acme")
    connection.execute("update tasks set status = 'archived' where id = ?", (card,))
    connection.commit()
    connection.close()
    assert ticket_scope("acme", "TASK-1004") == ""


def test_a_release_card_whose_age_the_board_cannot_say_still_counts_as_release_work(bare):
    """An older board has no created_at column: the card's age is unknown, and unknown is not old."""
    path = kanban.db_path("acme")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("create table tasks (id text primary key, title text, assignee text, status text)")
    connection.execute("insert into tasks values ('c-1', 'TASK-1005: dev', 'worker', 'ready')")
    connection.commit()
    connection.close()
    remember_card("acme", "c-1", "dev", "TASK-1005", scope="release")
    assert ticket_scope("acme", "TASK-1005") == "release"


def test_a_card_without_a_lane_is_not_counted_as_open_work_of_any_lane(bare):
    insert_card("acme", "c-1", "TASK-1006: dev", "", "ready")
    insert_card("acme", "c-2", "TASK-1007: dev", "worker", "ready")
    insert_card("acme", "c-3", "TASK-1008: dev", "worker", "review")
    assert kanban.open_cards("acme") == {"worker": 2}


def _push(number, status, card=""):
    row = {
        "id": f"TASK-1009/{number:03d}-push-branch",
        "ticket": "TASK-1009",
        "type": "push-branch",
        "status": status,
        "payload": {"repo": "api"},
    }
    if card:
        row["returned"] = {"card": card}
    return row


def _waiting_card(earlier_status):
    """A blocked rework card of a returned push, waiting for the push filed before it, which is in the given state."""
    from cockpitlib.kanban import BoardWrites

    intents.save(_push(1, earlier_status))
    card = put_card("acme", "TASK-1009: rework", "worker", "ready")
    intents.save(_push(2, "returned", card))
    writes = BoardWrites("acme")
    writes.block(card, PUBLISH_REASON)
    writes.flush()
    return card


def _row_of(card):
    return next(row for row in kanban.open_card_rows("acme") if row["id"] == card)


def test_a_card_waiting_for_a_push_that_is_out_names_it_until_the_housekeeping_has_answered(bare):
    card = _waiting_card("published")
    assert _row_of(card)["waits_publish"] == "TASK-1009/001-push-branch"


def test_a_card_waiting_for_a_push_still_to_publish_names_that_push(bare):
    card = _waiting_card("endorsed")
    assert _row_of(card)["waits_publish"] == "TASK-1009/001-push-branch"


def test_a_block_the_housekeeping_has_answered_does_not_wait_for_a_publish_any_more(bare):
    from cockpitlib.housekeeping import _block_key
    from cockpitlib.paths import watch_dir
    from cockpitlib.store import write_json

    card = _waiting_card("published")
    connection = kanban.read_db(kanban.db_path("acme"))
    key = _block_key(connection, card)
    connection.close()
    assert _row_of(card)["waits_publish"] == "TASK-1009/001-push-branch"
    os.makedirs(watch_dir(), exist_ok=True)
    write_json(os.path.join(watch_dir(), "publish-unblocked.json"), [key])
    assert _row_of(card)["waits_publish"] == ""


def test_a_board_whose_comments_table_cannot_be_read_lists_the_cards_read_before_it(bare):
    init_db("acme")
    connection = raw("acme")
    connection.execute("create table task_comments (id integer primary key, body text)")
    connection.commit()
    connection.close()
    insert_card("acme", "c-1", "TASK-1010: dev", "worker", "ready")
    insert_card("acme", "c-2", "TASK-1011: dev", "worker", "blocked")
    assert [row["id"] for row in kanban.open_card_rows("acme")] == ["c-1"]


def _comments(*rows):
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "create table task_comments (id integer primary key, task_id text, author text, body text, created_at integer)"
    )
    for number, (author, body) in enumerate(rows):
        connection.execute("insert into task_comments values (?, 'c-1', ?, ?, ?)", (number, author, body, number))
    return connection


def test_a_blocked_comment_that_does_not_say_needs_input_is_the_ask_as_written():
    connection = _comments(("worker", "BLOCKED: which branch do you want?"))
    assert kanban.ask_and_report(connection, "c-1", "worker", "") == ("which branch do you want?", "")


def test_a_long_block_reason_without_a_comment_asks_only_its_first_paragraph():
    reason = "Which base branch?\n\n" + "Details of the analysis. " * 60
    ask, report = kanban.ask_and_report(_comments(), "c-1", "worker", reason)
    assert ask == "Which base branch?"
    assert report == reason.strip()


def test_a_long_block_reason_with_no_paragraph_break_asks_its_first_screenful():
    reason = "word " * 400
    ask, report = kanban.ask_and_report(_comments(), "c-1", "worker", reason)
    assert ask == reason.strip()[: kanban.SHORT_ASK]
    assert len(ask) <= kanban.SHORT_ASK and report == reason.strip()


def test_a_card_of_a_board_that_does_not_exist_has_no_runs(bare):
    assert kanban.task_runs("acme", "c-1") == []


def test_a_card_of_a_board_without_a_runs_table_has_no_runs(bare):
    init_db("acme")
    insert_card("acme", "c-1", "TASK-1012: dev", "worker", "ready")
    assert kanban.task_runs("acme", "c-1") == []
