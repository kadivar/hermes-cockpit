# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The board page reads a board of any shape, and a card shows only the records of its own ticket folder.

A board without comments or runs still lists its cards, a record is listed once however often it is named, a reference
that leaves the records folder shows nothing, and a card's Brief comes from the card, else from the ticket's plan.
"""

import os
import time

import pytest

from cockpitlib import board_view, paths
from cockpitlib.pack import load
from tests.support.boards import init_db, insert_card, raw
from tests.support.both_packs import PACKS

BRIEF = "## Brief\n\n**Goal:** ship the change\n"


def _qa_file(ticket, name, text="x"):
    folder = os.path.join(paths.qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_board_without_comment_and_run_tables_lists_its_cards_with_no_last_comment_and_no_runs(
    bare, pack_file, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    init_db(pack["board"])
    insert_card(pack["board"], "c-1", "TASK-1001: dev", "worker", "ready")
    cards = board_view.board(pack)["cards"]
    assert [(card["id"], card["last_comment"], card["runs"]) for card in cards] == [("c-1", None, 0)]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_finished_ticket_with_no_recorded_step_has_no_activity_time(bare, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    init_db(pack["board"])
    connection = raw(pack["board"])
    connection.execute(
        "insert into tasks (id, title, assignee, status, created_at) values ('c-1', 'TASK-1002: dev', 'worker', 'done', ?)",
        (time.time(),),
    )
    connection.commit()
    connection.close()
    view = board_view.board(pack)
    assert [card["ticket"] for card in view["cards"]] == ["TASK-1002"]
    assert view["ticket_activity"] == {}


def _attached(task=None, comments=(), blocks=()):
    return board_view.attachments(task or {"title": "TASK-1003: dev", "body": ""}, list(comments), list(blocks))


def test_a_record_named_in_the_body_and_again_in_a_comment_is_listed_once(bare):
    _qa_file("TASK-1003", "notes.md", "# notes")
    folder = os.path.join(paths.qa(), "TASK-1003", "shots")
    os.makedirs(folder)
    task = {"title": "TASK-1003: dev", "body": "see qa/TASK-1003/notes.md and qa/TASK-1003/shots"}
    comments = [{"text": "again qa/TASK-1003/notes.md and qa/TASK-1003/shots"}]
    found = _attached(task, comments)
    assert [doc["rel"] for doc in found["docs"]] == ["qa/TASK-1003/notes.md"]
    assert [item["rel"] for item in found["dirs"]] == ["qa/TASK-1003/shots"]


def test_a_reference_that_climbs_out_of_the_records_folder_lists_nothing(bare):
    os.makedirs(os.path.join(paths.qa(), "TASK-1004"))
    with open(os.path.join(os.path.dirname(paths.qa()), "outside.md"), "w", encoding="utf-8") as handle:
        handle.write("# secret")
    found = _attached({"title": "TASK-1004: dev", "body": "qa/TASK-1004/../../outside.md"})
    assert found["docs"] == [] and found["files"] == [] and found["dirs"] == []


def test_a_reference_to_a_record_that_does_not_exist_lists_nothing(bare):
    found = _attached({"title": "TASK-1005: dev", "body": "qa/TASK-1005/missing.md"})
    assert found["docs"] == [] and found["files"] == [] and found["dirs"] == []


def test_a_document_without_a_brief_leaves_the_brief_to_the_card_itself(bare):
    _qa_file("TASK-1006", "plain.md", "# a note with no brief")
    found = _attached({"title": "TASK-1006: dev", "body": "qa/TASK-1006/plain.md\n" + BRIEF})
    assert [doc["rel"] for doc in found["docs"]] == ["qa/TASK-1006/plain.md"]
    assert "ship the change" in found["brief"]


def test_the_first_document_with_a_brief_gives_the_brief_and_a_later_one_does_not_replace_it(bare):
    _qa_file("TASK-1007", "first.md", "## Brief\n\n**Goal:** first goal\n")
    _qa_file("TASK-1007", "second.md", "## Brief\n\n**Goal:** second goal\n")
    found = _attached({"title": "TASK-1007: dev", "body": "qa/TASK-1007/first.md qa/TASK-1007/second.md"})
    assert len(found["docs"]) == 2
    assert "first goal" in found["brief"] and "second goal" not in found["brief"]


def test_a_file_that_is_not_a_document_is_listed_with_its_kind_and_size(bare):
    path = _qa_file("TASK-1008", "shot.png", "12345")
    found = _attached({"title": "TASK-1008: dev", "body": "qa/TASK-1008/shot.png"})
    assert found["files"] == [
        {"rel": "qa/TASK-1008/shot.png", "path": os.path.realpath(path), "kind": "image", "size": 5}
    ]


def test_a_file_whose_size_cannot_be_read_is_listed_with_size_zero(bare, monkeypatch):
    """The file may vanish between the check that it exists and the read of its size."""
    _qa_file("TASK-1009", "shot.png", "12345")
    real = os.path.getsize

    def vanished(path):
        if str(path).endswith("shot.png"):
            raise FileNotFoundError(path)
        return real(path)

    monkeypatch.setattr(os.path, "getsize", vanished)
    found = _attached({"title": "TASK-1009: dev", "body": "qa/TASK-1009/shot.png"})
    assert [(item["rel"], item["size"]) for item in found["files"]] == [("qa/TASK-1009/shot.png", 0)]


def test_a_cards_own_brief_is_shown_when_no_comment_has_one(bare):
    found = _attached({"title": "TASK-1010: dev", "body": BRIEF})
    assert "ship the change" in found["brief"] and "cockpit-brief" in found["brief"]


def test_the_ticket_plans_brief_is_shown_when_neither_a_comment_nor_the_card_has_one(bare):
    _qa_file("TASK-1011", "plan.md", "## Brief\n\n**Goal:** the planned goal\n")
    found = _attached({"title": "TASK-1011: dev", "body": "no brief here"})
    assert "the planned goal" in found["brief"] and "cockpit-brief" in found["brief"]
