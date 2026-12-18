# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""cockpitlib.acts.run_watcher: a watcher row's Run now may run every job cockpit registers (acts.watchers). A job that
takes longer than the page waits (the weekly export takes many minutes) was killed after a minute, before it could write
its record, so its red row could never be cleared from the button. A script that ends within RUN_WAIT answers as
before; a longer one goes on in the background, keeps the one-run-at-a-time lock until it ends, and the answer says so."""

import time

import pytest

from cockpitlib import acts


@pytest.fixture
def scripts(env, tmp_path, monkeypatch):
    root = tmp_path / "plugin"
    (root / "cron").mkdir(parents=True)
    (root / "bin").mkdir()
    done = tmp_path / "done"
    bodies = {
        "slow.sh": f"sleep 2\necho finished > '{done}'\necho slow ok\n",
        "fast.sh": "echo fast ok\n",
        "broken.sh": "echo 'it broke' >&2\nexit 3\n",
    }
    for name, body in bodies.items():
        (root / "cron" / name).write_text("#!/bin/sh\n" + body, encoding="utf-8")
        monkeypatch.setitem(acts.RECORD_JOBS, name[:-3], name)
    monkeypatch.setattr(acts, "PLUGIN_ROOT", str(root))
    monkeypatch.setattr(acts, "RUN_WAIT", 0.5, raising=False)
    return done


def _wait_for(check, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.1)
    return False


def test_a_watcher_that_outlasts_the_wait_goes_on_in_the_background_and_holds_its_lock(scripts):
    started = time.time()
    answer = acts.run_watcher("slow")
    assert time.time() - started < 1.5, "the answer comes after the wait, not after the script"
    assert answer["ok"] is True and answer["running"] is True
    assert answer["summary"] == "slow runs in the background; its row updates when it ends"
    assert not scripts.exists()
    assert acts.run_watcher("slow")["already"] is True, "a second Run now while it runs does not start it twice"
    assert _wait_for(scripts.exists), "the script ran to its end after the answer"
    assert _wait_for(lambda: not acts.run_watcher("fast").get("already")), "the lock is free once the script ended"
    assert not acts.run_watcher("slow").get("already")


def test_a_watcher_that_ends_within_the_wait_answers_with_its_output_as_before(scripts):
    assert acts.run_watcher("fast") == {"ok": True, "out": "fast ok", "name": "fast", "script": "fast.sh"}


def test_a_watcher_that_fails_within_the_wait_answers_with_its_error_output(scripts):
    assert acts.run_watcher("broken") == {"ok": False, "out": "it broke", "name": "broken", "script": "broken.sh"}
