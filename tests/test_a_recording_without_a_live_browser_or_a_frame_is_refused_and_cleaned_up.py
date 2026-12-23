# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit record` never trusts a browser it cannot reach: a folder without a usable DevTools port or with nothing
listening behind it is no browser, a page that paints nothing leaves no video, a recorder that ignores the stop
request is ended, and the external browser is recorded only while its loan runs."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import time

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.support import words
from tests.support.both_packs import PACKS
from tests.test_browser_standard import FakeTarget, _jpegs, _on_card, _run_dir, _session_browser, _test_kickoff

FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class SilentTarget(FakeTarget):
    """A page that paints nothing: no screencast frame is pushed and a screenshot comes back without data."""

    def __init__(self):
        super().__init__([b"unused"])
        encode = self.encode

        def quiet(payload: bytes, mask: bool = True) -> bytes:
            message = json.loads(payload)
            if message.get("method") == "Page.screencastFrame":
                return b""
            if "result" in message and "data" in message["result"]:
                message["result"] = {}
            return encode(json.dumps(message).encode(), mask=mask)

        self.encode = quiet


def _free_port() -> int:
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    port = holder.getsockname()[1]
    holder.close()
    return port


def _browser_folder(lane: str, session: str, name: str, content: str, when: float) -> str:
    """A Hermes browser folder of the seat as `_session_browser` lays it out, with the given DevToolsActivePort."""
    from cockpitlib.lanes import profile_dir

    home = os.path.normcase(os.path.realpath(profile_dir(lane)))
    digest = hashlib.sha256(f"{home}\0bu-named-{session}".encode()).hexdigest()[:16]
    folder = os.path.join(home, "cache", "browser", "chromium", f"{digest}-{name}")
    os.makedirs(folder)
    path = os.path.join(folder, "DevToolsActivePort")
    open(path, "w", encoding="utf-8").write(content)
    os.utime(path, (when, when))
    return folder


def test_a_browser_folder_without_a_usable_port_or_a_listener_is_no_browser(env):
    from cockpitlib import record

    session = "tester-1-TASK-1001"
    now = time.time()
    _browser_folder("tester-1", session, "1-1", "not-a-port\n/devtools/browser/B\n", now)
    _browser_folder("tester-1", session, "2-2", f"{_free_port()}\n/devtools/browser/B\n", now + 5)
    assert record.builtin_port("tester-1", session) is None


def test_the_newest_browser_folder_that_answers_wins_over_a_newer_one_that_does_not(env):
    from cockpitlib import record

    session = "tester-1-TASK-1002"
    now = time.time()
    target = FakeTarget([b"unused"])
    try:
        _browser_folder("tester-1", session, "1-1", f"{target.port}\n/devtools/browser/B\n", now)
        _browser_folder("tester-1", session, "2-2", f"{_free_port()}\n/devtools/browser/B\n", now + 5)
        assert record.builtin_port("tester-1", session) == target.port
    finally:
        target.close()


def test_a_process_is_alive_when_the_machine_has_no_proc_entry_for_it(monkeypatch):
    from cockpitlib import record

    def refuse_proc(path, *args, **kwargs):
        if str(path).startswith("/proc/"):
            raise OSError("no /proc here")
        return open(path, *args, **kwargs)

    monkeypatch.setattr(record, "open", refuse_proc, raising=False)
    assert record._alive(os.getpid()) is True
    ended = subprocess.Popen(["true"])
    ended.wait()
    assert record._alive(ended.pid) is False
    assert record._alive("not a pid") is False


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_page_that_paints_nothing_leaves_no_video_and_no_leftover(env, pack_file, monkeypatch):
    from cockpitlib import record
    from cockpitlib.paths import workspace

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-481"
    card = _test_kickoff(pack, ticket, chrome=False)
    run = _run_dir(pack, ticket)
    target = SilentTarget()
    session = f"tester-1-{ticket}"
    _session_browser("tester-1", session, target.port)
    _on_card(monkeypatch, pack, card)
    out = os.path.relpath(os.path.join(run, words.evidence(pack), "videos", "s2-blank-page-repro.mp4"), workspace())
    try:
        record.start(pack, session, out, "order 1", "a blank page", max_seconds=30)
        time.sleep(1.0)  # long enough for the recorder to find the page silent and to take its own screenshot
        with pytest.raises(CockpitError, match="has no frames"):
            record.stop(pack, session)
    finally:
        target.close()
    assert not os.path.exists(os.path.join(workspace(), out))
    assert record.status()["recordings"] == []
    assert "Page.captureScreenshot" in target.methods


def test_a_recorder_that_ignores_the_stop_request_is_ended_and_its_leftovers_removed(env, monkeypatch):
    from cockpitlib import record

    pack = load(PACKS[0])
    monkeypatch.setattr(record, "STOP_WAIT", 0.3)
    folder = record._state_dir()
    os.makedirs(folder, exist_ok=True)
    frames = os.path.join(folder, "stuck.frames")
    os.makedirs(frames)
    child = subprocess.Popen(["sleep", "60"], start_new_session=True)
    state = {"session": "stuck", "frames": frames, "pid": child.pid, "started": time.time()}
    record._write_json(record._state_file("stuck"), state)
    try:
        with pytest.raises(CockpitError, match="has no frames"):
            record.stop(pack, "stuck")
        assert child.wait(timeout=5) != 0  # ended by the stop, never left running
    finally:
        if child.poll() is None:
            child.kill()
    assert os.path.exists(os.path.join(frames, "stop")) is False  # the frames folder went with the state
    assert not os.path.exists(record._state_file("stuck"))


@pytest.mark.skipif(not FFMPEG, reason="ffmpeg and ffprobe make and check the video")
@pytest.mark.parametrize("pack_file", PACKS)
def test_a_test_kickoff_on_the_external_browser_records_its_page_while_the_loan_runs(
    env, pack_file, monkeypatch, tmp_path
):
    from cockpitlib import record
    from cockpitlib.paths import workspace

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-482"
    card = _test_kickoff(pack, ticket, chrome=True)
    run = _run_dir(pack, ticket)
    target = FakeTarget(_jpegs(str(tmp_path)))
    _on_card(monkeypatch, pack, card)
    out = os.path.relpath(os.path.join(run, words.evidence(pack), "videos", "s4-lent-browser-repro.mp4"), workspace())
    lent = {**pack, "human_browser_port": target.port}
    try:
        started = record.start(lent, f"tester-1-{ticket}", out, "order 2", "the lent browser", max_seconds=30)
        assert started["tab"] == "https://app.test/editor"
        state = json.load(open(record._state_file(f"tester-1-{ticket}"), encoding="utf-8"))
        assert state["external"] is True and state["port"] == target.port
        time.sleep(1.0)
        result = record.stop(lent, f"tester-1-{ticket}")
    finally:
        target.close()
    assert record.playable(os.path.join(workspace(), result["video"])) == ""
