# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The quiet paths of the acts a human answers a card with: a move that needs no write, a card with no ticket, a board
older than the card's title, a record that is not the shape expected. Each one leaves the card and the files as the
human reads them."""

import json
import os
import sqlite3

import pytest

from cockpitlib import acts
from cockpitlib.kanban import db_path, place_card
from cockpitlib.pack import load
from cockpitlib.paths import qa, watch_dir
from tests.support.boards import put_card


def _pack():
    return load(os.environ["COCKPIT_PACK"])


def _status_of(board, card) -> str:
    connection = sqlite3.connect(f"file:{db_path(board)}?mode=ro", uri=True)
    try:
        return connection.execute("select status from tasks where id = ?", (card,)).fetchone()[0]
    finally:
        connection.close()


def _comments(board, card) -> list:
    connection = sqlite3.connect(f"file:{db_path(board)}?mode=ro", uri=True)
    try:
        return [row[0] for row in connection.execute("select body from task_comments where task_id = ?", (card,))]
    finally:
        connection.close()


def _move(board, card, status, result=""):
    connection = acts._open(board)
    try:
        acts._status(connection, card, status, result)
        connection.commit()
    finally:
        connection.close()


def test_a_ready_move_leaves_a_running_card_running(bare):
    pack = _pack()
    card = put_card(pack["board"], "TASK-1001: work", "worker-1", "running")
    _move(pack["board"], card, "ready")
    assert _status_of(pack["board"], card) == "running"


def test_a_block_with_no_reason_on_a_blocked_card_adds_no_comment(bare):
    pack = _pack()
    card = place_card(pack["board"], "TASK-1002: work", "worker-1", "blocked", reason="waiting for alice")
    before = _comments(pack["board"], card)
    _move(pack["board"], card, "blocked")
    assert _status_of(pack["board"], card) == "blocked"
    assert _comments(pack["board"], card) == before
    _move(pack["board"], card, "blocked", "still waiting for alice")
    assert _comments(pack["board"], card) == before + ["still waiting for alice"]


def test_completing_a_card_with_no_ticket_in_its_title_ends_it_without_a_plan_section(bare):
    pack = _pack()
    card = place_card(pack["board"], "tidy the notes", "analyst-1", "blocked")
    result = acts.answer_card(pack, card, "complete")
    assert result["out"] == "completed"
    assert _status_of(pack["board"], card) == "done"


def test_a_tester_complete_with_no_ticket_in_its_title_ends_when_the_records_root_holds_the_run(bare):
    from cockpitlib.test_flow import RESULTS_FILE

    pack = _pack()
    os.makedirs(qa(), exist_ok=True)
    open(os.path.join(qa(), "shot.png"), "wb").write(b"png")
    open(os.path.join(qa(), RESULTS_FILE), "w", encoding="utf-8").write("1 ✅ shot.png\n")
    card = place_card(pack["board"], "check the notes", "tester-1", "blocked")
    result = acts.answer_card(pack, card, "complete")
    assert result["out"] == "completed"
    assert _status_of(pack["board"], card) == "done"


def test_a_go_that_lifts_a_rule_without_a_value_to_read_back_is_commented_and_resumed(bare):
    pack = _pack()
    os.makedirs(qa(), exist_ok=True)
    target = os.path.join(qa(), "notes.txt")
    card = place_card(pack["board"], "TASK-1003: test", "tester-1", "blocked")
    result = acts.answer_card(pack, card, f"go with changes: path {target} read")
    assert result["out"] == "unblocked"
    assert _status_of(pack["board"], card) == "ready"
    comments = _comments(pack["board"], card)
    assert comments[-1] == f"path: {target} read "
    assert not any(line.startswith("Human:") for line in comments)


def test_an_answer_on_a_board_without_titles_unblocks_the_card(bare):
    pack = _pack()
    path = db_path(pack["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("create table tasks (id text primary key, status text)")
    connection.execute("create table task_comments (id integer primary key, task_id text, author text, body text)")
    connection.execute("insert into tasks (id, status) values ('c1', 'blocked')")
    connection.commit()
    connection.close()
    result = acts.answer_card(pack, "c1", "use the staging copy")
    assert result["ok"] is True and result["out"] == "unblocked" and result["published"] == ""
    connection = sqlite3.connect(path)
    assert connection.execute("select status from tasks where id = 'c1'").fetchone()[0] == "ready"
    connection.close()


@pytest.mark.parametrize("held", ['{"c1": 1}', '"c1"', "7"])
def test_a_login_record_that_is_not_a_list_is_read_as_empty_and_the_card_is_blocked(bare, held):
    pack = _pack()
    os.makedirs(watch_dir(), exist_ok=True)
    path = os.path.join(watch_dir(), "login-blocks.json")
    open(path, "w", encoding="utf-8").write(held)
    card = place_card(pack["board"], "TASK-1004: test", "tester-1", "ready")
    result = acts.fail_login(pack, card, "login rejected")
    assert result["blocked"] is True
    assert _status_of(pack["board"], card) == "blocked"
    assert json.loads(open(path, encoding="utf-8").read()) == [card]


def test_naming_rows_to_run_again_keeps_blank_lines_and_every_other_row(bare):
    folder = os.path.join(qa(), "TASK-1005")
    os.makedirs(folder)
    path = acts._results_path("TASK-1005")
    open(path, "w", encoding="utf-8").write("1 ✅ a.png\n\n2 ❌ b.png\nnote without a number\n3 ✅ c.png")
    assert acts._reset_named_rows("TASK-1005", [2]) == ["2"]
    assert open(path, encoding="utf-8").read() == "1 ✅ a.png\n\n2 Not run\nnote without a number\n3 ✅ c.png\n"


def test_a_screenshot_name_that_leaves_the_records_is_a_missing_screenshot_even_when_the_file_exists(bare):
    os.makedirs(os.path.join(qa(), "TASK-1006"))
    outside = os.path.join(os.path.dirname(qa()), "elsewhere.png")
    open(outside, "wb").write(b"png")
    assert acts._shot_path("TASK-1006", "../../elsewhere.png") == ""
    assert acts._missing_shots("TASK-1006", "1 ✅ ../../elsewhere.png\n") == ["../../elsewhere.png"]


def test_a_session_on_a_slot_provider_of_the_pack_leaves_the_checkouts_to_the_provider(bare, monkeypatch):
    pack = dict(_pack(), slot_provider="command", slots={"provider": "command", "commands": {}})
    made = []
    monkeypatch.setattr("cockpitlib.ops.worktree_add", lambda _pack, ticket, *name: made.append((ticket, name)) or [])
    assert acts.session_open(pack, 1, "TASK-1007") == "session TASK-1007"
    assert made == []
    from cockpitlib.slots import read_owner

    assert read_owner(1) != "free"


def test_a_kickoff_without_a_router_or_a_coding_tool_home_names_neither(bare):
    pack = dict(_pack(), agent={}, skills={})
    text = acts.kickoff_text(pack, "TASK-1008", "intake", "")
    assert text.splitlines()[0] == "TASK-1008: intake"
    assert "skill router" not in text and "Coding tool home" not in text
    with_both = acts.kickoff_text(_pack(), "TASK-1008", "intake", "")
    assert "Follow the skill router at" in with_both and "Coding tool home:" in with_both


def test_a_new_recording_replaces_only_the_recording_of_its_own_row(bare):
    folder = os.path.join(qa(), "TASK-1009", "recordings")
    os.makedirs(folder)
    for name in ("1.txt", "1-extra.txt", "2.txt", "10.txt"):
        open(os.path.join(folder, name), "w", encoding="utf-8").write("old\n")
    acts.record_fail("TASK-1009", 1, "the button stays grey")
    assert sorted(os.listdir(folder)) == ["1.txt", "10.txt", "2.txt"]
    assert open(os.path.join(folder, "1.txt"), encoding="utf-8").read() == "the button stays grey\n"
    assert open(os.path.join(folder, "2.txt"), encoding="utf-8").read() == "old\n"


def test_a_pull_request_lists_its_files_by_name_and_skips_anything_else():
    listed = acts._files({"files": ["a.py", {"path": "b.py"}, {"filename": "c.py"}, 7, None, {"path": ""}, "d.py"]})
    assert listed == ["a.py", "b.py", "c.py", "d.py"]
    assert acts._files({}) == [] and acts._files({"files": None}) == []


def test_the_changes_page_skips_a_record_that_names_no_repo_and_reads_the_others_in_order(bare):
    folder = acts.changes_dir()
    os.makedirs(folder)
    rows = {
        "web-2.json": {"repo": "web", "number": 2, "status": "relevant", "merged_at": "2026-01-02"},
        "orphan-1.json": {"number": 1, "status": "relevant", "merged_at": "2026-01-01"},
        "api-3.json": {"repo": "api", "number": 3, "status": "relevant", "merged_at": "2026-01-03"},
    }
    for name, row in rows.items():
        open(os.path.join(folder, name), "w", encoding="utf-8").write(json.dumps(row))
    open(os.path.join(folder, "list.json"), "w", encoding="utf-8").write("[1, 2]")
    assert [(row["repo"], row["number"]) for row in acts.ordered_changes()] == [("web", 2), ("api", 3)]


def test_a_change_that_already_carries_its_diff_is_shown_as_it_was_kept(bare):
    folder = acts.changes_dir()
    os.makedirs(folder)
    record = {"repo": "api", "number": 5, "title": "fix", "diff": {"diff": "+one line\n"}}
    open(os.path.join(folder, "api-5.json"), "w", encoding="utf-8").write(json.dumps(record))
    shown = acts.change_detail("api", 5)
    assert shown["diff"] == {"diff": "+one line\n"} and shown["title"] == "fix"


def test_a_graduated_record_that_names_no_repo_hides_no_bump(bare):
    pack = _pack()
    repo = pack["repos"]["repos"][0]["name"]
    acts._write(
        acts._graduated_path(),
        {"prs": ["skip", {"number": 4}, {"repo": repo}, {"repo": repo, "number": 5, "pack": pack["name"]}]},
    )
    listed = [
        {
            "number": number,
            "title": "deps",
            "headRefName": "dependabot/npm",
            "headRefOid": f"sha{number}",
            "author": {"login": "dependabot"},
            "files": [],
        }
        for number in (4, 5)
    ]

    class Reply:
        returncode, stderr = 0, ""

        def __init__(self, body):
            self.stdout = body

    def runner(argv):
        target = argv[argv.index("--repo") + 1]
        return Reply(json.dumps(listed if target.endswith("/" + repo) else []))

    acts.scan_bumps(pack, runner=runner)
    found = json.load(open(acts.bumps_path(), encoding="utf-8"))["repos"][repo]
    assert [row["number"] for row in found] == [4]


def test_the_ticket_page_skips_a_pull_request_record_that_is_not_a_numbered_object(env):
    folder = os.path.join(qa(), "TASK-1010", "pr")
    os.makedirs(folder)
    open(os.path.join(folder, "list.json"), "w", encoding="utf-8").write("[1]")
    open(os.path.join(folder, "bare.json"), "w", encoding="utf-8").write(json.dumps({"repo": "api"}))
    open(os.path.join(folder, "api-2.json"), "w", encoding="utf-8").write(json.dumps({"repo": "api", "number": 2}))
    open(os.path.join(folder, "note.txt"), "w", encoding="utf-8").write("{}")
    shown = acts.describe_ticket(_pack(), "TASK-1010")["prs"]
    assert [(row["repo"], row["number"], row["closed"]) for row in shown] == [("api", 2, False)]


def test_a_reviewer_comment_that_is_neither_text_nor_an_object_adds_no_line_to_the_treat_card(env):
    folder = os.path.join(qa(), "TASK-1011", "pr")
    os.makedirs(folder)
    state = {
        "ticket": "TASK-1011",
        "repo": "api",
        "number": 1,
        "comments": ["from alice", 7, None, {"author": "bob", "body": "nit"}],
    }
    open(os.path.join(folder, "api-1.json"), "w", encoding="utf-8").write(json.dumps(state))
    out = acts.treat_pr(_pack(), "TASK-1011", "api", 1)["out"].splitlines()
    assert any("from alice" in line for line in out) and any("nit" in line for line in out)
    assert any(line.startswith("### bob") for line in out)
    assert "7" not in out and "None" not in out


def test_a_flaky_mark_without_a_repo_takes_it_from_the_intent_of_that_commit(env):
    from cockpitlib.outbox import create

    pack = _pack()
    ticket = "TASK-1012"
    sha = "abcdef0123456789"
    create(pack, ticket, "push-branch", "c1", "other", {"repo": "api", "branch": "main", "sha": "0" * 16})
    create(pack, ticket, "push-branch", "c2", "mine", {"repo": "web", "branch": "main", "sha": sha})
    marked = acts.mark_ci(pack, ticket, sha, "flaky", "", "42")
    from cockpitlib.intents import load as load_intent

    rerun = load_intent(marked["intent"])
    assert marked["created"] is True and rerun["type"] == "ci-rerun"
    assert rerun["payload"]["repo"] == "web" and str(rerun["payload"]["run_id"]) == "42"
