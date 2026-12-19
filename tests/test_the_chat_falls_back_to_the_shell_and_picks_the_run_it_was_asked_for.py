# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The chat opens the run it was asked for and otherwise the newest, lists only transcript files, names a ticket only
from a folder that holds one, runs the human's shell when the pack names no coding command, and sets the fork variable
only for a chat that forks."""

import os
import pty

import pytest

from cockpitlib import chat
from cockpitlib.paths import root

CODING = {"command": ["coder", "--print", "--max-turns", "3"], "transcript_glob": "{root}/runs/{ticket}/*.jsonl"}


@pytest.fixture
def coding(bare, monkeypatch):
    monkeypatch.delenv("COCKPIT_CHAT_ARGV", raising=False)
    monkeypatch.setattr(chat, "_providers", lambda: {"coding": CODING})
    return CODING


def _run(ticket, name, text, at) -> str:
    folder = os.path.join(root(), "runs", ticket)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.utime(path, (at, at))
    return path


def test_a_ticket_chat_runs_the_shell_when_the_pack_names_no_coding_command(bare, monkeypatch):
    monkeypatch.delenv("COCKPIT_CHAT_ARGV", raising=False)
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setattr(chat, "_providers", lambda: {"coding": {"command": []}})

    assert chat._argv("TASK-1001") == ["/bin/sh", "-i"]


def test_a_ticket_chat_runs_the_coding_command_as_a_conversation_when_the_pack_names_one(coding):
    assert chat._argv("TASK-1001") == ["coder"]


def test_a_chat_without_a_fork_leaves_the_fork_variable_unset_in_the_child(bare, monkeypatch, tmp_path):
    class Exited(Exception):
        pass

    def leave(code):
        raise Exited(code)

    def no_such(name, argv):
        raise FileNotFoundError(2, "No such file or directory", name)

    with monkeypatch.context() as patch:
        patch.chdir(os.getcwd())
        patch.delenv("COCKPIT_FORK_FROM", raising=False)
        patch.setattr(pty, "fork", lambda: (0, -1))
        patch.setattr(os, "execvp", no_such)
        patch.setattr(os, "_exit", leave)
        with pytest.raises(Exited) as left:
            chat.Term(["no-such-tool"], str(tmp_path), 80, 24)
        assert left.value.args == (127,)
        assert "COCKPIT_FORK_FROM" not in os.environ


def test_a_path_that_is_the_transcript_folder_itself_names_the_folder_not_a_ticket(coding):
    base = os.path.join(root(), "runs")

    assert chat.ticket_of_transcript(base + os.sep) == "runs"
    assert chat.ticket_of_transcript(os.path.join(base, "TASK-1001-api", "a.jsonl")) == "TASK-1001"


def test_a_folder_among_the_transcripts_is_not_listed_as_a_run(coding):
    _run("TASK-1001", "run-a.jsonl", '{"prompt": "first"}\n', 1_700_000_000)
    os.makedirs(os.path.join(root(), "runs", "TASK-1001", "run-b.jsonl.d"))
    os.makedirs(os.path.join(root(), "runs", "TASK-1001", "nested.jsonl"))

    assert [row["id"] for row in chat.lane_runs("TASK-1001")] == ["run-a"]


def test_a_run_is_picked_by_its_name_then_by_its_card_and_else_the_newest(coding):
    _run("TASK-1001", "run-a.jsonl", '{"card": "c1", "prompt": "first"}\n', 1_700_000_000)
    _run("TASK-1001", "run-b.jsonl", '{"card": "c2", "prompt": "second"}\n', 1_700_000_100)
    _run("TASK-1001", "run-c.jsonl", '{"card": "c3", "prompt": "third"}\n', 1_700_000_200)

    assert chat._pick_run("TASK-1001", source="run-a")["id"] == "run-a"
    assert chat._pick_run("TASK-1001", source="run-b", card="c3")["id"] == "run-b"  # the name wins over the card
    assert chat._pick_run("TASK-1001", source="run-gone", card="c2")["id"] == "run-b"  # a name nobody has: the card
    assert chat._pick_run("TASK-1001", card="c2")["id"] == "run-b"
    assert chat._pick_run("TASK-1001", card="c-unknown")["id"] == "run-c"  # no card has it: the newest run
    assert chat._pick_run("TASK-1001", source="run-gone")["id"] == "run-c"
    assert chat._pick_run("TASK-9999") is None
