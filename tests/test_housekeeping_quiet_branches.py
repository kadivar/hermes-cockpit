# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Housekeeping reads a record that is the wrong shape, a lane login with no address, and a board older than the columns
it asks for as an empty record or an empty board: it neither fails nor invents a row."""

import json
import os
import sqlite3

from cockpitlib import housekeeping
from cockpitlib.pack import load
from cockpitlib.paths import watch_dir


def _pack():
    return load(os.environ["COCKPIT_PACK"])


def _memory_board(*statements):
    connection = sqlite3.connect(":memory:")
    for statement in statements:
        connection.execute(statement)
    connection.commit()
    return connection


def _watch_file(name: str, text: str) -> str:
    os.makedirs(watch_dir(), exist_ok=True)
    path = os.path.join(watch_dir(), name)
    open(path, "w", encoding="utf-8").write(text)
    return path


def test_a_record_of_cleared_lanes_that_is_not_a_list_is_read_as_empty_and_the_lane_is_noted(bare):
    once = _watch_file("own-session-once.json", '{"tester-1": true}')
    result = housekeeping.note_other_session("tester-1", "own@example.test", "own@example.test")
    assert result == {"question": False, "pending": True, "lane": "tester-1"}
    noted = json.loads(open(os.path.join(watch_dir(), "own-session.json"), encoding="utf-8").read())
    assert noted == {"lane": "tester-1", "account": "own@example.test"}
    assert json.loads(open(once, encoding="utf-8").read()) == {"tester-1": True}


def test_a_record_of_questions_that_is_not_a_list_is_replaced_by_the_one_new_question(bare):
    path = _watch_file("session-questions.json", '{"lane": "worker-1"}')
    result = housekeeping.note_other_session("tester-1", "other@example.test", "own@example.test")
    assert result == {"question": True, "account": "other@example.test", "lane": "tester-1"}
    assert json.loads(open(path, encoding="utf-8").read()) == [{"lane": "tester-1", "account": "other@example.test"}]


def test_clearing_a_noted_session_reads_a_cleared_record_that_is_not_a_list_as_empty(bare):
    _watch_file("own-session.json", json.dumps({"lane": "tester-1", "account": "own@example.test"}))
    once = _watch_file("own-session-once.json", "7")
    assert housekeeping._clear_noted_session() == 1
    assert not os.path.exists(os.path.join(watch_dir(), "own-session.json"))
    assert json.loads(open(once, encoding="utf-8").read()) == ["tester-1"]


def test_a_lane_login_without_an_address_is_not_an_own_account(monkeypatch):
    rows = [
        {"lane": "tester-1", "email": ""},
        {"lane": "tester-1"},
        {"lane": "tester-1", "email": "t1@example.test"},
    ]
    monkeypatch.setattr("cockpitlib.vault.login_metadata", lambda lane: rows)
    assert housekeeping._own_emails("tester-1") == {"t1@example.test"}


def test_an_empty_comment_adds_nothing_to_the_text_a_card_is_read_by(monkeypatch):
    monkeypatch.setattr(housekeeping, "block_reason", lambda connection, card: "")
    board = _memory_board(
        "create table tasks (id text, status text)",
        "create table task_comments (id integer primary key, task_id text, body text)",
        "insert into tasks values ('c1', 'blocked')",
        "insert into task_comments (task_id, body) values ('c1', '')",
        "insert into task_comments (task_id, body) values ('c1', NULL)",
        "insert into task_comments (task_id, body) values ('c1', 'logged in on another machine')",
        "insert into task_comments (task_id, body) values ('c2', 'a comment of another card')",
    )
    assert housekeeping._card_session_text(board, "c1", {"id", "status"}) == "logged in on another machine"


def test_a_board_without_status_columns_has_no_card_blocked_for_a_login(monkeypatch):
    monkeypatch.setattr(housekeeping, "block_reason", lambda connection, card: "CREDENTIALS NEEDED · ACME_LOGIN")
    board = _memory_board(
        "create table tasks (id text, status text)",
        "create table task_comments (id integer primary key, task_id text, body text)",
        "insert into tasks values ('c1', 'blocked')",
        "insert into task_comments (task_id, body) values ('c1', 'CREDENTIALS NEEDED · ACME_LOGIN')",
    )
    assert housekeeping._credential_cards(board, {"body"}) == []
    assert housekeeping._credential_cards(board, {"id", "status"}) == ["c1"]


def test_a_ready_card_stamped_with_a_rate_limit_is_stale_when_the_board_keeps_no_runs():
    board = _memory_board(
        "create table tasks (id text, status text, last_failure_error text)",
        "insert into tasks values ('c1', 'ready', 'quota exceeded')",
        "insert into tasks values ('c2', 'ready', 'syntax error')",
        "insert into tasks values ('c3', 'blocked', 'quota exceeded')",
    )
    columns = {"id", "status", "last_failure_error"}
    assert housekeeping._stale_failures(board, columns, 10_000) == ["c1"]


def test_stranded_cards_are_not_looked_for_on_a_board_without_a_status_column(bare, monkeypatch):
    board = _memory_board("create table tasks (id text, title text)", "insert into tasks values ('c1', 'a card')")
    monkeypatch.setattr(housekeeping, "_db", lambda pack: board)
    assert housekeeping.unstrand(_pack()) == "0"
