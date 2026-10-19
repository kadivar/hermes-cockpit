"""Cron scripts find cockpit without PATH, and state-commit writes local commits only."""
import json
import os
import subprocess

from cockpitlib.kanban import place_card
from cockpitlib.pack import load
from cockpitlib.setup import _crons, retire_named, retired_job_ids
from cockpitlib.statecommit import state_commit


def _git(folder, *args):
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = "Dev"
    env["GIT_AUTHOR_EMAIL"] = "dev@example.test"
    env["GIT_COMMITTER_NAME"] = "Dev"
    env["GIT_COMMITTER_EMAIL"] = "dev@example.test"
    subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True, env=env)


def _old(path):
    os.utime(path, (1_000_000_000, 1_000_000_000))


def test_state_commit_is_local_and_quiet(env):
    pack = load(os.environ["COCKPIT_PACK"])
    assert state_commit(pack) == "HOLD no git workspace"
    from cockpitlib.ops import workspace_watch
    assert workspace_watch(pack) == "no git workspace"
    health = json.load(open(os.path.join(str(env["workspace"]), "hermes", "watch", "workspace-watch.json"), encoding="utf-8"))
    assert health["ok"] is False and health["summary"] == "no git workspace"
    os.remove(os.path.join(str(env["workspace"]), "hermes", "watch", "workspace-watch.json"))
    assert pack["workspace_branch"] == "master"
    root = str(env["workspace"])
    _git(root, "init", "-b", "master")
    git_dir = subprocess.run(["git", "-C", root, "rev-parse", "--git-dir"], check=True, capture_output=True, text=True).stdout.strip()
    if not os.path.isabs(git_dir):
        git_dir = os.path.join(root, git_dir)
    for name in ("index.lock", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG"):
        path = os.path.join(git_dir, name)
        open(path, "w", encoding="utf-8").write("x")
        assert name in state_commit(pack)
        os.remove(path)
    for name in ("rebase-merge", "rebase-apply"):
        path = os.path.join(git_dir, name)
        os.makedirs(path)
        assert name in state_commit(pack)
        os.rmdir(path)
    fresh = os.path.join(root, "hermes", "qa", "TASK-100", "note.txt")
    os.makedirs(os.path.dirname(fresh))
    open(fresh, "w", encoding="utf-8").write("now\n")
    assert "still changing" in state_commit(pack, quiet_seconds=10**9)
    _old(fresh)
    place_card("acme", "TASK-100: intake", "intake", "running")
    assert "still running" in state_commit(pack, quiet_seconds=0)
    kept = os.path.join(root, "hermes", "watch", "note.json")
    os.makedirs(os.path.dirname(kept), exist_ok=True)
    open(kept, "w", encoding="utf-8").write("{}\n")
    open(os.path.join(root, "hermes", "qa", "README"), "w", encoding="utf-8").write("human\n")
    sweep = os.path.join(root, "hermes", "outbox", "_sweep.requested")
    os.makedirs(os.path.dirname(sweep), exist_ok=True)
    open(sweep, "w", encoding="utf-8").write("x\n")
    record = os.path.join(root, "hermes", "qa", "TASK-200", "done.txt")
    os.makedirs(os.path.dirname(record))
    open(record, "w", encoding="utf-8").write("done\n")
    _old(record)
    platform = os.path.join(root, "hermes", "platform", "changes", "api-1.json")
    os.makedirs(os.path.dirname(platform))
    open(platform, "w", encoding="utf-8").write("{}\n")
    _old(platform)
    receipt = os.path.join(root, "hermes", "outbox", "_published.log")
    open(receipt, "w", encoding="utf-8").write("one\n")
    _old(receipt)
    made = state_commit(pack, quiet_seconds=0)
    assert "TASK-200" in made and "api-1.json" in made and "receipt log" in made
    logged = subprocess.run(["git", "-C", root, "log", "--oneline"], check=True, capture_output=True, text=True).stdout
    assert "TASK-200" in logged and "api-1.json" in logged
    assert "origin" not in subprocess.run(["git", "-C", root, "remote"], check=True, capture_output=True, text=True).stdout
    open(receipt, "a", encoding="utf-8").write("two\n")
    _old(receipt)
    assert "within the hour" in state_commit(pack, quiet_seconds=0)
    status = subprocess.run(["git", "-C", root, "status", "--porcelain"], check=True, capture_output=True, text=True).stdout
    assert "README" in status and "hermes/watch/" in status and "_sweep.requested" in status
    _git(root, "checkout", "-b", "elsewhere")
    held = os.path.join(root, "hermes", "qa", "TASK-300", "held.txt")
    os.makedirs(os.path.dirname(held))
    open(held, "w", encoding="utf-8").write("wait\n")
    _old(held)
    from cockpitlib.ops import workspace_watch
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from dashboard.cockpit.api import router
    text = workspace_watch(pack)
    assert text == "workspace is on elsewhere; workspace-watch commits only on master"
    assert "TASK-300" not in subprocess.run(["git", "-C", root, "log", "--oneline"], check=True, capture_output=True, text=True).stdout
    health = json.load(open(os.path.join(root, "hermes", "watch", "workspace-watch.json"), encoding="utf-8"))
    assert health["ok"] is False and health["fails"] == 1
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    row = next(item for item in client.get("/needs-you").json()["watchers"] if item["name"] == "workspace-watch")
    assert row["ok"] is False and "elsewhere" in row["reason"]
    _git(root, "checkout", "master")
    resumed = workspace_watch(pack)
    assert "TASK-300" in resumed
    health = json.load(open(os.path.join(root, "hermes", "watch", "workspace-watch.json"), encoding="utf-8"))
    assert health["ok"] is True and health["fails"] == 0
    assert all(item["name"] != "workspace-watch" for item in client.get("/needs-you").json()["watchers"])


def test_a_pack_with_no_branch_does_not_commit(env):
    root = str(env["workspace"])
    _git(root, "init", "-b", "master")
    _git(root, "commit", "--allow-empty", "-m", "init")
    note = os.path.join(root, "hermes", "qa", "TASK-100", "note.txt")
    os.makedirs(os.path.dirname(note))
    open(note, "w", encoding="utf-8").write("x\n")
    _old(note)
    from cockpitlib.ops import workspace_watch
    text = workspace_watch({"board": "acme", "name": "bare"})
    assert text == "pack has no workspace branch"
    assert "master" not in text
    logged = subprocess.run(["git", "-C", root, "log", "--oneline"], check=True, capture_output=True, text=True).stdout
    assert "TASK-100" not in logged
    status = subprocess.run(["git", "-C", root, "status", "--porcelain"], check=True, capture_output=True, text=True).stdout
    assert "hermes/" in status


def test_retired_cron_name_and_stale_script(env, monkeypatch):
    home = str(env["home"])
    assert retired_job_ids(os.path.join(home, "missing.json")) == []
    path = os.path.join(home, "cron", "jobs.json")
    os.makedirs(os.path.dirname(path))
    open(path, "w", encoding="utf-8").write("{")
    assert retired_job_ids(path) == []
    open(path, "w", encoding="utf-8").write("[]")
    assert retired_job_ids(path) == []
    open(path, "w", encoding="utf-8").write(json.dumps({"jobs": [{"name": "rc-watch", "id": "abc"}, {"name": "ci-watch", "id": "def"}, {"name": "rc-watch"}]}))
    calls = []

    def runner(argv):
        calls.append(argv)

    assert retire_named(home, runner) == ["abc"]
    assert calls == [["hermes", "cron", "remove", "abc"]]
    scripts = os.path.join(home, "scripts")
    os.makedirs(scripts, exist_ok=True)
    open(os.path.join(scripts, "rc-watch.sh"), "w", encoding="utf-8").write("old\n")
    open(os.path.join(scripts, "state-commit.sh"), "w", encoding="utf-8").write("old\n")
    assert os.path.basename(_crons()) == "scripts"
    assert not os.path.isfile(os.path.join(scripts, "rc-watch.sh"))
    assert not os.path.isfile(os.path.join(scripts, "state-commit.sh"))
    assert os.path.isfile(os.path.join(scripts, "base-watch.sh"))
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr("cockpitlib.setup.shutil.which", lambda _name: "")
    from cockpitlib.setup import _retire_crons
    _retire_crons()
    monkeypatch.setattr("cockpitlib.setup.shutil.which", lambda _name: "/bin/hermes")

    def _run(*_args, **_kwargs):
        calls.append("ran")
        return None

    monkeypatch.setattr("cockpitlib.setup.subprocess.run", _run)
    _retire_crons()
    assert "ran" in calls


def test_legacy_records_move_under_hermes_and_backups_stay_home(env):
    root = env["workspace"]
    home = env["home"]
    legacy = root / "qa"
    (legacy / "_health").mkdir(parents=True)
    (legacy / "_health" / "ci-watch.json").write_text("{}\n", encoding="utf-8")
    (legacy / "_health" / "rc-watch.json").write_text("{}\n", encoding="utf-8")
    (legacy / "_health" / "state-commit.json").write_text("{}\n", encoding="utf-8")
    stamp = legacy / "_platform" / "backups" / "vault" / "stamp"
    stamp.mkdir(parents=True)
    (stamp / "recipient").write_text("ABCD\n", encoding="utf-8")
    (legacy / "_platform" / "map.json").write_text("{}\n", encoding="utf-8")
    (legacy / "_chat").mkdir()
    (legacy / "_chat" / "own.json").write_text("{}\n", encoding="utf-8")
    (legacy / "TASK-100").mkdir()
    (legacy / "TASK-100" / "plan.md").write_text("plan\n", encoding="utf-8")
    (root / "outbox").mkdir()
    (root / "outbox" / "note.json").write_text("{}\n", encoding="utf-8")
    kept = root / "hermes" / "watch"
    kept.mkdir(parents=True)
    (kept / "ci-watch.json").write_text("kept\n", encoding="utf-8")
    nested = legacy / "_platform" / "extra"
    nested.mkdir()
    (nested / "one.json").write_text("{}\n", encoding="utf-8")
    (root / "hermes" / "platform" / "extra").mkdir(parents=True)
    from cockpitlib.paths import _move_tree, chat_dir, qa, relocate_records
    _move_tree(str(root / "missing-source"), str(root / "missing-dest"))
    relocate_records()
    assert chat_dir().endswith(os.path.join("hermes", "chat"))
    assert (root / "hermes" / "platform" / "extra" / "one.json").is_file()
    assert (kept / "ci-watch.json").read_text(encoding="utf-8") == "kept\n"
    assert not (root / "hermes" / "watch" / "rc-watch.json").exists()
    assert (root / "hermes" / "platform" / "map.json").is_file()
    assert (root / "hermes" / "chat" / "own.json").is_file()
    assert (root / "hermes" / "qa" / "TASK-100" / "plan.md").is_file()
    assert (root / "hermes" / "outbox" / "note.json").is_file()
    assert (home / "backups" / "vault" / "stamp" / "recipient").is_file()
    assert not any(path.name == "recipient" for path in root.rglob("*"))
    assert not (root / "outbox").exists()
    relocate_records()
    assert qa().endswith(os.path.join("hermes", "qa"))
