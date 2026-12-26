# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A card's row says which profile is run, so beside another pack a lane does not write its board's database. Cockpit's
own card writes go over the pack's gate, which writes that pack's board and gives a card to that pack's seats only."""

import contextlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading

import pytest

from cockpitlib import barrier, board_gate, paths
from cockpitlib.errors import CockpitError
from cockpitlib.kanban import db_path, place_card, read_db
from cockpitlib.pack import load

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the barrier is Linux only")
if os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1":
    pytestmark = pytest.mark.skip(reason="NOT VERIFIED: this machine says it cannot run the barrier")


@pytest.fixture
def gate(two_packs, env, monkeypatch):
    """acme with a seat, a card on its board and its gate answering."""
    monkeypatch.setattr(barrier, "PRIVATE", ())  # the fixture packs live under /tmp
    for name in ("worker-1_acme", "worker-1_bravo"):
        os.makedirs(env["home"] / "profiles" / name, exist_ok=True)
    barrier.pin_all()
    with paths.use_pack("acme"):
        board = load(paths.pack_path())["board"]
        card = place_card(board, "ABC-1: a change", "worker-1_acme", "blocked", reason="waits")
    folder = tempfile.mkdtemp(prefix="board-", dir="/tmp")  # noqa: S108 - a socket's address is short
    path = os.path.join(folder, "b.sock")
    server = board_gate.Gate(path, "acme")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv(board_gate.ENV, path)
    yield {"board": board, "card": card, "server": server, "path": path, "home": env["home"]}
    server.shutdown()
    server.server_close()


def _comments(board: str) -> list:
    connection = read_db(db_path(board))
    found = [row[0] for row in connection.execute("select body from task_comments")]
    connection.close()
    return found


def test_a_comment_reaches_the_board(gate):
    op = {"op": "comment", "id": gate["card"], "author": "worker-1", "body": "from inside"}
    board_gate.ask({"board": gate["board"], "ops": [op]})
    assert "from inside" in _comments(gate["board"])


@pytest.mark.parametrize(
    "op",
    [
        {"op": "create", "title": "t", "assignee": "default"},
        {"op": "create", "title": "t", "assignee": "worker-1_bravo"},
        {"op": "create", "title": "t"},
        {"op": "create", "title": "t", "assignee": "worker-1_acme", "workspace_path": "/"},
        {"op": "create", "title": "t", "assignee": "worker-1_acme", "workspace_kind": "dir"},
        {"op": "assign", "id": "t_1", "profile": "default"},
        {"op": "delete", "id": "t_1"},
    ],
)
def test_a_write_that_would_run_something_else_is_refused(gate, op):
    with pytest.raises(CockpitError, match="board helper failed"):
        board_gate.ask({"board": gate["board"], "ops": [op]})


def test_no_other_board_is_written(gate):
    with pytest.raises(CockpitError, match="no other is written"):
        board_gate.ask({"board": "bravo", "ops": []})


def test_inside_the_barrier_the_database_is_read_and_not_written(gate):
    database = db_path(gate["board"])
    scratch = os.path.join(os.path.dirname(database), "workspaces", "card")
    os.makedirs(scratch)  # as the dispatcher makes a card's folder
    script = (
        "import os, sqlite3, sys\n"
        "database, scratch = sys.argv[1:]\n"
        "print(sqlite3.connect(f'file:{database}?mode=ro', uri=True).execute('select count(*) from tasks').fetchone()[0])\n"
        "try:\n"
        "    line = sqlite3.connect(database)\n"
        "    line.execute(\"update tasks set assignee = 'default'\")\n"
        "    line.commit()\n"
        "    print('written')\n"
        "except sqlite3.Error as exc:\n"
        "    print('refused')\n"
        "open(os.path.join(scratch, 'note'), 'w').write('x')\n"
        "try:\n"
        "    os.mkdir(scratch + '-beside')\n"
        "except OSError:\n"
        "    print('no')\n"
    )
    argv = [*barrier.command("acme"), sys.executable, "-c", script, database, scratch]
    done = subprocess.run(argv, capture_output=True, text=True, check=False, cwd="/")
    assert done.stdout.split() == ["1", "refused", "no"], done.stdout + done.stderr
    assert os.path.isfile(os.path.join(scratch, "note"))


def test_a_lane_changes_only_cards_its_packs_seats_hold(gate, monkeypatch):
    with monkeypatch.context() as person, paths.use_pack("acme"):
        person.delenv(board_gate.ENV)  # the person's own cards, written with no gate
        theirs = place_card(gate["board"], "ABC-2: the person's own", "default", "blocked", reason="waits")
        free = place_card(gate["board"], "ABC-3: nobody's yet", "worker-1_acme", "blocked", reason="waits")
    with contextlib.closing(sqlite3.connect(db_path(gate["board"]))) as line, line:
        line.execute("update tasks set assignee = null where id = ?", (free,))
    for op in (
        {"op": "unblock", "id": theirs},
        {"op": "edit", "id": theirs, "body": "do this"},
        {"op": "comment", "id": theirs, "author": "worker-1", "body": "do this"},
        {"op": "link", "parent": gate["card"], "child": theirs},
        {"op": "edit", "id": free, "body": "do this"},
    ):
        with pytest.raises(CockpitError, match="a lane changes only"):
            board_gate.ask({"board": gate["board"], "ops": [op]})
    board_gate.ask({"board": gate["board"], "ops": [{"op": "comment", "id": free, "author": "worker-1", "body": "ok"}]})
    with contextlib.closing(sqlite3.connect(db_path(gate["board"]))) as line, line:
        line.execute("update tasks set idempotency_key = 'k-1' where id = ?", (theirs,))
    again = {"op": "create", "title": "t", "assignee": "worker-1_acme", "idempotency_key": "k-1"}
    with pytest.raises(CockpitError, match="a lane changes only"):
        board_gate.ask({"board": gate["board"], "ops": [again]})


def test_a_summary_names_no_file_the_notifier_would_upload(gate):
    said = "see /home/x/secret.txt and ~/a/b.pdf, not https://example.test/c.md"
    assert board_gate.unsent(said).count("/home/x/") == 0 and "https://example.test/c.md" in board_gate.unsent(said)
    assert not board_gate._PATH.search(board_gate.unsent(said + " x-/etc/a.txt"))
