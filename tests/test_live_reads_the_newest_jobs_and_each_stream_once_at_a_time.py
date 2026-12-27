# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Live's "all jobs" stays cheap on a board with a long history: the newest jobs and the ones being worked on, one read at
a time of the same stream, a lane's first prompts read once, and HTML only for the rows that are shown."""

import os
import sqlite3
import threading

import pytest

from cockpitlib import lane_feed
from tests.test_the_live_feed_reads_a_board_with_missing_tables_and_a_lane_once import _lane_db


def _jobs(monkeypatch, count):
    rows = [{"ticket": f"TASK-{number}", "last": ""} for number in range(count, 0, -1)]
    monkeypatch.setattr(lane_feed, "jobs", lambda _pack: rows)


def test_all_jobs_are_the_twenty_newest_and_every_one_a_lane_works_on(monkeypatch):
    _jobs(monkeypatch, 30)
    cards = [{"ticket": "TASK-2", "status": "running"}, {"ticket": "TASK-3", "status": "done"}, {"status": "running"}]
    newest = [f"TASK-{number}" for number in range(30, 10, -1)]
    assert lane_feed._stream_tickets({}, "all", cards) == [*newest, "TASK-2"]
    assert lane_feed._stream_tickets({"desktop": {"live_jobs": 2}}, "", cards) == ["TASK-30", "TASK-29", "TASK-2"]
    assert lane_feed._stream_tickets({}, "TASK-3", cards) == ["TASK-3"]


def test_the_same_stream_asked_for_meanwhile_is_read_once_and_a_later_one_again():
    started, go, reads, answers = threading.Event(), threading.Event(), [], []

    def work():
        reads.append(1)
        started.set()
        assert go.wait(10)
        return {"entries": len(reads)}

    first = threading.Thread(target=lambda: answers.append(lane_feed._once("all", work)))
    first.start()
    assert started.wait(10)
    second = threading.Thread(target=lambda: answers.append(lane_feed._once("all", work)))
    second.start()
    assert lane_feed._once("another", lambda: "its own") == "its own"
    go.set()
    first.join(10)
    second.join(10)
    assert answers[0] == {"entries": 1} and len(answers) == 2
    assert lane_feed._once("all", work) == {"entries": len(reads)} and not lane_feed._RUNNING


def test_a_stream_that_fails_leaves_the_next_one_free():
    def broken():
        raise ValueError("no board")

    with pytest.raises(ValueError, match="no board"):
        lane_feed._once("all", broken)
    assert lane_feed._once("all", lambda: "read") == "read"


def test_a_first_prompt_is_read_once_and_a_new_session_or_another_file_is_noticed(bare, monkeypatch):
    path = _lane_db("tester-1", [("s1", "user", "Run card t_aaa111", None, None, 100.0)])
    read = []
    prompts = lane_feed._prompts
    monkeypatch.setattr(lane_feed, "_prompts", lambda db, ids: read.append(list(ids)) or prompts(db, ids))
    texts = lambda card: [row["text"] for row in lane_feed.lane_messages({"id": card, "assignee": "tester-1"})]
    assert texts("t_aaa111") == ["Run card t_aaa111"] and texts("t_aaa111") == ["Run card t_aaa111"]
    assert read == [[1]]
    connection = sqlite3.connect(path)
    connection.executemany(
        "insert into messages (session_id, role, content, timestamp) values (?, 'user', ?, ?)",
        [("s1", "and t_bbb222", 101.0), ("s2", "Run card t_bbb222", 102.0)],
    )
    connection.commit()
    connection.close()
    assert texts("t_bbb222") == ["Run card t_bbb222"] and read == [[1], [3]]
    os.remove(path)
    _lane_db("tester-1", [("s1", "user", "Run card t_ccc333", None, None, 100.0)])
    assert texts("t_ccc333") == ["Run card t_ccc333"] and texts("t_aaa111") == []


def test_the_card_of_a_prompt_is_the_first_whole_id_in_it():
    for prompt in ("Run t_12ab, then t_34cd", "at_12 t_ab", "xt_1", "t_g t_1f.", "t_ab_ t_cd", "", None):
        found = lane_feed.CARD_ID.search(prompt or "")
        assert lane_feed._owner(prompt) == (found.group(0) if found else "")


def test_only_the_rows_that_are_shown_are_rendered():
    rows = [
        {"who": "worker-1", "ts": f"2026-01-01T00:00:{n:02}Z", "text": str(n), "markdown": f"**{n}**"} for n in range(5)
    ]
    shown = lane_feed._render(lane_feed.per_lane(rows, 2))
    assert [row["text"] for row in shown] == ["3", "4"] and all("<strong>" in row["html"] for row in shown)
    assert "html" not in rows[0] and "markdown" not in shown[0]
