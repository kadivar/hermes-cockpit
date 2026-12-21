# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The board's tasks are read once until the board changes: the Inbox, the Outbox and the Board each read the whole
board, a page asks them together, and a large board read once per request took longer than the Desktop waits. A change
committed by any other connection, or a new board at the same path, is read at the next request. The same holds for
what every list repeats: a comment's rendered markdown, and the checks file each record looks in."""

import os
import sqlite3
import threading

import pytest

from cockpitlib import kanban


def _board(path, cards):
    connection = sqlite3.connect(path)
    connection.execute("create table if not exists tasks (id text, title text, status text, assignee text, body text)")
    connection.executemany("insert into tasks values (?, ?, ?, 'worker-1', '')", cards)
    connection.commit()
    connection.close()


@pytest.fixture
def board(bare, monkeypatch, tmp_path):
    path = str(tmp_path / "kanban.db")
    _board(path, [(f"t_{n}", f"TASK-{n}: implement", "running") for n in range(3)])
    monkeypatch.setattr(kanban, "db_path", lambda _slug: path)
    monkeypatch.setattr(kanban, "_index", lambda: {})
    return path


def test_an_unchanged_board_is_read_once_and_a_committed_change_is_read_at_the_next_request(board):
    first = kanban.board_rows(board)[1]
    assert kanban.board_rows(board)[1] is first  # the same read, not a second one
    assert {card["id"] for card in kanban.board_cards("acme")} == {"t_0", "t_1", "t_2"}
    _board(board, [("t_3", "TASK-3: implement", "ready")])
    assert kanban.board_rows(board)[1] is not first
    assert {card["id"] for card in kanban.board_cards("acme")} == {"t_0", "t_1", "t_2", "t_3"}
    connection = sqlite3.connect(board)
    connection.execute("update tasks set status = 'done' where id = 't_0'")
    connection.commit()
    connection.close()
    assert {card["id"]: card["status"] for card in kanban.board_cards("acme")}["t_0"] == "done"


def test_a_new_board_at_the_same_path_is_read_and_a_missing_one_has_no_cards(board):
    assert len(kanban.board_cards("acme")) == 3
    os.remove(board)
    assert kanban.board_cards("acme") == []
    _board(board, [("t_9", "TASK-9: implement", "ready")])
    assert [card["id"] for card in kanban.board_cards("acme")] == ["t_9"]


def test_requests_together_share_one_read(board, monkeypatch):
    opened = []
    real = kanban.read_db
    monkeypatch.setattr(kanban, "read_db", lambda *a, **k: opened.append(1) or real(*a, **k))
    _board(board, [("t_5", "TASK-5: implement", "ready")])  # the next request reads it
    seen = []
    readers = [threading.Thread(target=lambda: seen.append(len(kanban.board_cards("acme")))) for _ in range(8)]
    for reader in readers:
        reader.start()
    for reader in readers:
        reader.join()
    assert seen == [4] * 8 and len(opened) <= 1


def test_the_inbox_reads_no_summary_of_an_answer_it_does_not_show(bare, monkeypatch, tmp_path):
    from cockpitlib import answers

    path = str(tmp_path / "kanban.db")
    _board(path, [("t_1", "TASK-1: analysis", "done"), ("t_2", "TASK-2: analysis", "done")])
    monkeypatch.setattr(kanban, "db_path", lambda _slug: path)
    monkeypatch.setattr(
        kanban, "_index", lambda: {"acme": {card: {"kind": "analyst", "ticket": card} for card in ("t_1", "t_2")}}
    )
    monkeypatch.setattr(answers, "_state", lambda: {"t_1": {"dismissed": "2026-01-01T00:00:00"}})
    read = []
    monkeypatch.setattr(kanban, "completion_summary", lambda _c, card: read.append(card) or "done")
    pack = {"board": "acme"}
    assert [card["card"] for card in answers._done_cards(pack, {"analyst"}, frozenset({"t_1"}))] == ["t_2"]
    assert read == ["t_2"]
    read.clear()
    assert {card["card"] for card in answers._done_cards(pack, {"analyst"})} == {"t_1", "t_2"}
    assert sorted(read) == ["t_1", "t_2"]


def test_a_text_rendered_again_is_not_rendered_again_and_a_new_text_is():
    from cockpitlib import render

    text = "A **finding** in [the PR](https://example.test/pr) for TASK-1301"
    first = render.forge_markdown(text)
    before = render._forge_rendered.cache_info().hits
    assert render.forge_markdown(text) == first
    assert render._forge_rendered.cache_info().hits > before
    assert render.forge_markdown(text + " and more") != first
    assert render.forge_markdown(None) == render.forge_markdown("") == render.markdown("")


def test_the_checks_file_is_parsed_once_until_it_is_written_again(bare, monkeypatch):
    from cockpitlib import record_write
    from cockpitlib.paths import records

    record = os.path.join(records(), "TASK-1302", "ci", "api-0123456789ab.json")
    parsed = []
    real = record_write._load
    monkeypatch.setattr(record_write, "_load", lambda kind: parsed.append(kind) or real(kind))
    checks = record_write.Checks("ci")
    checks.mark(record)
    checks.save()
    parsed.clear()
    seen = [record_write.with_checked("ci", record, {"last_check": "2000-01-01T00:00:00"}) for _ in range(5)]
    assert len(parsed) == 1 and all(shown["last_check"] != "2000-01-01T00:00:00" for shown in seen)
    later = record_write.Checks("ci")
    later.data[record_write._key(record)] = {"at": "2999-01-01T00:00:00"}
    later.save()
    assert record_write.with_checked("ci", record, {"last_check": "2000-01-01T00:00:00"})["last_check"].startswith(
        "2999"
    )
