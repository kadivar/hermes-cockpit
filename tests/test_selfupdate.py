"""Cockpit updating itself: the status of the checkout against its repository, the hourly check, the Inbox row, and the
update (fast-forward, dependencies when they changed, bytecode, the Desktop bundle time, Hermes's record, the gateway)."""
import json
import os
import subprocess
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cockpitlib.errors import CockpitError
from dashboard.cockpit.api import router


def _client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _git(folder, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Dev", "GIT_AUTHOR_EMAIL": "dev@example.test", "GIT_COMMITTER_NAME": "Dev", "GIT_COMMITTER_EMAIL": "dev@example.test"}
    return subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


def _plugin_pair(tmp_path):
    """A plugin checkout with a bare origin that is one commit ahead once `advance` runs."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    seed = tmp_path / "seed"
    seed.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "master", str(seed)], check=True)
    (seed / "pyproject.toml").write_text("[project]\nname = 'x'\ndependencies = []\n", encoding="utf-8")
    (seed / "desktop").mkdir()
    (seed / "desktop" / "plugin.js").write_text("export {}\n", encoding="utf-8")
    (seed / "kernel" / "cockpitlib").mkdir(parents=True)
    (seed / "kernel" / "cockpitlib" / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(str(seed), "add", "-A")
    _git(str(seed), "commit", "-q", "-m", "first")
    _git(str(seed), "remote", "add", "origin", str(origin))
    _git(str(seed), "push", "-q", "origin", "master")
    plugin = tmp_path / "plugin"
    subprocess.run(["git", "clone", "-q", "-b", "master", str(origin), str(plugin)], check=True)

    def advance(touch_pyproject=False, touch_desktop=False, message="second"):
        (seed / "kernel" / "cockpitlib" / "a.py").write_text(f"x = {time.time()}\n", encoding="utf-8")
        if touch_pyproject:
            (seed / "pyproject.toml").write_text("[project]\nname = 'x'\ndependencies = ['PyYAML']\n", encoding="utf-8")
        if touch_desktop:
            (seed / "desktop" / "plugin.js").write_text(f"export const v = {time.time()}\n", encoding="utf-8")
        _git(str(seed), "add", "-A")
        _git(str(seed), "commit", "-q", "-m", message)
        _git(str(seed), "push", "-q", "origin", "master")
        return _git(str(seed), "rev-parse", "HEAD")
    return str(plugin), advance


def test_status_check_and_the_inbox_row_follow_the_repository(env, tmp_path, monkeypatch):
    from cockpitlib import selfupdate
    plugin, advance = _plugin_pair(tmp_path)
    monkeypatch.setenv("COCKPIT_PLUGIN_ROOT", plugin)
    seen = selfupdate.status(plugin)
    assert seen["installed"]["branch"] == "master" and seen["installed"]["subject"] == "first" and seen["dirty"] is False and seen["remote"] == {}
    assert selfupdate.inbox_row() == {}
    assert selfupdate.check_if_due(plugin, now=1000.0) == "up to date"
    assert selfupdate.check_if_due(plugin, now=1000.0 + 10) == "up to date"   # within the hour: the record answers, no fetch
    newest = advance()
    assert selfupdate.check_if_due(plugin, now=1000.0 + 10) == "up to date"
    seen = selfupdate.check(plugin, now=5000.0)
    assert seen["remote"]["behind"] == 1 and seen["remote"]["sha"] == newest and seen["remote"]["error"] == ""
    assert selfupdate.check_if_due(plugin, now=5000.0 + 10) == "1 behind"
    row = selfupdate.inbox_row()
    assert row["name"] == "update" and "1 commit(s) behind" in row["reason"] and newest[:7] in row["reason"]
    body = _client().get("/needs-you").json()
    assert any(item["name"] == "update" for item in body["watchers"])
    shown = _client().get("/update").json()
    assert shown["remote"]["behind"] == 1 and shown["installed"]["short"] == seen["installed"]["short"]
    # a checkout that moved since the check no longer carries the count
    _git(plugin, "pull", "-q", "--ff-only", "origin", "master")
    assert selfupdate.status(plugin)["remote"]["behind"] is None and selfupdate.inbox_row() == {}
    # a local branch with no counterpart on origin (a fix branch checked out in place) still follows origin's default branch
    _git(plugin, "checkout", "-q", "-b", "live/fix")
    assert selfupdate.remote_branch(plugin) == "master"
    newest = advance(message="after the fix branch")
    seen = selfupdate.check(plugin, now=6000.0)
    assert seen["remote"]["behind"] == 1 and seen["remote"]["branch"] == "master" and seen["installed"]["branch"] == "live/fix"
    done = selfupdate.apply(plugin, restart=False)
    assert done["to"] == newest[:7] and _git(plugin, "rev-parse", "--abbrev-ref", "HEAD") == "live/fix"
    _git(plugin, "checkout", "-q", "master")
    # an origin that does not answer is a recorded error, not a failure
    _git(plugin, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    seen = selfupdate.check(plugin, now=9000.0)
    assert seen["remote"]["error"] and seen["remote"]["behind"] is None
    assert selfupdate.check_if_due(plugin, now=20000.0).startswith("check skipped")


def test_apply_fast_forwards_refreshes_what_changed_and_asks_the_gateway_to_restart(env, tmp_path, monkeypatch):
    from cockpitlib import selfupdate
    plugin, advance = _plugin_pair(tmp_path)
    monkeypatch.setenv("COCKPIT_PLUGIN_ROOT", plugin)
    launched = []
    monkeypatch.setattr(selfupdate, "_spawn", lambda argv: launched.append(list(argv)))
    monkeypatch.setattr(selfupdate.shutil, "which", lambda name: "/usr/bin/hermes" if name == "hermes" else None)
    recorded = []
    monkeypatch.setattr(selfupdate, "_record_hermes_revision", lambda name, revision: recorded.append((name, revision)) or "")
    done = selfupdate.apply(plugin, restart=True)
    assert done["changed"] is False and done["out"] == "already up to date" and launched == [] and recorded == []
    pip_log = tmp_path / "pip.log"
    os.makedirs(os.path.join(plugin, ".venv", "bin"), exist_ok=True)
    pip = os.path.join(plugin, ".venv", "bin", "pip")
    open(pip, "w", encoding="utf-8").write(f"#!/bin/sh\necho \"$@\" >> {pip_log}\n")
    os.chmod(pip, 0o755)
    os.makedirs(os.path.join(plugin, "kernel", "cockpitlib", "__pycache__"), exist_ok=True)
    old_entry = os.path.getmtime(os.path.join(plugin, "desktop", "plugin.js"))
    newest = advance(touch_pyproject=True)
    time.sleep(0.05)
    done = selfupdate.apply(plugin, restart=True, now=7000.0)
    assert done["changed"] is True and done["to"] == newest[:7] and done["commits"] and done["commits"][0].endswith(" second")
    assert done["pip"] == "dependencies refreshed" and "install -q -e ." in pip_log.read_text(encoding="utf-8")
    assert not os.path.isdir(os.path.join(plugin, "kernel", "cockpitlib", "__pycache__")) and done["bytecode_cleared"] == 1
    assert done["desktop"] is False and os.path.getmtime(os.path.join(plugin, "desktop", "plugin.js")) == old_entry   # nothing under desktop/ changed
    assert launched == [["/usr/bin/hermes", "gateway", "restart"]] and recorded == [(os.path.basename(plugin), newest)] and done["restart"] == "requested"
    assert selfupdate.status(plugin)["remote"]["behind"] == 0 and selfupdate.inbox_row() == {}
    # a second apply with nothing new restarts nothing; one without restart never launches
    advance(touch_desktop=True, message="third")
    done = selfupdate.apply(plugin, restart=False)
    assert done["changed"] is True and done["restart"] == "skipped" and len(launched) == 1 and done["desktop"] is True   # the bundle changed: the Desktop needs its restart
    # local edits refuse the update
    open(os.path.join(plugin, "kernel", "cockpitlib", "a.py"), "a", encoding="utf-8").write("# edited here\n")
    with pytest.raises(CockpitError, match="local changes"):
        selfupdate.apply(plugin)
    assert _client().get("/update").json()["dirty"] is True
    assert _client().post("/update-apply", json={}).status_code == 400
    _git(plugin, "checkout", "--", "kernel/cockpitlib/a.py")
    advance(message="fourth")
    shown = _client().post("/update-apply", json={"restart": False}).json()
    assert shown["ok"] and shown["changed"] is True and shown["restart"] == "skipped"
    assert _client().post("/update-check", json={}).json()["remote"]["behind"] == 0


def test_the_update_command_prints_the_status_the_check_and_the_apply(env, tmp_path, monkeypatch, capsys):
    from cockpitlib import selfupdate
    from cockpitlib.cli import main
    plugin, advance = _plugin_pair(tmp_path)
    monkeypatch.setenv("COCKPIT_PLUGIN_ROOT", plugin)
    monkeypatch.setattr(selfupdate, "_record_hermes_revision", lambda name, revision: "")
    assert main(["update"]) == 0 and json.loads(capsys.readouterr().out)["installed"]["subject"] == "first"
    advance()
    assert main(["update", "check"]) == 0 and json.loads(capsys.readouterr().out)["remote"]["behind"] == 1
    assert main(["update", "apply", "--no-restart"]) == 0 and json.loads(capsys.readouterr().out)["changed"] is True
    assert main(["update", "nope"]) == 2 and main(["update", "apply", "--now"]) == 2
