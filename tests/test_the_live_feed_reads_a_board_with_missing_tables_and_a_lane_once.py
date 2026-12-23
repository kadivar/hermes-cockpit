# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Live feed reads what a board has and no more: a card on a board with no comment, event or run table still opens,
a card with no ticket in its title is not a job, a session that names a card twice is shown once, and a lane's sessions
are read once for every card of a stream that shares their index."""

import os
import sqlite3

import pytest

from cockpitlib import lane_feed
from cockpitlib.kanban import db_path, place_card
from cockpitlib.pack import load
from cockpitlib.paths import hermes_home
from tests.support.both_packs import PACKS


def _lane_db(name, rows) -> str:
    path = os.path.join(hermes_home(), "profiles", name, "state.db")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        "create table messages (id integer primary key, session_id text, role text, content text, tool_calls text,"
        " tool_name text, timestamp real)"
    )
    connection.executemany(
        "insert into messages (session_id, role, content, tool_calls, tool_name, timestamp) values (?, ?, ?, ?, ?, ?)",
        rows,
    )
    connection.commit()
    connection.close()
    return path


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_on_a_board_without_comment_event_or_run_tables_opens_with_those_lists_empty(bare, pack_file):
    pack = load(pack_file)
    path = db_path(pack["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        "create table tasks (id text primary key, title text, status text, assignee text, body text, result text,"
        " block_kind text)"
    )
    connection.execute(
        "insert into tasks values ('t_abc123', 'TASK-1001: work', 'ready', 'worker-1', 'do **it**', '', '')"
    )
    connection.commit()
    connection.close()

    found = lane_feed.card(pack, "t_abc123")

    assert (found["title"], found["status"], found["assignee"]) == ("TASK-1001: work", "ready", "worker-1")
    assert "<strong>it</strong>" in found["body_html"]
    assert found["comments"] == [] and found["events"] == [] and found["runs"] == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_with_no_ticket_in_its_title_is_not_listed_as_a_job(env, pack_file):
    pack = load(pack_file)
    project = pack["tracker"]["project"]
    place_card(pack["board"], "a stray chore", "worker-1", "ready")
    place_card(pack["board"], f"{project}-1001: work", "worker-1", "ready", ticket=f"{project}-1001", pack=pack)

    assert [row["ticket"] for row in lane_feed.jobs(pack)] == [f"{project}-1001"]


def test_a_session_that_names_a_card_in_two_prompts_shows_its_answer_once(bare):
    _lane_db(
        "tester-1",
        [
            ("s1", "user", "a free question", None, None, 100.0),
            ("s1", "user", "now about t_ccc333", None, None, 101.0),
            ("s1", "user", "and again t_ccc333", None, None, 102.0),
            ("s1", "assistant", "the answer", None, None, 103.0),
        ],
    )

    rows = lane_feed.lane_messages({"id": "t_ccc333", "assignee": "tester-1"})

    assert [row["text"] for row in rows if row["kind"] == "text"] == ["the answer"]
    assert [row["text"] for row in rows if row["kind"] == "prompt"] == [
        "a free question",
        "now about t_ccc333",
        "and again t_ccc333",
    ]


def test_a_stream_over_many_cards_reads_a_lanes_sessions_once_and_each_card_finds_its_own(bare):
    path = _lane_db(
        "tester-1",
        [
            ("s1", "user", "Run card t_aaa111", None, None, 100.0),
            ("s1", "assistant", "testing aaa", None, None, 101.0),
            ("s2", "user", "Run card t_bbb222", None, None, 102.0),
            ("s2", "assistant", "testing bbb", None, None, 103.0),
        ],
    )
    shared = {}

    first = lane_feed.lane_messages({"id": "t_aaa111", "assignee": "tester-1"}, "", shared)
    index = shared[path]
    second = lane_feed.lane_messages({"id": "t_bbb222", "assignee": "tester-1"}, "", shared)

    assert shared[path] is index and len(shared) == 1  # the second card reused the first one's index
    assert [row["text"] for row in first if row["kind"] == "text"] == ["testing aaa"]
    assert [row["text"] for row in second if row["kind"] == "text"] == ["testing bbb"]
