# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The egress fence refuses on the rule that matches, however many other rules sit before it: an infrastructure path
listed after one that does not match still blocks a command and a file edit, a seat's write outside its roots is refused
with no pack at all, and a loan is found in any comment of a card, not only the first."""

import os
import shutil
import sqlite3
import time

import pytest
import yaml

from cockpitlib import egress, paths
from cockpitlib.kanban import db_path, place_card
from cockpitlib.pack import load
from tests.support.both_packs import PACKS


def test_an_infrastructure_path_blocks_a_command_whatever_other_paths_the_pack_lists_before_it():
    paths = ["/elsewhere", "/infra"]

    assert egress.check("cat /infra/secret", infra_paths=paths) == "blocked"
    assert "an infrastructure path (/infra)" in egress._WHY.text
    assert egress.check("cat /srv/data/file", infra_paths=paths) == ""
    assert egress.check("cat /infra/secret", infra_paths=["", "/elsewhere"]) == ""  # an empty entry matches nothing


def _with_infra_paths(pack_file, tmp_path, paths) -> str:
    folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), folder)
    egress_file = folder / "egress.yaml"
    raw = yaml.safe_load(egress_file.read_text(encoding="utf-8"))
    raw["infra_paths"] = paths
    egress_file.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return str(folder / "pack.yaml")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_file_edit_under_an_infrastructure_path_is_refused_after_paths_that_do_not_match(
    env, pack_file, tmp_path, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", _with_infra_paths(pack_file, tmp_path, ["/srv/elsewhere", "/srv/infra"]))

    assert egress.check_tool("write_file", {"path": "/srv/infra/config.yaml", "contents": "x"}) == "blocked"
    assert "an infrastructure path (/srv/infra)" in egress._WHY.text
    assert egress.check_tool("write_file", {"path": "/srv/other/config.yaml", "contents": "x"}) == ""


def test_a_command_in_parentheses_is_read_for_the_files_it_writes_without_the_parentheses():
    assert egress._command_words(["(", "tee", "/srv/out.txt", ")"]) == (["tee", "/srv/out.txt"], [])
    assert egress._write_targets("(tee /srv/out.txt)") == ["/srv/out.txt"]


@pytest.mark.parametrize("lane", ["reviewer-1", "tester-1", "gatekeeper-1"])
def test_a_seat_that_only_writes_its_records_is_refused_a_write_elsewhere_even_with_no_pack(bare, monkeypatch, lane):
    monkeypatch.setenv("COCKPIT_LANE", lane)

    assert egress._readonly_write("", None, targets=["/srv/elsewhere/notes.txt"]) == "blocked"
    assert "a write outside your roots (/srv/elsewhere/notes.txt)" in egress._WHY.text
    assert egress._readonly_write("", None, targets=[os.path.join(paths.outbox(), "a.json")]) == ""


def test_a_reviewers_read_is_noted_under_the_first_key_that_names_a_file(bare, monkeypatch):
    noted = []
    monkeypatch.setenv("COCKPIT_LANE", "reviewer-1")
    monkeypatch.setattr("cockpitlib.skill_log.current_ticket", lambda: "TASK-1001")
    monkeypatch.setattr("cockpitlib.outbox.note_read", lambda ticket, where: noted.append((ticket, where)))

    egress._note_review_read("read_file", {"path": "  ", "file_path": 7, "file": " src/b.py ", "line": 9})
    egress._note_review_read("read_file", {"path": "", "line": 3})

    assert noted == [("TASK-1001", "src/b.py:9")]  # blank and non-text names are passed over; no name notes nothing


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_loan_written_on_a_later_comment_of_the_card_opens_the_browser_and_a_plain_comment_does_not(
    env, pack_file, monkeypatch
):
    pack = load(pack_file)
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    ticket = f"{pack['tracker']['project']}-1001"
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "ready", kind="test", ticket=ticket, pack=pack)

    def comment(body):
        connection = sqlite3.connect(db_path(pack["board"]))
        connection.execute(
            "insert into task_comments (task_id, author, body, created_at) values (?, 'alice', ?, ?)",
            (card, body, int(time.time())),
        )
        connection.commit()
        connection.close()

    comment("a plain note")
    comment("another plain note")
    assert egress._card_says_lent(pack, ticket) is False
    comment("browser lent for this ticket")
    assert egress._card_says_lent(pack, ticket) is True
