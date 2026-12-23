# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a lock names as its holder, and what a clean-up reads about a ticket's pull requests, may be missing or broken.

A holder note a crashed process left half-written, a pull-request record that is not JSON, a ticket key that names no
folder, a host without `lsof`: none of them stops the one who waits or the pass that cleans up. Each reads as empty,
and the message that names a holder says what it can.
"""

import json
import os
import subprocess

import pytest

from cockpitlib import cleanup, store


def _fd(tmp_path, content: bytes):
    path = tmp_path / "holder"
    path.write_bytes(content)
    fd = os.open(path, os.O_RDWR)
    return fd


@pytest.mark.parametrize("content", [b"{not json", b"[1, 2]", b""])
def test_a_holder_note_that_is_not_an_object_reads_as_no_holder(tmp_path, content):
    fd = _fd(tmp_path, content)
    try:
        assert store._lock_data(fd) == {}
    finally:
        os.close(fd)


def test_a_waiter_is_told_what_is_busy_even_when_the_holder_note_is_broken(tmp_path):
    folder = tmp_path / "TASK-1001"
    folder.mkdir()
    note = folder / store.LOCK_NAME
    note.write_text("{half a note", encoding="utf-8")
    assert (
        store._busy(str(note)) == "the intents of TASK-1001: another process is writing; nothing was changed, try again"
    )
    assert store._busy(str(folder / "missing")).endswith("another process is writing; nothing was changed, try again")


def test_a_waiter_is_told_who_holds_the_lock_when_the_note_names_a_pid(tmp_path):
    folder = tmp_path / "TASK-1001"
    folder.mkdir()
    note = folder / store.LOCK_NAME
    note.write_text(json.dumps({"pid": 4242, "command": "cockpit outbox", "since": 0}), encoding="utf-8")
    said = store._busy(str(note))
    assert "(pid 4242, cockpit outbox, for " in said and said.startswith("the intents of TASK-1001: ")


def test_a_process_of_another_user_counts_as_alive(monkeypatch):
    def refuse(pid, signal):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "kill", refuse)
    assert store._alive(1) is True


def test_a_host_without_lsof_has_no_working_directories_to_protect(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("lsof")

    monkeypatch.setattr(subprocess, "run", missing)
    assert cleanup._cwds() == []


def test_a_ticket_key_that_names_no_folder_has_no_pull_requests(bare):
    assert cleanup._pull_requests("not/a/ticket", "api") == []


def test_a_pull_request_record_that_is_not_json_is_left_out_and_the_others_are_kept(bare):
    from cockpitlib.paths import qa_of

    folder = qa_of("TASK-1001", "pr")
    os.makedirs(folder)
    files = {
        "broken.json": "{nope",
        "api-3.json": json.dumps({"repo": "api", "number": 3}),
        "web-4.json": json.dumps({"repo": "web", "number": 4}),
        "notes.txt": "not a record",
    }
    for name, text in files.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    assert [row["number"] for row in cleanup._pull_requests("TASK-1001", "api")] == [3]
