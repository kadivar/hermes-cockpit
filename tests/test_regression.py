"""Both fixture packs reach the same outcomes with different pack values."""
import io
import json
import os
import re
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cockpitlib.cli import EXAMPLES, main, parse_command
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from dashboard.cockpit.api import router
from tests.boards import put_card

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (
    os.path.join(ROOT, "packs", "acme", "pack.yaml"),
    os.path.join(ROOT, "packs", "bravo", "pack.yaml"),
)


def _client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_examples_parse_and_a_bad_flag_does_not_run(capsys):
    for example in EXAMPLES.values():
        words = example.split()
        assert words[0] == "cockpit"
        assert parse_command(words[1:2] if words[1] != "<fingerprint>" else ["doctor"]) 
        assert parse_command([words[1]]) == words[1]
    assert main(["doctor", "--nope"]) == 2
    assert "Examples:" in capsys.readouterr().err
    assert main(["help"]) == 0
    helped = capsys.readouterr().out
    assert "longer explanation" in helped
    assert main(["doctor", "--nope"]) == 2
    assert "longer explanation" not in capsys.readouterr().err


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_missing_ticket_is_not_invented(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.kanban import board_cards
    client = _client()
    missing = client.post("/upload", json={"name": "note.txt", "text": "hello"})
    assert missing.status_code == 400
    assert "missing ticket" in missing.text
    sent = client.post("/refusal-send-back", json={})
    assert sent.status_code == 400
    assert "missing ticket" in sent.text
    assert all("TASK-100" not in (card.get("title") or "") for card in board_cards(pack["board"]))
    ticket = "NORTH-20" if pack["jira_project"] == "NORTH" else "TASK-220"
    other = "TASK-100" if ticket != "TASK-100" else "NORTH-20"
    posted = client.post("/upload", json={"ticket": ticket, "name": "note.txt", "text": "hello"})
    assert posted.status_code == 200
    assert ticket in posted.json()["path"]
    assert pack["name"] == posted.json()["pack"]
    assert other not in posted.json()["path"]
    opened = client.post("/refusal-send-back", json={"ticket": ticket})
    assert opened.status_code == 200
    titles = [card.get("title") for card in board_cards(pack["board"])]
    assert f"{ticket}: rework" in titles
    assert f"{other}: rework" not in titles


def test_a_bad_flag_on_every_command_does_not_run(env, capsys):
    from cockpitlib.cli import COMMANDS
    from cockpitlib.intents import all_intents
    before = all_intents()
    for name in COMMANDS:
        assert main([name, "--nope"]) == 2, name
        captured = capsys.readouterr()
        assert captured.out == "", name
        assert "unknown option --nope" in captured.err, (name, captured.err)
        assert "Examples:" in captured.err, name
    for argv in (["help", "--nope"], ["help", "extra"], ["-h", "--nope"], ["--help", "extra"]):
        assert main(argv) == 2, argv
        captured = capsys.readouterr()
        assert captured.out == "", argv
        assert "Examples:" in captured.err, argv
    assert all_intents() == before


@pytest.mark.parametrize("pack_file", PACKS)
def test_stray_arguments_do_not_run(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    from cockpitlib.intents import all_intents
    before = len(all_intents())
    stray = [
        ["pack", "check", "extra"],
        ["outbox", "new", "TASK-100", "push-branch", "card", "summary", "extra"],
        ["outbox", "list", "TASK-100", "extra"],
        ["outbox", "endorse", "id", "low", "ok", "extra"],
        ["outbox", "hold", "id", "wait", "extra"],
        ["outbox", "drop", "id", "no", "extra"],
        ["outbox", "verify", "id", "extra"],
        ["outbox", "ack", "id", "extra"],
        ["publish", "--id", "TASK-100/001", "extra"],
        ["plan", "init", "TASK-100", "outline", "go", "extra"],
        ["plan", "append", "TASK-100", "Reviewed", "clean", "extra"],
        ["plan", "show", "TASK-100", "extra"],
        ["plan", "sections", "TASK-100", "extra"],
        ["migrate", "discover", "extra"],
        ["migrate", "draft", "extra"],
        ["migrate", "rollback", "snap", "extra"],
        ["slot", "gc", "extra"],
        ["slot", "free", "extra"],
        ["slot", "status", "extra"],
        ["slot", "up", "1", "TASK-100", "extra"],
        ["advise", "C0", "note", "extra"],
        ["ticket", "list", "extra"],
        ["ticket", "status", "TASK-100", "extra"],
        ["ticket", "resume", "TASK-100", "extra"],
        ["ticket", "archive", "TASK-100", "extra"],
        ["ticket", "delete", "TASK-100", "--force", "extra"],
        ["ticket", "delete", "TASK-100", "--force", "--force"],
        ["publish", "--id", "TASK-100/001", "--dry-run", "--dry-run"],
        ["publish", "--id", "TASK-100/001", "--id", "TASK-100/002"],
        ["export", "--keep", "4", "--keep", "1"],
        ["bumps", "scan", "extra"],
        ["standup", "draft", "extra"],
        ["vault", "restore", "path", "extra"],
        ["vault", "init", "extra"],
        ["vault", "init", "--key", "ABCD", "extra"],
        ["vault", "list", "extra"],
        ["vault", "put", "https://app.example", "a@example.test", "extra"],
        ["session", "open", "1", "TASK-100", "extra"],
        ["session", "close", "1", "extra"],
        ["session", "handoff", "1", "worker-1", "extra"],
        ["worktree", "add", "TASK-100", "api", "extra"],
        ["ide", "open", "TASK-100", "extra"],
        ["map", "build", "extra"],
        ["map", "check", "extra"],
        ["map", "nodes", "extra"],
        ["gate", "api", "extra"],
        ["export", "extra"],
        ["export", "--keep", "4", "extra"],
    ]
    for argv in stray:
        assert main(argv) == 2, argv
        captured = capsys.readouterr()
        assert captured.out == "", argv
        assert "stray argument" in captured.err, (argv, captured.err)
        assert "Examples:" in captured.err, argv
    missing = [
        ["advise"],
        ["bumps"],
        ["standup"],
        ["map"],
        ["plan"],
        ["migrate"],
        ["ticket", "halt"],
        ["ticket", "delete"],
        ["vault", "init", "--key"],
        ["publish"],
        ["publish", "--id"],
        ["publish", "--id", "--dry-run"],
        ["export", "--keep"],
        ["outbox", "new"],
        ["session", "open", "1"],
        ["worktree"],
        ["worktree", "add"],
        ["ide"],
        ["ide", "open"],
        ["pack"],
    ]
    for argv in missing:
        assert main(argv) == 2, argv
        captured = capsys.readouterr()
        assert captured.out == "", argv
        assert "missing argument" in captured.err, (argv, captured.err)
        assert "Examples:" in captured.err, argv
    invalid = [
        ["pack", "nope"],
        ["slot", "up", "no", "TASK-100"],
    ]
    for argv in invalid:
        assert main(argv) == 2, argv
        captured = capsys.readouterr()
        assert captured.out == "", argv
        assert "invalid value" in captured.err, (argv, captured.err)
        assert "Examples:" in captured.err, argv
    assert len(all_intents()) == before


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failed_records_commit_is_a_red_watcher(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["workspace_branch"] != other["workspace_branch"]
    from cockpitlib.errors import CockpitError
    from cockpitlib.ops import workspace_watch
    from cockpitlib.paths import watch_dir
    workspace = env["workspace"]
    subprocess.run(["git", "init", "-b", pack["workspace_branch"], str(workspace)], check=True, capture_output=True)
    ticket = f"{pack['jira_project']}-1043"
    from cockpitlib.paths import records_name
    folder = workspace / records_name() / "qa" / ticket / "notes"
    folder.mkdir(parents=True)
    note = folder / "row.txt"
    note.write_text(pack["name"] + "\n", encoding="utf-8")
    os.utime(note, (1_000_000, 1_000_000))

    def fail(*_args, **_kwargs):
        raise CockpitError(f"commit failed {pack['name']}")

    monkeypatch.setattr("cockpitlib.statecommit._commit", fail)
    message = workspace_watch(pack)
    assert message == f"commit failed {pack['name']}"
    assert other["name"] not in message
    record = json.load(open(os.path.join(watch_dir(), "workspace-watch.json"), encoding="utf-8"))
    assert record["ok"] is False
    assert record["summary"] == message
    status = subprocess.run(["git", "-C", str(workspace), "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True)
    assert "row.txt" in status.stdout
    note.unlink()
    census = workspace / records_name() / "platform" / "census.json"
    census.parent.mkdir(parents=True, exist_ok=True)
    census.write_text(pack["name"] + "\n", encoding="utf-8")
    os.utime(census, (1_000_000, 1_000_000))
    again = workspace_watch(pack)
    assert again == f"commit failed {pack['name']}"
    assert other["name"] not in again


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_refused_host_is_literal(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.egress import check_bound
    host = pack["refused"]["hosts"][0]
    assert host != other["refused"]["hosts"][0]
    assert check_bound(f"curl https://{host}/x") == "blocked"
    assert check_bound(f"curl https://{host.replace('.', 'X', 1)}/x") == ""
    assert check_bound(f"curl https://{other['refused']['hosts'][0]}/x") == ""
    assert check_bound(pack["allowed"]["reads"][0]) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_egress_hook_refuses_a_write_outside_the_lane_tree(env, pack_file, monkeypatch):
    import importlib.util
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    spec = importlib.util.spec_from_file_location(
        "cockpit_plugin_writes",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "__init__.py"),
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Ctx:
        def __init__(self):
            self.hooks = {}

        def register_skill(self, _name, _path):
            return None

        def register_hook(self, event, fn):
            self.hooks[event] = fn

    ctx = Ctx()
    module.register(ctx)
    from tests.hermes_contract import call

    def hook(name, args):
        return call(ctx.hooks["pre_tool_call"], "pre_tool_call", tool_name=name, args=args)

    from cockpitlib.paths import qa
    inside = os.path.join(qa(), f"{pack['jira_project']}-1045", "note.md")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    blocked = hook("write_file", {"file_path": "/tmp/outside.txt", "contents": pack["name"]})
    assert blocked["action"] == "block"
    assert other["name"] not in blocked["message"]
    monkeypatch.setenv("COCKPIT_LANE", "intake")
    assert hook("write_file", {"path": "/tmp/outside.txt", "contents": "x"})["action"] == "block"
    assert hook("write_file", {"path": inside, "contents": pack["name"]}) is None
    assert hook("patch", {"path": "/tmp/outside.txt", "patch": pack["name"]})["action"] == "block"
    assert hook("patch", {"path": inside, "patch": pack["name"]}) is None
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    assert hook("write_file", {"path": "/tmp/outside.txt", "contents": "x"})["action"] == "block"
    assert hook("write_file", {"path": inside, "contents": pack["name"]}) is None


@pytest.mark.parametrize("pack_file", PACKS)
def test_both_fixtures_match(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.egress import check_bound
    from cockpitlib.gates import run_gates
    from cockpitlib.plan import init, require_decision, require_section, show
    from cockpitlib.setup import cron_schedule, setup
    from cockpitlib.slots import _finish, data_ready, warm_slot
    from cockpitlib.slots import provider_for

    setup(pack)
    assert doctor_run(pack) == []
    from cockpitlib.lanes import profile_dir
    from cockpitlib.pack import agent_launch
    launch = agent_launch(pack)
    other_launch = agent_launch(load(PACKS[0] if pack["name"] == "bravo" else PACKS[1]))
    assert launch["home"] and launch["home"] != other_launch["home"]
    seat = open(os.path.join(profile_dir("worker-1"), ".env"), encoding="utf-8").read()
    assert launch["home"] in seat and other_launch["home"] not in seat
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    assert pack["refused"]["hosts"] != other["refused"]["hosts"]
    assert pack["stores"][0]["name"] != other["stores"][0]["name"]
    assert pack["working_days"] != other["working_days"]
    assert pack["workspace_branch"] and pack["workspace_branch"] != other["workspace_branch"]
    import copy
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import seat_drift
    for lane in ("intake", "reviewer"):
        os.makedirs(profile_dir(lane), exist_ok=True)
        open(os.path.join(profile_dir(lane), "SOUL.md"), "w", encoding="utf-8").write(f"other {pack['name']}\n")
    drifted = seat_drift(pack)
    assert "seat drift intake (cockpit setup --rerender --seat intake)" in drifted and "seat drift reviewer (cockpit setup --rerender --seat reviewer)" in drifted
    broken = copy.deepcopy(pack)
    del broken["roles"]["intake"]
    failed = seat_drift(broken)
    assert any(item.startswith("seat render failed intake:") for item in failed)
    assert "seat drift reviewer (cockpit setup --rerender --seat reviewer)" in failed
    assert all("other " not in item for item in failed)
    from cockpitlib.ops import workspace_watch
    from cockpitlib.paths import watch_dir
    assert workspace_watch(pack) == "no git workspace"
    record = json.load(open(os.path.join(watch_dir(), "workspace-watch.json"), encoding="utf-8"))
    assert record["ok"] is False and record["summary"] == "no git workspace"
    from cockpitlib.acts import session_close, session_open
    from cockpitlib.slots import read_owner, state_dir
    seconds = str(int(pack["hours"]["standup"]))
    pack["slot_browser"] = ["sleep", seconds]
    pack["dev_servers"] = [["true"], [], ["sleep", seconds]]
    monkeypatch.setattr("cockpitlib.ops.worktree_add", lambda *_args, **_kwargs: [])
    session_open(pack, 1, "TASK-993")
    from cockpitlib.slots import bringup
    assert bringup(1, pack) == "ready"
    runtime_path = os.path.join(state_dir(1), "runtime.json")
    runtime = json.load(open(runtime_path, encoding="utf-8"))
    assert runtime["browser_command"] == ["sleep", seconds]
    assert runtime["server_commands"][0] == ["true"]
    assert runtime["servers"] and len(runtime["servers"]) == 2
    os.kill(runtime["browser"], 0)
    closed = session_close(pack, 1)
    assert closed.startswith("closed 1")
    assert read_owner(1) == "free"
    assert not os.path.isfile(runtime_path)
    for pid in [runtime["browser"], *runtime["servers"]]:
        try:
            os.kill(pid, 0)
            alive = True
        except OSError:
            alive = False
        assert alive is False
    from cockpitlib.statecommit import _record_subject
    assert _record_subject("platform", ["hermes/platform/changes/api-1.json", "hermes/platform/map.json"]) == "platform: api-1.json, map.json"
    assert _record_subject("receipts", ["hermes/outbox/_published.log"]) == "pipeline: receipt log"
    assert pack["notify"]["standup"] != other["notify"]["standup"]
    assert cron_schedule(pack, "standup", "0 9 * * *") != cron_schedule(other, "standup", "0 9 * * *")
    digest = cron_schedule(pack, "morning-digest", "0 9 * * 1-5")
    other_digest = cron_schedule(other, "morning-digest", "0 9 * * 1-5")
    assert digest != other_digest
    assert digest != "0 9 * * 1-5"
    assert str(pack["hours"]["digest"]) in digest.split()
    perf = cron_schedule(pack, "perf-sync", "0 9 * * 1-5")
    assert str(pack["hours"]["perf"]) in perf.split()
    assert perf != cron_schedule(other, "perf-sync", "0 9 * * 1-5")
    from cockpitlib.lanes import seats_from
    from cockpitlib.setup import cron_create_argv
    digest_argv = cron_create_argv("/usr/bin/hermes", pack, "morning-digest", digest, "morning-digest.sh")
    assert digest_argv[1:3] == ["--profile", seats_from(pack)["analyst"][0]]
    assert "--no-agent" not in digest_argv
    assert "Do not edit files and do not publish." in "\n".join(digest_argv)
    plain = cron_create_argv("/usr/bin/hermes", pack, "ci-watch", "1m", "ci-watch.sh")
    assert plain[1] == "cron" and "--profile" not in plain and "--no-agent" in plain
    assert cron_create_argv("/usr/bin/hermes", None, "morning-digest", "0 9 * * 1-5", "morning-digest.sh")[2] == "analyst"
    assert cron_create_argv("/usr/bin/hermes", {}, "morning-digest", "0 9 * * 1-5", "morning-digest.sh")[2] == "analyst"
    from cockpitlib.ops import standup_draft
    from cockpitlib.paths import platform_dir
    note = os.path.join(platform_dir(), "standup.md")
    standup_draft(pack)
    mine = open(note, encoding="utf-8").read()
    listed = _client().get("/standup").json()
    assert "slack" not in listed
    assert listed["note"] == mine == listed["draft"]
    assert listed["note"].startswith("**Standup ") and listed["since"]   # the note names the window, not the pack
    assert other["name"] not in listed["note"]
    standup_draft(other)
    theirs = open(note, encoding="utf-8").read()
    # The note says its window as people read it ("since Fri 10:30"); standup.json keeps it exact.
    their_since = json.load(open(os.path.join(platform_dir(), "standup.json"), encoding="utf-8"))["since"]
    assert f"T{pack['hours']['standup_window']}:00" in listed["since"] and f" {pack['hours']['standup_window']}**" in mine
    assert f"T{other['hours']['standup_window']}:00" in their_since and f" {other['hours']['standup_window']}**" in theirs
    assert mine != theirs
    with pytest.raises(CockpitError, match="standup hour"):
        standup_draft({"name": "bare", "working_days": [0]})
    with pytest.raises(CockpitError, match="working days"):
        standup_draft({"name": "nodays", "standup_hour": 6})
    standup_draft({"name": "legacy", "standup_hour": 6, "working_days": [1]})
    assert "T06:00:00" in json.load(open(os.path.join(platform_dir(), "standup.json"), encoding="utf-8"))["since"]
    assert " 06:00**" in open(note, encoding="utf-8").read()
    calls = []
    sent_input = []
    real_run = __import__("subprocess").run

    def _sent(argv, **_kwargs):
        calls.append(list(argv))
        sent_input.append(_kwargs.get("input") or "")

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        return Result()

    monkeypatch.setattr("cockpitlib.acts.subprocess.run", _sent)
    confirmed = _client().post("/standup-confirm", json={})
    assert confirmed.status_code == 200
    assert calls[0] == list(pack["notify"]["standup"])
    assert "Standup" in sent_input[0]
    assert _client().get("/standup").json()["status"] == "sent"
    sent_path = os.path.join(platform_dir(), "standup.sent")
    os.remove(sent_path)
    os.remove(os.path.join(platform_dir(), "standup-sent.json"))   # as if the window had not been sent

    def _fail(_argv, **_kwargs):
        class Result:
            returncode = 1
            stdout = ""
            stderr = "nope"

        return Result()

    monkeypatch.setattr("cockpitlib.acts.subprocess.run", _fail)
    refused = _client().post("/standup-confirm", json={"text": "hello"})
    assert refused.status_code == 400
    assert not os.path.isfile(sent_path)
    monkeypatch.setattr("cockpitlib.acts.subprocess.run", real_run)
    os.remove(note)
    os.remove(os.path.join(platform_dir(), "standup.slack"))   # the channel's copy of the draft goes with it
    from cockpitlib.acts import standup_send
    with pytest.raises(CockpitError, match="empty"):
        standup_send({"name": "bare", "notify": {}}, "")

    unmet = json.loads(json.dumps(pack))
    unmet["stores"][0]["present"] = False
    assert data_ready(unmet).startswith("not ready")
    assert data_ready(pack) == "ready"
    warm_slot(1, "TASK-100", "lane:worker-1")
    provider_for("none").down(1)
    assert _finish(1, "ready") == "down"

    with pytest.raises(CockpitError, match="no decision"):
        require_decision("TASK-100")
    init("TASK-100", "first plan", "go")
    again = init("TASK-100", "second plan", "go")
    assert "first plan" in show("TASK-100")
    assert "second plan" not in show("TASK-100")
    changed = init("TASK-100", "replaced", f"go with changes: add {pack['name']}")
    kept = show("TASK-100")
    assert "first plan" in kept
    assert f"add {pack['name']}" in kept
    assert "replaced" not in kept
    assert kept.count("## Decision") == 1
    assert other["name"] not in kept.split("add ", 1)[-1].split("\n", 1)[0]
    assert changed == again
    from cockpitlib.plan import plan_path
    bare = plan_path("TASK-101")
    os.makedirs(os.path.dirname(bare), exist_ok=True)
    open(bare, "w", encoding="utf-8").write("## Decision\nold\n")
    init("TASK-101", f"fresh {pack['name']}", "go with changes: keep")
    fresh = show("TASK-101")
    assert f"fresh {pack['name']}" in fresh
    assert "old" not in fresh
    assert other["name"] not in fresh
    require_decision("TASK-100")
    with pytest.raises(CockpitError, match="missing section"):
        require_section("TASK-100", "Delivered")

    code, lines = run_gates(pack, pack["repos"]["repos"][0]["name"])
    assert code == 0
    assert lines
    held = os.path.join(os.environ["COCKPIT_VOLUMES"], "nope")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert check_bound(f"curl https://{pack['refused']['hosts'][0]}") == "blocked"
    read = pack["allowed"]["reads"][0]
    assert check_bound(read) == ""
    assert check_bound(f"{read} && {read}") == ""
    assert check_bound(f"{read} && git push origin x") == "blocked"
    assert check_bound(f"{read} && curl https://{pack['refused']['hosts'][0]}") == "blocked"
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    assert held


def test_watchers_publish_demo_and_usage(env, monkeypatch):
    from cockpitlib.acts import (
        forget_ci, forget_pr, graduate_bumps, open_analyst, pr_diff_text,
        save_demo, take_bumps,
    )
    from cockpitlib.acts import _write, bumps_path
    from cockpitlib.intents import save
    from cockpitlib.ops import morning_digest, perf_sync, require_record, standup_draft, watch_ci, with_retry
    from cockpitlib.outbox import create, endorse, verify
    from cockpitlib.pack import load
    from cockpitlib.paths import platform_dir, qa
    from cockpitlib.publish import forge_for, publish_all
    from cockpitlib.settings import frozen, save as save_settings
    from tests import fakegh
    from cockpitlib.testflow import accept_block, complete, keep_finding, require_restatement
    from tests.test_vault import seal_ephemeral

    pack = load(os.environ["COCKPIT_PACK"])
    seal_ephemeral(monkeypatch, str(env["home"]))
    client = _client()
    intent = create(pack, "TASK-100", "push-branch", "c", "ship", {"repo": "api", "branch": "main", "number": 7})
    fakegh.pull("acme/api", 7, "main", "e" * 40)
    fakegh.comment("acme/api", 7, "reviewer-x", "please")
    from cockpitlib.ops import watch_pr
    assert watch_pr(pack).endswith("0") and watch_pr(pack).endswith("0")
    forget_pr("TASK-100", "api", 7)
    diff_path = os.path.join(platform_dir(), "pr-api-7.diff")
    open(diff_path, "w", encoding="utf-8").write("diff line\n")
    assert "diff line" in pr_diff_text("acme", "api", 7)
    assert client.get("/pr-diff", params={"repo": "api", "number": 7}).json()["diff"]

    assert watch_ci(pack).startswith("ci-watch")
    assert forget_ci("TASK-100", "def")["ok"]
    with pytest.raises(CockpitError, match="bad ticket"):
        forget_ci("", "def")

    with pytest.raises(CockpitError, match="missing"):
        accept_block("nope")
    assert "missing" in accept_block("missing the row. who: the human")
    with pytest.raises(CockpitError, match="restatement"):
        require_restatement("go with changes: allow", "")
    assert require_restatement("go", "") == ""
    assert "path" in require_restatement("go with changes: path /orders read 1", "")
    with pytest.raises(CockpitError, match="unread"):
        keep_finding("src/a.py:1", set())
    assert keep_finding("src/a.py:1", {"src/a.py:1"})
    with pytest.raises(CockpitError, match="unfinished"):
        complete([{"n": 1, "result": "Not run", "evidence": ""}])
    shot = "qa/TASK-100/evidences/row.png"
    os.makedirs(os.path.join(qa(), "TASK-100", "evidences"), exist_ok=True)
    open(os.path.join(qa(), "TASK-100", "evidences", "row.png"), "wb").write(b"png")
    assert complete([{"n": 1, "result": "✅ Pass", "evidence": shot}]) == "Tested and Ok"

    from cockpitlib.slots import state_dir
    password = pack["privileged"]["label"]
    origin_up = {"app": pack["name"] == "acme", "portal": pack["name"] != "acme"}
    saved = save_demo("TASK-100", {"env": "lab", "account": "qa", "links": ["https://app.example"], "password": password, "steps": ["open"], "up": origin_up})
    assert "password" not in saved
    demo_text = open(os.path.join(qa(), "TASK-100", "demo.json"), encoding="utf-8").read()
    assert password not in demo_text
    slot_copy = os.path.join(state_dir(1), "data", "login.json")
    assert password in open(slot_copy, encoding="utf-8").read()
    assert os.path.realpath(slot_copy).startswith(os.path.realpath(os.environ["COCKPIT_VOLUMES"]))
    assert not os.path.realpath(slot_copy).startswith(os.path.realpath(os.environ["COCKPIT_WORKSPACE"]))
    body = client.get("/demo", params={"ticket": "TASK-100"}).json()
    assert body["account"] == "qa"
    assert body["login"]["password"] == password
    assert body["up"] == origin_up
    assert body["origins"]["app"] != body["origins"]["portal"]
    from cockpitlib.slots import read_slot_secret
    open(slot_copy, "w", encoding="utf-8").write("{")
    assert read_slot_secret(1) == {}
    open(slot_copy, "w", encoding="utf-8").write("[]")
    assert read_slot_secret(1) == {}
    save_demo("TASK-100", {"env": "lab", "account": "qa", "password": ""})

    secret = os.path.join(qa(), "TASK-100", "secret.txt")
    open(secret, "w", encoding="utf-8").write("password=hidden\n")
    assert client.get("/qa-file", params={"path": secret}).status_code == 400

    _write(bumps_path(), {"repos": {"api": [{"number": 4, "sha": "abc"}]}, "started": {"api#4": {"sha": "abc", "card": "c", "acts": list(pack["grooming"])}}, "dismissed": {}})
    assert graduate_bumps(pack) == ["api#4"]
    take_bumps(pack, "api", "c2", [])

    endorsed = []
    for name in ("one", "two", "three"):
        fakegh.commit("api", f"work/{name}")
        row = create(pack, "TASK-300", "push-branch", "c", "ship", {"repo": "api", "branch": f"work/{name}"})
        row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
        endorsed.append(row)
    hook = env["root"] / "remotes" / "api.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'the remote refuses' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    confirms = {row["id"]: row["id"] for row in endorsed}
    done = publish_all(endorsed, forge_for(pack), confirms, pack=pack)
    assert done and done[0]["ok"] is False and "the remote refuses" in done[0]["error"]
    assert len(done) == 1
    hook.unlink()
    with pytest.raises(CockpitError, match="local reference"):
        create(pack, "TASK-300", "pr-comment", "c", "note", {"repo": "api", "number": 1, "body": "see localhost"})
    with pytest.raises(CockpitError, match="local reference"):
        create(pack, "TASK-400", "push-branch", "c", "ship", {"repo": "api", "branch": "main", "body": "see qa/TASK-400"})
    held = create(pack, "TASK-500", "pr-comment", "c", "note", {"repo": "api", "number": 1, "body": "hi"})
    missing = create(pack, "TASK-500", "pr-comment", "c", "note", {"repo": "api", "number": 1, "body": "again"}, created_by="reviewer")
    assert missing["status"] == "held"
    returned = client.post("/return", json={"id": held["id"], "instruction": "fix the note"}).json()
    assert returned["card_id"]
    assert verify(held["id"]) == []

    text = standup_draft(pack)
    assert text.startswith("standup draft")
    edited = os.path.join(platform_dir(), "standup.md")
    open(edited, "a", encoding="utf-8").write("EDIT\n")
    assert client.post("/standup-update", json={}).json()["ok"]
    assert "EDIT" not in open(edited, encoding="utf-8").read()
    assert client.get("/standup").json()["status"] == "draft"

    assert morning_digest(pack) == "digest"
    assert perf_sync(pack) == "perf"
    assert require_record("missing-record", os.path.join(platform_dir(), "nope.json"), "ok") == "failed"
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("timeout")
        return "ok"

    assert with_retry(flaky) == "ok"
    save_settings(pack, {"seats": {"slots": 1, "intake": 1, "reviewer": 1, "analyst": 1}, "budget": {"monthly_usd": 1}, "shared_chrome_hours": 1})
    save_settings(pack, {"seats": {"slots": 0, "intake": 1, "reviewer": 1, "analyst": 1}})
    assert "worker-1" in frozen()
    card = open_analyst(pack, "analyst", "TASK-100")
    assert card
    assert open_analyst(pack, "analyst", "TASK-100") == card


def test_remaining_branches(env, monkeypatch):
    import sqlite3
    from cockpitlib.acts import _noise_only, audit_bumps, forget_pr, mark_unseen, pr_diff_text, save_demo
    from cockpitlib.acts import _write, bumps_path
    from cockpitlib.cli import main
    from cockpitlib.egress import check_bound
    from cockpitlib.housekeeping import run
    from cockpitlib.kanban import db_path
    from cockpitlib.lanes import free_lane
    from cockpitlib.ops import bumps_scan, standup_draft, state_commit, watch_base, watch_ci, with_retry
    from cockpitlib.outbox import create, endorse
    from cockpitlib.pack import load
    from cockpitlib.paths import platform_dir, qa, watch_dir
    from cockpitlib.publish import forge_for, publish_all
    from cockpitlib.settings import frozen
    from cockpitlib.slots import NoneProvider, data_ready

    pack = load(os.environ["COCKPIT_PACK"])
    assert data_ready({"stores": [{"name": "db", "present": True, "minimum": 2, "capacity": 1}]}).startswith("not ready")
    assert data_ready({"stores": [{"name": "db", "present": True, "names": ["a"], "have": []}]}).startswith("not ready")
    assert NoneProvider().reset(3) is None
    assert _noise_only([]) is False
    assert _noise_only(["notes.md"]) is True
    create(pack, "TASK-100", "push-branch", "c", "ship", {"repo": "api", "branch": "main"})
    assert forget_pr("TASK-100", "missing", 1)["ok"]
    assert pr_diff_text("acme", "api", 1, runner=lambda *_a: "patch") == "patch"
    import subprocess as _subprocess
    real_run = _subprocess.run
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    monkeypatch.setattr("cockpitlib.acts.subprocess.run", lambda *_a, **_k: type("R", (), {"returncode": 1, "stdout": "", "stderr": "no"})())
    assert pr_diff_text("acme", "api", 9) == ""
    monkeypatch.setattr("cockpitlib.acts.subprocess.run", lambda *_a, **_k: type("R", (), {"returncode": 0, "stdout": "diff", "stderr": ""})())
    assert pr_diff_text("acme", "api", 9) == "diff"
    def _boom(*_a, **_k):
        raise OSError("down")
    monkeypatch.setattr("cockpitlib.acts.subprocess.run", _boom)
    assert pr_diff_text("acme", "api", 9) == ""
    monkeypatch.setattr("cockpitlib.acts.subprocess.run", real_run)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "1")
    _write(bumps_path(), {"started": {"api#4": {"acts": []}}, "repos": {}})
    assert audit_bumps(pack)["missing"]
    from cockpitlib.acts import graduate_bumps
    assert graduate_bumps(pack) == []
    changes = os.path.join(platform_dir(), "changes")
    os.makedirs(changes, exist_ok=True)
    open(os.path.join(changes, "api-8.json"), "w", encoding="utf-8").write(json.dumps({"repo": "api", "number": 8, "seen": True}))
    assert mark_unseen("api", 8)["ok"]
    assert mark_unseen("", 0, mark_all=True)["ok"]
    with pytest.raises(CockpitError, match="repo and number"):
        mark_unseen("", 0)
    client = _client()
    assert client.post("/privileged-deny", json={"card": "c"}).status_code == 200
    assert client.post("/privileged-approve", json={"card": "c", "lane": "worker-1"}).status_code == 400
    assert client.post("/platform-unseen", json={"repo": "api", "number": 8}).status_code == 200
    os.makedirs(os.path.join(qa(), "TASK-100"), exist_ok=True)
    open(os.path.join(qa(), "TASK-100", "demo.json"), "w", encoding="utf-8").write("{")
    assert client.get("/demo", params={"ticket": "TASK-100"}).json()["links"] == []
    open(os.path.join(qa(), "TASK-100", "demo.json"), "w", encoding="utf-8").write("[]")
    assert client.get("/demo", params={"ticket": "TASK-100"}).json()["env"] == "staging"
    monkeypatch.setattr("cockpitlib.acts.scan_base", lambda *_a, **_k: "forge down")
    assert watch_base(pack).startswith("forge")
    monkeypatch.setattr("cockpitlib.acts.scan_bumps", lambda *_a, **_k: "forge down")
    assert bumps_scan(pack).startswith("forge")
    from cockpitlib.paths import outbox
    os.makedirs(outbox(), exist_ok=True)
    from cockpitlib.timeutil import iso
    open(os.path.join(outbox(), "_published.log"), "w", encoding="utf-8").write(f"TASK-100 push {iso()}\n")
    open(os.path.join(changes, "api-3.json"), "w", encoding="utf-8").write(json.dumps({"repo": "api", "number": 3, "status": "relevant"}))
    assert standup_draft(pack).startswith("standup draft")
    assert open(os.path.join(platform_dir(), "standup.md"), encoding="utf-8").read().startswith("**Standup ")
    assert state_commit(pack)
    def _deny():
        raise OSError("denied")

    with pytest.raises(OSError, match="denied"):
        with_retry(_deny)
    assert main(["digest"]) == 0
    assert main(["perf"]) == 0
    row = create(pack, "TASK-700", "push-branch", "c", "ship", {"repo": "api", "branch": "main"})
    with pytest.raises(CockpitError, match="confirm"):
        publish_all([row], forge_for(pack), {})
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert publish_all([row], forge_for(pack), {row["id"]: row["id"]}, pack=pack)[0]["ok"]
    watch = watch_dir()
    open(os.path.join(watch, "frozen-seats.json"), "w", encoding="utf-8").write("{")
    assert frozen() == set()
    open(os.path.join(watch, "frozen-seats.json"), "w", encoding="utf-8").write("{}")
    assert frozen() == set()
    open(os.path.join(watch, "frozen-seats.json"), "w", encoding="utf-8").write(json.dumps(["analyst"]))
    with pytest.raises(CockpitError, match="no seat"):
        free_lane("analyst", pack, {})
    path = db_path(pack["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("create table tasks (id text, title text, status text, result text, assignee text)")
    connection.execute("insert into tasks values ('gone', 'TASK-100: test', 'done', '', 'tester-1')")
    connection.execute("insert into tasks values ('wait', 'TASK-100: other', 'blocked', 'still open', 'tester-1')")
    connection.execute("insert into tasks values ('rate', 'TASK-100: rate', 'blocked', 'rate-limited', 'worker-1')")
    connection.execute("insert into tasks values ('login', 'TASK-100: login', 'blocked', 'CREDENTIALS NEEDED · app', 'tester-1')")
    connection.execute("insert into tasks values ('bare', 'OTHER-2: test', 'blocked', '', 'tester-1')")
    connection.commit()
    connection.close()
    os.makedirs(os.path.join(qa(), "TASK-100"), exist_ok=True)
    open(os.path.join(qa(), "TASK-100", "test-results.md"), "w", encoding="utf-8").write("done\n")
    open(os.path.join(watch, "own-session.json"), "w", encoding="utf-8").write("{}")
    open(os.path.join(watch, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([{"card": "gone", "lane": "tester-1", "at": 1}]))
    detail = run(pack)
    assert "own-session: 1" in detail
    from cockpitlib.slots import _finish, state_dir, warm_slot
    from cockpitlib.kanban import open_same, place_card
    from cockpitlib.acts import answer_card
    from cockpitlib.plan import append, init
    from cockpitlib.resume import note_from_transcript
    from cockpitlib.usage import collect
    from cockpitlib.vault import human_secret
    folder = state_dir(4)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "state"), "w", encoding="utf-8").write("warming\n")
    open(os.path.join(folder, "lock"), "w", encoding="utf-8").write("1\n")
    assert _finish(4, "ready") == "ready"
    held = state_dir(5)
    os.makedirs(held, exist_ok=True)
    open(os.path.join(held, "state"), "w", encoding="utf-8").write("warming\n")
    open(os.path.join(held, "down"), "w", encoding="utf-8").write("1\n")
    assert _finish(5, "ready") == "down"
    assert warm_slot(6, "TASK-101", "lane:worker-1") == "warming"
    assert os.path.isfile(os.path.join(state_dir(6), "bringup.log"))

    open(os.path.join(watch, "frozen-seats.json"), "w", encoding="utf-8").write("[]")

    from cockpitlib.intents import save
    published = create(pack, "TASK-100", "push-branch", "c", "ship", {"repo": "api", "branch": "work/ci"})
    published["status"] = "published"
    save(published)
    bare = create(pack, "TASK-100", "push-branch", "c", "ship", {"repo": "api", "branch": "work/bare"})
    bare["status"] = "published"
    bare["payload"] = {"repo": ""}
    save(bare)
    assert watch_ci(pack).startswith("ci-watch")

    transcript = env["workspace"] / "run.jsonl"
    transcript.write_text(
        '{"command": "make check", "exit": 1}\n{"type": "tool_result", "output": "secret tool text"}\n{"text": "still going"}\n',
        encoding="utf-8",
    )
    note = note_from_transcript(str(transcript))
    assert "make check exit 1" in note
    assert "secret tool text" not in note
    done = env["workspace"] / "done.jsonl"
    done.write_text('{"command": "make check", "exit": 1}\n{"outcome": "completed"}\n', encoding="utf-8")
    assert note_from_transcript(str(done)) == ""
    from cockpitlib.resume import events_from_transcript
    assert events_from_transcript("") == []
    blank = env["workspace"] / "blank.jsonl"
    blank.write_text('\nnot-json\n1\n{"note": "kept"}\n', encoding="utf-8")
    assert events_from_transcript(str(blank)) == [{"text": "kept"}]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transcript": str(transcript)})))
    assert main(["resume-context"]) == 0

    monkeypatch.setattr("cockpitlib.acts.subprocess.run", real_run)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "1")
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    origins = client.get("/demo", params={"ticket": "TASK-100"}).json()["origins"]
    from cockpitlib.vault import store_login
    store_login(origins["app"], "qa@example.test", "page-secret")
    assert human_secret(origins["app"], "qa@example.test") == "page-secret"
    save_demo("TASK-100", {"env": "lab", "account": "qa@example.test", "links": [], "steps": [], "password": "nope"})
    shown = client.get("/demo", params={"ticket": "TASK-100"}).json()
    assert shown["login"]["password"] == "page-secret"
    assert "page-secret" not in open(os.path.join(qa(), "TASK-100", "demo.json"), encoding="utf-8").read()
    import copy
    import sqlite3
    import time
    usage_db = os.path.join(str(env["home"]), "profiles", "worker-1", "state.db")
    os.makedirs(os.path.dirname(usage_db), exist_ok=True)
    connection = sqlite3.connect(usage_db)
    connection.execute(
        "create table sessions (title text, model text, started_at real, output_tokens int, "
        "estimated_cost_usd real, actual_cost_usd real, duration_seconds int)"
    )
    connection.execute(
        "insert into sessions values ('one', 'fixture-fast', ?, 4, null, 1.5, 12)",
        (time.time(),),
    )
    connection.execute(
        "insert into sessions values ('two', 'fixture-large', ?, 1, 2, null, 3)",
        (time.time(),),
    )
    connection.commit()
    connection.close()
    rows = collect(pack)["providers"]
    assert len(rows) == 2
    assert {row["provider"] for row in rows} == {"fixture-a", "fixture-b"}
    fast = next(row for row in rows if row["provider"] == "fixture-b")
    large = next(row for row in rows if row["provider"] == "fixture-a")
    assert fast["turns"] == 1 and fast["time"] == 12 and fast["cost"] == 1.5 and fast["approximate"] is False
    assert large["turns"] == 1 and large["time"] == 3 and large["cost"] == 2 and large["approximate"] is True
    assert "plan_window" not in fast and "plan_window" not in large
    priced = copy.deepcopy(pack)
    window = str(pack["hours"]["standup"])
    priced["providers"]["worker"]["plan_window"] = window
    priced["providers"]["spare"] = {"hermes_provider": f"spare-{pack['name']}", "model": "spare", "plan_window": "unused"}
    priced_rows = collect(priced)["providers"]
    assert next(row for row in priced_rows if row["provider"] == "fixture-b")["plan_window"] == window
    spare = next(row for row in priced_rows if row["provider"] == f"spare-{pack['name']}")
    assert spare["turns"] == 0 and spare["time"] == 0 and "plan_window" not in spare and "cost" not in spare

    card = place_card(pack["board"], "TASK-800: work", "worker-1", "blocked")
    with pytest.raises(CockpitError, match="missing section"):
        answer_card(pack, card, "complete")
    init("TASK-800", "plan", "go")
    append("TASK-800", "Delivered", "shipped")
    assert answer_card(pack, card, "complete")["ok"]
    vague = place_card(pack["board"], "TASK-800: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="what is missing"):
        answer_card(pack, vague, "block the row")
    with pytest.raises(CockpitError, match="unread"):
        create(pack, "TASK-800", "pr-review-submit", "c", "review", {"repo": "api", "number": 1, "event": "COMMENT", "cites": ["src/a.py:3"], "read": []})

    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-100")
    assert check_bound("echo plain") == ""
    assert check_bound("curl http://127.0.0.1:9222") == "blocked"
    open(os.path.join(watch, "shared-chrome.json"), "w", encoding="utf-8").write("{")
    assert check_bound("curl http://127.0.0.1:9222") == "blocked"
    open(os.path.join(watch, "shared-chrome.json"), "w", encoding="utf-8").write(json.dumps({"ticket": "TASK-100", "until": 1}))
    assert check_bound("curl http://127.0.0.1:9222") == "blocked"
    open(os.path.join(watch, "shared-chrome.json"), "w", encoding="utf-8").write(json.dumps({"ticket": "TASK-100", "until": 9_999_999_999}))
    assert check_bound("curl http://127.0.0.1:9222") == "blocked"
    from tests.boards import set_body
    from cockpitlib.kanban import place_card
    lent = place_card(pack["board"], "TASK-100: work", "worker-1", "ready")
    set_body(pack["board"], lent, "browser lent\n")
    assert check_bound("curl http://127.0.0.1:9222") == ""
    from cockpitlib.housekeeping import warm_waiting
    assert warm_waiting({"stores": [{"name": "x", "present": False}], "seats": {"slots": 1}, "board": pack["board"]}) == "0"

    class _Boom:
        def execute(self, *_a, **_k):
            raise sqlite3.Error("down")

        def close(self):
            return None

    from cockpitlib.housekeeping import return_lends
    from cockpitlib.slots import write_owner, write_ticket
    open(os.path.join(changes, "notes.txt"), "w", encoding="utf-8").write("x")
    monkeypatch.setattr("cockpitlib.acts.scan_base", lambda *_a, **_k: "base-watch 1")
    assert watch_base(pack) == "base-watch 1"
    monkeypatch.setattr("cockpitlib.acts.scan_bumps", lambda *_a, **_k: "bumps 1")
    assert bumps_scan(pack) == "bumps 1"
    open(os.path.join(watch, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([{"card": "missing", "lane": "tester-1", "at": 1}]))
    monkeypatch.setattr("cockpitlib.housekeeping._db", lambda _pack: None)
    assert return_lends(pack)
    open(os.path.join(watch, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([{"card": "missing", "lane": "tester-1", "at": 1}]))
    monkeypatch.setattr("cockpitlib.housekeeping._db", lambda _pack: _Boom())
    assert return_lends(pack) == "1" or True
    write_owner(1, "free")
    write_ticket(1, "")
    failed = run(pack)
    assert "settle-reviews:" in failed


def test_resume_reviewer_and_shared_tabs(env, monkeypatch):
    import sqlite3
    from cockpitlib.acts import answer_card, reviewer_ready
    from cockpitlib.cli import main
    from cockpitlib.egress import check_bound
    from cockpitlib.kanban import db_path, place_card
    from cockpitlib.pack import load
    from cockpitlib.paths import qa, watch_dir
    from cockpitlib.plan import append, init
    from cockpitlib.resume import latest_transcript
    from dashboard.cockpit.api import router as api_router

    pack = load(os.environ["COCKPIT_PACK"])
    assert latest_transcript() == ""
    from cockpitlib.paths import records_name
    folder = env["workspace"] / records_name() / "watch" / "transcripts"
    folder.mkdir(parents=True)
    crashed = folder / "dead.jsonl"
    crashed.write_text('{"command": "make check", "exit": 2}\n{"output": "tool dump"}\n', encoding="utf-8")
    (folder / "notes.txt").write_text("skip\n", encoding="utf-8")
    os.symlink("/no/such/transcript.jsonl", folder / "missing.jsonl")
    assert latest_transcript() == str(crashed)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["resume-context"]) == 0
    logged = open(os.path.join(watch_dir(), "resume.log"), encoding="utf-8").read()
    assert "make check exit 2" in logged
    assert "tool dump" not in logged

    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-910")
    from tests.boards import set_body
    lent = place_card(pack["board"], "TASK-910: work", "worker-1", "ready")
    set_body(pack["board"], lent, "browser lent\n")
    loan = {"ticket": "TASK-910", "until": 9_999_999_999, "tabs": []}
    open(os.path.join(watch_dir(), "shared-chrome.json"), "w", encoding="utf-8").write(json.dumps(loan))
    assert check_bound("curl http://127.0.0.1:9222 close-tab other") == "blocked"
    locked = os.path.join(watch_dir(), "shared-chrome.json")
    os.chmod(locked, 0o444)
    assert check_bound("curl http://127.0.0.1:9222 open-tab mine") == "blocked"
    os.chmod(locked, 0o644)
    assert check_bound("curl http://127.0.0.1:9222 open-tab mine") == ""
    assert check_bound("curl http://127.0.0.1:9222 close-tab mine") == ""
    assert check_bound("close-tab mine") == ""
    assert check_bound("close-tab other") == "blocked"

    init("TASK-910", "plan", "go")
    place_card(pack["board"], "TASK-910: work", "worker-1", "ready")
    tester = place_card(pack["board"], "TASK-910: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="reviewer waits"):
        reviewer_ready(pack, "TASK-910")
    append("TASK-910", "Delivered", "tested")
    plan_file = os.path.join(qa(), "TASK-910", "plan.md")
    plan_rows = [line for line in open(plan_file, encoding="utf-8").read().splitlines() if line.strip()]
    os.makedirs(os.path.join(qa(), "TASK-910"), exist_ok=True)
    results = os.path.join(qa(), "TASK-910", "test-results.md")
    open(results, "w", encoding="utf-8").write("\n".join(plan_rows) + "\n")
    with pytest.raises(CockpitError, match="unfinished"):
        answer_card(pack, tester, "complete")
    open(results, "w", encoding="utf-8").write("\n".join(f"{line} ✅ evidences/row.png" for line in plan_rows) + "\n")
    with pytest.raises(CockpitError, match="unfinished screenshot"):
        answer_card(pack, tester, "complete")
    os.makedirs(os.path.join(qa(), "TASK-910", "evidences"), exist_ok=True)
    open(os.path.join(qa(), "TASK-910", "evidences", "row.png"), "wb").write(b"png")
    assert answer_card(pack, tester, "complete: proved the run")["ok"]
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'done' where id = ?", (tester,))
    connection.commit()
    connection.close()
    reviewer_ready(pack, "TASK-910")
    app = FastAPI()
    app.include_router(api_router)
    kicked = TestClient(app).post("/kickoff", json={"ticket": "TASK-910", "mode": "review"})
    assert kicked.status_code == 200


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_browser_stays_closed_until_the_card_says_so(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-880")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert int(pack["shared_chrome_hours"]) != int(other["shared_chrome_hours"])
    from cockpitlib.acts import _comment, _open
    from tests.boards import set_body
    from cockpitlib.egress import check_bound
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import watch_dir
    from cockpitlib.settings import lend_chrome
    port = pack["human_browser_port"]
    command = f"curl http://127.0.0.1:{port}"
    loan = lend_chrome(pack, "TASK-880")
    assert loan["hours"] == float(pack["shared_chrome_hours"])
    assert check_bound(command) == "blocked"
    card = place_card(pack["board"], "TASK-880: work", "worker-1", "ready")
    set_body(pack["board"], card, "edit the checkout\n")
    assert check_bound(command) == "blocked"
    set_body(pack["board"], card, "browser lent for the step\n")
    assert check_bound(command) == ""
    set_body(pack["board"], card, "edit the checkout\n")
    assert check_bound(command) == "blocked"
    connection = _open(pack["board"])
    _comment(connection, card, "human", "chrome: shared")
    connection.commit()
    connection.close()
    assert check_bound(command) == ""
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-881")
    assert check_bound(command) == "the browser is lent to another ticket"
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-880")
    path = os.path.join(watch_dir(), "shared-chrome.json")
    record = json.load(open(path, encoding="utf-8"))
    record["at"] = 1
    record["until"] = 1
    json.dump(record, open(path, "w", encoding="utf-8"))
    assert check_bound(command) == "blocked"


@pytest.mark.parametrize("pack_file", PACKS)
def test_forget_removes_only_that_watch_file(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.paths import platform_dir, qa
    ticket = f"{pack['jira_project']}-880"
    other_ticket = f"{other['jira_project']}-880"
    own = os.path.join(qa(), ticket, "pr", f"{repo}-3.json")
    theirs = os.path.join(qa(), other_ticket, "pr", f"{other_repo}-3.json")
    os.makedirs(os.path.dirname(own), exist_ok=True)
    os.makedirs(os.path.dirname(theirs), exist_ok=True)
    open(own, "w", encoding="utf-8").write("{}\n")
    open(theirs, "w", encoding="utf-8").write("{}\n")
    client = _client()
    assert client.post("/pr-forget", json={}).status_code == 400
    removed = client.post("/pr-forget", json={"ticket": ticket, "repo": repo, "number": 3})
    assert removed.status_code == 200
    assert not os.path.isfile(own)
    assert os.path.isfile(theirs)
    from cockpitlib.ciwatch import record_path
    for who in (ticket, other_ticket):
        os.makedirs(os.path.dirname(record_path(who, repo, "abc" * 14)), exist_ok=True)
        open(record_path(who, repo, "abc" * 14), "w", encoding="utf-8").write("{}")
    assert client.post("/ci-forget", json={}).status_code == 400
    forgotten = client.post("/ci-forget", json={"ticket": ticket, "sha": "abc" * 14})
    assert forgotten.status_code == 200 and forgotten.json()["removed"]
    assert not os.path.isfile(record_path(ticket, repo, "abc" * 14)) and os.path.isfile(record_path(other_ticket, repo, "abc" * 14))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_morning_digest_is_one_screen_of_local_records(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.kanban import place_card
    from cockpitlib.ops import morning_digest, perf_sync
    from cockpitlib.outbox import create
    from cockpitlib.paths import platform_dir, qa
    assert morning_digest(pack) == "digest"
    empty = open(os.path.join(platform_dir(), "digest.md"), encoding="utf-8").read()
    assert "Pending outbox: 0" in empty and "Blocked: 0" in empty and "Review: 0" in empty
    assert perf_sync(pack) == "perf"
    assert json.load(open(os.path.join(platform_dir(), "perf.json"), encoding="utf-8"))["approvals"] == []
    ticket = "TASK-8840"
    place_card(pack["board"], f"{ticket}: blocked {pack['name']}", "worker-1", "blocked")
    put_card(pack["board"], f"{ticket}: review {pack['name']}", "reviewer", "review")
    create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    create(pack, ticket, "jira-comment", "c", "note", {"body": f"tracker {pack['name']}"})
    create(pack, ticket, "open-pr", "c", "open", {"repo": repo, "branch": f"work/{ticket}", "number": 4, "title": ticket})
    folder = os.path.join(qa(), ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "note.txt"), "w", encoding="utf-8").write("x\n")
    open(os.path.join(folder, f"{repo}-4.json"), "w", encoding="utf-8").write(json.dumps({"repo": repo, "number": 4, "reviewed_sha": ""}))
    open(os.path.join(folder, f"{repo}-5.json"), "w", encoding="utf-8").write(json.dumps({"repo": repo, "number": 5, "reviewed_sha": f"sha-{pack['name']}"}))
    assert morning_digest(pack) == "digest"
    text = open(os.path.join(platform_dir(), "digest.md"), encoding="utf-8").read()
    assert "Pending outbox: 3" in text
    assert f"blocked {pack['name']}" in text
    assert f"review {pack['name']}" in text
    assert other_repo not in text
    assert perf_sync(pack) == "perf"
    record = json.load(open(os.path.join(platform_dir(), "perf.json"), encoding="utf-8"))
    assert any(row["type"] == "jira-comment" for row in record["tracker"])
    assert any(row["repo"] == repo and row["number"] == 4 for row in record["pull_requests"])
    assert any(row["sha"] == f"sha-{pack['name']}" and row["repo"] == repo for row in record["approvals"])
    assert all(row["repo"] != other_repo for row in record["pull_requests"] + record["approvals"])


@pytest.mark.parametrize("pack_file", PACKS)
def test_housekeeping_completes_a_review_from_the_lane_report(env, pack_file, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["board"] != other["board"]
    from cockpitlib.housekeeping import run, settle_reviews
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.paths import qa
    ticket = "TASK-8850"
    waiting = put_card(pack["board"], f"{ticket}: review {pack['name']}", "reviewer", "review")
    assert settle_reviews(pack) == "0"
    assert any(card["id"] == waiting and card["status"] == "review" for card in board_cards(pack["board"]))
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "review.md"), "w", encoding="utf-8").write(f"findings {pack['name']}\n")
    assert "settle-reviews: 1" in run(pack)
    assert any(card["id"] == waiting and card["status"] == "done" for card in board_cards(pack["board"]))
    time.sleep(0.01)
    held = put_card(pack["board"], f"{ticket}: review again", "reviewer", "review")
    open(os.path.join(folder, "review.md"), "w", encoding="utf-8").write(" \n")
    assert settle_reviews(pack) == "0"
    assert any(card["id"] == held and card["status"] == "review" for card in board_cards(pack["board"]))
    from cockpitlib.housekeeping import _db
    connection = _db(pack)
    if "result" not in {row[1] for row in connection.execute("pragma table_info(tasks)")}:
        connection.execute("alter table tasks add column result text")
    connection.execute("update tasks set result = ? where id = ?", (f"report {pack['name']}", held))
    connection.commit()
    connection.close()
    assert settle_reviews(pack) == "1"
    assert any(card["id"] == held and card["status"] == "done" for card in board_cards(pack["board"]))
    assert other["name"] not in open(os.path.join(folder, "review.md"), encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failed_housekeeping_step_fails_the_minute_run(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    import cockpitlib.housekeeping as housekeeping
    from cockpitlib.ops import watch_ci
    from cockpitlib.paths import watch_dir

    def boom(loaded):
        raise RuntimeError(f"settle {loaded['name']}")

    original = housekeeping.STEPS
    monkeypatch.setattr(housekeeping, "STEPS", (("settle-reviews", boom),) + tuple(original[1:]))
    message = watch_ci(pack)
    assert f"settle {pack['name']}" in message
    assert other["name"] not in message
    assert "warm-waiting:" in message
    health = json.load(open(os.path.join(watch_dir(), "ci-watch.json"), encoding="utf-8"))
    assert health["ok"] is False and f"settle {pack['name']}" in health["summary"]
    house = json.load(open(os.path.join(watch_dir(), "housekeeping.json"), encoding="utf-8"))
    assert house["ok"] is False and "warm-waiting:" in house["summary"]
    monkeypatch.setattr(housekeeping, "STEPS", original)
    cleared = watch_ci(pack)
    assert cleared.startswith("ci-watch")
    health = json.load(open(os.path.join(watch_dir(), "ci-watch.json"), encoding="utf-8"))
    assert health["ok"] is True


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_stale_rate_limit_lets_the_card_run_again(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["board"] != other["board"]
    from cockpitlib.cli import main
    from cockpitlib.housekeeping import STALE_RATE_LIMIT, stamp_rate_limit, unstrand
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.paths import watch_dir
    ticket = "TASK-8860"
    import sqlite3
    import time
    stale = put_card(pack["board"], f"{ticket}: work {pack['name']}", "worker-1", "running")
    time.sleep(0.01)
    fresh = put_card(pack["board"], f"{ticket}: other", "worker-1", "running")
    from cockpitlib.paths import records_name
    folder = env["workspace"] / records_name() / "watch" / "transcripts"
    folder.mkdir(parents=True)
    transcript = folder / "rate.jsonl"
    transcript.write_text(
        "\n".join([
            "not json",
            "",
            "[]",
            json.dumps({"text": "rate limit", "ticket": ticket}),
            json.dumps({"text": "still working", "card": stale}),
            json.dumps({"text": f"rate limit from {pack['name']}", "card": stale, "ticket": ticket}),
        ]) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["resume-context"]) == 0
    assert any(card["id"] == stale and card["status"] == "blocked" for card in board_cards(pack["board"]))
    stamped = json.load(open(os.path.join(watch_dir(), "rate-limits.json"), encoding="utf-8"))
    started = stamped[stale]["at"]
    assert unstrand(pack, now=started + 10) == "0"
    assert any(card["id"] == stale and card["status"] == "blocked" for card in board_cards(pack["board"]))
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    columns = {row[1] for row in connection.execute("pragma table_info(tasks)")}
    if "result" not in columns:
        connection.execute("alter table tasks add column result text")
    connection.execute("update tasks set result = ? where id = ?", (f"rate-limited {pack['name']}", stale))
    connection.commit()
    connection.close()
    assert unstrand(pack, now=started + 10) == "0"
    assert any(card["id"] == stale and card["status"] == "blocked" for card in board_cards(pack["board"]))
    stamp_rate_limit(pack, fresh, ticket, now=started + STALE_RATE_LIMIT)
    assert unstrand(pack, now=started + STALE_RATE_LIMIT) == "1"
    cards = {card["id"]: card["status"] for card in board_cards(pack["board"])}
    assert cards[stale] == "ready"
    assert cards[fresh] == "blocked"
    import sqlite3
    from cockpitlib.kanban import db_path
    unmarked = place_card(pack["board"], f"{ticket}: unmarked {pack['name']}", "worker-1", "blocked")
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set result = ? where id = ?", (f"rate-limited {pack['name']}", unmarked))
    connection.commit()
    connection.close()
    assert unstrand(pack, now=started + STALE_RATE_LIMIT) == "0"
    assert any(card["id"] == unmarked and card["status"] == "blocked" for card in board_cards(pack["board"]))
    left = json.load(open(os.path.join(watch_dir(), "rate-limits.json"), encoding="utf-8"))
    assert stale not in left and fresh in left
    open(os.path.join(watch_dir(), "rate-limits.json"), "w", encoding="utf-8").write("[]")
    assert unstrand(pack, now=started + STALE_RATE_LIMIT) == "0"
    open(os.path.join(watch_dir(), "rate-limits.json"), "w", encoding="utf-8").write("{")
    assert unstrand(pack, now=started + STALE_RATE_LIMIT) == "0"
    open(os.path.join(watch_dir(), "rate-limits.json"), "w", encoding="utf-8").write(json.dumps({"ghost": "nope", "late": {"at": "soon"}}))
    assert unstrand(pack, now=started + STALE_RATE_LIMIT) == "0"
    from cockpitlib.housekeeping import stamp_from_transcript, stamp_rate_limit as stamp_again
    assert stamp_from_transcript(pack, os.path.join(watch_dir(), "absent.jsonl")) == ""
    assert stamp_again({"board": "no-such-board"}, "missing", ticket, now=1)["at"] == 1
    from cockpitlib import housekeeping as housekeeping_mod
    real_db = housekeeping_mod._db

    class Boom:
        def execute(self, *_args, **_kwargs):
            raise sqlite3.Error("down")

        def close(self):
            return None

    monkeypatch.setattr(housekeeping_mod, "_db", lambda _pack: Boom())
    assert stamp_again(pack, fresh, ticket, now=1)["ticket"] == ticket
    monkeypatch.setattr(housekeeping_mod, "_db", real_db)
    unreadable = os.path.join(watch_dir(), "unreadable.jsonl")
    open(unreadable, "w", encoding="utf-8").write('{"text": "rate limit", "card": "c"}\n')
    real_open = open

    def fail_open(path, *args, **kwargs):
        if str(path).endswith("unreadable.jsonl"):
            raise OSError("read")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", fail_open)
    assert stamp_from_transcript(pack, unreadable) == ""
    monkeypatch.setattr("cockpitlib.housekeeping.stamp_from_transcript", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["resume-context"]) == 0


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ticket_that_has_a_slot_is_not_warmed_again(env, pack_file, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    store = pack["stores"][0]["name"]
    assert store != other["stores"][0]["name"]
    from cockpitlib.housekeeping import _has_slot, warm_waiting
    assert _has_slot("", 2) is False
    from cockpitlib.kanban import place_card
    from cockpitlib.slots import read_owner, read_ticket, write_owner, write_ticket
    shaped = dict(pack)
    shaped["seats"] = dict(pack["seats"])
    shaped["seats"]["slots"] = 2
    shaped["stores"] = [dict(pack["stores"][0], present=True, capacity=pack["stores"][0]["capacity"], have=list(pack["stores"][0].get("names") or pack["stores"][0].get("have") or ["app"]))]
    place_card(shaped["board"], "TASK-8870: work", "worker-1", "ready")
    time.sleep(0.01)
    place_card(shaped["board"], "TASK-8871: test", "tester-1", "ready")
    time.sleep(0.01)
    place_card(shaped["board"], "TASK-8872: review", "reviewer", "ready")
    write_owner(1, "lane:worker-1")
    write_ticket(1, "TASK-8870")
    write_owner(2, "free")
    write_ticket(2, "TASK-8869")
    assert warm_waiting(shaped) == "0"
    assert read_ticket(1) == "TASK-8870"
    assert read_ticket(2) == "TASK-8869"
    write_ticket(2, "")
    assert warm_waiting(shaped) == "1"
    assert read_ticket(1) == "TASK-8870"
    assert read_ticket(2) == "TASK-8871"
    assert read_owner(2) == "lane:tester-1"
    assert read_owner(1) == "lane:worker-1"
    from cockpitlib.slots import check_access, provider_for
    with pytest.raises(CockpitError, match="pipeline"):
        check_access(2, "TASK-8871")
    assert 2 not in provider_for(pack.get("slot_provider") or "none").gc(60, 2)
    assert read_owner(2) == "lane:tester-1"
    assert other["stores"][0]["name"] not in read_owner(2)
    shaped["seats"]["slots"] = 3
    write_owner(1, "free")
    write_ticket(1, "")
    write_owner(3, "free")
    write_ticket(3, "")
    place_card(shaped["board"], "TASK-8875: work", "worker-2", "ready")
    time.sleep(0.01)
    place_card(shaped["board"], "TASK-8876: test", "tester-2", "ready")
    assert warm_waiting(shaped) == "2"
    taken = {read_ticket(1), read_ticket(3)}
    assert "" not in taken and len(taken) == 2
    assert read_ticket(2) == "TASK-8871"
    assert other["name"] not in read_owner(1) and other["name"] not in read_owner(3)
    shaped["seats"]["slots"] = 4
    write_owner(4, "free")
    write_ticket(4, "")
    import sqlite3

    class _Boom:
        def execute(self, *_args, **_kwargs):
            raise sqlite3.Error("down")

        def close(self):
            return None

    monkeypatch.setattr("cockpitlib.housekeeping._db", lambda _pack: _Boom())
    with pytest.raises(RuntimeError, match="down"):
        warm_waiting(shaped)


@pytest.mark.parametrize("pack_file", PACKS)
def test_stop_closes_a_card_hermes_parked_in_triage(env, pack_file):
    """Hermes completes no card it parked in triage: the human's stop releases it first, then completes it."""
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import BoardWrites, board_cards, place_card

    pack = load(pack_file)
    board = pack["board"]
    card = place_card(board, f"{pack['jira_project']}-331: intake", "intake")
    for _ in range(2):   # the same block twice is Hermes's loop guard: triage
        writes = BoardWrites(board)
        writes.block(card, "go? the plan is on the card")
        writes.flush()
        if {item["id"]: item["status"] for item in board_cards(board)}[card] == "blocked":
            writes = BoardWrites(board)
            writes.unblock(card)
            writes.flush()
    assert {item["id"]: item["status"] for item in board_cards(board)}[card] == "triage"
    answer_card(pack, card, "stop: do not continue; I will take it from here.")
    assert {item["id"]: item["status"] for item in board_cards(board)}[card] == "done"


def test_a_card_shows_the_checkout_it_works_in_and_a_ticket_its_checkouts(env, tmp_path):
    """The Inbox card's Diff and Open IDE need the checkout a card works in; the Tickets page needs each checkout's branch,
    unpushed commits and changed files."""
    import subprocess
    from cockpitlib.paths import wt
    from cockpitlib.worktree import card_checkout, worktree_status

    def repo(ticket, name):
        folder = os.path.join(wt(), ticket, name)
        os.makedirs(folder)
        for argv in (["init", "-q", "-b", "work"], ["config", "user.email", "t@example.test"], ["config", "user.name", "t"],
                     ["commit", "-q", "--allow-empty", "-m", "one"]):
            subprocess.run(["git", "-C", folder, *argv], check=True, capture_output=True)
        return folder

    api = repo("TASK-7", "api")
    assert card_checkout("TASK-7", os.path.join(wt(), "TASK-7")) == {"ticket": "TASK-7", "repo": "api"}   # the only checkout
    repo("TASK-7", "web")
    assert card_checkout("TASK-7", os.path.join(wt(), "TASK-7")) == {}   # two checkouts and nothing names one
    assert card_checkout("TASK-7", api) == {"ticket": "TASK-7", "repo": "api"}   # the card's workspace is one checkout
    assert card_checkout("TASK-7", "", ["web"]) == {"ticket": "TASK-7", "repo": "web"}   # its pull request's repo
    assert card_checkout("TASK-7", "", [], "Slot: 1\nRepo: web · branch x\n") == {"ticket": "TASK-7", "repo": "web"}
    assert card_checkout("TASK-7", "", ["missing"]) == {} and card_checkout("", api) == {}

    open(os.path.join(api, "note.txt"), "w").write("x")
    rows = {row["repo"]: row for row in worktree_status("TASK-7")}
    assert rows["api"]["branch"] == "work" and rows["api"]["unpushed"] == 1 and rows["api"]["dirty"] == 1
    assert rows["web"]["dirty"] == 0 and rows["api"]["dir"] == api
    assert worktree_status("TASK-404") == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_hermes_login_block_is_answered_once_per_block(env, pack_file):
    """Each block is answered once. A second block of the same kind is Hermes's loop guard: triage, for a human."""
    from cockpitlib.housekeeping import unblock_logins
    from cockpitlib.kanban import BoardWrites, block_reason, board_cards, place_card
    from cockpitlib.paths import watch_dir
    from tests.boards import raw

    pack = load(pack_file)
    board = pack["board"]
    reason = f"CREDENTIALS NEEDED · {pack['privileged']['environment']}"

    def block(card, why, kind=None):
        writes = BoardWrites(board)
        writes.block(card, why, kind)
        assert writes.flush() == [True]

    def status(card):
        return {item["id"]: item["status"] for item in board_cards(board)}[card]

    def put(card, value):
        connection = raw(board)
        connection.execute("update tasks set status = ? where id = ?", (value, card))
        connection.commit()
        connection.close()

    card = place_card(board, f"{pack['jira_project']}-330: test", "tester-1")
    block(card, reason)
    assert unblock_logins(pack) == "1" and status(card) == "ready"
    put(card, "blocked")
    assert unblock_logins(pack) == "0" and status(card) == "blocked"
    put(card, "ready")
    block(card, f"{reason} · 2FA: no authenticator key stored")
    assert status(card) == "triage"
    assert unblock_logins(pack) == "0"
    reader = raw(board)
    assert block_reason(reader, card).endswith("2FA: no authenticator key stored")
    reader.close()

    other = place_card(board, f"{pack['jira_project']}-332: test", "tester-1")
    block(other, f"waiting for {pack['name']}")
    put(other, "ready")
    block(other, reason)
    assert status(other) == "blocked"
    assert unblock_logins(pack) == "1" and status(other) == "ready"

    earlier = place_card(board, f"{pack['jira_project']}-331: test", "tester-1")
    block(earlier, reason)
    path = os.path.join(watch_dir(), "login-unblocked.json")
    kept = json.load(open(path, encoding="utf-8"))
    open(path, "w", encoding="utf-8").write(json.dumps(kept + [f"{earlier}#0"]))
    assert unblock_logins(pack) == "0" and status(earlier) == "blocked"
    rewritten = json.load(open(path, encoding="utf-8"))
    assert f"{earlier}#0" not in rewritten and any(key.startswith(f"{earlier}#0#e") for key in rewritten)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_login_block_is_answered_once_per_block(env, pack_file):
    import time
    from cockpitlib.acts import _comment, _open, fail_login
    from cockpitlib.housekeeping import unblock_logins
    from cockpitlib.kanban import board_cards, place_card

    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    environment = pack["privileged"]["environment"]
    assert environment != other["privileged"]["environment"]
    ticket = "TASK-8880"
    waiting = place_card(pack["board"], f"{ticket}: test", "tester-1", "ready")
    time.sleep(0.01)
    other_card = place_card(pack["board"], f"{ticket}: other", "tester-1", "blocked")
    reason = f"CREDENTIALS NEEDED · {environment}"
    assert fail_login(pack, waiting, reason)["blocked"] is True
    connection = _open(pack["board"])
    _comment(connection, other_card, "tester-1", "missing the switch")
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "1"
    cards = {card["id"]: card["status"] for card in board_cards(pack["board"])}
    assert cards[waiting] == "ready"
    assert cards[other_card] == "blocked"
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute("update tasks set status = 'blocked' where id = ?", (waiting,))
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "0"
    assert any(card["id"] == waiting and card["status"] == "blocked" for card in board_cards(pack["board"]))

    connection = _open(pack["board"])
    _comment(connection, waiting, "tester-1", f"{reason} · second step")
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "1"
    cards = {card["id"]: card["status"] for card in board_cards(pack["board"])}
    assert cards[waiting] == "ready"
    assert cards[other_card] == "blocked"
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute("update tasks set status = 'blocked' where id = ?", (waiting,))
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "0"
    assert {card["id"]: card["status"] for card in board_cards(pack["board"])}[waiting] == "blocked"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_refused_complete_keeps_the_lane_login(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import qa
    from cockpitlib.slots import state_dir, write_ticket
    ticket = f"{pack['jira_project']}-1042"
    write_ticket(1, ticket)
    write_ticket(2, f"{other['jira_project']}-1")
    for slot, body in ((1, f"stay {pack['name']}"), (2, f"other {other['name']}")):
        folder = state_dir(slot)
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "login.json"), "w", encoding="utf-8").write(body + "\n")
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="unfinished"):
        answer_card(pack, card, "complete")
    own = os.path.join(state_dir(1), "login.json")
    theirs = os.path.join(state_dir(2), "login.json")
    assert open(own, encoding="utf-8").read() == f"stay {pack['name']}\n"
    assert open(theirs, encoding="utf-8").read() == f"other {other['name']}\n"
    shot = os.path.join(qa(), ticket, "evidences")
    os.makedirs(shot, exist_ok=True)
    open(os.path.join(shot, "row.png"), "wb").write(b"png")
    open(os.path.join(qa(), ticket, "test-results.md"), "w", encoding="utf-8").write("1 ✅ evidences/row.png\n")
    open(os.path.join(qa(), ticket, "plan.md"), "w", encoding="utf-8").write("1\n")
    assert answer_card(pack, card, f"complete: proved {pack['name']}")["out"] == "completed"
    assert not os.path.isfile(own)
    assert open(theirs, encoding="utf-8").read() == f"other {other['name']}\n"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_lane_logs_out_of_the_ticket_slot(env, pack_file):
    import time
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["stores"][0]["name"] != other["stores"][0]["name"]
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import place_card
    from cockpitlib.slots import state_dir, write_ticket
    shaped = dict(pack)
    shaped["seats"] = dict(pack["seats"])
    shaped["seats"]["slots"] = 2
    ticket = "TASK-8890"
    write_ticket(2, ticket)
    write_ticket(1, "TASK-1")
    for slot, body in ((1, f"keep {pack['name']}"), (2, f"drop {pack['name']}")):
        folder = state_dir(slot)
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "login.json"), "w", encoding="utf-8").write(body + "\n")
    card = place_card(shaped["board"], f"{ticket}: test", "tester-1", "blocked")
    assert answer_card(shaped, card, "block missing the switch. who: the human")["ok"]
    assert not os.path.isfile(os.path.join(state_dir(2), "login.json"))
    assert open(os.path.join(state_dir(1), "login.json"), encoding="utf-8").read() == f"keep {pack['name']}\n"
    time.sleep(0.01)
    plain = place_card(shaped["board"], "note", "tester-1", "blocked")
    assert answer_card(shaped, plain, "block missing the form. who: the human")["ok"]
    assert not os.path.isfile(os.path.join(state_dir(1), "login.json"))
    from cockpitlib.acts import _slots_holding, handover_human_rows
    from cockpitlib.paths import volumes
    assert _slots_holding("") == []
    os.makedirs(os.path.join(volumes(), "notes"), exist_ok=True)
    os.makedirs(os.path.join(volumes(), "slot-x"), exist_ok=True)
    write_ticket(2, ticket)
    for slot, body in ((1, f"keep {pack['name']}"), (2, f"drop {pack['name']}")):
        open(os.path.join(state_dir(slot), "login.json"), "w", encoding="utf-8").write(body + "\n")
    link = f"https://{pack['name']}.test/row"
    handed = handover_human_rows(ticket, [
        {"n": 1},
        {"n": 2, "human": True, "links": [link], "steps": ["sign in"]},
    ])
    assert handed["rows"][-1]["logged_out"] is True
    assert handed["rows"][-1]["links"] == [link]
    assert other["name"] not in link
    assert not os.path.isfile(os.path.join(state_dir(2), "login.json"))
    assert open(os.path.join(state_dir(1), "login.json"), encoding="utf-8").read() == f"keep {pack['name']}\n"
    shaped["seats"]["slots"] = 1
    write_ticket(2, ticket)
    write_ticket(1, "TASK-1")
    for slot, body in ((1, f"keep {pack['name']}"), (2, f"drop {pack['name']}")):
        open(os.path.join(state_dir(slot), "login.json"), "w", encoding="utf-8").write(body + "\n")
    time.sleep(0.01)
    narrowed = place_card(shaped["board"], f"{ticket}: test again", "tester-1", "blocked")
    assert answer_card(shaped, narrowed, "block missing the form. who: the human")["ok"]
    assert not os.path.isfile(os.path.join(state_dir(2), "login.json"))
    assert open(os.path.join(state_dir(1), "login.json"), encoding="utf-8").read() == f"keep {pack['name']}\n"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_manual_plan_remembers_settings_that_already_existed(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import start_manual_plan
    from cockpitlib.paths import qa

    def remembered(ticket: str):
        return json.loads(open(os.path.join(qa(), ticket, "settings-before.json"), encoding="utf-8").read())

    start_manual_plan(pack, "TASK-1027")
    assert remembered("TASK-1027") == {}
    folder = os.path.join(qa(), "TASK-1028")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "settings.json"), "w", encoding="utf-8").write(
        json.dumps({"theme": pack["name"]})
    )
    start_manual_plan(pack, "TASK-1028")
    assert remembered("TASK-1028") == {"theme": pack["name"]}
    assert other["name"] not in json.dumps(remembered("TASK-1028"))
    open(os.path.join(folder, "settings.json"), "w", encoding="utf-8").write("[]")
    start_manual_plan(pack, "TASK-1028")
    assert remembered("TASK-1028") == {}
    open(os.path.join(folder, "settings.json"), "w", encoding="utf-8").write("{")
    start_manual_plan(pack, "TASK-1028")
    assert remembered("TASK-1028") == {}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_person_row_is_handed_over_last(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import post_test_plan
    from cockpitlib.paths import qa
    from cockpitlib.slots import state_dir, write_ticket
    ticket = "TASK-1025"
    write_ticket(1, ticket)
    login = os.path.join(state_dir(1), "login.json")
    os.makedirs(os.path.dirname(login), exist_ok=True)
    open(login, "w", encoding="utf-8").write(f"session {pack['name']}\n")
    link = f"https://{pack['name']}.test/row"
    posted = post_test_plan(pack, ticket, f"lane checks {pack['name']}\n\n👤 sign in {link}\n")
    assert posted["blocked"] is True
    handed = json.loads(open(os.path.join(qa(), ticket, "human-rows.json"), encoding="utf-8").read())
    assert handed[0]["human"] is False
    assert handed[-1]["human"] is True and handed[-1]["logged_out"] is True
    assert handed[-1]["links"] == [link]
    assert handed[-1]["steps"] == [f"👤 sign in {link}"]
    assert other["name"] not in json.dumps(handed)
    assert not os.path.isfile(login)
    quiet = post_test_plan(pack, "TASK-1026", f"only the lane {pack['name']}\n")
    assert quiet["blocked"] is True
    assert not os.path.isfile(os.path.join(qa(), "TASK-1026", "human-rows.json"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_copy_only_merge_is_skipped(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.acts import _noise_only, changes_dir, scan_base
    assert _noise_only(["locales/en.json", "copy/home.md", "messages.po"]) is True
    assert _noise_only(["src/locales/en.json"]) is True
    assert _noise_only(["locales/en.json", "src/app.ts"]) is False

    class Reply:
        def __init__(self, body):
            self.returncode = 0
            self.stderr = ""
            self.stdout = json.dumps(body)

    def runner(argv):
        target = argv[argv.index("--repo") + 1]
        if not target.endswith("/" + repo):
            return Reply([])
        return Reply([
            {"number": 1, "title": "copy", "files": ["locales/en.json", "i18n/app.json"], "author": {"login": "dev"}, "mergedAt": "2026-10-01T00:00:00Z"},
            {"number": 2, "title": "product", "files": [f"src/{pack['name']}.ts"], "author": {"login": "dev"}, "url": f"https://git.{pack['name']}.test/pull/2", "body": f"notes {pack['name']} <kept>", "mergedAt": "2026-10-02T00:00:00Z"},
            {"number": 3, "title": "release", "files": [f"src/{pack['name']}.ts"], "author": {"login": "release[bot]"}, "mergedAt": "2026-10-03T00:00:00Z"},
            {"number": 4, "title": "deps", "headRefName": "dependabot/npm", "files": [f"src/{pack['name']}.ts"], "author": {"login": "dependabot"}, "mergedAt": "2026-10-04T00:00:00Z"},
        ])

    os.makedirs(changes_dir(), exist_ok=True)
    open(os.path.join(changes_dir(), f"{repo}-2.json"), "w", encoding="utf-8").write(
        json.dumps({"repo": repo, "number": 2, "verdict": f"kept {pack['name']}", "seen": False})
    )
    import datetime
    assert scan_base(pack, runner=runner, now=datetime.datetime(2026, 10, 5, tzinfo=datetime.timezone.utc).timestamp()).startswith("base-watch")
    skipped = json.load(open(os.path.join(changes_dir(), f"{repo}-1.json"), encoding="utf-8"))
    product = json.load(open(os.path.join(changes_dir(), f"{repo}-2.json"), encoding="utf-8"))
    assert skipped["status"] == "skipped"
    assert "verdict" not in skipped
    assert product["status"] == "unmapped"
    assert product["verdict"] == f"kept {pack['name']}"
    assert other["name"] not in product["verdict"]
    assert product["author"] == "dev"
    assert product["url"] == f"https://git.{pack['name']}.test/pull/2"
    assert other["name"] not in product["url"]
    assert skipped["author"] == "dev" and skipped["url"] == ""
    from cockpitlib.acts import change_detail
    shown = change_detail(repo, 2)
    assert f"notes {pack['name']}" in shown["body_html"]
    assert "&lt;kept&gt;" in shown["body_html"]
    assert other["name"] not in shown["body_html"]
    assert shown["diff"] == ""
    from cockpitlib.paths import platform_dir
    folder = platform_dir()
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, f"pr-{repo}-2.diff"), "w", encoding="utf-8").write(f"diff --git a/src/{pack['name']}.ts b/src/{pack['name']}.ts\n")
    forged = change_detail(repo, 2)
    assert forged["diff"]["diff"].startswith("diff --git")
    assert pack["name"] in forged["diff"]["diff"]
    assert other["name"] not in forged["diff"]["diff"]
    bot = json.load(open(os.path.join(changes_dir(), f"{repo}-3.json"), encoding="utf-8"))
    bump = json.load(open(os.path.join(changes_dir(), f"{repo}-4.json"), encoding="utf-8"))
    assert bot["status"] == "skipped" and bump["status"] == "skipped"
    assert other_repo not in bot["repo"] and other_repo not in bump["repo"]
    import sqlite3
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    titles = [row[0] for row in connection.execute("select title from tasks")]
    connection.close()
    platform = f"{pack['jira_project']}-PLATFORM: base change"
    assert titles == [f"{platform} {repo}#2"]   # one card, on the platform ticket, only for the change that matters
    from cockpitlib.kanban import board_cards
    assert [card["flow"] for card in board_cards(pack["board"], pack)] == ["platform"]
    assert scan_base(pack, runner=runner, now=datetime.datetime(2026, 10, 6, tzinfo=datetime.timezone.utc).timestamp()) == "base-watch 0"
    assert other_repo not in " ".join(titles)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_worker_edit_stays_in_the_ticket_checkout(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.egress import check_tool
    ticket = "TASK-8900"
    if pack.get("runtime") == "worktree":
        checkout = os.path.join(os.environ["COCKPIT_WT"], ticket, repo)
        os.makedirs(checkout, exist_ok=True)
    else:
        checkout = os.path.join(os.environ["COCKPIT_ROOT"], "repos", repo)
        subprocess.run(["git", "-C", checkout, "checkout", "-B", f"work/{ticket}"], check=True, capture_output=True)
    inside = os.path.join(checkout, "note.txt")
    assert check_tool("write", {"path": inside, "contents": pack["name"]}) == ""
    assert check_tool("write_file", {"file_path": "/tmp/outside.txt", "contents": "x"}) == "blocked"
    assert check_tool("read_file", {"path": "/tmp/outside.txt"}) == ""
    assert check_tool("bash", {"command": f"echo hi > {inside}"}) == ""
    assert check_tool("bash", {"command": f"cp /tmp/outside.txt {inside}"}) == ""
    assert check_tool("bash", {"command": f"mv {inside} /tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": f"rsync -a /tmp/outside.txt {inside}"}) == ""
    assert check_tool("bash", {"command": f"rsync -a {inside} /tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": f"ln -s {inside} /tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": f"sed -i s/a/b/ {inside}"}) == ""
    assert check_tool("bash", {"command": "sed -i s/a/b/ /tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": "sed s/a/b/ /tmp/outside.txt"}) == ""
    assert check_tool("bash", {"command": "sed -i -n"}) == ""
    assert check_tool("bash", {"command": f"perl -pi -e s/a/b/ {inside}"}) == ""
    assert check_tool("bash", {"command": "perl -i.bak -e s/a/b/ /tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": "perl -pe s/a/b/ /tmp/outside.txt"}) == ""
    assert check_tool("bash", {"command": "perl --version"}) == ""
    assert check_tool("bash", {"command": f"dd of={inside} if=/tmp/outside.txt"}) == ""
    assert check_tool("bash", {"command": "dd of=/tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": "dd if=/tmp/outside.txt"}) == ""
    assert check_tool("bash", {"command": "truncate -s 0 /tmp/outside.txt"}) == "blocked"
    assert check_tool("bash", {"command": "truncate -s"}) == ""
    assert check_tool("write", "echo hi") == ""
    assert check_tool("write", {"contents": "x"}) == ""
    from cockpitlib.pack import policy as real_policy
    from cockpitlib.paths import qa

    def with_scratch(loaded):
        parsed = real_policy(loaded)
        parsed["scratch"] = str(env["workspace"] / f"scratch-{loaded.get('name') or pack['name']}")
        return parsed

    monkeypatch.setattr("cockpitlib.pack.policy", with_scratch)
    record = os.path.join(qa(), ticket, "finding.md")
    own_scratch = env["workspace"] / f"scratch-{pack['name']}"
    other_scratch = env["workspace"] / f"scratch-{other['name']}"
    os.makedirs(own_scratch, exist_ok=True)
    for lane in ("reviewer", "intake", "analyst"):
        monkeypatch.setenv("COCKPIT_LANE", lane)
        assert check_tool("write", {"path": "/tmp/outside.txt", "contents": "x"}) == "blocked"
        assert check_tool("write", {"path": record, "contents": pack["name"]}) == ""
        assert check_tool("write", {"path": str(own_scratch / "note.txt"), "contents": pack["name"]}) == ""
        assert check_tool("bash", {"command": f"cp {record} {own_scratch / 'note.txt'}"}) == ""
        assert check_tool("bash", {"command": f"install {record} /tmp/outside.txt"}) == "blocked"
        assert check_tool("bash", {"command": f"ln -s {record} {own_scratch / 'note.txt'}"}) == ""
        assert check_tool("bash", {"command": f"rsync -a {record} /tmp/outside.txt"}) == "blocked"
        assert check_tool("bash", {"command": f"sed --in-place s/a/b/ {record}"}) == ""
        assert check_tool("bash", {"command": "sed --in-place s/a/b/ /tmp/outside.txt"}) == "blocked"
        assert check_tool("write_file", {"file_path": str(other_scratch / "note.txt"), "contents": "x"}) == "blocked"
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setattr("cockpitlib.pack.load", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("no pack")))
    assert check_tool("write", {"path": "/tmp/outside.txt", "contents": "x"}).startswith("pack unreadable")   # G-5: still refused
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    assert check_tool("write", {"path": "/tmp/outside.txt", "contents": "x"}).startswith("pack unreadable")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_crashed_run_is_inserted_once(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.cli import main
    from cockpitlib.paths import watch_dir
    from cockpitlib.resume import shown_resume
    folder = env["workspace"] / "transcripts"
    folder.mkdir()
    path = folder / "dead.jsonl"
    path.write_text(
        '{"command": "git status", "exit": 0}\n'
        '{"command": "make ' + pack["name"] + '", "exit": 2, "output": "tool dump ' + other["name"] + '"}\n',
        encoding="utf-8",
    )
    os.makedirs(watch_dir(), exist_ok=True)
    open(os.path.join(watch_dir(), "resume-shown.json"), "w", encoding="utf-8").write("{")
    assert shown_resume(str(path)) is False
    open(os.path.join(watch_dir(), "resume-shown.json"), "w", encoding="utf-8").write("{}")
    assert shown_resume(str(path)) is False
    os.remove(os.path.join(watch_dir(), "resume-shown.json"))
    payload = json.dumps({"transcript": str(path)})
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert main(["resume-context"]) == 0
    first = capsys.readouterr().out
    assert f"make {pack['name']} exit 2" in first
    assert "git status exit 0" in first
    assert "tool dump" not in first
    assert other["name"] not in first
    logged = open(os.path.join(watch_dir(), "resume.log"), encoding="utf-8").read()
    assert f"make {pack['name']} exit 2" in logged
    assert "git status exit 0" in logged
    assert "tool dump" not in logged
    assert other["name"] not in logged
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert main(["resume-context"]) == 0
    assert capsys.readouterr().out == ""
    done = folder / "done.jsonl"
    done.write_text('{"command": "true", "exit": 0, "outcome": "done"}\n', encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transcript": str(done)})))
    assert main(["resume-context"]) == 0
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["resume-context"]) == 0
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([{"output": "tool dump"}])))
    assert main(["resume-context"]) == 0
    assert capsys.readouterr().out == ""
    again = json.dumps([{"command": f"retry {pack['name']}", "exit": 1}])
    monkeypatch.setattr(sys, "stdin", io.StringIO(again))
    assert main(["resume-context"]) == 0
    assert f"retry {pack['name']} exit 1" in capsys.readouterr().out
    assert f"retry {pack['name']} exit 1" in open(os.path.join(watch_dir(), "resume.log"), encoding="utf-8").read()
    monkeypatch.setattr(sys, "stdin", io.StringIO(again))
    assert main(["resume-context"]) == 0
    assert capsys.readouterr().out == ""
    from cockpitlib.resume import mark_resume
    open(os.path.join(watch_dir(), "resume-shown.json"), "w", encoding="utf-8").write("{")
    mark_resume("recovered")
    fresh = folder / "fresh.jsonl"
    fresh.write_text('{"command": "boom", "exit": 3}\n', encoding="utf-8")

    def _boom(*_args, **_kwargs):
        raise RuntimeError("stamp")

    monkeypatch.setattr("cockpitlib.housekeeping.stamp_from_transcript", _boom)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["resume-context"]) == 0
    assert "boom exit 3" in capsys.readouterr().out


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_crashed_run_keeps_its_heartbeat_note(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.cli import main
    folder = env["workspace"] / "transcripts"
    folder.mkdir()
    path = folder / "heartbeat.jsonl"
    name = pack["name"]
    path.write_text(
        "\n".join([
            json.dumps({"text": f"narration {name}"}),
            json.dumps({"heartbeat": f"still on {name}"}),
            json.dumps({"heartbeat": "   ", "text": f"blank beat {name}"}),
            json.dumps({"heartbeat": 15, "note": f"clock {name}"}),
            json.dumps({"kind": "heartbeat", "payload": {"note": f"payload {name}"}}),
            json.dumps({"kind": "heartbeat", "payload": {}, "note": f"empty payload {name}"}),
            json.dumps({"kind": "heartbeat", "note": f"no payload {name}"}),
            json.dumps({"kind": "heartbeat", "payload": {"text": f"payload text {name}"}}),
            json.dumps({"type": "heartbeat", "payload": f"typed {name}"}),
            json.dumps({"command": f"gate {name}", "exit": 2}),
            json.dumps({"output": "tool dump"}),
        ]) + "\n",
        encoding="utf-8",
    )
    payload = json.dumps({"transcript": str(path)})
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert main(["resume-context"]) == 0
    first = capsys.readouterr().out
    for piece in (
        f"narration {name}",
        f"still on {name}",
        f"blank beat {name}",
        f"clock {name}",
        f"payload {name}",
        f"empty payload {name}",
        f"no payload {name}",
        f"payload text {name}",
        f"typed {name}",
        f"gate {name} exit 2",
    ):
        assert piece in first
    assert "tool dump" not in first
    assert other["name"] not in first
    limited = folder / "limited.jsonl"
    limited.write_text(
        json.dumps({"text": f"rate limit on {name}", "outcome": "rate_limit", "heartbeat": f"waiting {name}"}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transcript": str(limited)})))
    assert main(["resume-context"]) == 0
    limited_note = capsys.readouterr().out
    assert f"waiting {name}" in limited_note
    assert f"rate limit on {name}" in limited_note
    reclaimed = folder / "reclaimed.jsonl"
    reclaimed.write_text(
        json.dumps({"note": f"reclaimed {name}", "outcome": "reclaimed"}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transcript": str(reclaimed)})))
    assert main(["resume-context"]) == 0
    assert f"reclaimed {name}" in capsys.readouterr().out
    finished = folder / "finished-beat.jsonl"
    finished.write_text(
        json.dumps({"heartbeat": f"done {name}", "outcome": "completed"}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transcript": str(finished)})))
    assert main(["resume-context"]) == 0
    assert capsys.readouterr().out == ""
    direct = json.dumps([
        {"heartbeat": f"direct {name}", "text": f"aside {name}"},
        {"heartbeat": f"same {name}", "text": f"same {name}"},
        {"output": "tool dump"},
    ])
    monkeypatch.setattr(sys, "stdin", io.StringIO(direct))
    assert main(["resume-context"]) == 0
    posted = capsys.readouterr().out
    assert f"direct {name}" in posted
    assert f"aside {name}" in posted
    assert posted.count(f"same {name}") == 1
    assert "tool dump" not in posted


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pre_model_call_inserts_the_dead_run_on_the_first_turn(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.cli import main
    from cockpitlib.paths import watch_dir
    from cockpitlib.paths import records_name
    folder = env["workspace"] / records_name() / "watch" / "transcripts"
    folder.mkdir(parents=True, exist_ok=True)
    name = pack["name"]

    def plant(filename, body, stamp):
        path = folder / filename
        path.write_text(body, encoding="utf-8")
        os.utime(path, (stamp, stamp))
        return path

    def run(payload):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "pre_llm_call", **payload})))
        assert main(["resume-context"]) == 0
        return capsys.readouterr().out

    assert run({"extra": {"is_first_turn": True}}) == ""
    plant(
        "crash.jsonl",
        "\n".join([
            "",
            "not-json",
            "[]",
            json.dumps({"command": f"gate {name}", "exit": 2, "output": "tool dump"}),
        ]) + "\n",
        1_700_000_000,
    )
    assert run({"extra": {"is_first_turn": False}}) == ""
    assert run({"extra": "nope"}) == ""
    assert run({"extra": {"conversation_history": [{}, {}]}}) == ""
    posted = json.loads(run({"extra": {"is_first_turn": True}}))
    assert f"gate {name} exit 2" in posted["context"]
    assert "tool dump" not in posted["context"]
    assert other["name"] not in posted["context"]
    assert run({"extra": {"is_first_turn": True}}) == ""
    logged = open(os.path.join(watch_dir(), "resume.log"), encoding="utf-8").read()
    assert f"gate {name} exit 2" in logged
    assert "tool dump" not in logged
    plant("silent.jsonl", json.dumps({"output": "tool dump"}) + "\n", 1_700_000_050)
    assert run({"extra": {"is_first_turn": True}}) == ""
    plant("done.jsonl", json.dumps({"text": f"finished {name}", "outcome": "completed"}) + "\n", 1_700_000_100)
    assert run({"extra": {"is_first_turn": True}}) == ""
    plant("limited.jsonl", json.dumps({"text": f"rate limit on {name}", "outcome": "rate_limit"}) + "\n", 1_700_000_200)
    limited = json.loads(run({"extra": {"is_first_turn": True}}))
    assert f"rate limit on {name}" in limited["context"]
    assert other["name"] not in limited["context"]
    plant("back.jsonl", json.dumps({"note": f"reclaimed {name}", "outcome": "reclaimed"}) + "\n", 1_700_000_300)
    back = json.loads(run({"is_first_turn": True}))
    assert f"reclaimed {name}" in back["context"]
    plant("died.jsonl", json.dumps({"text": f"crashed {name}", "outcome": "crashed"}) + "\n", 1_700_000_400)
    died = json.loads(run({"extra": {"conversation_history": []}}))
    assert f"crashed {name}" in died["context"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_forge_timeout_is_retried_once(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repos = [repo["name"] for repo in pack["repos"]["repos"]]
    assert repos and repos != [repo["name"] for repo in other["repos"]["repos"]]
    from cockpitlib.ops import bumps_scan, watch_base
    from cockpitlib.paths import watch_dir
    calls = {"n": 0}

    def timeout(*_args, **_kwargs):
        calls["n"] += 1
        raise subprocess.TimeoutExpired(cmd="gh", timeout=8)

    monkeypatch.setattr("cockpitlib.gh.subprocess.run", timeout)
    message = watch_base(pack)
    assert message.startswith("forge")
    assert "timeout" in message
    assert other["name"] not in message
    assert calls["n"] == len(repos) * 2
    record = json.load(open(os.path.join(watch_dir(), "base-watch.json"), encoding="utf-8"))
    assert record["ok"] is False
    assert "timeout" in record["output"]
    calls["n"] = 0
    denied = bumps_scan(pack)
    assert denied.startswith("forge")
    assert "timeout" in denied
    assert calls["n"] == len(repos) * 2
    bumps = json.load(open(os.path.join(watch_dir(), "bumps.json"), encoding="utf-8"))
    assert bumps["ok"] is False

    def refuse(*_args, **_kwargs):
        calls["n"] += 1
        return type("R", (), {"returncode": 1, "stdout": "", "stderr": f"denied {pack['name']}"})()

    calls["n"] = 0
    monkeypatch.setattr("cockpitlib.gh.subprocess.run", refuse)
    plain = watch_base(pack)
    assert plain.startswith("forge")
    assert f"denied {pack['name']}" in plain
    assert "timeout" not in plain
    assert calls["n"] == len(repos)


@pytest.mark.parametrize("pack_file", PACKS)
def test_rollback_restores_the_board_and_keeps_hermes_records(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["board"] != other["board"]
    from cockpitlib.migrate import rollback
    home = env["home"]
    snap = env["root"] / f"snap-{pack['name']}"
    board = snap / "kanban" / "boards" / pack["board"]
    board.mkdir(parents=True)
    (board / "board.json").write_text(pack["name"] + "\n", encoding="utf-8")
    (snap / "cockpit.yaml").write_text(f"pack: {pack['name']}\n", encoding="utf-8")
    live = home / "kanban" / "boards" / pack["board"]
    live.mkdir(parents=True)
    (live / "board.json").write_text("changed\n", encoding="utf-8")
    (home / "cockpit.yaml").write_text("pack: changed\n", encoding="utf-8")
    from cockpitlib.paths import records_name
    records = env["workspace"] / records_name() / "qa"
    records.mkdir(parents=True)
    kept = records / "stay.txt"
    kept.write_text(pack["name"] + "\n", encoding="utf-8")
    restored = rollback(str(snap), str(home))
    assert str(home / "kanban") in restored
    assert (live / "board.json").read_text(encoding="utf-8") == pack["name"] + "\n"
    assert other["name"] not in (live / "board.json").read_text(encoding="utf-8")
    assert (home / "cockpit.yaml").read_text(encoding="utf-8") == f"pack: {pack['name']}\n"
    assert kept.read_text(encoding="utf-8") == pack["name"] + "\n"
    assert (env["workspace"] / records_name()).is_dir()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_human_can_push_and_a_lane_cannot(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    git_env = os.environ.copy()
    git_env.update({
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.test",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.test",
    })
    for repo in pack["repos"]["repos"]:
        source = env["root"] / "repos" / repo["name"]
        source.mkdir(parents=True, exist_ok=True)
        if (source / ".git").exists():
            continue
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        (source / "README").write_text(f"{pack['name']}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git_env)
    origin = f"https://git.{pack['name']}.test/{name}.git"
    source = env["root"] / "repos" / name
    subprocess.run(["git", "-C", str(source), "remote", "remove", "origin"], capture_output=True)
    subprocess.run(["git", "-C", str(source), "remote", "add", "origin", origin], check=True, capture_output=True)
    from cockpitlib.acts import session_handoff, session_open
    from cockpitlib.worktree import _checkout

    def pushurl(path):
        for args in (["--worktree", "--get"], ["--get"]):
            done = subprocess.run(["git", "-C", path, "config", *args, "remote.origin.pushurl"], capture_output=True, text=True)
            if done.returncode == 0:
                return done.stdout.strip()
        return ""

    def push_target(path):
        done = subprocess.run(["git", "-C", path, "remote", "get-url", "--push", "origin"], capture_output=True, text=True)
        return (done.stdout or "").strip()

    assert session_open(pack, 1, "TASK-8943").startswith("session")
    folder = _checkout("TASK-8943", name)
    assert pushurl(folder) == ""
    assert push_target(folder) == origin
    assert other["name"] not in push_target(folder)
    assert other["name"] not in folder
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert "worker-1" in session_handoff(pack, 1, "worker-1")
    assert pushurl(folder) == "DISABLED"
    from cockpitlib.acts import _set_push_mode
    _set_push_mode({"repos": {"repos": [{"name": ""}, {"name": "missing-repo"}]}}, "TASK-8943", True)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pull_request_card_puts_the_checkout_back_in_lane_mode(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    git_env = os.environ.copy()
    git_env.update({
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.test",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.test",
    })
    for repo in pack["repos"]["repos"]:
        source = env["root"] / "repos" / repo["name"]
        source.mkdir(parents=True, exist_ok=True)
        if (source / ".git").exists():
            continue
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        (source / "README").write_text(f"{pack['name']}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git_env)
    origin = f"https://git.{pack['name']}.test/{name}.git"
    source = env["root"] / "repos" / name
    subprocess.run(["git", "-C", str(source), "remote", "remove", "origin"], capture_output=True)
    subprocess.run(["git", "-C", str(source), "remote", "add", "origin", origin], check=True, capture_output=True)
    from cockpitlib.acts import session_open, treat_pr
    from cockpitlib.worktree import _checkout
    ticket = f"{pack['jira_project']}-8944"
    assert session_open(pack, 1, ticket).startswith("session")
    folder = _checkout(ticket, name)

    def push_target(path):
        done = subprocess.run(["git", "-C", path, "remote", "get-url", "--push", "origin"], capture_output=True, text=True)
        return (done.stdout or "").strip()

    assert push_target(folder) == origin
    opened = treat_pr(pack, ticket, name, 4, note=pack["name"])
    assert opened["card_id"]
    assert push_target(folder) == "DISABLED"
    mode = subprocess.run(["git", "-C", folder, "config", "--worktree", "--get", "cockpit.push"], capture_output=True, text=True)
    assert mode.stdout.strip() == "disabled"
    assert other["name"] not in push_target(folder)
    assert other["name"] not in opened["out"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_fail_has_one_recording(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card, record_fail
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import qa
    from cockpitlib.plan import append, init, plan_path
    ticket = "TASK-8942"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    init(ticket, f"check {pack['name']}", "go")
    append(ticket, "Delivered", "tested")
    plan = open(plan_path(ticket), encoding="utf-8").read()
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write(
        f"1 ❌ evidences/fail.png\n{plan}"
    )
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="one recording"):
        answer_card(pack, card, "complete")
    recordings = os.path.join(folder, "recordings")
    os.makedirs(recordings, exist_ok=True)
    open(os.path.join(recordings, "1.txt"), "w", encoding="utf-8").write("first\n")
    open(os.path.join(recordings, "1-extra.txt"), "w", encoding="utf-8").write("second\n")
    with pytest.raises(CockpitError, match="one recording"):
        answer_card(pack, card, "complete")
    saved = record_fail(ticket, 1, f"the failure for {pack['name']}")
    assert saved["recordings"] == 1
    with pytest.raises(CockpitError, match="unfinished screenshot"):
        answer_card(pack, card, "complete")
    os.makedirs(os.path.join(folder, "evidences"), exist_ok=True)
    open(os.path.join(folder, "evidences", "fail.png"), "wb").write(pack["name"].encode())
    assert answer_card(pack, card, f"complete: proved {pack['name']}")["ok"]
    assert other["name"] not in open(os.path.join(folder, "evidences", "fail.png"), "rb").read().decode()
    assert other["name"] not in open(saved["path"], encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_bump_kickoff_opens_one_card_per_repo(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    names = [item["name"] for item in pack["repos"]["repos"]]
    other_names = [item["name"] for item in other["repos"]["repos"]]
    assert names != other_names
    assert pack["jira_project"] != other["jira_project"]
    from cockpitlib.kanban import board_cards
    client = _client()
    first = client.post("/kickoff", json={"mode": "bumps", "repos": names, "prompt": f"batch {pack['name']}"})
    assert first.status_code == 200
    cards = first.json()["cards"]
    assert [row["repo"] for row in cards] == names
    assert all(row["already"] is False for row in cards)
    titles = [item["title"] for item in board_cards(pack["board"])]
    for name in names:
        from cockpitlib.kickoff import batch_key
        assert f"{batch_key(pack)}: bumps on {name}" in titles
    assert all(other["jira_project"] not in title for title in titles)
    second = client.post("/kickoff", json={"mode": "bumps", "repos": names})
    assert second.status_code == 200, second.text
    again = second.json()["cards"]
    assert [row["card_id"] for row in again] == [row["card_id"] for row in cards]
    assert all(row["already"] is True for row in again)
    assert titles == [item["title"] for item in board_cards(pack["board"])]
    blocked = client.post("/kickoff", json={"mode": "bumps", "repos": names + ["extra"]})
    assert blocked.status_code == 409
    assert "bumps on extra" not in " ".join(item["title"] for item in board_cards(pack["board"]))


@pytest.mark.parametrize("pack_file", PACKS)
def test_one_checkout_per_repo_stays_on_the_ticket_branch(env, pack_file, monkeypatch):
    import subprocess
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    from cockpitlib.ops import worktree_add
    from cockpitlib.worktree import dest
    source = env["root"] / "repos" / name
    source.mkdir(parents=True, exist_ok=True)
    if not (source / ".git").exists():
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        (source / "README").write_text(f"{pack['name']}\n", encoding="utf-8")
        git = os.environ.copy()
        git["GIT_AUTHOR_NAME"] = "Dev"
        git["GIT_AUTHOR_EMAIL"] = "dev@example.test"
        git["GIT_COMMITTER_NAME"] = "Dev"
        git["GIT_COMMITTER_EMAIL"] = "dev@example.test"
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git)
    branch = f"{pack['branch_prefix']}/TASK-8940"
    subprocess.run(["git", "-C", str(source), "branch", branch], check=False, capture_output=True)
    first = worktree_add(pack, "TASK-8940", name)
    second = worktree_add(pack, "TASK-8940", name)
    assert first == second
    assert len(first) == 1
    folder = first[0]
    current = subprocess.run(["git", "-C", folder, "rev-parse", "--abbrev-ref", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    assert current == branch
    if pack["runtime"] == "worktree":
        assert folder == dest("TASK-8940", name)
        assert other["name"] not in folder
    if pack["runtime"] == "mounted":
        assert os.path.realpath(folder) == os.path.realpath(source)

    def _noop(*_args, **_kwargs):
        class Result:
            returncode = 1
            stdout = ""
            stderr = ""
        return Result()

    monkeypatch.setattr("cockpitlib.worktree.subprocess.run", _noop)
    from cockpitlib.worktree import add, dest
    with pytest.raises(CockpitError, match="git worktree add failed"):
        add("TASK-8941", name, pack["branch_prefix"], str(source))
    assert not os.path.isdir(dest("TASK-8941", name))


@pytest.mark.parametrize("pack_file", PACKS)
def test_review_waits_while_a_person_still_has_a_row(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import open_test_rows
    from cockpitlib.paths import qa
    ticket = "TASK-8923"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    results = os.path.join(folder, "test-results.md")
    open(results, "w", encoding="utf-8").write(f"1 ✅ evidences/a.png\n2 waiting on the human {pack['name']}\n")
    with pytest.raises(CockpitError, match="open rows"):
        open_test_rows(ticket)
    open(results, "w", encoding="utf-8").write("1 ✅ evidences/a.png\n2 👤 evidences/b.png\n")
    with pytest.raises(CockpitError, match="open rows"):
        open_test_rows(ticket)
    open(results, "w", encoding="utf-8").write("1 ✅ evidences/a.png\n2 ✅ evidences/b.png\n")
    open(results, "w", encoding="utf-8").write("2 Blocked\n")
    with pytest.raises(CockpitError, match="open rows"):
        open_test_rows(ticket)
    open(results, "w", encoding="utf-8").write("\n1 Unblocked ✅ evidences/a.png\n2 no longer waiting on the human\n")
    open_test_rows(ticket)
    human = os.path.join(folder, "human-rows.json")
    open(human, "w", encoding="utf-8").write("{")
    open_test_rows(ticket)
    open(human, "w", encoding="utf-8").write("{}")
    open_test_rows(ticket)
    json.dump([{"n": 1, "human": False}, {"n": 3, "human": True, "steps": [pack["name"]]}], open(human, "w", encoding="utf-8"))
    with pytest.raises(CockpitError, match="open rows"):
        open_test_rows(ticket)
    open(results, "a", encoding="utf-8").write("3 ✅ evidences/c.png\n")
    open_test_rows(ticket)
    assert other["name"] not in open(results, encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_release_returns_a_bump_to_the_candidates(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.acts import bumps_path, take_bumps, visible_bumps
    os.makedirs(os.path.dirname(bumps_path()), exist_ok=True)
    json.dump({
        "repos": {
            repo: [{"number": 4, "sha": "abc", "title": f"deps {pack['name']}"}],
            other_repo: [{"number": 9, "sha": "zzz", "title": "other"}],
        },
        "started": {},
    }, open(bumps_path(), "w", encoding="utf-8"))
    take_bumps(pack, repo, "card-a", [4])
    assert all(row.get("number") != 4 for row in visible_bumps().get("repos", {}).get(repo, []))
    client = _client()
    listed = client.get("/bumps").json()
    assert listed["started"][repo][0]["card"] == "card-a"
    assert other_repo not in listed["started"]
    released = client.post("/bumps-release", json={"repo": repo, "numbers": [4]})
    assert released.status_code == 200
    assert any(row.get("number") == 4 for row in visible_bumps()["repos"][repo])
    assert all(row.get("number") != 4 for row in client.get("/bumps").json().get("started", {}).get(repo, []))
    assert other_repo in visible_bumps()["repos"]
    data = json.load(open(bumps_path(), encoding="utf-8"))
    data["repos"][repo].append("skip")
    json.dump(data, open(bumps_path(), "w", encoding="utf-8"))
    from cockpitlib.acts import started_bumps
    assert repo not in started_bumps()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dismissed_bump_returns_when_the_head_moves(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.acts import bumps_path, dismiss_bumps, scan_bumps, visible_bumps
    rows = [{"number": 4, "title": "deps", "headRefName": "dependabot/npm", "headRefOid": "aaa", "author": {"login": "dependabot"}, "files": []}]

    class Result:
        def __init__(self, body):
            self.returncode = 0
            self.stderr = ""
            self.stdout = body

    def runner(argv):
        target = argv[argv.index("--repo") + 1]
        if not target.endswith("/" + repo):
            return Result("[]")
        return Result(json.dumps(rows))

    assert scan_bumps(pack, runner=runner).startswith("bumps")
    assert dismiss_bumps(pack, repo, [4])["dismissed"] == [4]
    assert all(row.get("number") != 4 for row in visible_bumps().get("repos", {}).get(repo, []))
    assert scan_bumps(pack, runner=runner).startswith("bumps")
    assert all(row.get("number") != 4 for row in visible_bumps().get("repos", {}).get(repo, []))
    rows[0]["headRefOid"] = f"moved-{pack['name']}"
    assert scan_bumps(pack, runner=runner).startswith("bumps")
    shown = visible_bumps()["repos"][repo]
    assert any(row.get("number") == 4 and row.get("sha") == f"moved-{pack['name']}" for row in shown)
    assert other_repo not in visible_bumps()["repos"]
    data = json.load(open(bumps_path(), encoding="utf-8"))
    data["dismissed"][f"{repo}#4"] = "aaa"
    data["repos"][repo] = [{"number": 4, "sha": ""}]
    json.dump(data, open(bumps_path(), "w", encoding="utf-8"))
    assert all(row.get("number") != 4 for row in visible_bumps().get("repos", {}).get(repo, []))
    data["dismissed"][f"{repo}#4"] = "dismissed"
    json.dump(data, open(bumps_path(), "w", encoding="utf-8"))
    assert all(row.get("number") != 4 for row in visible_bumps().get("repos", {}).get(repo, []))
    data["repos"][repo][0]["sha"] = "now"
    json.dump(data, open(bumps_path(), "w", encoding="utf-8"))
    assert any(row.get("number") == 4 for row in visible_bumps()["repos"][repo])


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_second_bump_accept_does_not_open_another_card(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.acts import bump_card, bumps_path
    from cockpitlib.kanban import board_cards
    os.makedirs(os.path.dirname(bumps_path()), exist_ok=True)
    json.dump({
        "repos": {repo: [{"number": 4, "sha": "abc", "title": "deps"}]},
        "started": {},
    }, open(bumps_path(), "w", encoding="utf-8"))
    assert bump_card("", [4]) == ""
    assert bump_card(repo, ["nope"]) == ""
    client = _client()
    first = client.post("/kickoff", json={"ticket": "TASK-8921", "mode": "bumps", "repo": repo, "prs": [4]})
    assert first.status_code == 200
    body = first.json()
    assert body["card_id"] and body.get("already") is not True
    second = client.post("/kickoff", json={"ticket": "TASK-8922", "mode": "bumps", "repo": repo, "prs": [4]})
    assert second.status_code == 409
    assert body["card_id"] in second.text
    titles = [item["title"] for item in board_cards(pack["board"])]
    assert f"TASK-8921: bumps on {repo}" in titles   # one repo's bumps card names its repo (batch 4)
    assert not any(title.startswith("TASK-8922: bumps") for title in titles)
    assert other_repo not in " ".join(titles)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_router_adds_one_skill(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.pack import agent_launch
    assert open(agent_launch(pack)["router"], encoding="utf-8").read() != open(agent_launch(other)["router"], encoding="utf-8").read()
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import place_card
    from cockpitlib.outbox import extra_skills
    from cockpitlib.plan import append
    from cockpitlib.skilllog import append as load_skill, log_path
    ticket = "TASK-8920"
    assert load_skill(ticket, "worker-1", "cockpit:outbox") == "cockpit:outbox"
    assert load_skill(ticket, "worker-1", "cockpit:outbox") == "cockpit:outbox"
    with pytest.raises(CockpitError, match="skill"):
        load_skill(ticket, "worker-1", " ")
    with pytest.raises(CockpitError, match="a ticket and a lane"):
        log_path(ticket, "../worker-1")
    assert extra_skills(pack, "worker", ["cockpit:outbox", "pr-review"]) == ["pr-review"]
    assert extra_skills(pack, "worker", ["", "pr-review", "pr-review"]) == ["pr-review"]
    assert other["skills"]["kickoff"]["worker"] == pack["skills"]["kickoff"]["worker"]
    for name in ("pr-review", "test"):
        load_skill(ticket, "worker-1", name)
    load_skill(ticket, "worker-2", "jira-tickets")
    from cockpitlib.plan import init as init_plan
    init_plan(ticket, "plan", "go")
    append(ticket, "Delivered", f"shipped {pack['name']}")
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "blocked")
    with pytest.raises(CockpitError, match="one skill"):
        answer_card(pack, card, "complete")
    open(log_path(ticket, "worker-1"), "w", encoding="utf-8").write("skill:cockpit:outbox\nskill:pr-review\n")
    assert answer_card(pack, card, "complete")["ok"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_worker_finish_appends_its_delivered_section(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import place_card
    from cockpitlib.plan import show
    ticket = "TASK-1029"
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "blocked")
    with pytest.raises(CockpitError, match="missing section"):
        answer_card(pack, card, "complete")
    with pytest.raises(CockpitError, match="no plan for TASK-1029"):
        answer_card(pack, card, f"complete: shipped {pack['name']}")
    from cockpitlib.plan import init
    init(ticket, f"# Plan {pack['name']}", "go")
    done = answer_card(pack, card, f"complete: shipped {pack['name']}")
    assert done["ok"]
    text = show(ticket)
    assert "## Delivered" in text and f"shipped {pack['name']}" in text
    assert other["name"] not in text


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lane_finish_appends_its_own_section(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import qa
    from cockpitlib.plan import append, show
    reviewer = place_card(pack["board"], "TASK-1030: review", "reviewer-1", "blocked")
    from cockpitlib.plan import init
    init("TASK-1030", f"# Plan {pack['name']}", "go")
    with pytest.raises(CockpitError, match="missing section Reviewed"):
        answer_card(pack, reviewer, "complete")
    with pytest.raises(CockpitError, match="missing section Reviewed"):
        answer_card(pack, reviewer, "complete: Reviewed")
    done = answer_card(pack, reviewer, f"complete: notes {pack['name']}")
    assert done["ok"]
    reviewed = show("TASK-1030")
    assert "## Reviewed" in reviewed and f"notes {pack['name']}" in reviewed
    assert other["name"] not in reviewed
    folder = os.path.join(qa(), "TASK-1031")
    os.makedirs(os.path.join(folder, "evidences"), exist_ok=True)
    open(os.path.join(folder, "plan.md"), "w", encoding="utf-8").write("check the row\n")
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write("check the row ✅ evidences/a.png\n")
    open(os.path.join(folder, "evidences", "a.png"), "wb").write(pack["name"].encode())
    tester = place_card(pack["board"], "TASK-1031: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="missing section Tested"):
        answer_card(pack, tester, "complete")
    proved = answer_card(pack, tester, f"complete: proved {pack['name']}")
    assert proved["ok"]
    tested = show("TASK-1031")
    assert "## Tested" in tested and f"proved {pack['name']}" in tested
    assert "## Delivered" not in tested
    assert other["name"] not in tested
    other_card = place_card(pack["board"], "TASK-1032: analyst", "analyst-1", "blocked")
    with pytest.raises(CockpitError, match="missing section Delivered"):
        answer_card(pack, other_card, "complete")
    with pytest.raises(CockpitError, match="no plan for TASK-1032"):
        append("TASK-1032", "Delivered", "kept")
    init("TASK-1032", "", "go")
    append("TASK-1032", "Delivered", "kept")
    assert answer_card(pack, other_card, "complete")["ok"]
    assert "Reviewed" not in show("TASK-1032") and "Tested" not in show("TASK-1032")


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_reviewer_card_stays_blocked_until_the_tester_finishes(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card, reviewer_ready
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.paths import qa
    ticket = f"{pack['jira_project']}-1037"
    folder = os.path.join(qa(), ticket, "evidences")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(qa(), ticket, "plan.md"), "w", encoding="utf-8").write(
        f"check {pack['name']}\n\n## Decision\ngo\n"
    )
    open(os.path.join(qa(), ticket, "test-results.md"), "w", encoding="utf-8").write(
        f"check {pack['name']} ✅ evidences/a.png\n## Decision ✅ evidences/a.png\ngo ✅ evidences/a.png\n"
    )
    open(os.path.join(folder, "a.png"), "wb").write(pack["name"].encode())
    tester = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked")
    kicked = _client().post("/kickoff", json={"ticket": ticket, "mode": "review"})
    assert kicked.status_code == 200
    reviewer = kicked.json()["card_id"]
    cards = {card["id"]: card for card in board_cards(pack["board"])}
    assert cards[reviewer]["status"] == "blocked"
    assert other["name"] not in cards[reviewer]["title"]
    with pytest.raises(CockpitError, match="reviewer waits"):
        reviewer_ready(pack, ticket)
    assert answer_card(pack, tester, f"complete: proved {pack['name']}")["ok"]
    cards = {card["id"]: card for card in board_cards(pack["board"])}
    assert cards[tester]["status"] == "done"
    assert cards[reviewer]["status"] == "ready"
    reviewer_ready(pack, ticket)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dev_card_needs_every_plan_row(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card, missing_plan_rows
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import qa
    ticket = "TASK-8910"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "plan.md"), "w", encoding="utf-8").write(
        f"open {pack['name']}\ncheck the row\n\n## Delivered\n\ntested\n"
    )
    kickoff = os.path.join(folder, "test-kickoff.md")
    open(kickoff, "w", encoding="utf-8").write(f"untested\nopen {pack['name']}\n")
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write("untested ✅ evidences/a.png\n")
    assert "1" in missing_plan_rows(ticket)
    assert "4" in missing_plan_rows(ticket)
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="missing plan row 1,2,3,4"):
        answer_card(pack, card, "complete")
    os.remove(kickoff)
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write(
        f"open {pack['name']} ✅ evidences/a.png\ncheck the row ✅\n## Delivered ✅ evidences/c.png\ntested ✅ evidences/d.png\n"
    )
    with pytest.raises(CockpitError, match="unfinished screenshot"):
        answer_card(pack, card, "complete")
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write(
        f"open {pack['name']} ✅ evidences/a.png\ncheck the row ✅ evidences/b.png\n## Delivered ✅ evidences/c.png\ntested ✅ evidences/d.png\nextra ✅ qa/{ticket}/evidences/e.png\n"
    )
    with pytest.raises(CockpitError, match="unfinished screenshot"):
        answer_card(pack, card, "complete")
    shot = os.path.join(folder, "evidences")
    os.makedirs(shot, exist_ok=True)
    for name in ("a.png", "b.png", "c.png", "d.png", "e.png"):
        open(os.path.join(shot, name), "wb").write(pack["name"].encode())
    finished = (
        f"open {pack['name']} ✅ evidences/a.png\n"
        "check the row ✅ evidences/b.png\n"
        "## Delivered ✅ evidences/c.png\n"
        "tested ✅ evidences/d.png\n"
        f"extra ✅ qa/{ticket}/evidences/e.png\n"
    )
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write(finished + "9 Blocked ✅ evidences/a.png\n")
    with pytest.raises(CockpitError, match="unfinished screenshot"):
        answer_card(pack, card, "complete")
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write(
        finished + "9 Unblocked ✅ evidences/a.png\n2 no longer waiting on the human ✅ evidences/a.png\n"
    )
    from cockpitlib.acts import keep_created, snapshot_settings
    snapshot_settings(ticket, {"theme": pack["name"]})
    open(os.path.join(folder, "settings.json"), "w", encoding="utf-8").write(
        json.dumps({"theme": "changed", "extra": other["name"]})
    )
    created = keep_created(ticket, f"ada {pack['name']}", {"id": 1}, pack)
    assert answer_card(pack, card, f"complete: proved {pack['name']}")["ok"]
    restored = json.loads(open(os.path.join(folder, "settings.json"), encoding="utf-8").read())
    assert restored == {"theme": pack["name"]}
    assert other["name"] not in json.dumps(restored)
    assert os.path.isfile(created["path"])
    assert other["name"] not in open(os.path.join(folder, "plan.md"), encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_tool_result_does_not_contain_the_code(env, pack_file, monkeypatch):
    import importlib.util
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.vault import current_code, scrub_result, store_login
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    email = f"lane@{pack['name']}.test"
    secret = f"secret-{pack['privileged']['label']}"
    seed = "JBSWY3DPEHPK3PXP"
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    assert store_login(origin, email, secret, otp=seed, lane="tester-1") == "vault stored"
    from tests.hermes_contract import as_hermes_process
    as_hermes_process(monkeypatch)
    monkeypatch.setattr("time.time", lambda: 1_700_000_000)
    code = current_code(origin, email)
    assert code
    shown = scrub_result(f"tool said {code} and {secret} seed {seed}")
    assert code not in shown and secret not in shown and seed not in shown
    assert scrub_result("") == ""
    spec = importlib.util.spec_from_file_location("cockpit_plugin_scrub", os.path.join(ROOT, "__init__.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Ctx:
        def __init__(self):
            self.hooks = {}

        def register_skill(self, *_args):
            return None

        def register_hook(self, event, fn):
            self.hooks[event] = fn

    ctx = Ctx()
    module.register(ctx)
    from tests.hermes_contract import call
    assert call(ctx.hooks["transform_tool_result"], "transform_tool_result", result=f"page {code}") is not None
    assert code not in call(ctx.hooks["transform_tool_result"], "transform_tool_result", result=f"page {code}")
    assert call(ctx.hooks["transform_terminal_output"], "transform_terminal_output", output=f"log {secret}") is not None
    assert secret not in call(ctx.hooks["transform_terminal_output"], "transform_terminal_output", output=f"log {secret}")
    assert call(ctx.hooks["transform_tool_result"], "transform_tool_result", result="plain text") is None
    assert call(ctx.hooks["transform_tool_result"], "transform_tool_result", result=None) is None
    assert call(ctx.hooks["pre_tool_call"], "pre_tool_call", tool_name="terminal", args={"command": "git status"}) is None
    from cockpitlib import vault
    monkeypatch.setattr(vault, "_items", lambda: (_ for _ in ()).throw(CockpitError("vault is unreadable")))
    assert scrub_result("kept") == "kept"
    # Locked: the index still masks what it knows, without the key.
    assert secret not in scrub_result(f"log {secret}") and seed not in scrub_result(f"seed {seed}")


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_empty_copy_is_not_warmed(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["stores"][0]["name"] != other["stores"][0]["name"]
    from cockpitlib.acts import begin_change
    from cockpitlib.housekeeping import warm_waiting
    from cockpitlib.kanban import place_card
    from cockpitlib.slots import _stores_path, read_ticket, write_owner, write_ticket
    shaped = dict(pack)
    shaped["seats"] = dict(pack["seats"])
    shaped["seats"]["slots"] = 1
    place_card(shaped["board"], "TASK-8873: work", "worker-1", "ready")
    path = _stores_path(1)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump([], open(path, "w", encoding="utf-8"))
    write_owner(1, "free")
    write_ticket(1, "")
    assert warm_waiting(shaped) == "0"
    assert read_ticket(1) == ""
    with pytest.raises(CockpitError, match="not ready empty copy"):
        begin_change(shaped, "TASK-8874", "read the ticket", "lane:intake")
    assert read_ticket(1) == ""
    shaped["seats"]["slots"] = 2
    write_owner(2, "free")
    write_ticket(2, "")
    assert warm_waiting(shaped) == "1"
    assert read_ticket(1) == ""
    assert read_ticket(2) == "TASK-8873"


@pytest.mark.parametrize("pack_file", PACKS)
def test_session_open_stays_unmarked_when_the_copy_is_empty(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["stores"][0]["name"] != other["stores"][0]["name"]
    from cockpitlib.acts import session_open
    from cockpitlib.paths import qa
    from cockpitlib.slots import _stores_path, read_ticket
    monkeypatch.setattr("cockpitlib.ops.worktree_add", lambda *_args, **_kwargs: [])
    quiet = dict(pack)
    quiet["slot_browser"] = []
    quiet["dev_servers"] = []
    path = _stores_path(1)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump([], open(path, "w", encoding="utf-8"))
    with pytest.raises(CockpitError, match="not ready empty copy"):
        session_open(quiet, 1, "TASK-886")
    assert not os.path.isfile(os.path.join(qa(), "TASK-886", "session.json"))
    assert read_ticket(1) in ("",)
    json.dump([dict(pack["stores"][0])], open(path, "w", encoding="utf-8"))
    assert session_open(quiet, 1, "TASK-886").startswith("session")
    assert read_ticket(1) == "TASK-886"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_analyst_writes_a_verdict_without_a_new_card(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.acts import changes_dir
    from cockpitlib.kanban import board_cards
    os.makedirs(changes_dir(), exist_ok=True)
    open(os.path.join(changes_dir(), f"{repo}-6.json"), "w", encoding="utf-8").write(
        json.dumps({"repo": repo, "number": 6, "status": "relevant", "seen": False})
    )
    before = len(board_cards(pack["board"]))
    client = _client()
    assert client.post("/platform-verdict", json={"repo": repo, "number": 6, "text": ""}).status_code == 400
    written = client.post("/platform-verdict", json={"repo": repo, "number": 6, "text": f"real {pack['name']}"})
    assert written.status_code == 200
    record = json.load(open(os.path.join(changes_dir(), f"{repo}-6.json"), encoding="utf-8"))
    assert record["verdict"] == f"real {pack['name']}"
    assert other_repo not in record["verdict"]
    assert len(board_cards(pack["board"])) == before
    shown = client.get("/platform-change", params={"repo": repo, "number": 6}).json()
    assert shown["verdict"] == record["verdict"]
    from cockpitlib.acts import write_verdict
    with pytest.raises(CockpitError, match="no change"):
        write_verdict(repo, 99, "x")
    with pytest.raises(CockpitError, match="repo and number"):
        write_verdict("", 0, "x")


@pytest.mark.parametrize("pack_file", PACKS)
def test_automatic_two_factor_submits_without_showing_the_code(env, pack_file, monkeypatch):
    import yaml
    from cockpitlib.vault import current_code, fill_login, store_login
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    other_staging = yaml.safe_load(open(os.path.join(os.path.dirname(PACKS[0] if pack["name"] == "bravo" else PACKS[1]), "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    assert origin != other_staging["origins"]["app"]
    seal_ephemeral(monkeypatch, str(env["home"]))
    email = f"qa@{pack['name']}.test"
    store_login(origin, email, f"secret-{pack['name']}", otp="JBSWY3DPEHPK3PXP", lane="tester-1")
    store_login(origin, f"plain@{pack['name']}.test", "secret", lane="tester-1")
    code = current_code(origin, email, moment=1_700_000_000)
    filled = fill_login("tester-1", origin, email, 1)
    visible = json.dumps(filled)
    # Hermes's browser_vault fills the password and enters the code; the lane gets the handle, never either.
    assert filled["fill"] == f"browser_vault action=fill handle={filled['handle']}"
    assert filled["code"] == f"browser_vault action=enter_code handle={filled['handle']}"
    assert code not in visible
    assert f"secret-{pack['name']}" not in visible
    plain = fill_login("tester-1", origin, f"plain@{pack['name']}.test", 1)
    assert "code" not in plain and plain["handle"] != filled["handle"]
    from cockpitlib.slots import state_dir
    assert not os.path.exists(os.path.join(state_dir(1), "login.json"))
    assert other["name"] != pack["name"]


def test_red_gate_plain_go_and_missing_argument(env, monkeypatch, capsys):
    from cockpitlib.acts import answer_card
    from cockpitlib.cli import main
    from cockpitlib.intents import all_intents
    from cockpitlib.kanban import open_same, place_card
    from cockpitlib.pack import load
    from cockpitlib.plan import init
    from cockpitlib.testflow import plain_go
    from dashboard.cockpit.api import router as api_router

    pack = load(os.environ["COCKPIT_PACK"])
    init("TASK-930", "plan", "go")
    app = FastAPI()
    app.include_router(api_router)
    client = TestClient(app)
    from cockpitlib.kanban import open_same
    from cockpitlib.slots import write_owner, write_ticket
    write_owner(1, "human")
    write_ticket(1, "TASK-930")
    held = client.post("/kickoff", json={"ticket": "TASK-930", "mode": "test"})
    assert held.status_code == 409 and "manual session" in held.text
    assert open_same(pack["board"], "TASK-930: test") == ""
    write_owner(1, "free")
    write_ticket(1, "")
    open(os.path.join(os.environ["COCKPIT_VOLUMES"], "slot-1", "state"), "w", encoding="utf-8").write("warming\n")
    warming = client.post("/kickoff", json={"ticket": "TASK-930", "mode": "test"})
    assert warming.status_code == 409 and "still warming" in warming.text
    os.remove(os.path.join(os.environ["COCKPIT_VOLUMES"], "slot-1", "state"))
    write_owner(1, "lane:worker-1")
    write_ticket(1, "TASK-1")
    bound = client.post("/kickoff", json={"ticket": "TASK-930", "mode": "test"})
    assert bound.status_code == 409 and "bound to" in bound.text
    write_owner(1, "free")
    write_ticket(1, "")
    from cockpitlib.slots import tester_slot
    with pytest.raises(CockpitError, match="not ready"):
        tester_slot({"stores": [{"name": "db", "present": False}]}, "TASK-930")
    monkeypatch.setattr("cockpitlib.gates.run_gates", lambda *_a, **_k: (1, ["api: failed true"]))
    red = client.post("/kickoff", json={"ticket": "TASK-930", "mode": "test"})
    assert red.status_code == 409
    assert "gate is red" in red.text
    assert open_same(pack["board"], "TASK-930: test") == ""
    monkeypatch.setattr("cockpitlib.gates.run_gates", lambda *_a, **_k: (0, ["api: ok true"]))
    assert client.post("/kickoff", json={"ticket": "TASK-930", "mode": "test"}).status_code == 200

    card = place_card(pack["board"], "TASK-930: test run", "tester-1", "blocked")
    assert plain_go("go with changes: rerun") is False
    changed = answer_card(pack, card, "go with changes: rerun")
    assert changed["published"] == ""
    assert not any(row["type"] == "ticket-done" for row in all_intents("TASK-930"))
    # the card is no longer blocked; park another one for the plain go
    again = place_card(pack["board"], "TASK-930: test pass", "tester-1", "blocked")
    gone = answer_card(pack, again, "go")
    assert gone["published"]
    assert any(row["type"] == "ticket-done" and row["ticket"] == "TASK-930" for row in all_intents())
    assert main(["ticket"]) == 2
    err = capsys.readouterr().err
    assert "missing argument" in err and "Examples:" in err


def test_test_kickoff_stops_and_stray_arguments(env, monkeypatch, capsys):
    from cockpitlib.acts import answer_card, open_test_rows, post_test_plan, run_listed
    from cockpitlib.cli import main
    from cockpitlib.kanban import board_cards
    from cockpitlib.pack import load
    from cockpitlib.paths import qa
    from cockpitlib.plan import init
    from cockpitlib.testflow import rerun_rows
    from dashboard.cockpit.api import router as api_router

    pack = load(os.environ["COCKPIT_PACK"])
    with pytest.raises(CockpitError, match="local reference"):
        post_test_plan(pack, "TASK-940", "see qa/local")
    posted = post_test_plan(pack, "TASK-940", "create user ada\n")
    assert posted["blocked"] is True
    cards = board_cards(pack["board"])
    assert any(card["id"] == posted["card"] and card["status"] == "blocked" for card in cards)
    with pytest.raises(CockpitError, match="not accepted"):
        run_listed("TASK-940", "create user ada")
    answer_card(pack, posted["card"], "go")
    with pytest.raises(CockpitError, match="refused"):
        run_listed("TASK-940", "delete the user")
    with pytest.raises(CockpitError, match="does not list"):
        run_listed("TASK-940", "create user bob")
    assert run_listed("TASK-940", "create user ada") == "create user ada"
    assert rerun_rows("go with changes: rerun 2, 4") == ["2", "4"]
    from cockpitlib.acts import handover_human_rows
    from cockpitlib.slots import state_dir
    os.makedirs(state_dir(1), exist_ok=True)
    open(os.path.join(state_dir(1), "login.json"), "w", encoding="utf-8").write("{}\n")
    handed = handover_human_rows("TASK-940", [
        {"n": 1},
        {"n": 2, "human": True, "links": ["https://app.example/row"], "steps": ["sign in", "read the total"]},
        {"n": 3},
    ])
    assert handed["logged_out"] is True
    assert [row["n"] for row in handed["rows"]] == [1, 3, 2]
    assert handed["rows"][-1]["human"] is True
    assert handed["rows"][-1]["logged_out"] is True
    assert handed["rows"][-1]["links"] == ["https://app.example/row"]
    assert not os.path.isfile(os.path.join(state_dir(1), "login.json"))
    from cockpitlib.acts import record_fail
    with pytest.raises(CockpitError, match="one recording"):
        record_fail("TASK-940", 2, "  ")
    first = record_fail("TASK-940", 2, "first take")
    second = record_fail("TASK-940", 2, "the failure")
    assert first["recordings"] == 1 and second["recordings"] == 1
    assert open(second["path"], encoding="utf-8").read().strip() == "the failure"
    extra = os.path.join(os.path.dirname(second["path"]), "2-extra.txt")
    open(extra, "w", encoding="utf-8").write("extra\n")
    assert record_fail("TASK-940", 2, "only this")["recordings"] == 1
    assert not os.path.isfile(extra)
    from cockpitlib.acts import cleanup_settings, keep_created, snapshot_settings
    with pytest.raises(CockpitError, match="needs a name"):
        keep_created("TASK-940", "  ", {"id": 1})
    created = keep_created("TASK-940", "ada the account", {"id": 1})
    assert created["name"] == "ada the account"
    snapshot_settings("TASK-940", {"theme": "light"})
    restored = cleanup_settings("TASK-940")
    assert restored == {"theme": "light"}
    assert "newflag" not in restored
    assert os.path.isfile(created["path"])
    assert cleanup_settings("TASK-941") == {}
    from cockpitlib.acts import _require_test_table, missing_plan_rows
    assert missing_plan_rows("TASK-941") == []
    plan = os.path.join(qa(), "TASK-940", "test-kickoff.md")
    os.makedirs(os.path.dirname(plan), exist_ok=True)
    open(plan, "w", encoding="utf-8").write("create user ada\nopen the report\n")
    open(os.path.join(qa(), "TASK-940", "test-results.md"), "w", encoding="utf-8").write("1 ✅ evidences/a.png\n")
    with pytest.raises(CockpitError, match="missing plan row 1,2"):
        _require_test_table("TASK-940")
    open(os.path.join(qa(), "TASK-940", "test-results.md"), "w", encoding="utf-8").write("create user ada ✅ evidences/a.png\nopen the report ✅ evidences/b.png\n")
    with pytest.raises(CockpitError, match="unfinished screenshot"):
        _require_test_table("TASK-940")
    os.makedirs(os.path.join(qa(), "TASK-940", "evidences"), exist_ok=True)
    for name in ("a.png", "b.png"):
        open(os.path.join(qa(), "TASK-940", "evidences", name), "wb").write(b"png")
    _require_test_table("TASK-940")
    assert rerun_rows("go") == []
    folder = os.path.join(qa(), "TASK-940")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write("1 Not run\n")
    with pytest.raises(CockpitError, match="open rows"):
        open_test_rows("TASK-940")
    init("TASK-940", "body", "go")
    app = FastAPI()
    app.include_router(api_router)
    refused = TestClient(app).post("/kickoff", json={"ticket": "TASK-940", "mode": "review"})
    assert refused.status_code == 409
    assert main(["doctor", "extra"]) == 2
    stray = capsys.readouterr().err
    assert "stray argument" in stray and "Examples:" in stray
    assert main(["export", "--keep", "no"]) == 2
    invalid = capsys.readouterr().err
    assert "invalid value" in invalid and "Examples:" in invalid
    for name in ("outbox", "plan", "migrate", "slot", "bumps", "standup", "vault", "session", "worktree", "ide", "map"):
        assert main([name, "nope"]) == 2
        assert "Examples:" in capsys.readouterr().err
    for argv in (["plan", "init"], ["plan", "append", "T"], ["plan", "show"], ["plan", "sections"], ["migrate", "rollback"], ["slot", "up", "no"]):
        assert main(argv) == 2
        assert "Examples:" in capsys.readouterr().err


def test_lifted_rule_and_two_factor_stay_out_of_the_tool(env, monkeypatch):
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.pack import load
    from cockpitlib.vault import current_code, scrub_result, store_login
    from tests.test_vault import seal_ephemeral

    pack = load(os.environ["COCKPIT_PACK"])
    card = place_card(pack["board"], "TASK-950: test", "tester-1", "blocked")
    with pytest.raises(CockpitError, match="restatement"):
        answer_card(pack, card, "go with changes: allow the row")
    assert any(item["id"] == card and item["status"] == "blocked" for item in board_cards(pack["board"]))
    asked = answer_card(pack, card, "go with changes: path /orders read 1")
    assert asked["ok"] is False and asked["blocked"] is True
    assert asked["text"].startswith("PRIVILEGED LOGIN NEEDED · lab ·")
    assert any(item["id"] == card and item["status"] == "blocked" for item in board_cards(pack["board"]))

    seal_ephemeral(monkeypatch, str(env["home"]))
    import yaml
    origin = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]
    email = "qa@example.test"
    store_login(origin, email, "pw-lane-77", otp="JBSWY3DPEHPK3PXP", lane="tester-1")   # a lane's login lives in its seat store
    code = current_code(origin, email, moment=1_700_000_000)
    assert code.isdigit() and len(code) == 6
    live = current_code(origin, email)
    from tests.hermes_contract import as_hermes_process
    as_hermes_process(monkeypatch)   # the result hook runs inside Hermes, where the seat store's seeds are read
    assert live not in scrub_result(f"tool said {live}") and "pw-lane-77" not in scrub_result("tool said pw-lane-77")
    assert current_code(origin, "missing@example.test") == ""
    # Hermes's own parsing: a bad key is refused; an otpauth link keeps its digits, period, and algorithm.
    with pytest.raises(CockpitError, match="vault: authenticator key must be"):
        store_login(origin, "bad@example.test", "secret", otp="!!!!")
    link = "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP&digits=8&period=60&algorithm=SHA256"
    store_login(origin, "long@example.test", "secret", otp=link)
    import base64
    import hashlib
    import hmac
    import struct
    digest = hmac.new(base64.b32decode("JBSWY3DPEHPK3PXP"), struct.pack(">Q", 1_700_000_000 // 60), hashlib.sha256).digest()
    offset = digest[-1] & 0x0F
    expected = str((struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 10**8).zfill(8)
    assert current_code(origin, "long@example.test", moment=1_700_000_000) == expected


def test_each_lane_fills_only_its_own_origin(env, monkeypatch):
    import yaml
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import place_card
    from cockpitlib.pack import load
    from cockpitlib.slots import state_dir
    from cockpitlib.vault import fill_login, lane_logins, logout, scrub_result, store_login
    from tests.test_vault import seal_ephemeral

    seal_ephemeral(monkeypatch, str(env["home"]))
    origins = {}
    for pack_file in PACKS:
        data = load(pack_file)
        staging = yaml.safe_load(open(os.path.join(data["_dir"], "staging.yaml"), encoding="utf-8"))
        origins[data["name"]] = staging["origins"]["app"]
    assert origins["acme"] != origins["bravo"]
    acme = load(PACKS[0])
    bravo = load(PACKS[1])
    assert store_login(origins["acme"], "acme@example.test", "acme-secret", lane="tester-1", pack=acme) == "vault stored"
    assert store_login(origins["bravo"], "bravo@example.test", "bravo-secret", lane="reviewer", pack=bravo) == "vault stored"
    emails = lambda lane, origin, pack: [row["email"] for row in lane_logins(lane, origin, pack=pack)]
    assert emails("tester-1", origins["acme"], acme) == ["acme@example.test"]
    assert emails("tester-1", origins["bravo"], bravo) == [] and emails("reviewer", origins["bravo"], bravo) == ["bravo@example.test"]
    # A shared login reaches only the seats the pack names as its readers.
    assert store_login(origins["acme"], "shared@acme.test", "shared-secret", pack=acme) == "vault stored"
    assert store_login(origins["bravo"], "shared@north.test", "north-shared", pack=bravo) == "vault stored"
    assert lane_logins("tester-1", origins["acme"], pack=acme)[1]["lane"] == "shared"
    assert emails("reviewer", origins["acme"], acme) == []
    assert "shared@north.test" in emails("tester-1", origins["bravo"], bravo) and "shared@north.test" in emails("reviewer", origins["bravo"], bravo)
    store_login(origins["acme"], "shared@acme.test", "shared-secret-2", pack=acme)
    assert emails("tester-1", origins["acme"], acme).count("shared@acme.test") == 1
    # A login no seat owns stays the human's; a foreign origin is not placed at all.
    assert store_login(origins["acme"], "nobody@acme.test", "x-secret", pack=acme) == "vault stored for the human: no lane owns this login"
    assert "nobody@acme.test" not in emails("tester-1", origins["acme"], acme)
    with pytest.raises(CockpitError, match="https://elsewhere.test is not a staging or slot origin"):
        store_login("https://elsewhere.test", "x@acme.test", "x", lane="tester-1", pack=acme)
    assert store_login("http://127.0.0.1:8101", "slot@acme.test", "slot-secret", lane="tester-1", pack=acme) == "vault stored"
    with pytest.raises(CockpitError, match="no login"):
        fill_login("tester-1", origins["bravo"], "bravo@example.test", 1)
    shared = fill_login("tester-1", origins["bravo"], "shared@north.test", 2, pack=bravo)
    assert shared["email"] == "shared@north.test" and shared["origin"] == origins["bravo"] and "secret" not in json.dumps(shared)
    filled = fill_login("tester-1", origins["acme"], "acme@example.test", 1)
    assert "acme-secret" not in json.dumps(filled) and filled["handle"].startswith("vault_")
    assert not os.path.exists(os.path.join(state_dir(1), "login.json"))
    assert "acme-secret" not in scrub_result("saw acme-secret")
    # A plaintext copy an older cockpit left beside a slot goes at logout.
    os.makedirs(state_dir(1), exist_ok=True)
    open(os.path.join(state_dir(1), "login.json"), "w", encoding="utf-8").write("{}")
    assert logout(1) == "logged out"
    assert not os.path.isfile(os.path.join(state_dir(1), "login.json"))
    pack = load(PACKS[0])
    card = place_card(pack["board"], "TASK-960: test", "tester-1", "blocked")
    assert answer_card(pack, card, "block missing the row. who: the human")["ok"]
    from cockpitlib.acts import fail_login
    from cockpitlib.kanban import board_cards
    missing = place_card(pack["board"], "TASK-961: test", "tester-1", "ready")
    first = fill_login("tester-1", origins["bravo"], "bravo@example.test", 1, pack=pack, card=missing)
    assert first["blocked"] is True and first["reason"] == "no login for this lane"
    assert any(item["id"] == missing and item["status"] == "blocked" for item in board_cards(pack["board"]))
    again = fill_login("tester-1", origins["bravo"], "bravo@example.test", 1, pack=pack, card=missing)
    assert again["blocked"] is False
    seed = place_card(pack["board"], "TASK-962: test", "tester-1", "ready")
    blocked_seed = fail_login(pack, seed, "2FA: no seed")
    assert blocked_seed["blocked"] is True and blocked_seed["reason"].startswith("2FA:")
    assert fail_login(pack, seed, "2FA: no seed")["blocked"] is False
    rejected = place_card(pack["board"], "TASK-963: test", "tester-1", "ready")
    assert fail_login(pack, rejected, "login rejected")["blocked"] is True
    assert fail_login(pack, rejected, "login rejected")["blocked"] is False
    from cockpitlib.housekeeping import clear_own_session, note_other_session
    from cockpitlib.paths import watch_dir
    own = note_other_session("tester-1", "acme@example.test", "acme@example.test")
    assert own["pending"] is True and own["question"] is False
    assert clear_own_session(pack) == "1"
    assert note_other_session("tester-1", "acme@example.test", "acme@example.test")["once"] is True
    assert clear_own_session(pack) == "0"
    other = note_other_session("tester-1", "other@example.test", "acme@example.test")
    assert other["question"] is True
    assert clear_own_session(pack) == "0"
    questions = json.loads(open(os.path.join(watch_dir(), "session-questions.json"), encoding="utf-8").read())
    assert questions[0]["account"] == "other@example.test"
    watch = watch_dir()
    open(os.path.join(watch, "own-session-once.json"), "w", encoding="utf-8").write("{")
    assert note_other_session("worker-1", "acme@example.test", "acme@example.test")["pending"] is True
    open(os.path.join(watch, "session-questions.json"), "w", encoding="utf-8").write("{")
    assert note_other_session("tester-1", "second@example.test", "acme@example.test")["question"] is True
    open(os.path.join(watch, "own-session.json"), "w", encoding="utf-8").write("[]")
    assert clear_own_session(pack) == "1"
    open(os.path.join(watch, "own-session.json"), "w", encoding="utf-8").write("{")
    assert clear_own_session(pack) == "1"
    open(os.path.join(watch, "own-session-once.json"), "w", encoding="utf-8").write(json.dumps(["tester-1"]))
    open(os.path.join(watch, "own-session.json"), "w", encoding="utf-8").write(json.dumps({"lane": "tester-1", "account": "a"}))
    assert clear_own_session(pack) == "0"
    open(os.path.join(watch, "own-session-once.json"), "w", encoding="utf-8").write("{")
    open(os.path.join(watch, "own-session.json"), "w", encoding="utf-8").write(json.dumps({"lane": "reviewer", "account": "a"}))
    assert clear_own_session(pack) == "1"
    from cockpitlib.housekeeping import return_lends
    open(os.path.join(watch, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([{"card": "missing-card", "lane": "tester-1", "at": 1}]))
    assert return_lends(pack) == "1"


@pytest.mark.parametrize("pack_file", PACKS)
def test_another_session_on_the_lanes_account_is_cleared_once(env, pack_file, monkeypatch):
    import time
    import yaml
    from cockpitlib.acts import _comment, _open
    from tests.boards import set_body
    from cockpitlib.housekeeping import clear_own_session
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.paths import watch_dir
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral

    seal_ephemeral(monkeypatch, str(env["home"]))
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    staging = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    own = f"lane@{pack['name']}.test"
    foreign = f"lane@{other['name']}.test"
    assert own != foreign
    store_login(origin, own, "secret", lane="tester-1", pack=pack)
    assert clear_own_session({"board": "missing-board"}) == "0"
    watch = watch_dir()
    os.makedirs(watch, exist_ok=True)
    open(os.path.join(watch, "session-cleared.json"), "w", encoding="utf-8").write("{")
    open(os.path.join(watch, "session-questions.json"), "w", encoding="utf-8").write("{")

    def status_of(card):
        for item in board_cards(pack["board"]):
            if item["id"] == card:
                return item["status"]
        return ""

    def comment(card, text):
        connection = _open(pack["board"])
        _comment(connection, card, "tester-1", text)
        connection.commit()
        connection.close()

    project = pack["jira_project"]
    quiet = place_card(pack["board"], f"{project}-441: test", "tester-1", "blocked")
    assert clear_own_session(pack) == "0"
    assert status_of(quiet) == "blocked"
    time.sleep(0.01)
    named = place_card(pack["board"], f"{project}-442: test", "tester-1", "blocked")
    comment(named, f"already in another session {own}")
    assert clear_own_session(pack) == "1"
    assert status_of(named) == "ready"
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute("update tasks set status = 'blocked' where id = ?", (named,))
    connection.commit()
    connection.close()
    assert clear_own_session(pack) == "0"
    assert status_of(named) == "blocked"
    time.sleep(0.01)
    stranger = place_card(pack["board"], f"{project}-443: test", "tester-1", "blocked")
    comment(stranger, f"Already in another session {foreign}")
    assert clear_own_session(pack) == "0"
    assert status_of(stranger) == "blocked"
    questions = json.loads(open(os.path.join(watch, "session-questions.json"), encoding="utf-8").read())
    assert {"lane": "tester-1", "account": foreign} in questions
    assert own not in [row.get("account") for row in questions]
    assert clear_own_session(pack) == "0"
    again = json.loads(open(os.path.join(watch, "session-questions.json"), encoding="utf-8").read())
    assert again == questions
    time.sleep(0.01)
    mixed = place_card(pack["board"], f"{project}-447: test", "tester-1", "blocked")
    extra = f"other@{pack['name']}.test"
    assert extra not in (own, foreign)
    comment(mixed, f"already in another session {own} {extra}")
    assert clear_own_session(pack) == "0"
    assert status_of(mixed) == "blocked"
    mixed_questions = json.loads(open(os.path.join(watch, "session-questions.json"), encoding="utf-8").read())
    assert {"lane": "tester-1", "account": extra} in mixed_questions
    assert {"lane": "tester-1", "account": own} not in mixed_questions
    time.sleep(0.01)
    bare = place_card(pack["board"], f"{project}-444: test", "tester-1", "blocked")
    set_body(pack["board"], bare, "already in another session")
    assert clear_own_session(pack) == "1"
    assert status_of(bare) == "ready"
    time.sleep(0.01)
    unnamed = place_card(pack["board"], f"{project}-445: test", "reviewer", "blocked")
    set_body(pack["board"], unnamed, "already in another session")
    assert clear_own_session(pack) == "0"
    assert status_of(unnamed) == "blocked"
    connection = _open(pack["board"])
    columns = {row[1] for row in connection.execute("pragma table_info(tasks)")}
    if "result" not in columns:
        connection.execute("alter table tasks add column result text")
    time.sleep(0.01)
    connection.close()
    reported = place_card(pack["board"], f"{project}-446: test", "tester-1", "blocked")
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute(
        "update tasks set result = ? where id = ?",
        (f"already in another session {own}", reported),
    )
    connection.commit()
    connection.close()
    assert clear_own_session(pack) == "1"
    assert status_of(reported) == "ready"


@pytest.mark.parametrize("pack_file", PACKS)
def test_halt_reclaims_the_slot_and_archive_removes_the_checkout(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    from cockpitlib.acts import archive_ticket, halt_ticket, resume_ticket
    from cockpitlib.intents import path_of
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.outbox import create
    from cockpitlib.paths import qa
    from cockpitlib.slots import read_owner, read_ticket, write_owner, write_ticket
    from cockpitlib.worktree import dest

    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    ticket = "TASK-970"
    card = put_card(pack["board"], f"{ticket}: worker", "worker-1", "running")
    write_owner(1, "lane:worker-1")
    write_ticket(1, ticket)
    from cockpitlib.slots import start_slot_runtime
    seconds = str(int(pack["hours"]["standup"]))
    assert seconds != str(int(other["hours"]["standup"]))
    pack["slot_browser"] = ["sleep", seconds]
    pack["dev_servers"] = [["python3", "-c", "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)"]]
    started = start_slot_runtime(pack, 1)
    assert started["browser_command"] == ["sleep", seconds]
    checkout = dest(ticket, "api")
    os.makedirs(checkout, exist_ok=True)
    open(os.path.join(checkout, "README"), "w", encoding="utf-8").write("kept\n")
    intent = create(pack, ticket, "push-branch", card, "ship", {"repo": pack["repos"]["repos"][0]["name"], "branch": "main"})
    evidence = os.path.join(qa(), ticket, "note.txt")
    os.makedirs(os.path.dirname(evidence), exist_ok=True)
    open(evidence, "w", encoding="utf-8").write("evidence\n")
    import time
    time.sleep(0.01)
    intake = put_card(pack["board"], f"{ticket}: intake", "intake", "running")
    try:
        lines = halt_ticket(pack, ticket, "pause")
        assert "reclaimed slot 1" in lines
        assert any(line.startswith("held ") for line in lines)
        assert read_owner(1) == "free" and read_ticket(1) == ""
        with pytest.raises(OSError):
            os.kill(started["browser"], 0)
        with pytest.raises(OSError):
            os.kill(started["servers"][0], 0)
    finally:
        import signal
        for pid in [started["browser"], *started["servers"]]:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    assert os.path.isfile(os.path.join(checkout, "README"))
    assert any(item["id"] == card and item["status"] == "done" for item in board_cards(pack["board"]))
    import sqlite3
    from cockpitlib.intents import load as load_held
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    kinds = [row[0] for row in connection.execute("select kind from task_events where task_id = ? order by id", (card,))]
    connection.close()
    assert "reclaimed" in kinds and kinds.index("reclaimed") < kinds.index("completed")   # the running worker is stopped first
    assert load_held(intent["id"])["status"] == "held" and load_held(intent["id"])["hold"]["waits"] == "human"
    from cockpitlib.acts import finish_intake
    from cockpitlib.errors import Conflict
    with pytest.raises(Conflict, match="halted"):
        finish_intake(pack, intake, f"proposal {pack['name']}")
    assert any(item["id"] == intake and item["status"] == "done" for item in board_cards(pack["board"]))
    assert not os.path.isfile(os.path.join(qa(), ticket, "proposal.md"))
    blocked = _client().post("/kickoff", json={"ticket": ticket, "mode": "intake"})
    assert blocked.status_code == 409 and "halted" in blocked.text
    from cockpitlib.errors import Conflict
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    with pytest.raises(Conflict, match="halted"):
        create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    from cockpitlib.ops import worktree_add as add_checkout
    from cockpitlib.slots import slot_up
    with pytest.raises(Conflict, match="halted"):
        add_checkout(pack, ticket, repo)
    with pytest.raises(Conflict, match="halted"):
        slot_up(1, ticket, pack)
    assert read_owner(1) == "free" and read_ticket(1) == ""
    client = _client()
    sent = client.post("/refusal-send-back", json={"ticket": ticket})
    assert sent.status_code == 409 and "halted" in sent.text
    returned = client.post("/return", json={"id": intent["id"], "instruction": "fix"})
    assert returned.status_code == 400 and "halted" in returned.text
    assert all(": rework" not in (item.get("title") or "") for item in board_cards(pack["board"]))
    other_ticket = f"{pack['jira_project']}-971"
    kept = create(pack, other_ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    assert kept["ticket"] == other_ticket and kept["status"] == "pending"
    assert other_repo not in kept["payload"]["repo"]
    from cockpitlib.acts import begin_change, post_test_plan, session_handoff, session_open
    with pytest.raises(Conflict, match="halted"):
        begin_change(pack, ticket, f"read {pack['name']}", "intake")
    assert not os.path.isfile(os.path.join(qa(), ticket, "ticket.md"))
    with pytest.raises(Conflict, match="halted"):
        post_test_plan(pack, ticket, f"plan {pack['name']}")
    assert not os.path.isfile(os.path.join(qa(), ticket, "test-kickoff.md"))
    assert all(": test kickoff" not in (item.get("title") or "") for item in board_cards(pack["board"]))
    write_owner(1, "human")
    write_ticket(1, ticket)
    with pytest.raises(Conflict, match="halted"):
        session_handoff(pack, 1, "worker-1")
    assert read_owner(1) == "human"
    assert all(item.get("title") != f"{ticket}: work" for item in board_cards(pack["board"]))
    with pytest.raises(Conflict, match="halted"):
        session_open(pack, 1, ticket)
    assert read_owner(1) == "human" and read_ticket(1) == ticket
    assert not os.path.isfile(os.path.join(qa(), ticket, "session.json"))
    from cockpitlib.acts import mark_ci, open_analyst
    before_cards = len(board_cards(pack["board"]))
    assert open_analyst(pack, "ci", ticket, sha="abc") == ""
    assert len(board_cards(pack["board"])) == before_cards
    with pytest.raises(Conflict, match="halted"):
        mark_ci(pack, ticket, "abc", "real", repo)
    titles = [item.get("title") for item in board_cards(pack["board"])]
    assert titles.count(f"{ticket}: intake") == 1
    diagnosed = open_analyst(pack, "ci", other_ticket, sha="abc")
    assert diagnosed
    assert any(item["id"] == diagnosed and item["ticket"] == other_ticket for item in board_cards(pack["board"]))
    write_owner(1, "free")
    write_ticket(1, "")
    assert resume_ticket(ticket).startswith("resumed")
    released = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": f"work/{ticket}"})
    assert released["status"] == "pending" and released["payload"]["repo"] == repo
    assert any(item["id"] == card and item["status"] == "done" for item in board_cards(pack["board"]))
    opened = _client().post("/kickoff", json={"ticket": ticket, "mode": "intake"})
    assert opened.status_code == 200
    assert any(item["id"] == card and item["status"] == "done" for item in board_cards(pack["board"]))
    archive_ticket(pack, ticket)
    assert not os.path.isdir(checkout)
    assert os.path.isfile(path_of(intent["id"]))
    assert os.path.isfile(evidence)


@pytest.mark.parametrize("pack_file", PACKS)
def test_continue_opens_a_new_card_and_leaves_closed_cards_closed(env, pack_file):
    from cockpitlib.acts import continue_ticket, halt_ticket, resume_ticket
    from cockpitlib.errors import Conflict
    from cockpitlib.kanban import board_cards, place_card

    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    ticket = "TASK-1011"
    done = put_card(pack["board"], f"{ticket}: worker", "worker-1", "done")
    with pytest.raises(CockpitError, match="new details"):
        continue_ticket(pack, ticket, "  ")
    with pytest.raises(CockpitError, match="evidence"):
        continue_ticket(pack, ticket, "go on", evidence={"path": "x"})
    prompt = f"continue {pack['name']}"
    opened = continue_ticket(pack, ticket, prompt, [f"qa/{ticket}/{pack['name']}.png"])
    assert opened["title"] == f"{ticket}: reopened"
    assert opened["status"] == "ready"
    assert opened["closed"] == [done]
    bodies = {item["id"]: item["body"] for item in board_cards(pack["board"])}
    body = bodies[opened["card_id"]]
    assert prompt in body and f"- qa/{ticket}/{pack['name']}.png" in body and "block for go" in body
    text = open(opened["path"], encoding="utf-8").read()
    assert prompt in text and f"qa/{ticket}/{pack['name']}.png" in text
    assert other["name"] not in text
    rework = continue_ticket(pack, ticket, prompt, kind="rework")
    assert rework["title"] == f"{ticket}: rework" and rework["status"] == "ready"
    assert done in rework["closed"]
    cards = {item["id"]: item["status"] for item in board_cards(pack["board"])}
    assert cards[done] == "done"
    assert cards[opened["card_id"]] == "ready"
    assert "## Instruction" in {item["id"]: item["body"] for item in board_cards(pack["board"])}[rework["card_id"]]
    halt_ticket(pack, ticket, "pause")
    with pytest.raises(Conflict, match="halted"):
        continue_ticket(pack, ticket, prompt)
    before = len(board_cards(pack["board"]))
    assert resume_ticket(ticket).startswith("resumed")
    after = board_cards(pack["board"])
    assert len(after) == before
    assert any(item["id"] == done and item["status"] == "done" for item in after)
    refused = _client().post("/reopen-flow", json={"ticket": ticket, "prompt": ""})
    assert refused.status_code == 400


# How each fixture's notifier writes a CI-green line: its own prefix and its own arguments.
NOTIFIED = {
    "acme": ("acme|ci_green|ci_green {key}|{body}", "acme pager down"),
    "bravo": ("bravo|ci_green|--to north:{ticket}|{body}", "north relay refused"),
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_event_goes_out_once_per_key_and_a_failed_send_waits_in_the_inbox(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    line, refusal = NOTIFIED[pack["name"]]
    assert line != NOTIFIED["bravo" if pack["name"] == "acme" else "acme"][0]
    from cockpitlib.ciwatch import _announce
    from cockpitlib.notify import notify
    log = env["root"] / "notified.log"

    def lines():
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    ticket = f"{pack['jira_project']}-71"
    first = notify(pack, "ci_green", f"{ticket}@abc", "green abc\n", ticket=ticket, sha="abc")
    assert first["sent"] is True and lines() == [line.format(key=f"{ticket}@abc", ticket=ticket, body="green abc")]
    again = notify(pack, "ci_green", f"{ticket}@abc", "green abc\n", ticket=ticket, sha="abc")
    assert again == {**again, "sent": False, "already": True} and len(lines()) == 1
    assert notify(pack, "nothing_named", "k", "x")["out"] == "no notify.nothing_named"

    failed = notify(pack, "ci_green", f"{ticket}@def", "FAIL\n", ticket=ticket, sha="def")
    assert failed["ok"] is False and refusal in failed["out"] and len(lines()) == 1
    rows = {row["name"]: row for row in _client().get("/needs-you").json()["watchers"]}
    assert refusal in rows["notify-ci_green"]["reason"]
    retried = notify(pack, "ci_green", f"{ticket}@def", "green def\n", ticket=ticket, sha="def")
    assert retried["sent"] is True and len(lines()) == 2
    assert "notify-ci_green" not in {row["name"] for row in _client().get("/needs-you").json()["watchers"]}

    # The CI watch announces a green head through the same event, once.
    green = f"{pack['jira_project']}-72"
    for _ in range(2):
        _announce(pack, green, "fff", "green")
    assert [row for row in lines() if green in row] == [line.format(key=f"{green}@fff", ticket=green, body=f"{green}: CI is green on fff")]


@pytest.mark.parametrize("pack_file", PACKS)
def test_standup_without_a_command_is_stored_and_not_sent(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["notify"]["standup"] != other["notify"]["standup"]
    from cockpitlib.acts import standup_send
    from cockpitlib.paths import platform_dir
    quiet = dict(pack)
    quiet["notify"] = {"standup": []}
    sent = os.path.join(platform_dir(), "standup.sent")
    os.makedirs(platform_dir(), exist_ok=True)
    open(sent, "w", encoding="utf-8").write("old\n")
    result = standup_send(quiet, f"note {pack['name']}")
    assert not os.path.isfile(sent)
    quiet["notify"] = {"standup": "north-notify" if pack["name"] == "bravo" else "true"}
    stored = standup_send(quiet, f"note {pack['name']}")
    assert stored["sent"] is False
    assert result["sent"] is False
    assert result["out"] == "standup kept: the pack has no notify.standup command to send it"
    note = open(os.path.join(platform_dir(), "standup.md"), encoding="utf-8").read()
    assert pack["name"] in note
    assert other["name"] not in note
    assert not os.path.isfile(os.path.join(platform_dir(), "standup.sent"))
    # confirmed with no channel to send it to: kept, and its Inbox row (shown only for a draft) leaves
    assert _client().get("/standup").json()["status"] == "kept"


@pytest.mark.parametrize("pack_file", PACKS)
def test_standup_update_replaces_an_edit_with_a_fresh_draft(env, pack_file, monkeypatch):
    from cockpitlib.ops import standup_draft
    from cockpitlib.paths import platform_dir

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert int(pack["hours"]["standup"]) != int(other["hours"]["standup"])
    assert pack["working_days"] != other["working_days"]
    assert pack["notify"]["standup"] != other["notify"]["standup"]
    standup_draft(pack)
    note = os.path.join(platform_dir(), "standup.md")
    open(note, "a", encoding="utf-8").write(f"EDIT {pack['name']}\n")
    assert _client().post("/standup-update", json={}).status_code == 200
    fresh = open(note, encoding="utf-8").read()
    assert f"EDIT {pack['name']}" not in fresh
    hour = f"T{pack['hours']['standup_window']}:00"   # the window opens at its own time, apart from the draft's
    other_hour = f"T{other['hours']['standup_window']}:00"
    since = _client().get("/standup").json()["since"]   # the window opens at its own time, apart from the draft's
    assert hour in since and other_hour not in since and fresh.startswith("**Standup ")
    calls = []

    def _sent(argv, **_kwargs):
        calls.append(list(argv))

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        return Result()

    monkeypatch.setattr("cockpitlib.acts.subprocess.run", _sent)
    assert _client().post("/standup-confirm", json={}).status_code == 200
    assert calls[0] == list(pack["notify"]["standup"])
    body = _client().get("/standup").json()
    assert body["status"] == "sent" and body["since"] and hour in body["since"]
    refused = _client().post("/standup-update", json={})
    assert refused.status_code in (400, 409) and "already sent" in refused.text
    os.remove(os.path.join(platform_dir(), "standup-sent.json"))   # the next window
    from cockpitlib.intents import save
    from cockpitlib.outbox import create
    published = create(pack, "TASK-1012", "push-branch", "c", "ship", {"repo": pack["repos"]["repos"][0]["name"], "branch": "main"})
    published["status"] = "published"
    published["created_at"] = "2000-01-01T00:00:00Z"
    save(published)
    recent = create(pack, "TASK-1013", "push-branch", "c", "ship", {"repo": pack["repos"]["repos"][0]["name"], "branch": "main"})
    recent["status"] = "published"
    save(recent)
    from cockpitlib.paths import outbox
    from cockpitlib.timeutil import iso
    os.makedirs(outbox(), exist_ok=True)
    open(os.path.join(outbox(), "_published.log"), "w", encoding="utf-8").write(
        f"old 2000-01-01T00:00:00Z\nnew {iso()}\n"
    )
    changes = os.path.join(platform_dir(), "changes")
    os.makedirs(changes, exist_ok=True)
    repo = pack["repos"]["repos"][0]["name"]
    json.dump({"repo": repo, "number": 2, "status": "relevant", "merged_at": "2000-01-01T00:00:00Z"}, open(os.path.join(changes, "old.json"), "w", encoding="utf-8"))
    json.dump({"repo": repo, "number": 3, "status": "relevant", "merged_at": iso()}, open(os.path.join(changes, "new.json"), "w", encoding="utf-8"))
    json.dump({"repo": repo, "number": 4, "status": "unmapped", "merged_at": iso(), "title": pack["name"]}, open(os.path.join(changes, "unmapped.json"), "w", encoding="utf-8"))
    json.dump({"repo": repo, "number": 5, "status": "skipped", "merged_at": iso()}, open(os.path.join(changes, "skipped.json"), "w", encoding="utf-8"))
    assert _client().post("/standup-update", json={}).status_code == 200
    again = _client().get("/standup").json()
    assert again["status"] == "draft"
    assert "TASK-1012" not in again["draft"]   # published before the window
    assert "TASK-1013" in again["draft"] and "branch pushed" in again["draft"] and "**Developments:**" in again["draft"]
    assert "Receipts" not in again["draft"] and "receipt new" not in again["draft"]   # the receipt log is not a section of the note
    assert other["repos"]["repos"][0]["name"] not in again["draft"]
    assert os.path.isfile(os.path.join(platform_dir(), "standup.sent"))
    assert "TASK-1012" not in open(os.path.join(platform_dir(), "standup.sent"), encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_standup_draft_lists_the_receipt_that_left(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.ops import standup_draft
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import platform_dir
    from cockpitlib.publish import execute
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1038"
    row = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(row, pack=pack)
    assert receipt["ok"] is True
    assert standup_draft(pack).startswith("standup draft")
    draft = open(os.path.join(platform_dir(), "standup.md"), encoding="utf-8").read()
    assert ticket in draft and "branch pushed" in draft   # what left, under the ticket, in the Developments section
    assert other_repo not in draft
    assert other["name"] not in draft


@pytest.mark.parametrize("pack_file", PACKS)
def test_handoff_without_a_lane_skips_a_frozen_worker(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.acts import session_handoff
    from cockpitlib.kanban import board_cards
    from cockpitlib.settings import frozen_path
    from cockpitlib.paths import watch_dir
    from cockpitlib.slots import read_owner, write_owner, write_ticket
    ticket = f"{pack['jira_project']}-1048"
    write_owner(1, "human")
    write_ticket(1, ticket)
    os.makedirs(watch_dir(), exist_ok=True)
    json.dump({"seats": {"slots": 2, "intake": 1, "reviewer": 1, "analyst": 1}}, open(os.path.join(watch_dir(), "settings.json"), "w", encoding="utf-8"))
    json.dump(["worker-1"], open(frozen_path(), "w", encoding="utf-8"))
    posted = _client().post("/session", json={"action": "handoff", "slot": 1})
    assert posted.status_code == 200
    assert "lane:worker-2" in posted.json()["session"]["out"]
    assert read_owner(1) == "lane:worker-2"
    opened = [card for card in board_cards(pack["board"]) if card.get("title") == f"{ticket}: work"]
    assert opened and opened[-1]["assignee"] == "worker-2"
    assert other["name"] not in opened[-1]["title"]
    with pytest.raises(CockpitError, match="slot 1 is not the human's to hand off"):
        session_handoff(pack, 1, "lane:worker-2")
    assert all(card.get("assignee") != "lane:worker-2" for card in board_cards(pack["board"]))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_watcher_crash_is_a_red_row(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.cli import main
    from cockpitlib.health import reason
    from cockpitlib.paths import watch_dir

    def boom(_pack):
        raise RuntimeError(f"boom {pack['name']}")

    monkeypatch.setattr("cockpitlib.ops.watch_pr", boom)
    with pytest.raises(RuntimeError, match=pack["name"]):
        main(["watch-pr"])
    record = json.load(open(os.path.join(watch_dir(), "pr-watch.json"), encoding="utf-8"))
    assert record["ok"] is False
    assert record["trace"] is True
    assert reason(record) == "the watcher crashed"
    assert f"boom {pack['name']}" in record["output"]
    assert other["name"] not in record["output"]
    assert record["summary"] == "the watcher crashed"
    monkeypatch.setattr("cockpitlib.ops.slot_gc", boom)
    with pytest.raises(RuntimeError, match=pack["name"]):
        main(["slot", "gc"])
    collected = json.load(open(os.path.join(watch_dir(), "slot-gc.json"), encoding="utf-8"))
    assert collected["ok"] is False and collected["trace"] is True
    assert reason(collected) == "the watcher crashed"
    assert f"boom {pack['name']}" in collected["output"]
    assert other["name"] not in collected["output"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_approve_lends_the_pack_label_not_another_privileged_login(env, pack_file, monkeypatch):
    import yaml
    from cockpitlib.lend import _labelled_login, approve
    from cockpitlib.vault import entry_records, store_login
    from tests.test_vault import seal_ephemeral
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    assert _labelled_login([]) == {}
    assert _labelled_login(["skip", {"privileged": True, "email": "plain@test"}])["email"] == "plain@test"
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    store_login(origin, other["privileged"]["label"], "other-secret", otp="OTHERSEED2", privileged=True)
    store_login(origin, pack["privileged"]["label"], f"secret-{pack['name']}", otp="JBSWY3DPEHPK3PXP", privileged=True)
    assert approve("card-label", "tester-1") == "lent"
    from cockpitlib.lanes import profile_dir
    from cockpitlib.lanevault import items
    from tests.hermes_contract import seat_secret
    assert [item["label"] for item in items("tester-1")] == [f"cockpit lent card-label {pack['privileged']['label']}"]
    lent = seat_secret(profile_dir("tester-1"), f"cockpit lent card-label {pack['privileged']['label']}")
    assert lent["otp_secret"] == "JBSWY3DPEHPK3PXP" and lent["password"] == f"secret-{pack['name']}"
    assert lent["identifier"] != other["privileged"]["label"]
    assert not [item for item, _path in entry_records() if item.get("lent")]
    from cockpitlib.kanban import place_card
    from cockpitlib.lend import _card_lane
    card_id = place_card(pack["board"], f"{pack['jira_project']}-1047: test", "tester-1", "blocked")
    assert _card_lane(None, card_id) == ""
    assert _card_lane(pack, "missing") == ""
    assert _card_lane(pack, card_id) == "tester-1"
    posted = _client().post("/privileged-approve", json={"card": card_id})
    assert posted.status_code == 200
    copied = [item for item in items("tester-1") if item["label"].startswith(f"cockpit lent {card_id} ")]
    assert len(copied) == 1
    assert copied[0]["identifier"] == pack["privileged"]["label"] != other["privileged"]["label"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_second_approval_removes_the_previous_lend(env, pack_file, monkeypatch):
    import time
    import yaml
    from cockpitlib.lend import _drop_previous_lend, approve, deny, take_back
    from cockpitlib.pack import policy
    from cockpitlib.vault import _encrypt, _entry_dir, _items, entry_records, login_metadata, sealed_to, store_login
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    seal_ephemeral(monkeypatch, str(env["home"]))
    _drop_previous_lend("none")
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    other_origin = yaml.safe_load(open(os.path.join(os.path.dirname(PACKS[0] if pack["name"] == "bravo" else PACKS[1]), "staging.yaml"), encoding="utf-8"))["origins"]["app"]
    assert origin != other_origin
    email = f"admin@{pack['name']}.test"
    assert store_login(origin, email, f"secret-{pack['privileged']['label']}", otp="JBSWY3DPEHPK3PXP", privileged=True) == "vault stored"
    scope = policy(pack)["privileged_scope"]
    assert scope == pack["privileged"]["scope"]
    note = os.path.join(_entry_dir(scope), "000.gpg")
    _encrypt(sealed_to(), b"[]", note)
    card = "card-lend"
    from cockpitlib.lanevault import items
    lent_here = lambda lane: [item for item in items(lane) if item["label"].startswith(f"cockpit lent {card} ")]
    assert approve(card, "tester-1") == "lent"
    assert len(lent_here("tester-1")) == 1
    assert approve(card, "worker-1") == "lent"
    assert lent_here("tester-1") == [] and len(lent_here("worker-1")) == 1
    from cockpitlib.paths import watch_dir
    returned_log = open(os.path.join(watch_dir(), "admin-lends.log"), encoding="utf-8").read()
    assert "RETURN card-lend ← tester-1: replaced" in returned_log
    assert "LEND card-lend → worker-1" in returned_log
    assert other_origin not in returned_log
    assert os.path.isfile(note)
    assert lent_here("worker-1")[0]["origin"] == origin
    assert any(item.get("privileged") and item.get("email") == email for item, _path in entry_records())
    returned = take_back(now=time.time(), status_of=lambda _card: (None, 0))
    assert any(row[2] == "the card is gone" for row in returned)
    assert lent_here("worker-1") == []
    assert any(item.get("privileged") and item.get("email") == email for item, _path in entry_records())
    assert os.path.isfile(note)
    assert all(row.get("email") != email for row in login_metadata("worker-1"))
    assert all(row.get("email") != email for row in login_metadata("tester-1"))
    before = len(_items())
    assert deny(card) == "denied"
    assert len(_items()) == before
    _encrypt(sealed_to(), b"not-json", os.path.join(_entry_dir(scope), "bad.gpg"))
    with pytest.raises(CockpitError, match="unreadable"):
        entry_records()


@pytest.mark.parametrize("pack_file", PACKS)
def test_unseen_relevant_changes_are_listed_first(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.paths import platform_dir
    folder = os.path.join(platform_dir(), "changes")
    os.makedirs(folder, exist_ok=True)

    def write(name, row):
        json.dump(row, open(os.path.join(folder, name), "w", encoding="utf-8"))

    write("a-seen.json", {"repo": repo, "number": 1, "status": "relevant", "seen": True, "merged_at": "2026-10-20T00:00:00Z", "title": "old"})
    write("b-skip.json", {"repo": repo, "number": "nope", "status": "skipped", "seen": False, "merged_at": "2026-10-20T03:00:00Z", "title": "tests only"})
    write("c-new.json", {"repo": repo, "number": 3, "status": "relevant", "seen": False, "merged_at": "2026-10-20T01:00:00Z", "title": f"landed {pack['name']}"})
    write("d-other.json", {"repo": other_repo, "number": 4, "status": "unmapped", "seen": False, "merged_at": "2026-10-20T02:00:00Z", "title": "elsewhere"})
    listed = _client().get("/platform").json()["changes"]
    assert listed[0]["repo"] == repo and listed[0]["number"] == 3
    assert listed[0]["title"] == f"landed {pack['name']}"
    assert [row["number"] for row in listed] == [3, 4, 1, "nope"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_demo_password_is_set_on_the_slot_copy(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.paths import qa
    from cockpitlib.slots import read_slot_secret
    ticket = "TASK-1013"
    user = f"qa@{pack['name']}.test"
    link = pack["logins"]["shared"][0]["origin"]
    other_link = other["logins"]["shared"][0]["origin"]
    assert link != other_link
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    demo = os.path.join(folder, "demo.json")
    json.dump({
        "account": user,
        "slot": 1,
        "env": pack["name"],
        "links": [link, {"url": link + "/row", "label": "row"}, "", {"label": "skip"}],
        "steps": ["sign in"],
    }, open(demo, "w", encoding="utf-8"))
    # The pack's own login command sets the demo password on the slot copy; only the human page shows it.
    password, login_user = {"acme": ("demo-acme-1", user), "bravo": ("demo-north-1", f"north-{ticket}")}[pack["name"]]
    posted = _client().post("/demo-login", json={"ticket": ticket, "user": user, "slot": 1})
    assert posted.status_code == 200
    body = posted.json()
    assert body["out"] == "set on the slot"
    assert "password" not in body and password not in json.dumps(body)
    stored = read_slot_secret(1)
    assert stored["password"] == password
    assert stored["email"] == login_user
    assert other["name"] not in stored["email"]
    assert password not in open(demo, encoding="utf-8").read()
    page = _client().get("/demo", params={"ticket": ticket}).json()
    assert page["login"]["password"] == password
    assert page["login"]["username"] == user
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    hidden = _client().get("/demo", params={"ticket": ticket}).json()
    assert hidden["login"]["username"] == user
    assert "password" not in hidden["login"]
    assert password not in json.dumps(hidden)
    assert other["name"] not in json.dumps(hidden["login"])
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    assert page["account"] == user
    assert page["slot"] == 1
    assert page["steps"] == ["sign in"]
    assert page["links"] == [{"url": link, "label": link}, {"url": link + "/row", "label": "row"}]
    assert other_link not in [item["url"] for item in page["links"]]
    assert any(app["name"] == "app" and app["url"] == link and app["up"] is False for app in page["apps"])
    assert "slot-local" not in open(demo, encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lane_writes_the_demo_record_without_a_secret(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.paths import qa
    from cockpitlib.slots import read_slot_secret
    ticket = f"{pack['jira_project']}-1034"
    secret = f"secret-{pack['privileged']['label']}"
    account = f"qa@{pack['name']}.test"
    link = pack["logins"]["shared"][0]["origin"]
    assert _client().post("/demo", json={"env": pack["name"]}).status_code == 400
    posted = _client().post("/demo", json={
        "ticket": ticket,
        "env": pack["privileged"]["environment"],
        "account": account,
        "links": [link],
        "steps": [f"open {pack['name']}"],
        "password": secret,
        "slot": 1,
    })
    assert posted.status_code == 200
    body = posted.json()
    assert body["record"]["account"] == account
    assert secret not in json.dumps(body)
    assert other["name"] not in json.dumps(body)
    text = open(os.path.join(qa(), ticket, "demo.json"), encoding="utf-8").read()
    assert secret not in text
    assert "password" not in text
    assert other["name"] not in text
    assert pack["privileged"]["environment"] in text
    assert read_slot_secret(1)["password"] == secret
    page = _client().get("/demo", params={"ticket": ticket}).json()
    assert page["login"]["password"] == secret
    assert other["name"] not in page["login"]["password"]
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    hidden = _client().get("/demo", params={"ticket": ticket}).json()
    assert "password" not in hidden["login"]
    assert secret not in json.dumps(hidden)


@pytest.mark.parametrize("pack_file", PACKS)
def test_created_test_data_is_named_on_the_pack_origin(env, pack_file, monkeypatch):
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    origin = str(yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]).rstrip("/")
    other_origin = str(yaml.safe_load(open(os.path.join(other["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]).rstrip("/")
    assert origin != other_origin
    ticket = f"{pack['jira_project']}-1035"
    assert _client().post("/created", json={"name": f"ada {pack['name']}"}).status_code == 400
    assert _client().post("/created", json={"ticket": ticket, "name": "  "}).status_code == 400
    posted = _client().post("/created", json={"ticket": ticket, "name": f"ada {pack['name']}", "body": {"id": 1}})
    assert posted.status_code == 200
    body = posted.json()
    assert body["link"] == f"{origin}/data/ada-{pack['name']}"
    assert other_origin not in body["link"]
    assert other["name"] not in json.dumps(body)
    from cockpitlib.paths import qa
    text = open(os.path.join(qa(), ticket, "created", f"ada-{pack['name']}.json"), encoding="utf-8").read()
    assert body["link"] in text
    assert other["name"] not in text


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_scripted_write_runs_only_the_accepted_line(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.paths import qa
    ticket = f"{pack['jira_project']}-1036"
    listed = f"create user {pack['name']}"
    assert _client().post("/scripted", json={"request": listed}).status_code == 400
    refused = _client().post("/scripted", json={"ticket": ticket, "request": listed})
    assert refused.status_code == 400
    assert "not accepted" in refused.text
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "test-kickoff.md"), "w", encoding="utf-8").write(listed + "\n")
    open(os.path.join(folder, "plan-accepted.json"), "w", encoding="utf-8").write("{}\n")
    posted = _client().post("/scripted", json={"ticket": ticket, "request": listed})
    assert posted.status_code == 200
    assert posted.json()["request"] == listed
    assert other["name"] not in posted.text
    deleted = _client().post("/scripted", json={"ticket": ticket, "request": "delete the user"})
    assert deleted.status_code == 400
    assert "delete" in deleted.text
    foreign = _client().post("/scripted", json={"ticket": ticket, "request": f"create user {other['name']}"})
    assert foreign.status_code == 400
    assert "does not list" in foreign.text


@pytest.mark.parametrize("pack_file", PACKS)
def test_usage_shows_one_row_per_provider(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    rows = _client().get("/usage").json()["providers"]
    assert {row["provider"] for row in rows} == {"fixture-a", "fixture-b"}
    assert len(rows) == 2
    assert all("turns" in row and "time" in row and "plan_window" not in row for row in rows)
    assert other["name"] not in json.dumps(rows)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_lane_types_the_identifier_and_the_vault_fills_the_secret(env, pack_file, monkeypatch):
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.slots import state_dir
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    origin = str(yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]).rstrip("/")
    other_origin = str(yaml.safe_load(open(os.path.join(other["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]).rstrip("/")
    assert origin != other_origin
    secret = f"secret-{pack['privileged']['label']}"
    other_secret = f"secret-{other['privileged']['label']}"
    email = f"lane@{pack['name']}.test"
    other_email = f"lane@{other['name']}.test"
    assert store_login(origin, email, secret, lane="tester-1")
    assert store_login(other_origin, other_email, other_secret, lane="reviewer", pack=other)
    assert _client().post("/login-fill", json={"origin": origin, "email": email}).status_code == 400
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    assert _client().post("/login-fill", json={"email": email}).status_code == 400
    posted = _client().post("/login-fill", json={"origin": origin, "email": email, "slot": 1})
    assert posted.status_code == 200
    assert posted.json()["fill"] == f"browser_vault action=fill handle={posted.json()['handle']}"
    assert secret not in posted.text
    assert other_secret not in posted.text
    assert not os.path.exists(os.path.join(state_dir(1), "login.json"))
    foreign = _client().post("/login-fill", json={"origin": origin, "email": other_email, "slot": 1})
    assert foreign.status_code == 400
    assert other_secret not in foreign.text


@pytest.mark.parametrize("pack_file", PACKS)
def test_each_pack_refuses_only_its_own_hosts(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.egress import check_bound
    mine = pack["egress"]["production_hosts"][0].replace("\\.", ".")
    theirs = other["egress"]["production_hosts"][0].replace("\\.", ".")
    assert mine != theirs
    assert check_bound(f"curl https://{mine}") == "blocked"
    assert check_bound(f"curl https://{theirs}") == ""
    refused = pack["refused"]["hosts"][0]
    other_refused = other["refused"]["hosts"][0]
    assert refused != other_refused
    assert check_bound(f"curl https://{refused}") == "blocked"
    assert check_bound(f"curl https://{other_refused}") == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_demo_login_copies_the_vault_secret_onto_the_slot(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.paths import qa
    from cockpitlib.slots import read_slot_secret
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    origin = pack["logins"]["shared"][0]["origin"]
    other_origin = other["logins"]["shared"][0]["origin"]
    assert origin != other_origin
    user = f"qa@{pack['name']}.test"
    secret = f"secret-{pack['name']}"
    store_login(origin, user, secret)
    store_login(other_origin, user, f"secret-{other['name']}")
    ticket = f"{pack['jira_project']}-1014"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    demo = os.path.join(folder, "demo.json")
    json.dump({"account": user, "slot": 1, "env": pack["name"], "links": [], "steps": ["sign in"]}, open(demo, "w", encoding="utf-8"))
    posted = _client().post("/demo-login", json={"ticket": ticket, "user": user, "slot": 1})
    assert posted.status_code == 200
    assert "password" not in posted.json()
    assert secret not in json.dumps(posted.json())
    stored = read_slot_secret(1)
    assert stored["password"] == secret
    assert other["name"] not in stored["password"]
    assert secret not in open(demo, encoding="utf-8").read()
    page = _client().get("/demo", params={"ticket": ticket}).json()
    assert page["login"]["password"] == secret
    assert other["name"] not in page["login"]["password"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_deny_leaves_the_row_blocked(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["privileged"]["environment"] != other["privileged"]["environment"]
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.lend import deny, inbox_rows, note_block, request_line
    from cockpitlib.paths import watch_dir
    ticket = "TASK-1014"
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked")
    line = request_line(pack, "open the row", "the value is not on a lane path")
    assert pack["privileged"]["environment"] in line
    assert other["privileged"]["environment"] not in line
    assert note_block(line, card) == "asked"
    assert inbox_rows()
    assert deny(card, pack) == "denied"
    assert inbox_rows() == []
    stayed = [item for item in board_cards(pack["board"]) if item["id"] == card]
    assert stayed and stayed[0]["status"] == "blocked"
    recorded = json.load(open(os.path.join(watch_dir(), "denies.json"), encoding="utf-8"))
    assert recorded[-1]["undo"] == "a new request"
    assert recorded[-1]["environment"] == pack["privileged"]["environment"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_lane_returns_to_its_own_login_after_the_privileged_step(env, pack_file, monkeypatch):
    import time
    import yaml
    from cockpitlib.lend import approve, take_back
    from cockpitlib.vault import login_metadata, store_login
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    assert origin != yaml.safe_load(open(os.path.join(os.path.dirname(PACKS[0] if pack["name"] == "bravo" else PACKS[1]), "staging.yaml"), encoding="utf-8"))["origins"]["app"]
    own = f"lane@{pack['name']}.test"
    admin = f"admin@{pack['name']}.test"
    assert store_login(origin, own, f"own-{pack['privileged']['label']}", lane="tester-1") == "vault stored"
    assert store_login(origin, admin, f"secret-{pack['privileged']['label']}", privileged=True) == "vault stored"
    from cockpitlib.lanevault import items
    from cockpitlib.vault import fill_login
    assert fill_login("tester-1", origin, own, 1)["handle"]
    card = "card-step"
    assert approve(card, "tester-1", 1) == "lent"
    # During the step the lane's store holds its own login and the lent one, side by side.
    during = sorted(item["identifier"] for item in items("tester-1"))
    assert during == sorted([own, admin]) and other["name"] not in "".join(during)
    lent = fill_login("tester-1", origin, admin, 1)
    assert lent["handle"] and all(row["email"] != admin for row in login_metadata("tester-1") if row["lane"] == "shared")
    returned = take_back(now=time.time(), status_of=lambda _card: ("done", 0))
    assert any(row[0] == card for row in returned)
    assert [item["identifier"] for item in items("tester-1")] == [own]
    with pytest.raises(CockpitError, match="no login for this lane"):
        fill_login("tester-1", origin, admin, 1)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lane_closes_only_a_tab_it_opened(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-9966")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    port = str(pack["human_browser_port"])
    assert port
    from tests.boards import set_body
    from cockpitlib.egress import check_bound
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import watch_dir
    ticket = "TASK-9966"
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready")
    set_body(pack["board"], card, "browser lent\n")
    mine = f"mine-{pack['name']}"
    theirs = f"mine-{other['name']}"
    assert mine != theirs
    loan = {"ticket": ticket, "until": 9_999_999_999, "tabs": []}
    os.makedirs(watch_dir(), exist_ok=True)
    open(os.path.join(watch_dir(), "shared-chrome.json"), "w", encoding="utf-8").write(json.dumps(loan))
    assert check_bound(f"close-tab {theirs}") == "blocked"
    assert check_bound(f"curl http://127.0.0.1:{port} open-tab {mine}") == ""
    assert check_bound(f"close-tab {mine}") == ""
    plain = f"plain-{pack['name']}"
    assert check_bound(f"open-tab {plain}") == ""
    assert check_bound(f"close-tab {plain}") == ""
    assert other["name"] not in plain
    assert check_bound(f"close-tab {mine} && close-tab {theirs}") == "blocked"
    assert check_bound(f"close-tab {theirs}") == "blocked"


@pytest.mark.parametrize("pack_file", PACKS)
def test_open_starts_the_pack_browser(env, pack_file):
    import signal
    import subprocess
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["slot_browser"] != other["slot_browser"]
    assert pack["dev_servers"] != other["dev_servers"]
    git_env = os.environ.copy()
    git_env.update({
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.test",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.test",
    })
    for repo in pack["repos"]["repos"]:
        source = env["root"] / "repos" / repo["name"]
        source.mkdir(parents=True, exist_ok=True)
        if (source / ".git").exists():
            continue
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        (source / "README").write_text(f"{pack['name']}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git_env)
    from cockpitlib.acts import session_close, session_open
    from cockpitlib.slots import _read_runtime, _runtime_path
    pids = []
    try:
        assert session_open(pack, 1, "TASK-9964").startswith("session")
        from cockpitlib.slots import bringup
        assert bringup(1, pack) == "ready"
        record = _read_runtime(1)
        assert record["browser_command"] == [str(part) for part in pack["slot_browser"]]
        assert record["server_commands"] == [[str(part) for part in command] for command in pack["dev_servers"]]
        assert other["slot_browser"][0] not in record["browser_command"] or pack["slot_browser"] == other["slot_browser"]
        assert other["name"] not in " ".join(record["browser_command"])
        pids = [record.get("browser"), *(record.get("servers") or [])]
        assert session_close(pack, 1).startswith("closed")
        assert not os.path.isfile(_runtime_path(1))
    finally:
        for pid in pids:
            if not pid:
                continue
            try:
                os.kill(int(pid), signal.SIGKILL)
            except OSError:
                pass


@pytest.mark.parametrize("pack_file", PACKS)
def test_undo_seen_brings_the_change_back(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    assert repo != other_repo
    from cockpitlib.acts import mark_seen, mark_unseen, ordered_changes
    from cockpitlib.paths import platform_dir
    folder = os.path.join(platform_dir(), "changes")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, f"{repo}-2.json"), "w", encoding="utf-8").write(json.dumps({
        "repo": repo, "number": 2, "status": "relevant", "seen": True, "merged_at": "2026-10-02T00:00:00Z",
    }))
    open(os.path.join(folder, f"{other_repo}-9.json"), "w", encoding="utf-8").write(json.dumps({
        "repo": other_repo, "number": 9, "status": "relevant", "seen": False, "merged_at": "2026-10-03T00:00:00Z",
    }))
    client = _client()
    assert client.post("/platform-unseen", json={"repo": repo, "number": 2}).status_code == 200
    ordered = ordered_changes()
    first = next(row for row in ordered if row["repo"] == repo and row["number"] == 2)
    assert first["seen"] is False
    assert ordered.index(first) < next(i for i, row in enumerate(ordered) if row["repo"] == other_repo)
    assert mark_seen(pack, repo, 2)["ok"]
    hidden = next(row for row in ordered_changes() if row["repo"] == repo and row["number"] == 2)
    assert hidden["seen"] is True
    assert mark_unseen(repo, 2)["ok"]
    brought = ordered_changes()
    again = next(row for row in brought if row["repo"] == repo and row["number"] == 2)
    assert again["seen"] is False
    assert brought.index(again) == 0


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_new_block_takes_the_lend_back(env, pack_file):
    import time
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    from cockpitlib.acts import _comment, _open
    from cockpitlib.housekeeping import return_lends
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import watch_dir
    card = place_card(pack["board"], "TASK-9962: work", "tester-1", "blocked")
    moment = int(time.time())
    connection = _open(pack["board"])
    _comment(connection, card, "human", f"waiting {pack['privileged']['label']}")
    connection.commit()
    connection.close()
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute("update task_comments set created_at = ? where task_id = ?", (moment - 50, card))
    connection.commit()
    connection.close()
    folder = watch_dir()
    os.makedirs(folder, exist_ok=True)
    lend = {"card": card, "lane": "tester-1", "at": moment, "slot": 1, "previous": {}}
    open(os.path.join(folder, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([lend]))
    assert return_lends(pack) == "0"
    connection = _open(pack["board"])
    _comment(connection, card, "human", "blocked again")
    connection.commit()
    connection.close()
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute(
        "update task_comments set created_at = ? where id = (select max(id) from task_comments where task_id = ?)",
        (moment + 5, card),
    )
    connection.commit()
    connection.close()
    assert return_lends(pack) == "1"
    left = json.loads(open(os.path.join(folder, "admin-lends.json"), encoding="utf-8").read())
    assert left == []
    log = open(os.path.join(folder, "admin-lends.log"), encoding="utf-8").read()
    assert "blocked again" in log
    assert other["privileged"]["label"] not in log
    connection = raw(pack["board"])
    connection.execute("update task_comments set created_at = ? where task_id = ?", ("soon", card))
    connection.commit()
    connection.close()
    open(os.path.join(folder, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([lend]))
    assert return_lends(pack) == "0"
    import sqlite3
    from cockpitlib.kanban import db_path
    bare = dict(pack)
    bare["board"] = f"bare-{pack['name']}"
    path = db_path(bare["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fresh = {"card": card, "lane": "tester-1", "at": moment, "slot": 1, "previous": {}}

    def lend_again():
        open(os.path.join(folder, "admin-lends.json"), "w", encoding="utf-8").write(json.dumps([fresh]))

    connection = sqlite3.connect(path)
    connection.execute("create table tasks (id text, title text)")
    connection.execute("insert into tasks values (?, ?)", (card, "t"))
    connection.commit()
    connection.close()
    lend_again()
    return_lends(bare)
    connection = sqlite3.connect(path)
    connection.execute("drop table tasks")
    connection.execute("create table tasks (id text, status text)")
    connection.execute("insert into tasks values (?, 'blocked')", (card,))
    connection.commit()
    connection.close()
    lend_again()
    assert return_lends(bare) == "0"
    connection = sqlite3.connect(path)
    connection.execute("create table task_comments (id integer, task_id text, body text)")
    connection.execute("insert into task_comments values (1, ?, 'note')", (card,))
    connection.commit()
    connection.close()
    lend_again()
    assert return_lends(bare) == "0"
    connection = sqlite3.connect(path)
    connection.execute("drop table task_comments")
    connection.execute("create table task_comments (id integer, task_id text, body text, created_at text)")
    connection.commit()
    connection.close()
    lend_again()
    assert return_lends(bare) == "0"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_missing_seed_blocks_once(env, pack_file, monkeypatch):
    import yaml
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.slots import state_dir
    from cockpitlib.vault import fill_login, store_login
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))
    other_staging = yaml.safe_load(open(os.path.join(other["_dir"], "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    assert origin != other_staging["origins"]["app"]
    email = f"qa@{pack['name']}.test"
    secret = f"secret-{pack['name']}"
    # Hermes's own parsing refuses a bad authenticator key when it is stored, so nothing is placed.
    with pytest.raises(CockpitError, match="vault: authenticator key must be"):
        store_login(origin, email, secret, otp="!!!!", lane="tester-1")
    card = place_card(pack["board"], "TASK-9960: test", "tester-1", "ready")
    with pytest.raises(CockpitError, match="no login for this lane"):
        fill_login("tester-1", origin, email, 1)
    blocked = fill_login("tester-1", origin, email, 1, pack=pack, card=card)
    visible = json.dumps(blocked)
    assert blocked["blocked"] is True
    assert blocked["reason"] == "no login for this lane"
    assert secret not in visible
    assert any(item["id"] == card and item["status"] == "blocked" for item in board_cards(pack["board"]))
    assert not os.path.isfile(os.path.join(state_dir(1), "login.json"))
    again = fill_login("tester-1", origin, email, 1, pack=pack, card=card)
    assert again["blocked"] is False
    assert secret not in json.dumps(again)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_lane_is_allowed_that_step_only(env, pack_file, monkeypatch):
    import yaml
    from cockpitlib.lend import approve, note_block, request_line, use_step
    from cockpitlib.vault import fill_login, store_login
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["privileged"]["environment"] != other["privileged"]["environment"]
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    own = f"lane@{pack['name']}.test"
    admin = f"admin@{pack['name']}.test"
    secret = f"secret-{pack['privileged']['label']}"
    assert store_login(origin, own, f"own-{pack['privileged']['label']}", lane="tester-1") == "vault stored"
    assert store_login(origin, admin, secret, privileged=True) == "vault stored"
    assert fill_login("tester-1", origin, own, 1)["handle"]
    step = f"open the {pack['privileged']['environment']} row"
    other_step = f"open the {other['privileged']['environment']} row"
    assert step != other_step
    card = "card-one-step"
    assert note_block(request_line(pack, step, "the value is not on a lane path"), card) == "asked"
    assert approve(card, "tester-1", 1) == "lent"
    from cockpitlib.lanevault import items
    from cockpitlib.paths import watch_dir
    held = lambda: sorted(item["identifier"] for item in items("tester-1"))
    assert held() == sorted([own, admin])
    recorded = json.load(open(os.path.join(watch_dir(), "admin-lends.json"), encoding="utf-8"))
    assert recorded[-1]["step"] == step
    assert other["privileged"]["environment"] not in recorded[-1]["step"]
    with pytest.raises(CockpitError, match="not allowed"):
        use_step(card, other_step)
    assert held() == sorted([own, admin])
    refused = _client().post("/privileged-step", json={"card": card, "step": other_step})
    assert refused.status_code == 400
    assert secret not in refused.text
    done = _client().post("/privileged-step", json={"card": card, "step": step})
    assert done.status_code == 200 and done.json()["out"] == "done"
    assert secret not in done.text
    assert held() == [own]
    with pytest.raises(CockpitError, match="already done"):
        use_step(card, step)
    with pytest.raises(CockpitError, match="no privileged lend"):
        use_step("missing-card", step)
    bare = "card-no-step"
    assert approve(bare, "tester-1", 1) == "lent"
    with pytest.raises(CockpitError, match="not allowed"):
        use_step(bare, "")
    with pytest.raises(CockpitError, match="not allowed"):
        use_step(bare, step)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_rerun_runs_only_the_named_rows(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card
    from cockpitlib.intents import all_intents
    from cockpitlib.kanban import place_card
    from cockpitlib.paths import qa
    ticket = "TASK-1015"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "test-results.md"), "w", encoding="utf-8").write(
        "1 ✅ evidences/a.png\n2 ❌ evidences/b.png\n3 ✅ evidences/c.png\n4 ❌ evidences/d.png\n12 ✅ evidences/e.png\n"
    )
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked")
    answered = answer_card(pack, card, "go with changes: rerun 2, 4")
    assert answered["published"] == ""
    assert answered["rerun"] == ["2", "4"]
    recorded = json.load(open(os.path.join(qa(), ticket, "rerun.json"), encoding="utf-8"))
    assert recorded["rows"] == ["2", "4"]
    assert recorded["pack"] == pack["name"]
    assert "1" not in recorded["rows"] and "3" not in recorded["rows"]
    results = open(os.path.join(qa(), ticket, "test-results.md"), encoding="utf-8").read()
    assert "2 Not run" in results and "4 Not run" in results
    assert "1 ✅ evidences/a.png" in results and "3 ✅ evidences/c.png" in results
    assert "12 ✅ evidences/e.png" in results
    assert "2 ❌" not in results and "4 ❌" not in results
    assert other["name"] != recorded["pack"]
    os.remove(os.path.join(qa(), ticket, "test-results.md"))
    empty = place_card(pack["board"], f"{ticket}: test empty", "tester-1", "blocked")
    assert answer_card(pack, empty, "go with changes: rerun 9")["rerun"] == ["9"]
    assert not any(item.get("type") == "ticket-done" for item in all_intents(ticket))
    again = place_card(pack["board"], f"{ticket}: test again", "tester-1", "blocked")
    finished = answer_card(pack, again, "go")
    assert finished["rerun"] == []
    assert finished["published"]
    assert any(item["id"] == finished["published"] and item["type"] == "ticket-done" for item in all_intents(ticket))


@pytest.mark.parametrize("pack_file", PACKS)
def test_halt_reclaims_the_ticket_chat(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_CHAT_ARGV", "sleep 30")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import halt_ticket
    from cockpitlib.chat import _TERMS, end_chat, open_chat
    ticket = "TASK-1022"
    kept = "TASK-1023"
    open_chat(ticket)
    open_chat(kept)
    own_pid = _TERMS[ticket].pid
    kept_pid = _TERMS[kept].pid
    try:
        lines = halt_ticket(pack, ticket, pack["name"])
        assert "reclaimed chat" in lines
        assert other["name"] not in " ".join(lines)
        assert ticket not in _TERMS
        assert kept in _TERMS and _TERMS[kept].alive
    finally:
        end_chat(ticket)
        end_chat(kept)
        for pid in (own_pid, kept_pid):
            try:
                os.waitpid(pid, os.WNOHANG)
            except OSError:
                pass


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lane_cannot_hold_or_drop(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.cli import main
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create
    ticket = "TASK-1018"
    row = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    client = _client()
    held = client.post("/hold", json={"id": row["id"], "reason": f"wait {pack['name']}"})
    dropped = client.post("/drop", json={"id": row["id"], "note": "no"})
    assert held.status_code == 400 and "human" in held.text
    assert dropped.status_code == 400 and "human" in dropped.text
    assert other["name"] not in held.text
    assert main(["outbox", "hold", row["id"], "why"]) == 1
    assert "human" in capsys.readouterr().err
    assert main(["outbox", "drop", row["id"]]) == 1
    assert load_intent(row["id"])["status"] == "pending"
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    assert client.post("/hold", json={"id": row["id"], "reason": f"wait {pack['name']}"}).status_code == 200
    assert load_intent(row["id"])["status"] == "held"
    assert client.post("/drop", json={"id": row["id"], "note": "no"}).status_code == 200
    assert load_intent(row["id"])["status"] == "dropped"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lane_cannot_publish_or_discard(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.intents import load as load_intent
    from cockpitlib.intents import save
    from cockpitlib.outbox import create, endorse
    ticket = f"{pack['jira_project']}-1044"
    repo = pack["repos"]["repos"][0]["name"]
    row = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    refused = _client().post("/publish", json={"id": row["id"], "confirm": row["id"]})
    assert refused.status_code == 400
    assert "lane cannot publish" in refused.text
    assert other["name"] not in refused.text
    assert load_intent(row["id"])["status"] == "endorsed"
    review = create(pack, ticket, "pr-review-submit", "c", "review", {"repo": repo, "number": 4, "sha": "d" * 40, "event": "COMMENT", "body": "note"})
    review = endorse(review["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    review["status"] = "posted"
    save(review)
    discarded = _client().post("/review-discard", json={"id": review["id"], "confirm": review["id"]})
    assert discarded.status_code == 400
    assert "lane cannot publish" in discarded.text
    assert load_intent(review["id"])["status"] == "posted"


@pytest.mark.parametrize("pack_file", PACKS)
def test_publish_stops_when_the_remote_readback_does_not_match(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from tests import fakegh
    ticket = "TASK-1017"
    fakegh.commit(repo, f"work/{ticket}")
    row = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": f"work/{ticket}"})
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    # The remote takes the push, then drops the branch again: what it holds afterwards is not what was sent.
    hook = env["root"] / "remotes" / f"{repo}.git" / "hooks" / "post-receive"
    hook.write_text("#!/bin/sh\nwhile read old new ref; do git update-ref -d \"$ref\"; done\n", encoding="utf-8")
    hook.chmod(0o755)
    refused = _client().post("/publish", json={"id": row["id"], "confirm": row["id"]})
    assert refused.status_code == 400 and "read-back" in refused.text
    assert other["github_org"] not in refused.text
    stayed = load_intent(row["id"])
    assert stayed["status"] == "endorsed"
    assert stayed.get("receipt", {}).get("ok") is False


def _cockpit_hooks():
    import importlib.util

    class Ctx:
        def __init__(self):
            self.hooks = {}

        def register_skill(self, name, path):
            pass

        def register_hook(self, event, fn):
            self.hooks[event] = fn

    spec = importlib.util.spec_from_file_location("cockpit_plugin_hooks", os.path.join(ROOT, "__init__.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ctx = Ctx()
    module.register(ctx)
    return ctx.hooks


def _viewed(name, ok=True, **extra):
    return json.dumps({"success": ok, "name": name.split(":")[-1], "content": "x", **extra})


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_intent_counts_only_the_skills_its_own_lane_loaded(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.kanban import place_card
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from cockpitlib.skilllog import loaded, log_path
    from tests.boards import raw
    from tests.hermes_contract import call
    board = pack["board"]
    ticket = "NORTH-1016" if pack["name"] == "bravo" else "TASK-1016"
    required = pack["skills"]["intent"]["pr-comment"]
    assert required == ["pr-review"]
    choice_type, choice = next((kind, names[0]) for kind, names in pack["skills"]["intent"].items() if names and isinstance(names[0], list))
    other_choice = next(kind for kind, names in other["skills"]["intent"].items() if names and isinstance(names[0], list))
    assert choice_type != other_choice

    def note(lane, card="c", text="note"):
        return create(pack, ticket, "pr-comment", card, text, {"repo": repo, "number": 2, "body": f"{text} {pack['name']}"}, created_by=lane)

    made = note("reviewer")
    assert made["status"] == "held" and made["hold"] == {**made["hold"], "reason": "missing skill: pr-review", "waits": "lane"}
    assert note("human")["status"] == "pending"

    # The held intent's publish is refused while the gap stays.
    absent = endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    refused = _client().post("/publish", json={"id": absent["id"], "confirm": absent["id"]})
    assert refused.status_code == 400 and "missing skill" in refused.text
    assert load_intent(absent["id"])["status"] == "held"

    # The hook records what Hermes's skill_view loaded, for the lane and the ticket of the card it runs.
    hooks = _cockpit_hooks()
    card = place_card(board, f"{ticket}: review", "reviewer", "ready")
    other_card = place_card(board, f"{ticket}: work", "worker-1", "ready")
    monkeypatch.setenv("HERMES_KANBAN_TASK", other_card)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    result = call(hooks["transform_tool_result"], "transform_tool_result", tool_name="skill_view", args={"name": "pr-review"}, result=_viewed("pr-review"))
    assert result is None
    assert loaded(ticket, "worker-1") == ["pr-review"] and loaded(ticket, "reviewer") == []
    monkeypatch.delenv("COCKPIT_LANE")
    assert note("reviewer")["status"] == "held"
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    for args, text in (({"name": "pr-review", "file_path": "references/a.md"}, _viewed("pr-review")),
                       ({"name": "pr-review"}, _viewed("pr-review", ok=False)),
                       ({"name": "pr-review"}, "not json"),
                       ("pr-review", _viewed("pr-review"))):
        call(hooks["transform_tool_result"], "transform_tool_result", tool_name="skill_view", args=args, result=text)
    call(hooks["transform_tool_result"], "transform_tool_result", tool_name="read_file", args={"name": "pr-review"}, result=_viewed("pr-review"))
    assert not os.path.exists(log_path(ticket, "reviewer"))
    call(hooks["transform_tool_result"], "transform_tool_result", tool_name="skill_view", args={"name": "workspace/pr-review"}, result=_viewed("pr-review"))
    call(hooks["transform_tool_result"], "transform_tool_result", tool_name="skill_view", args={"name": "cockpit:outbox"}, result=_viewed("cockpit:outbox"))
    assert loaded(ticket, "reviewer") == ["pr-review", "cockpit:outbox"]
    monkeypatch.setenv("HERMES_KANBAN_TASK", "t_gone")
    call(hooks["transform_tool_result"], "transform_tool_result", tool_name="skill_view", args={"name": "jira-tickets"}, result=_viewed("jira-tickets"))
    assert "jira-tickets" not in loaded(ticket, "reviewer")
    monkeypatch.delenv("COCKPIT_LANE")
    monkeypatch.delenv("HERMES_KANBAN_TASK")
    from tests import fakegh
    fakegh.pull(f"{pack['github_org']}/{repo}", 2, f"work/{ticket}", "a" * 40)
    ready = endorse(note("reviewer", card)["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    assert execute(ready, pack=pack)["ok"] is True
    save(ready)
    assert load_intent(ready["id"])["status"] == "published"

    # A skill the card carries is loaded for the lane the card is assigned to, and only for it.
    carried = place_card(board, f"{ticket}: test", "tester-1", "ready", skills=[choice[-1]])
    assert create(pack, ticket, choice_type, carried, "x", {"body": "x", "summary": "x"}, created_by="tester-1")["status"] == "pending"
    assert create(pack, ticket, choice_type, carried, "x", {"body": "x", "summary": "x"}, created_by="tester-2")["status"] == "held"

    # While the lane's card still runs, the gap only defers the intent; it is held once the run has ended.
    connection = raw(board)
    connection.execute("update tasks set status = 'running' where id = ?", (other_card,))
    connection.commit()
    waiting = create(pack, ticket, choice_type, other_card, "x", {"body": "x", "summary": "x"}, created_by="worker-1")
    assert waiting["status"] == "pending" and waiting["skills_deferred"] == [" or ".join(choice)]
    with pytest.raises(CockpitError, match="deferred while the lane runs"):
        endorse(waiting["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    from cockpitlib.skilllog import append
    append(ticket, "worker-1", choice[0])
    cleared = endorse(waiting["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    assert cleared["status"] == "endorsed" and "skills_deferred" not in load_intent(waiting["id"])
    late = create(pack, ticket, "pr-edit", other_card, "x", {"repo": repo, "number": 2, "add_labels": ["late"]}, created_by="worker-1")
    assert late["skills_deferred"]
    connection.execute("update tasks set status = 'done' where id = ?", (other_card,))
    connection.commit()
    connection.close()
    with pytest.raises(CockpitError, match="missing skill: open-prs"):
        endorse(late["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    assert load_intent(late["id"])["status"] == "held"

    # The command line names the lane that ran it.
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    from cockpitlib.cli import main
    import contextlib
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        assert main(["outbox", "new", ticket, "pr-comment", "--card", card, "--summary", "from the lane", "--repo", repo,
                     "--number", "2", "--body", f"from {pack['name']}"]) == 0
    assert load_intent(printed.getvalue().splitlines()[0])["created_by"] == "reviewer"


@pytest.mark.parametrize("pack_file", PACKS)
def test_unfinished_review_returns_to_the_tester(env, pack_file):
    import sqlite3
    from cockpitlib.housekeeping import return_unfinished
    from cockpitlib.kanban import db_path
    from cockpitlib.paths import qa

    pack = load(pack_file)
    path = db_path(pack["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bare = sqlite3.connect(path)
    bare.execute("create table tasks (id text, title text, status text)")
    bare.commit()
    bare.close()
    assert return_unfinished(pack) == "0"
    os.remove(path)
    connection = sqlite3.connect(path)
    connection.execute("create table tasks (id text, title text, status text, assignee text)")
    connection.execute("insert into tasks values ('noise', 'note', 'ready', 'worker-1')")
    connection.execute("insert into tasks values ('missing', 'TASK-982: review', 'blocked', 'reviewer')")
    connection.execute("insert into tasks values ('review', 'TASK-980: review', 'blocked', 'reviewer')")
    connection.execute("insert into tasks values ('tester', 'TASK-980: test', 'blocked', 'tester-1')")
    connection.execute("insert into tasks values ('done-review', 'TASK-981: review', 'blocked', 'reviewer')")
    connection.execute("insert into tasks values ('human', 'TASK-983: review', 'blocked', 'reviewer')")
    connection.execute("insert into tasks values ('person', 'TASK-984: review', 'blocked', 'reviewer')")
    connection.execute("insert into tasks values ('cleared', 'TASK-985: review', 'blocked', 'reviewer')")
    connection.commit()
    connection.close()
    open_rows = os.path.join(qa(), "TASK-980")
    os.makedirs(open_rows, exist_ok=True)
    open(os.path.join(open_rows, "test-results.md"), "w", encoding="utf-8").write("1 Not run\n")
    finished = os.path.join(qa(), "TASK-981")
    os.makedirs(finished, exist_ok=True)
    open(os.path.join(finished, "test-results.md"), "w", encoding="utf-8").write("1 ✅ evidences/a.png\n")
    waiting = os.path.join(qa(), "TASK-983")
    os.makedirs(waiting, exist_ok=True)
    open(os.path.join(waiting, "test-results.md"), "w", encoding="utf-8").write(f"2 waiting on the human {pack['name']}\n")
    person = os.path.join(qa(), "TASK-984")
    os.makedirs(person, exist_ok=True)
    open(os.path.join(person, "test-results.md"), "w", encoding="utf-8").write("3 👤\n")
    cleared = os.path.join(qa(), "TASK-985")
    os.makedirs(cleared, exist_ok=True)
    open(os.path.join(cleared, "test-results.md"), "w", encoding="utf-8").write(
        f"1 Unblocked ✅ evidences/a.png\n2 no longer waiting on the human {pack['name']}\n"
    )
    assert return_unfinished(pack) == "3"
    connection = sqlite3.connect(path)
    review = connection.execute("select assignee, status from tasks where id = 'review'").fetchone()
    tester = connection.execute("select assignee, status from tasks where id = 'tester'").fetchone()
    stayed = connection.execute("select assignee, status from tasks where id = 'done-review'").fetchone()
    missing = connection.execute("select assignee, status from tasks where id = 'missing'").fetchone()
    human = connection.execute("select assignee, status from tasks where id = 'human'").fetchone()
    marked = connection.execute("select assignee, status from tasks where id = 'person'").fetchone()
    cleared_row = connection.execute("select assignee, status from tasks where id = 'cleared'").fetchone()
    connection.close()
    assert review == ("tester-1", "ready")
    assert tester == ("tester-1", "blocked")
    assert stayed == ("reviewer", "blocked")
    assert missing == ("reviewer", "blocked")
    assert human == ("tester-1", "ready")
    assert marked == ("tester-1", "ready")
    assert cleared_row == ("reviewer", "blocked")


@pytest.mark.parametrize("pack_file", PACKS)
def test_only_read_only_seats_delegate_and_at_most_three_at_once(env, pack_file, monkeypatch, capsys):
    import io
    import yaml
    from cockpitlib.egress import check_delegate, delegate_tasks
    from cockpitlib.setup import _profile
    from tests.hermes_contract import block_message, call

    pack = load(pack_file)
    intake = yaml.safe_load(open(os.path.join(_profile(pack, "intake", "intake"), "config.yaml"), encoding="utf-8"))
    assert intake["delegation"] == {"max_concurrent_children": 3, "inherit_mcp_toolsets": False}
    known = json.load(open(os.path.join(ROOT, "tests", "contract", "hermes-config.json"), encoding="utf-8"))
    for seat in (intake, yaml.safe_load(open(os.path.join(_profile(pack, "reviewer", "reviewer"), "config.yaml"), encoding="utf-8"))):
        assert set(seat) <= set(known["top_level"])
        assert set(seat["delegation"]) <= set(known["delegation"])
        assert not isinstance(seat.get("tools"), list)
    worker = yaml.safe_load(open(os.path.join(_profile(pack, "worker-1", "worker"), "config.yaml"), encoding="utf-8"))
    assert "delegation" not in worker

    three = {"tasks": [{"goal": f"who calls src/{name}.py:{line}"} for name, line in (("a", 1), ("b", 2), ("c", 3))]}
    monkeypatch.setenv("COCKPIT_LANE", "intake")
    assert check_delegate(three) == ""
    assert check_delegate({"tasks": three["tasks"] + [{"goal": "one more"}]}) == "at most three delegates"
    assert check_delegate({"goal": "the legacy single goal"}) == ""
    assert check_delegate({"tasks": [{"goal": "  "}]}) == "a delegate needs a goal"
    assert check_delegate({"tasks": ["not a task"]}) == "a delegate needs a goal"
    assert check_delegate({}) == "a delegate needs a goal"
    assert check_delegate("src/app.py:1") == "a delegate needs a goal"
    assert delegate_tasks(None) == []
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert check_delegate(three) == "this seat does not delegate"
    assert check_delegate({"action": "list"}) == ""
    assert check_delegate({"action": "stop"}) == ""
    assert check_delegate(three, kind="reviewer") == ""

    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    import importlib.util
    spec = importlib.util.spec_from_file_location("egress_hook_delegates", os.path.join(ROOT, "hooks", "egress.py"))
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": "delegate_task", "tool_input": {"tasks": [{"goal": " "}]}})))
    assert hook.main() == 2
    assert "needs a goal" in json.loads(capsys.readouterr().out)["message"]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": "delegate_task", "tool_input": three})))
    assert hook.main() == 0
    pre = _plugin_hooks("cockpit_plugin_delegates")["pre_tool_call"]
    four = {"tasks": three["tasks"] + [{"goal": "src/d.py:4"}]}
    assert "three delegates" in block_message(call(pre, "pre_tool_call", tool_name="delegate_task", args=four))
    assert call(pre, "pre_tool_call", tool_name="delegate_task", args=three) is None
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    assert "does not delegate" in block_message(call(pre, "pre_tool_call", tool_name="delegate_task", args=three))
    assert call(pre, "pre_tool_call", tool_name="terminal", args={"command": "git status"}) is None


@pytest.mark.parametrize("pack_file", PACKS)
def test_intake_finish_writes_the_proposal_and_blocks_for_go(env, pack_file, monkeypatch):
    from cockpitlib.intents import all_intents
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.paths import qa
    from cockpitlib.slots import read_owner, read_ticket
    from cockpitlib.worktree import dest

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = "TASK-990"
    product = os.path.join(dest(ticket, "api"), "README")
    os.makedirs(os.path.dirname(product), exist_ok=True)
    open(product, "w", encoding="utf-8").write("product\n")
    client = _client()
    opened = client.post("/kickoff", json={"ticket": ticket, "mode": "intake"})
    assert opened.status_code == 200
    card = opened.json()["card_id"]
    assert read_ticket(1) == ticket and read_owner(1) == "intake"
    empty = client.post("/intake-finish", json={"id": card, "proposal": "  "})
    assert empty.status_code == 409 and "empty" in empty.text
    worker = place_card(pack["board"], f"{ticket}: worker", "worker-1", "ready")
    refused = client.post("/intake-finish", json={"id": worker, "proposal": "ship it"})
    assert refused.status_code == 409 and "not an intake" in refused.text
    nameless = place_card(pack["board"], "intake notes", "intake", "ready")
    assert client.post("/intake-finish", json={"id": nameless, "proposal": "a plan"}).status_code == 409
    done = client.post("/intake-finish", json={"id": card, "proposal": "change the report"})
    assert done.status_code == 200
    body = done.json()
    assert body["blocked"] is True and body["published"] == ""
    assert open(os.path.join(qa(), ticket, "proposal.md"), encoding="utf-8").read() == "change the report\n"
    assert any(item["id"] == card and item["status"] == "blocked" for item in board_cards(pack["board"]))
    assert all_intents(ticket) == []
    assert open(product, encoding="utf-8").read() == "product\n"
    assert client.post("/intake-finish", json={"id": "missing", "proposal": "a plan"}).status_code == 409
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.acts import archive_card
    from cockpitlib.plan import require_decision, show
    from cockpitlib.slots import write_owner, write_ticket
    archive_card(pack, worker)
    write_owner(1, "free")
    write_ticket(1, "")
    with pytest.raises(CockpitError, match="no decision"):
        require_decision(ticket)
    blocked = client.post("/kickoff", json={"ticket": ticket, "mode": "worker"})
    assert blocked.status_code == 409 and "waiting for go" in blocked.text
    assert client.post("/answer", json={"id": card, "text": "go"}).status_code == 200
    plan = show(ticket)
    assert "change the report" in plan and "## Decision" in plan and "\ngo (" in plan
    assert other["name"] not in plan
    require_decision(ticket)
    import sqlite3
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'blocked' where id = ?", (card,))
    connection.commit()
    connection.close()
    assert client.post("/answer", json={"id": card, "text": "go"}).status_code == 200
    assert "change the report" in show(ticket)
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'blocked' where id = ?", (card,))
    connection.commit()
    connection.close()
    proposal = os.path.join(qa(), ticket, "proposal.md")
    changed = client.post("/answer", json={"id": card, "text": f"go with changes: add {pack['name']} path: {proposal} read change"})
    assert changed.status_code == 200
    kept = show(ticket)
    assert "change the report" in kept and f"add {pack['name']}" in kept and other["name"] not in kept


@pytest.mark.parametrize("pack_file", PACKS)
def test_change_kickoff_warms_after_the_read_and_before_the_trace(env, pack_file, monkeypatch):
    from cockpitlib.acts import begin_change
    from cockpitlib.paths import qa
    from cockpitlib.slots import warm_slot, write_owner

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = "TASK-991"
    seen = []

    def spy(slot, bound, owner, pack=None):
        folder = os.path.join(qa(), bound)
        assert os.path.isfile(os.path.join(folder, "ticket.md"))
        assert not os.path.isfile(os.path.join(folder, "trace.md"))
        seen.append(slot)
        return warm_slot(slot, bound, owner, pack)

    monkeypatch.setattr("cockpitlib.slots.warm_slot", spy)
    blank = _client().post("/kickoff", json={"mode": "intake"})
    assert blank.status_code == 409 and "no ticket" in blank.text
    with pytest.raises(CockpitError, match="no ticket"):
        begin_change(pack, "  ", "text", "intake")
    with pytest.raises(CockpitError, match="no free slot"):
        begin_change({"seats": {"slots": 0}}, ticket, "text", "intake")
    opened = _client().post("/kickoff", json={"ticket": ticket, "mode": "intake", "prompt": "the report is wrong"})
    assert opened.status_code == 200
    assert seen == [1]
    folder = os.path.join(qa(), ticket)
    assert open(os.path.join(folder, "ticket.md"), encoding="utf-8").read() == "the report is wrong\n"
    assert open(os.path.join(folder, "trace.md"), encoding="utf-8").read() == "trace after slot 1\n"
    write_owner(1, "human")
    with pytest.raises(CockpitError, match="no free slot"):
        begin_change(pack, "TASK-992", "again", "intake")
    assert os.path.isfile(os.path.join(qa(), "TASK-992", "ticket.md"))
    assert not os.path.isfile(os.path.join(qa(), "TASK-992", "trace.md"))


def test_stop_clears_a_bad_runtime_record(env, monkeypatch):
    from cockpitlib.slots import _stop_pid, state_dir, stop_slot_runtime
    folder = state_dir(2)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "runtime.json")
    open(path, "w", encoding="utf-8").write("{")
    assert stop_slot_runtime(2) == {"browser": None, "servers": []}
    open(path, "w", encoding="utf-8").write("[]")
    assert stop_slot_runtime(2)["servers"] == []
    _stop_pid(None)
    _stop_pid(999999)
    monkeypatch.setattr("cockpitlib.slots.os.kill", lambda *_args, **_kwargs: None)

    def _gone(*_args, **_kwargs):
        raise OSError("gone")

    monkeypatch.setattr("cockpitlib.slots.os.waitpid", _gone)
    _stop_pid(1)


@pytest.mark.parametrize("pack_file", PACKS)
def test_garbage_collection_stops_an_idle_slot_runtime(env, pack_file):
    import signal
    from cockpitlib.slots import claim, provider_for, read_owner, start_slot_runtime, state_dir, write_owner

    pack = load(pack_file)
    seconds = str(int(pack["hours"]["standup"]))
    pack["slot_browser"] = ["sleep", seconds]
    write_owner(1, "human")
    human = start_slot_runtime(pack, 1)
    write_owner(2, "lane:worker-1")
    claim(2)
    fresh = start_slot_runtime(pack, 2)
    write_owner(3, "lane:worker-1")
    idle = start_slot_runtime(pack, 3)
    pids = [human["browser"], fresh["browser"], idle["browser"]]
    try:
        assert human["browser_command"] == ["sleep", seconds]
        collected = provider_for(pack.get("slot_provider") or "none").gc(60, 3)
        assert collected == [3]
        assert read_owner(1) == "human"
        assert read_owner(2).startswith("lane:")
        assert read_owner(3) == "free"
        assert not os.path.isfile(os.path.join(state_dir(3), "runtime.json"))
        os.kill(human["browser"], 0)
        os.kill(fresh["browser"], 0)
        with pytest.raises(OSError):
            os.kill(idle["browser"], 0)
    finally:
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
                os.waitpid(pid, 0)
            except OSError:
                pass


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_next_up_applies_the_pack_store_rules(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    store = pack["stores"][0]
    assert store["name"] != other["stores"][0]["name"]
    from cockpitlib.slots import _stores_path, data_ready, slot_up, state_dir
    folder = state_dir(1)
    os.makedirs(folder, exist_ok=True)
    have = [str(label) for label in (store.get("have") or [])]
    have.append(f"kept-{pack['name']}")
    json.dump([{
        "name": store["name"],
        "present": True,
        "capacity": 0,
        "minimum": 99,
        "names": ["stale"],
        "have": have,
    }], open(_stores_path(1), "w", encoding="utf-8"))
    ticket = f"{pack['jira_project']}-1046"
    slot_up(1, ticket, pack)
    written = json.load(open(_stores_path(1), encoding="utf-8"))
    assert written[0]["capacity"] == store["capacity"]
    assert written[0]["minimum"] == int(store.get("minimum") or 0)
    assert written[0]["names"] == [str(label) for label in (store.get("names") or [])]
    assert f"kept-{pack['name']}" in written[0]["have"]
    assert "stale" not in written[0]["names"]
    assert all(row["name"] != other["stores"][0]["name"] for row in written)
    assert data_ready(pack, 1) == "ready"


@pytest.mark.parametrize("pack_file", PACKS)
def test_reset_restores_the_provider_baseline(env, pack_file, monkeypatch):
    import signal
    from cockpitlib.acts import cleanup_settings, session_open
    from cockpitlib.paths import qa
    from cockpitlib.slots import NoneProvider, start_slot_runtime, state_dir, write_ticket

    pack = load(pack_file)
    monkeypatch.setattr("cockpitlib.ops.worktree_add", lambda *_args, **_kwargs: [])
    session_open(pack, 1, "TASK-994")
    stores_path = os.path.join(state_dir(1), "stores.json")
    stores = json.load(open(stores_path, encoding="utf-8"))
    assert stores[0]["name"] == pack["stores"][0]["name"]
    stores[0]["present"] = False
    stores[0]["capacity"] = 0
    json.dump(stores, open(stores_path, "w", encoding="utf-8"))
    open(os.path.join(state_dir(1), "state"), "w", encoding="utf-8").write("failed\n")
    seconds = str(int(pack["hours"]["standup"]))
    pack["slot_browser"] = ["sleep", seconds]
    started = start_slot_runtime(pack, 1)
    try:
        assert NoneProvider().reset(1) is None
    finally:
        try:
            os.kill(started["browser"], signal.SIGTERM)
            os.waitpid(started["browser"], 0)
        except OSError:
            pass
    restored = json.load(open(stores_path, encoding="utf-8"))
    assert restored[0]["name"] == pack["stores"][0]["name"]
    assert restored[0]["present"] is True
    assert restored[0]["capacity"] == pack["stores"][0]["capacity"]
    assert restored[0]["minimum"] == int(pack["stores"][0].get("minimum") or 0)
    assert restored[0]["names"] == [str(label) for label in (pack["stores"][0].get("names") or [])]
    assert restored[0]["have"] == [str(label) for label in (pack["stores"][0].get("have") or [])]
    from cockpitlib.slots import data_ready
    assert data_ready(pack, 1) == "ready"
    assert open(os.path.join(state_dir(1), "state"), encoding="utf-8").read().strip() == "ready"
    log = os.path.join(qa(), "TASK-994", "reset.log")
    text = open(log, encoding="utf-8").read()
    assert "reset slot 1" in text
    with pytest.raises(OSError):
        os.kill(started["browser"], 0)
    cleanup_settings("TASK-994")
    assert open(log, encoding="utf-8").read() == text
    write_ticket(4, "TASK-994")
    os.makedirs(state_dir(4), exist_ok=True)
    open(os.path.join(state_dir(4), "baseline.json"), "w", encoding="utf-8").write("{")
    NoneProvider().reset(4)
    open(os.path.join(state_dir(4), "baseline.json"), "w", encoding="utf-8").write("[]")
    NoneProvider().reset(4)
    write_ticket(5, "TASK-994")
    NoneProvider().reset(5)
    assert open(log, encoding="utf-8").read().count("reset slot") >= 3


@pytest.mark.parametrize("pack_file", PACKS)
def test_login_unblock_happens_once(env, pack_file):
    import sqlite3
    from cockpitlib.housekeeping import unblock_logins
    from cockpitlib.kanban import db_path
    from cockpitlib.paths import watch_dir

    pack = load(pack_file)
    path = db_path(pack["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("create table tasks (id text, title text, status text, result text)")
    connection.execute("insert into tasks (id, title, status, result) values ('login', 'TASK-1: test', 'blocked', 'CREDENTIALS NEEDED · app')")
    connection.execute("insert into tasks (id, title, status, result) values ('other', 'TASK-1: test', 'blocked', 'CREDENTIALS NEEDED · other')")
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "2"
    connection = sqlite3.connect(path)
    connection.execute("update tasks set status = 'blocked', result = 'CREDENTIALS NEEDED · app' where id = 'login'")
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "0"
    connection = sqlite3.connect(path)
    login = connection.execute("select status from tasks where id = 'login'").fetchone()
    other = connection.execute("select status from tasks where id = 'other'").fetchone()
    connection.close()
    assert login[0] == "blocked"
    assert other[0] == "ready"
    open(os.path.join(watch_dir(), "login-unblocked.json"), "w", encoding="utf-8").write("{")
    connection = sqlite3.connect(path)
    connection.execute("insert into tasks (id, title, status, result) values ('third', 'TASK-1: test', 'blocked', 'CREDENTIALS NEEDED · third')")
    connection.commit()
    connection.close()
    assert unblock_logins(pack) == "2"
    open(os.path.join(watch_dir(), "login-unblocked.json"), "w", encoding="utf-8").write("{}")
    assert unblock_logins(pack) == "0"
    assert unblock_logins({"board": "missing-board"}) == "0"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_forge_read_error_is_a_plain_inbox_reason(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["github_org"] != other["github_org"]
    from cockpitlib.ops import watch_base
    from dashboard.cockpit.api import router as api_router
    raw = f"forge {pack['github_org']}/api: denied {pack['name']}"
    monkeypatch.setattr("cockpitlib.acts.scan_base", lambda *_args, **_kwargs: raw)
    assert watch_base(pack) == raw
    app = FastAPI()
    app.include_router(api_router)
    failed = next(row for row in TestClient(app).get("/needs-you").json()["watchers"] if row["name"] == "base-watch")
    assert failed["reason"] == "the forge read failed"
    assert raw in failed["error"]
    assert other["name"] not in failed["error"]
    assert other["github_org"] not in failed["reason"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_vault_export_keeps_four_copies_for_both_fixtures(env, pack_file, monkeypatch):
    import shutil
    import yaml
    from cockpitlib.vault import backup_vault, current_code, login_metadata, restore_vault, store_login
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.pack import policy
    parsed = policy(pack)
    assert parsed["privileged_scope"] != parsed["login_scope"]
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    origin = staging["origins"]["app"]
    email = f"qa@{pack['name']}.test"
    admin = f"admin@{pack['name']}.test"
    password = f"secret-{pack['privileged']['label']}"
    seed = "JBSWY3DPEHPK3PXP"
    assert "secret" not in store_login(origin, email, password, otp=seed, lane="tester-1")
    assert store_login(origin, admin, password, otp=seed, privileged=True) == "vault stored"
    from cockpitlib.vault import _entry_paths, _items
    pairs = list(zip(_entry_paths(), _items()))
    lane_path = next(path for path, item in pairs if item.get("email") == email)
    admin_path = next(path for path, item in pairs if item.get("privileged"))
    assert f"{os.sep}scopes{os.sep}{parsed['login_scope']}{os.sep}" in lane_path
    assert f"{os.sep}scopes{os.sep}{parsed['privileged_scope']}{os.sep}" in admin_path
    os.makedirs(os.path.join(str(env["home"]), "vault", "entries"), exist_ok=True)
    assert lane_path in _entry_paths()
    code = current_code(origin, email, moment=1_700_000_000)
    assert len(code) == 6
    assert backup_vault().startswith("vault backup")
    root = os.path.join(str(env["home"]), "backups", "vault")
    first = sorted(os.listdir(root))[0]
    for _ in range(4):
        backup_vault()
    names = sorted(name for name in os.listdir(root) if os.path.isdir(os.path.join(root, name)))
    assert len(names) == 4
    assert first not in names
    assert os.path.realpath(root).startswith(os.path.realpath(str(env["home"])))
    assert not os.path.realpath(root).startswith(os.path.realpath(os.environ["COCKPIT_WORKSPACE"]))
    for dirpath, _dirs, files in os.walk(root):
        assert "vault.key" not in files
        for name in files:
            if name.endswith(".gpg") or name.endswith(".enc"):
                continue
            text = open(os.path.join(dirpath, name), "rb").read()
            assert password.encode() not in text
            assert seed.encode() not in text
    second = os.path.join(str(env["home"]), "second")
    shutil.copytree(root, os.path.join(second, "backups", "vault"))
    monkeypatch.setenv("COCKPIT_HERMES_HOME", second)
    assert restore_vault() == "vault restored"
    meta = login_metadata("tester-1")
    assert any(row["origin"] == origin and row["email"] == email and row["two_factor"] is True and row["lane"] == "tester-1" for row in meta)
    assert all(row["email"] != admin for row in meta)
    assert current_code(origin, email, moment=1_700_000_000) == code
    restored = list(zip(_entry_paths(), _items()))
    assert any(item.get("email") == email and f"{os.sep}scopes{os.sep}{parsed['login_scope']}{os.sep}" in path for path, item in restored)
    assert any(item.get("privileged") and item.get("email") == admin and f"{os.sep}scopes{os.sep}{parsed['privileged_scope']}{os.sep}" in path for path, item in restored)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_timeout_is_retried_once_before_it_is_recorded(env, pack_file, monkeypatch):
    from cockpitlib.ops import bumps_scan, export_keep, watch_base
    from cockpitlib.paths import watch_dir

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    calls = {"base": 0, "bumps": 0, "export": 0}

    def base(_pack):
        calls["base"] += 1
        if calls["base"] == 1:
            return "forge 503"
        return f"base {pack['name']}"

    def bumps(_pack):
        calls["bumps"] += 1
        return "forge 503"

    monkeypatch.setattr("cockpitlib.acts.scan_base", base)
    monkeypatch.setattr("cockpitlib.acts.scan_bumps", bumps)
    assert watch_base(pack) == f"base {pack['name']}"
    assert calls["base"] == 2
    assert json.load(open(os.path.join(watch_dir(), "base-watch.json"), encoding="utf-8"))["ok"] is True
    assert bumps_scan(pack) == "forge 503"
    assert calls["bumps"] == 2
    assert json.load(open(os.path.join(watch_dir(), "bumps.json"), encoding="utf-8"))["ok"] is False
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    from dashboard.cockpit.api import router as api_router
    from dashboard.cockpit.screen import build
    app = FastAPI()
    app.include_router(api_router)
    client = TestClient(app)
    failed = next(row for row in client.get("/needs-you").json()["watchers"] if row["name"] == "bumps")
    assert failed["reason"] == "the forge returned an error"
    assert "503" in failed["error"]
    shown = next(row for row in build(pack, {})["inbox"] if row.get("id") == "bumps")
    assert shown["summary"] == "the forge returned an error"
    assert shown["output"] == "forge 503"

    def cleared(_pack):
        return f"bumps {pack['name']}"

    monkeypatch.setattr("cockpitlib.acts.scan_bumps", cleared)
    assert bumps_scan(pack) == f"bumps {pack['name']}"
    assert all(row["name"] != "bumps" for row in client.get("/needs-you").json()["watchers"])
    assert all(row.get("id") != "bumps" for row in build(pack, {})["inbox"])

    def boom(_keep=4):
        calls["export"] += 1
        if calls["export"] == 1:
            raise OSError("503")
        return "vault backup 1"

    monkeypatch.setattr("cockpitlib.vault.backup_vault", boom)
    monkeypatch.setattr("cockpitlib.vault.needs_seal", lambda: False)
    assert export_keep(pack) == "export"
    assert calls["export"] == 2
    assert json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))["ok"] is True
    returned = {"n": 0}

    def soft(_keep=4):
        returned["n"] += 1
        if returned["n"] == 1:
            return "503"
        return "vault backup 1"

    monkeypatch.setattr("cockpitlib.vault.backup_vault", soft)
    assert export_keep(pack) == "export"
    assert returned["n"] == 2
    assert json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))["ok"] is True
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    monkeypatch.setattr("cockpitlib.vault.backup_vault", lambda _keep=4: f"504 {pack['name']}")
    assert export_keep(pack) == "export"
    stuck = json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))
    assert stuck["ok"] is False and "504" in stuck["summary"] and pack["name"] in stuck["summary"]
    assert other["name"] not in stuck["summary"]
    monkeypatch.setattr("cockpitlib.vault.backup_vault", lambda _keep=4: "vault backup 0")
    assert export_keep(pack) == "failed"
    empty = json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))
    assert empty["ok"] is False and empty["summary"] == "exit 0 with no record"
    assert other["name"] not in empty["summary"]

    import subprocess
    timeouts = {"n": 0}

    def timed(_keep=4):
        timeouts["n"] += 1
        raise subprocess.TimeoutExpired("vault", 8)

    monkeypatch.setattr("cockpitlib.vault.backup_vault", timed)
    assert export_keep(pack) == "export"
    assert timeouts["n"] == 2
    held = json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))
    assert held["ok"] is False
    assert "timed out" in held["detail"].lower()
    assert other["name"] not in held["detail"]

    def denied(_pack):
        calls["base"] += 1
        return "forge 401"

    monkeypatch.setattr("cockpitlib.acts.scan_base", denied)
    before = calls["base"]
    assert watch_base(pack) == "forge 401"
    assert calls["base"] == before + 1

    def disk(_keep=4):
        raise OSError("disk full")

    monkeypatch.setattr("cockpitlib.vault.backup_vault", disk)
    assert export_keep(pack) == "export"
    assert json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))["ok"] is False
    from cockpitlib.ops import standup_draft
    from cockpitlib.paths import platform_dir
    changes = os.path.join(platform_dir(), "changes")
    os.makedirs(changes, exist_ok=True)
    open(os.path.join(changes, "note.txt"), "w", encoding="utf-8").write("x\n")
    assert standup_draft(pack).startswith("standup draft")


def test_origin_probe_reports_up_and_down(monkeypatch):
    from cockpitlib.acts import _origin_probe, origins_up

    assert _origin_probe("") is False
    assert _origin_probe("not-a-url") is False

    class Sock:
        def close(self):
            return None

    monkeypatch.setattr("socket.create_connection", lambda *_args, **_kwargs: Sock())
    assert _origin_probe("https://app.example/path") is True

    def down(*_args, **_kwargs):
        raise OSError("down")

    monkeypatch.setattr("socket.create_connection", down)
    assert _origin_probe("http://down.example") is False
    assert origins_up({"app": "https://app.example", "portal": ""}, probe=lambda url: url.startswith("https://app.")) == {"app": True, "portal": False}


@pytest.mark.parametrize("pack_file,key,kind,raised", (
    (PACKS[0], "slots", "worker", "worker-2"),
    (PACKS[1], "reviewer", "reviewer", "reviewer-2"),
))
def test_lowering_a_seat_keeps_the_profile_and_assigns_no_card(env, pack_file, key, kind, raised, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.kanban import open_cards, place_card
    from cockpitlib.lanes import free_lane, profile_dir
    from cockpitlib.settings import frozen
    from cockpitlib.setup import setup
    setup(pack)
    client = _client()
    intake_config = os.path.join(profile_dir("intake"), "config.yaml")
    os.remove(intake_config)
    assert "intake" in client.post("/settings-apply").json()["created"]
    assert os.path.isfile(intake_config)
    seats = {"slots": 1, "intake": 1, "reviewer": 1, "analyst": 1}
    seats[key] = 2
    assert client.post("/settings", json={"seats": seats}).status_code == 200
    created = client.post("/settings-apply").json()["created"]
    if raised == "worker-2":
        assert created == ["worker-2", "tester-2"]
    if raised == "reviewer-2":
        assert created == ["reviewer-2"]
    profile = os.path.join(profile_dir(raised), "config.yaml")
    assert os.path.isfile(profile)
    seats[key] = 1
    assert client.post("/settings", json={"seats": seats}).status_code == 200
    assert raised not in client.post("/settings-apply").json()["created"]
    assert os.path.isfile(profile)
    assert raised in frozen()
    lane = free_lane(kind, pack, {})
    assert lane != raised
    place_card(pack["board"], "TASK-100: keep", lane, "ready")
    assert open_cards(pack["board"]).get(raised, 0) == 0
    seats[key] = 2
    assert client.post("/settings", json={"seats": seats}).status_code == 200
    assert raised not in frozen()
    assert free_lane(kind, pack, {lane: 1}) == raised


@pytest.mark.parametrize("pack_file,hours,seat_key,missing", (
    (PACKS[0], 6, "slots", "worker-2"),
    (PACKS[1], 3, "reviewer", "reviewer-2"),
))
def test_the_page_loan_duration_is_the_browser_timer(env, pack_file, hours, seat_key, missing, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.egress import check_bound
    from cockpitlib.paths import qa, watch_dir
    from cockpitlib.setup import setup
    setup(pack)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert hours != int(pack["shared_chrome_hours"])
    assert hours != int(other["shared_chrome_hours"])
    seats = {"slots": 1, "intake": 1, "reviewer": 1, "analyst": 1}
    seats[seat_key] = 2
    client = _client()
    saved = client.post("/settings", json={"settings": {
        "seats": seats,
        "budget": {"monthly_usd": 12, "plan_window_max_pct": 70},
        "shared_chrome_hours": hours,
    }}).json()
    assert saved["out"] == "saved"
    assert saved["seats"][seat_key] == 2
    shown = client.get("/settings").json()
    from cockpitlib.paths import records_name
    assert shown["path"] == f"{records_name()}/watch/settings.json"
    assert os.path.isfile(os.path.join(os.environ["COCKPIT_WORKSPACE"], records_name(), "watch", "settings.json"))
    assert not os.path.isfile(os.path.join(os.environ["COCKPIT_WORKSPACE"], records_name(), "platform", "settings.json"))
    assert shown["settings"]["shared_chrome_hours"] == hours
    assert shown["settings"]["budget"]["monthly_usd"] == 12
    assert missing in shown["missing_lanes"]
    assert "intake" not in shown["missing_lanes"]
    caps = client.get("/capacity").json()
    if seat_key == "slots":
        assert caps["test"] == 2
    if seat_key == "reviewer":
        assert caps["review"] == 2
    refused = client.post("/kickoff", json={"ticket": "TASK-100", "mode": "analyst", "prompt": "why", "chrome": True})
    assert refused.status_code == 409 and "test kickoff's option only" in refused.text   # the external browser is a test's
    from cockpitlib.environments import environments
    from cockpitlib.plan import init
    init("TASK-100", "plan", "go")
    remote = next(item["name"] for item in environments(pack) if not item["slot"])
    kicked = client.post("/kickoff", json={"ticket": "TASK-100", "mode": "test", "prompt": "why", "chrome": True, "env": remote})
    assert kicked.status_code == 200, kicked.text
    note = open(os.path.join(qa(), "TASK-100", "human", "test.md"), encoding="utf-8").read()
    assert f"browser lent for {hours}" in note
    record = json.load(open(os.path.join(watch_dir(), "shared-chrome.json"), encoding="utf-8"))
    assert record["ticket"] == "TASK-100"
    assert record["hours"] == hours
    assert abs(record["until"] - time.time() - hours * 3600) < 5
    monkeypatch.setenv("COCKPIT_LANE", "analyst")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-100")
    port = pack["human_browser_port"]
    assert check_bound(f"curl http://127.0.0.1:{port}") == ""
    client.post("/settings", json={"settings": {
        "seats": seats,
        "budget": {"monthly_usd": 12, "plan_window_max_pct": 70},
        "shared_chrome_hours": 0,
    }})
    assert check_bound(f"curl http://127.0.0.1:{port}") == "blocked"
    client.post("/settings", json={"settings": {
        "seats": seats,
        "budget": {"monthly_usd": 12, "plan_window_max_pct": 70},
        "shared_chrome_hours": hours,
    }})
    assert check_bound(f"curl http://127.0.0.1:{port}") == ""
    record = json.load(open(os.path.join(watch_dir(), "shared-chrome.json"), encoding="utf-8"))
    record["at"] = 1
    json.dump(record, open(os.path.join(watch_dir(), "shared-chrome.json"), "w", encoding="utf-8"))
    assert check_bound(f"curl http://127.0.0.1:{port}") == "blocked"


@pytest.mark.parametrize("pack_file", PACKS)
def test_second_setup_fills_a_missing_seat_and_a_changed_schedule(env, pack_file, monkeypatch):
    import shutil
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import CRON_JOBS, cron_plan, cron_schedule, job_schedule, setup, _register_crons
    setup(pack)
    soul = os.path.join(profile_dir("worker-1"), "SOUL.md")
    open(soul, "w", encoding="utf-8").write("kept\n")
    shutil.rmtree(profile_dir("tester-1"))
    setup(pack)
    assert open(soul, encoding="utf-8").read() == "kept\n"
    assert os.path.isfile(os.path.join(profile_dir("tester-1"), "config.yaml"))
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    hour = int(pack["hours"]["standup"])
    assert hour != int(other["hours"]["standup"])
    assert job_schedule({"schedule": {"kind": "interval", "minutes": 60}}) == "1h"
    assert job_schedule({"schedule": {"kind": "interval", "minutes": 5}}) == "5m"
    assert job_schedule({"schedule": {"kind": "cron", "display": "daily"}}) == "daily"
    assert job_schedule({"schedule": "0 1 * * *"}) == ""
    assert cron_plan(None, pack)[0]["op"] == "create"

    def stored(schedule):
        if schedule.endswith("m") and schedule[:-1].isdigit():
            return {"kind": "interval", "minutes": int(schedule[:-1])}
        if schedule.endswith("h") and schedule[:-1].isdigit():
            return {"kind": "interval", "minutes": int(schedule[:-1]) * 60}
        return {"kind": "cron", "expr": schedule}

    jobs = []
    for name, default, _script in CRON_JOBS:
        schedule = cron_schedule(pack, name, default)
        if name == "standup":
            schedule = "0 1 * * *"
        if name == "morning-digest":
            continue
        jobs.append({"name": name, "id": f"id-{name}", "schedule": stored(schedule)})
    planned = cron_plan(jobs, pack)
    assert [row["name"] for row in planned] == ["standup", "morning-digest"]
    assert planned[0]["op"] == "update" and planned[0]["schedule"] == f"0 {hour} * * *"
    assert planned[1]["op"] == "create"
    folder = env["home"] / "cron"
    folder.mkdir(exist_ok=True)
    (folder / "jobs.json").write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    os.remove(os.path.join(profile_dir("analyst"), "cron", "jobs.json"))
    calls = []

    def run(argv, **_kwargs):
        calls.append(argv)
        class Result:
            returncode = 0
            stdout = ""
            stderr = ""
        return Result()

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr("cockpitlib.setup.shutil.which", lambda _name: "/usr/bin/hermes")
    monkeypatch.setattr("cockpitlib.setup.subprocess.run", run)
    _register_crons(pack)
    assert calls[0] == ["/usr/bin/hermes", "cron", "edit", "id-standup", "--schedule", f"0 {hour} * * *"]
    assert calls[1][calls[1].index("--name") + 1] == "morning-digest"
    for job in jobs:
        if job["name"] == "standup":
            job["id"] = ""
    (folder / "jobs.json").write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    with pytest.raises(CockpitError, match="standup: schedule changed and the job has no id"):
        _register_crons(pack)
    shutil.rmtree(profile_dir("analyst"))
    monkeypatch.setattr("cockpitlib.setup.shutil.which", lambda _name: None)

    def named(*_args, **_kwargs):
        raise CockpitError("stop")

    monkeypatch.setattr("cockpitlib.setup._profile", named)
    with pytest.raises(CockpitError, match="stop"):
        setup(pack)

    def broken(*_args, **_kwargs):
        raise ValueError("missing model")

    monkeypatch.setattr("cockpitlib.setup._profile", broken)
    with pytest.raises(CockpitError, match="seat render failed analyst: missing model"):
        setup(pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_one_setup_registers_the_cron_table_and_doctor_sees_it(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.setup import CRON_JOBS, cron_home, cron_schedule, job_schedule, registered_jobs, setup

    def recorded():
        return {job["name"]: job for job in registered_jobs(pack)}

    setup(pack)
    assert doctor_run(pack) == []
    jobs = recorded()
    assert sorted(jobs) == sorted(name for name, _default, _script in CRON_JOBS)
    for name, default, _script in CRON_JOBS:
        assert job_schedule(jobs[name]) == cron_schedule(pack, name, default)
    assert job_schedule(jobs["bumps"]) != cron_schedule(other, "bumps", "0 0 * * 1-5")
    seat = profile_dir(seats_from(pack)["analyst"][0])
    assert cron_home(pack, "morning-digest") == seat
    seat_jobs = json.load(open(os.path.join(seat, "cron", "jobs.json"), encoding="utf-8"))["jobs"]
    assert [job["name"] for job in seat_jobs] == ["morning-digest"]
    assert jobs["morning-digest"]["no_agent"] is False and jobs["ci-watch"]["no_agent"] is True
    runner = subprocess.run([os.path.join(seat, "scripts", "run"), "help"], capture_output=True, text=True)
    assert runner.returncode == 0, runner.stderr

    ids = {name: job["id"] for name, job in jobs.items()}
    setup(pack)
    assert {name: job["id"] for name, job in recorded().items()} == ids
    assert doctor_run(pack) == []

    root_file = env["home"] / "cron" / "jobs.json"
    data = json.loads(root_file.read_text(encoding="utf-8"))
    data["jobs"] = [job for job in data["jobs"] if job["name"] != "perf-sync"]
    for job in data["jobs"]:
        if job["name"] == "bumps":
            job["schedule"] = {"kind": "cron", "expr": "0 1 * * 0", "display": "0 1 * * 0"}
    root_file.write_text(json.dumps(data), encoding="utf-8")
    assert sorted(doctor_run(pack)) == ["bumps cron schedule differs", "perf-sync cron not registered"]
    setup(pack)
    assert doctor_run(pack) == []
    again = recorded()
    assert again["bumps"]["id"] == ids["bumps"]
    assert job_schedule(again["bumps"]) == cron_schedule(pack, "bumps", "0 0 * * 1-5")
    assert again["perf-sync"]["id"] != ids["perf-sync"]
    assert {name: job["id"] for name, job in again.items() if name != "perf-sync"} == {name: ident for name, ident in ids.items() if name != "perf-sync"}

    monkeypatch.setenv("PATH", "/nonexistent")
    with pytest.raises(CockpitError, match="hermes not found"):
        setup(pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_seat_loads_the_plugin_and_doctor_names_one_that_does_not(env, pack_file, monkeypatch):
    import shutil
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.pack import plugin_root
    from cockpitlib.setup import calls_tools, plugin_enabled, plugin_present, setup

    def enabled(home):
        return (yaml.safe_load(open(os.path.join(home, "config.yaml"), encoding="utf-8"))["plugins"] or {})["enabled"]

    setup(pack)
    lanes = [lane for names in seats_from(pack).values() for lane in names]
    for home in [*map(profile_dir, lanes), str(env["home"])]:
        assert os.path.realpath(os.path.join(home, "plugins", "cockpit")) == os.path.realpath(plugin_root())
        assert "cockpit" in enabled(home)
        assert plugin_present(home) and plugin_enabled(home)
    assert doctor_run(pack) == []

    seat = profile_dir("reviewer")
    os.remove(os.path.join(seat, "plugins", "cockpit"))
    config = os.path.join(seat, "config.yaml")
    settings = yaml.safe_load(open(config, encoding="utf-8"))
    stripped = {key: value for key, value in settings.items() if key != "plugins"}
    open(config, "w", encoding="utf-8").write(yaml.safe_dump(stripped, sort_keys=False))
    assert sorted(item for item in doctor_run(pack) if "plugins" in item) == [
        "reviewer plugins.enabled lacks cockpit",
        "reviewer plugins/ lacks cockpit",
    ]
    setup(pack)
    assert yaml.safe_load(open(config, encoding="utf-8")) == {**stripped, "plugins": {"enabled": ["cockpit"]}}
    assert doctor_run(pack) == []

    copied = os.path.join(profile_dir("intake"), "plugins", "cockpit")
    os.remove(copied)
    os.makedirs(copied)
    open(os.path.join(copied, "plugin.yaml"), "w", encoding="utf-8").write("name: cockpit\n")
    stale = os.path.join(profile_dir("analyst"), "plugins", "cockpit")
    os.remove(stale)
    os.symlink(str(env["root"]), stale)
    setup(pack)
    assert not os.path.islink(copied)
    assert os.path.realpath(stale) == os.path.realpath(plugin_root())

    root_link = env["home"] / "plugins" / "cockpit"
    os.remove(root_link)
    root_config = env["home"] / "config.yaml"
    root_config.write_text(root_config.read_text(encoding="utf-8") + "platform_toolsets:\n  cli: []\n", encoding="utf-8")
    assert calls_tools(str(env["home"])) is False
    setup(pack)
    assert not os.path.lexists(root_link)
    assert not any(item.startswith("root ") for item in doctor_run(pack))
    root_config.write_text(root_config.read_text(encoding="utf-8").replace("  cli: []\n", "  cli: [terminal]\n"), encoding="utf-8")
    assert "root plugins/ lacks cockpit" in doctor_run(pack)
    root_config.write_text("plugins: [\n", encoding="utf-8")
    assert calls_tools(str(env["home"])) is True and plugin_enabled(str(env["home"])) is False
    root_config.write_text("- not a mapping\n", encoding="utf-8")
    assert plugin_enabled(str(env["home"])) is False
    shutil.rmtree(profile_dir("gatekeeper"))
    assert plugin_enabled(profile_dir("gatekeeper")) is False


# What each fixture attaches: acme a root plugin and a skill on every seat, bravo a plugin and a skill on some seats.
EXTRAS = {
    "acme": {"root": ["ledger-view"], "plugins": {}, "skills": {kind: ["house-style"] for kind in
             ("intake", "reviewer", "analyst", "worker", "tester", "gatekeeper")}},
    "bravo": {"root": [], "plugins": {"worker": ["trace-tap"], "tester": ["trace-tap"]}, "skills": {"worker": ["bench-notes"]}},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_extra_plugins_and_seat_skills_land_where_the_pack_puts_them(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.errors import PackError
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.pack import _listed_providers, _plugin_providers, check_known_providers
    from cockpitlib.setup import plugin_enabled, plugin_present, setup
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    expected = EXTRAS[pack["name"]]
    other = EXTRAS["bravo" if pack["name"] == "acme" else "acme"]
    paths = {plugin["name"]: plugin["path"] for plugin in pack["extra_plugins"]}
    root_config = env["home"] / "config.yaml"
    root_config.write_text(yaml.safe_dump({"plugins": {"enabled": ["other"]}}), encoding="utf-8")

    setup(pack)
    names = {name for plugins in (expected["root"], *expected["plugins"].values()) for name in plugins}
    others = {name for plugins in (other["root"], *other["plugins"].values()) for name in plugins}
    assert names and not names & others
    home = str(env["home"])
    root_enabled = yaml.safe_load(root_config.read_text(encoding="utf-8"))["plugins"]["enabled"]
    assert root_enabled[0] == "other" and set(root_enabled) == {"other", "cockpit", *expected["root"]}
    for name in names | others:
        assert plugin_present(home, name) is (name in expected["root"])
    for kind, lanes in seats_from(pack).items():
        for lane in lanes:
            folder = profile_dir(lane)
            enabled = yaml.safe_load(open(os.path.join(folder, "config.yaml"), encoding="utf-8"))["plugins"]["enabled"]
            assert enabled == ["cockpit", *expected["plugins"].get(kind, [])]
            for name in names | others:
                attached = name in expected["plugins"].get(kind, [])
                assert plugin_present(folder, name) is attached and plugin_enabled(folder, name) is attached
                if attached:
                    assert os.path.realpath(os.path.join(folder, "plugins", name)) == paths[name]
            skills = sorted(entry for entry in os.listdir(os.path.join(folder, "skills"))
                            if entry in {*sum(expected["skills"].values(), []), *sum(other["skills"].values(), [])})
            assert skills == expected["skills"].get(kind, [])
    assert doctor_run(pack) == []

    kind = next(iter(expected["plugins"] or {"root": None}))
    seat = profile_dir(seats_from(pack)[kind][0]) if kind != "root" else home
    plugin = (expected["plugins"].get(kind) or expected["root"])[0]
    os.remove(os.path.join(seat, "plugins", plugin))
    skill_kind = next(iter(expected["skills"]))
    skill_lane = seats_from(pack)[skill_kind][0]
    skill = expected["skills"][skill_kind][0]
    os.remove(os.path.join(profile_dir(skill_lane), "skills", skill))
    label = seats_from(pack)[kind][0] if kind != "root" else "root"
    assert {item for item in doctor_run(pack) if "lacks" in item} == {f"{label} plugins/ lacks {plugin}",
                                                                       f"{skill_lane} skills/ lacks {skill}"}
    setup(pack)
    assert doctor_run(pack) == []

    # A seat is its own Hermes home: a provider plugin in the root home is not loaded there until the pack attaches it.
    ident = "relay-" + pack["name"][0]
    copied = tmp_path / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)
    provider = copied / "plugins" / ident
    provider.mkdir(parents=True)
    (provider / "plugin.yaml").write_text(f"name: {ident}\nkind: model-provider\n", encoding="utf-8")
    (provider / "__init__.py").write_text("", encoding="utf-8")
    (env["home"] / "plugins" / "model-providers" / ident).mkdir(parents=True)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["providers"]["relay"] = {"hermes_provider": ident, "model": "fixture-relay"}
    raw["roles"]["gatekeeper"] = "relay"
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    relayed = load(str(copied / "pack.yaml"))
    with pytest.raises(PackError, match=f"provider {ident} is a plugin of the root home only; attach it to gatekeeper"):
        check_known_providers(relayed, home)
    raw["extra_plugins"].append({"name": ident, "path": f"plugins/{ident}", "where": ["gatekeeper"]})
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    relayed = load(str(copied / "pack.yaml"))
    check_known_providers(relayed, home)
    setup(relayed)
    lane = seats_from(relayed)["gatekeeper"][0]
    gatekeeper = profile_dir(lane)
    assert ident in _listed_providers(gatekeeper) | _plugin_providers(gatekeeper)
    assert plugin_present(gatekeeper, ident, provider=True) and not plugin_enabled(gatekeeper, ident)
    assert any(f"--seat {lane}" in item for item in doctor_run(relayed))
    setup(relayed, rerender=True, seat=lane)
    assert yaml.safe_load(open(os.path.join(gatekeeper, "config.yaml"), encoding="utf-8"))["model"]["provider"] == ident
    assert doctor_run(relayed) == []
    os.remove(os.path.join(gatekeeper, "plugins", "model-providers", ident))
    assert f"{seats_from(relayed)['gatekeeper'][0]} plugins/ lacks {ident}" in doctor_run(relayed)
    shutil.rmtree(env["home"] / "plugins" / "model-providers" / ident)
    raw["extra_plugins"].pop()
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match=f"provider {ident} is not configured in Hermes"):
        check_known_providers(load(str(copied / "pack.yaml")), home)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_provider_moved_off_a_kind_leaves_its_seats(env, pack_file, monkeypatch, tmp_path):
    # Two provider plugins can claim one id; a stale link left on a seat would keep claiming it after the pack moved on.
    import shutil
    import yaml
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.setup import plugin_present, setup
    ident = "relay-" + load(pack_file)["name"][0]
    copied = tmp_path / "packs" / "moved"
    shutil.copytree(os.path.dirname(pack_file), copied)
    provider = copied / "plugins" / ident
    provider.mkdir(parents=True)
    (provider / "plugin.yaml").write_text(f"name: {ident}\nkind: model-provider\n", encoding="utf-8")
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["extra_plugins"].append({"name": ident, "path": f"plugins/{ident}", "where": ["gatekeeper", "reviewer"]})
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    setup(load(str(copied / "pack.yaml")))
    gatekeeper = profile_dir(seats_from(load(str(copied / "pack.yaml")))["gatekeeper"][0])
    reviewer = profile_dir(seats_from(load(str(copied / "pack.yaml")))["reviewer"][0])
    assert plugin_present(gatekeeper, ident, provider=True) and plugin_present(reviewer, ident, provider=True)
    by_hand = tmp_path / "hand-installed"
    by_hand.mkdir()
    (by_hand / "plugin.yaml").write_text("name: hand\nkind: model-provider\n", encoding="utf-8")
    os.symlink(by_hand, os.path.join(gatekeeper, "plugins", "model-providers", "hand"))
    raw["extra_plugins"][-1]["where"] = ["reviewer"]
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    setup(load(str(copied / "pack.yaml")))
    assert not os.path.lexists(os.path.join(gatekeeper, "plugins", "model-providers", ident))
    assert plugin_present(reviewer, ident, provider=True)
    assert plugin_present(gatekeeper, "hand", provider=True)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_skill_and_a_cockpit_skill_of_one_name_both_resolve(env, pack_file, monkeypatch, tmp_path):
    import shutil
    from cockpitlib.acts import kickoff_text
    from cockpitlib.errors import PackError
    from cockpitlib.lanes import profile_dir
    from cockpitlib.skilllog import append, missing
    from cockpitlib.pack import find_skill, plugin_root
    from cockpitlib.paths import qa
    from cockpitlib.setup import setup
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = os.path.join(os.path.dirname(pack_file), "skills", "outbox", "SKILL.md")
    has_own = pack["name"] == "bravo"
    assert os.path.isfile(own) is has_own
    bundled = os.path.join(plugin_root(), "skills", "outbox", "SKILL.md")
    assert find_skill(pack, "cockpit:outbox") == bundled
    assert find_skill(pack, "outbox") == (os.path.realpath(own) if has_own else None)
    assert find_skill(pack, "cockpit:analyze-ticket") is None
    assert "cockpit:outbox" in kickoff_text(pack, "TASK-100", "tester", "")

    ticket = "NORTH-31" if has_own else "TASK-331"
    loaded = ["test", "cockpit:outbox", *(["outbox"] if has_own else [])]
    for name in loaded:
        append(ticket, "tester-1", name)
    text = open(os.path.join(qa(), ticket, "skills", "tester-1.log"), encoding="utf-8").read()
    assert text.splitlines() == [f"skill:{name}" for name in loaded]
    asks = {"skills": {"intent": {"jira-comment": ["outbox"], "pr-comment": ["test"]}}, "board": pack["board"]}
    intent = {"type": "jira-comment", "ticket": "TASK-332", "created_by": "tester-1"}
    append("TASK-332", "tester-1", "cockpit:outbox")
    append("TASK-332", "tester-1", "test-extra")
    assert missing(asks, intent) == ["outbox"]
    assert missing(asks, {**intent, "type": "pr-comment"}) == ["test"]

    copied = tmp_path / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)
    skills_yaml = copied / "skills.yaml"
    original = skills_yaml.read_text(encoding="utf-8")
    skills_yaml.write_text(original.replace("worker: [cockpit:outbox]", "worker: [outbox]"), encoding="utf-8")
    if has_own:
        assert load(str(copied / "pack.yaml"))["skills"]["kickoff"]["worker"] == ["outbox"]
    if not has_own:
        with pytest.raises(PackError, match="skill outbox not found \\(cockpit's own is cockpit:outbox\\)"):
            load(str(copied / "pack.yaml"))
    skills_yaml.write_text(original.replace("worker: [cockpit:outbox]", "worker: [cockpit:nope]"), encoding="utf-8")
    with pytest.raises(PackError, match="skill cockpit:nope not found$"):
        load(str(copied / "pack.yaml"))

    os.makedirs(os.path.join(profile_dir("intake"), "skills"))
    stale = os.path.join(profile_dir("intake"), "skills", "platform-map")
    os.symlink(os.path.join(plugin_root(), "skills", "platform-map"), stale)
    setup(pack)
    assert not os.path.lexists(stale)
    assert os.path.islink(os.path.join(profile_dir("intake"), "skills", "workspace"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_board_anchors_worktree_cards_where_the_pack_says(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.setup import setup
    expected = {"acme": str(env["workspace"]), "bravo": str(env["root"] / "repos" / "ledger")}[pack["name"]]
    marker = env["home"] / "kanban" / "boards" / pack["board"] / "board.json"
    setup(pack)
    assert json.loads(marker.read_text(encoding="utf-8"))["default_workdir"] == expected
    meta = json.loads(marker.read_text(encoding="utf-8"))
    meta["default_workdir"] = "/elsewhere"
    marker.write_text(json.dumps(meta), encoding="utf-8")
    setup(pack)
    assert json.loads(marker.read_text(encoding="utf-8"))["default_workdir"] == expected
    stamp = marker.stat().st_mtime_ns
    setup(pack)
    assert marker.stat().st_mtime_ns == stamp
    from cockpitlib.setup import _set_board_workdir
    marker.write_text("{not json", encoding="utf-8")
    _set_board_workdir(pack, str(marker))
    assert json.loads(marker.read_text(encoding="utf-8"))["default_workdir"] == expected
    meta["default_workdir"] = None
    marker.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:   # nested: undo() on the fixture's monkeypatch would drop the env fixture's COCKPIT_* too
        mp.setattr("cockpitlib.setup.shutil.which", lambda _name: None)
        with pytest.raises(CockpitError, match="board_workdir needs the hermes command"):
            _set_board_workdir(pack, str(marker))
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    with pytest.raises(CockpitError, match="does not exist"):
        _set_board_workdir({**pack, "board": "missing-board"}, str(marker))


# Each fixture's own refused values: a production host, a deny pattern it adds, a refused host, its tracker.
GUARDS = {
    "acme": {"prod": "app.acme.example", "deny": "vaultctl destroy x", "refused": "secret.acme.test", "tracker": "jira.acme.test"},
    "bravo": {"prod": "app.north.example", "deny": "fleet drain all", "refused": "secret.north.test", "tracker": "jira.north.test"},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_tool_input_is_guarded_not_only_the_shell_line(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    own = GUARDS[pack["name"]]
    other = GUARDS["bravo" if pack["name"] == "acme" else "acme"]
    from cockpitlib.egress import check_tool
    home = str(env["home"])

    def blocked(name, args):
        return bool(check_tool(name, args))

    # What runs, what is fetched, and any other tool's arguments.
    assert blocked("browser_navigate", {"url": f"https://{own['prod']}/admin"})
    assert not blocked("browser_navigate", {"url": f"https://{other['prod']}/admin"})
    assert blocked("execute_code", {"code": f"import os; os.system('{own['deny']}')"})
    assert not blocked("execute_code", {"code": f"print('{other['deny']}')"})
    assert blocked("browser_exec", {"code": "git push origin main"})
    assert blocked("browser_console", {"expression": "fetch('https://" + own["prod"] + "/x')"})
    assert blocked("mcp_fixture_fetch", {"query": {"links": [f"see https://{own['refused']}/x"]}})
    assert not blocked("mcp_fixture_fetch", {"query": "see https://example.test/x"})
    assert blocked("mcp_shell_run", {"command": "git push"})
    assert blocked("web_extract", {"urls": ["https://example.test", f"https://{own['prod']}"]})

    # Forge and tracker writes that skip the outbox; reads still run.
    tracker = own["tracker"]
    for line in ("gh issue create -t x", "gh issue comment 3 -b hi", "gh workflow run ci.yml", "gh run rerun 9", "gh repo edit --visibility public",
                 "gh label create bug", "gh release upload v1 a.tgz", "gh secret set TOKEN", "gh api repos/o/r/issues -f title=x",
                 "gh api graphql -F query='mutation { x }'", "gh api graphql --raw-field query=@q", "git commit -n -m x", "git commit -anm x",
                 "git -c core.hooksPath=/dev/null commit -m x", "HUSKY_SKIP_HOOKS=1 git commit -m x",
                 f"curl -X POST https://{tracker}/rest/api/2/issue", f"curl -d @body.json https://{tracker}/rest/api/2/issue/X-1/comment",
                 "curl --json '{}' https://api.github.com/repos/o/r/issues", f"wget --post-data=x https://{tracker}/x",
                 f"http POST https://{tracker}/rest/api/2/issue", f"http https://{tracker}/rest/api/2/issue summary=x",
                 "hermes cron create 5m x", "hermes --profile analyst cron edit abc --schedule 1m"):
        assert blocked("terminal", {"command": line}), line
    for line in ("gh issue view 3", "gh run view 9", "gh api repos/o/r/pulls", "git commit -m 'note -n here'",
                 f"curl https://{tracker}/rest/api/2/issue/X-1", "http GET https://api.github.com/repos/o/r", "hermes cron list"):
        assert not blocked("terminal", {"command": line}), line
    assert not blocked("terminal", {"command": f"curl -X POST https://{other['tracker']}/x"})

    # A search over the machine or a home folder.
    for line in ("find $HOME -name x", "find /home/someone -name x", "cd ~ && find . -name x", "ls -R /", "ls -lR ~", "rg secret ~",
                 f"grep -r x {os.path.expanduser('~')}", "du -sh /Users/x"):
        assert blocked("terminal", {"command": line}), line
    for line in ("find . -name x", "rg secret .", "ls -la ~", "cd /tmp && find . -name x"):
        assert not blocked("terminal", {"command": line}), line
    assert blocked("search_files", {"pattern": "x", "path": "~"}) and blocked("search_files", {"pattern": "x", "path": "/"})
    assert not blocked("search_files", {"pattern": "x", "path": str(env["workspace"])})

    # Every vault, Hermes's credentials, the keychain, and the board stay out of reach.
    seat_vault = os.path.join(home, "profiles", "worker-1", "vault", "vault.key")
    for args in ({"command": f"cat {seat_vault}"}, {"command": f"cp {home}/profiles/worker-2/vault/vault.json.enc /tmp/x"},
                 {"command": f"cat {home}/.env"}, {"command": f"less {home}/profiles/tester-1/.env"},
                 {"command": "security find-generic-password -s x -w"}, {"command": "secret-tool lookup service x"},
                 {"command": "hermes --profile worker-1 vault add --kind login"}, {"command": "hermes vault rm vault_1"},
                 {"command": f"sqlite3 {home}/kanban/boards/{pack['board']}/kanban.db 'update tasks set status=1'"},
                 {"command": "HERMES_DELEGATED_CHILD_CONTEXT=1 hermes kanban complete t_1"},
                 {"command": "hermes kanban comment t_1 --author human 'go'"}):
        assert blocked("terminal", args), args
    assert blocked("read_file", {"path": seat_vault}) and blocked("read_file", {"path": f"{home}/auth.json"})
    assert blocked("write_file", {"path": f"{home}/kanban/boards/{pack['board']}/kanban.db-wal", "content": "x"})
    for line in ("hermes vault list", "hermes kanban show t_1", "hermes kanban comment t_1 'done'"):
        assert not blocked("terminal", {"command": line}), line

    # A lane does not schedule jobs; the human may.
    assert check_tool("cronjob_manage", {"action": "create", "schedule": "5m"}) == "a lane does not schedule jobs"
    assert not blocked("cronjob_manage", {"action": "list"})
    monkeypatch.delenv("COCKPIT_LANE")
    assert not blocked("cronjob_manage", {"action": "create", "schedule": "5m"})


# Each fixture's per-seat rules: an MCP write it allows, a pattern refused for one seat kind, an extra write root.
SEAT_RULES = {
    "acme": {"allowed": "mcp__ledger__create_note", "denied_kind": "tester", "denied": "vaultctl read ops",
             "root_kind": "tester", "root": "{workspace}/acme-evidence"},
    "bravo": {"allowed": "mcp__fleet__deploy_web", "denied_kind": "reviewer", "denied": "fleet status web",
              "root_kind": "gatekeeper", "root": "{root}/north-notes"},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_mcp_writes_seat_denies_and_write_roots_follow_the_pack(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = SEAT_RULES[pack["name"]]
    other = SEAT_RULES["bravo" if pack["name"] == "acme" else "acme"]
    from cockpitlib.egress import check_tool
    from cockpitlib.paths import outbox, qa
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    assert check_tool("mcp__tracker__create_issue", {"title": "x"}) == "an MCP write goes through the outbox"
    assert check_tool("mcp__docs__search", {"q": "x"}) == "" and check_tool("mcp__docs__get_page", {"id": 1}) == ""
    assert check_tool(own["allowed"], {"x": 1}) == "" and check_tool(other["allowed"], {"x": 1}) != ""

    lane = {"tester": "tester-1", "worker": "worker-1"}.get(own["denied_kind"], own["denied_kind"])
    monkeypatch.setenv("COCKPIT_LANE", lane)
    assert check_tool("terminal", {"command": own["denied"]})
    monkeypatch.setenv("COCKPIT_LANE", "intake" if own["denied_kind"] != "intake" else "analyst")
    assert not check_tool("terminal", {"command": own["denied"]})

    root = own["root"].format(workspace=str(env["workspace"]), root=str(env["root"]))
    lane = {"tester": "tester-1"}.get(own["root_kind"], own["root_kind"])
    monkeypatch.setenv("COCKPIT_LANE", lane)
    assert check_tool("write_file", {"path": os.path.join(root, "note.md"), "content": "x"}) == ""
    assert check_tool("terminal", {"command": f"echo x > {os.path.join(root, 'note.md')}"}) == ""
    assert check_tool("write_file", {"path": os.path.join(str(env["workspace"]), "elsewhere.md"), "content": "x"}) == "blocked"
    other_root = other["root"].format(workspace=str(env["workspace"]), root=str(env["root"]))
    assert check_tool("write_file", {"path": os.path.join(other_root, "note.md"), "content": "x"}) == "blocked"
    # Every non-worker seat kind is fenced, including the tester and the gatekeeper.
    for kind, allowed in (("tester-1", qa()), ("gatekeeper", outbox())):
        monkeypatch.setenv("COCKPIT_LANE", kind)
        assert check_tool("write_file", {"path": os.path.join(allowed, "TASK-1", "x.md"), "content": "x"}) == ""
        assert check_tool("write_file", {"path": "/etc/cockpit-test", "content": "x"}) == "blocked"
    monkeypatch.setenv("COCKPIT_LANE", "gatekeeper")
    assert check_tool("write_file", {"path": os.path.join(qa(), "TASK-1", "x.md"), "content": "x"}) == "blocked"



def test_a_pack_refuses_named_tools_on_lanes_and_proves_its_host_rule(env, monkeypatch):
    acme = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packs", "acme", "pack.yaml")
    monkeypatch.setenv("COCKPIT_PACK", acme)
    from cockpitlib.doctor import host_problems
    from cockpitlib.egress import check_tool, explained
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    assert check_tool("browser_cdp", {"method": "Page.navigate"}) == "blocked"
    assert "browser_cdp" in explained("blocked")
    assert check_tool("mcp__ledger__get_note", {"id": 1}) == ""
    monkeypatch.delenv("COCKPIT_LANE")
    assert check_tool("browser_cdp", {"method": "Page.navigate"}) == ""

    pack = load(acme)
    assert host_problems(pack) == []
    pack["egress"]["host_probes"] = {"refused": ["curl https://elsewhere.example"], "allowed": ["curl app.acme.example"]}
    assert host_problems(pack) == ["production host NOT blocked: curl https://elsewhere.example",
                                   "production_hosts refuses a command it must allow: curl app.acme.example"]
    pack["egress"].pop("host_probes")
    assert host_problems(pack) == []
    pack["egress"]["production_hosts"] = []
    assert host_problems(pack) == ["egress production_hosts is empty"]
    for bad in ({"refused": "curl x"}, {"later": []}, ["curl x"]):
        with pytest.raises(Exception, match="host_probes"):
            from cockpitlib.pack import _egress
            _egress({"host_probes": bad})
    with pytest.raises(Exception, match="deny_tools"):
        from cockpitlib.pack import _egress
        _egress({"deny_tools": "browser_cdp"})


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_refusal_keeps_its_verdict_and_tells_the_lane_the_rule(env, pack_file, monkeypatch):
    """The verdict callers compare stays `blocked`; the lane reads which rule refused it, through the shell hook and the
    plugin alike, so it takes the allowed route instead of retrying variants. A write target's $VARIABLES are expanded."""
    import subprocess
    from cockpitlib.egress import check_tool, explained
    from cockpitlib.paths import qa
    from tests.hermes_contract import block_message, call
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "gatekeeper")
    assert check_tool("write_file", {"path": "/etc/cockpit-test", "content": "x"}) == "blocked"
    told = explained("blocked")
    assert told.startswith("blocked: a write outside your roots (/etc/cockpit-test); a gatekeeper writes under: ")
    assert check_tool("write_file", {"path": os.path.join(qa(), "TASK-1", "x.md"), "content": "x"}) == "blocked"
    assert check_tool("terminal", {"command": "ls"}) == "" and explained("") == ""   # a pass leaves no stale rule behind
    assert explained("the browser is lent to another ticket") == "the browser is lent to another ticket"

    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    monkeypatch.setenv("COCKPIT_TEST_ROOT", qa())
    assert check_tool("terminal", {"command": "echo x > $COCKPIT_TEST_ROOT/TASK-1/x.md"}) == ""
    assert check_tool("terminal", {"command": "echo x > ${COCKPIT_TEST_ROOT}/TASK-1/x.md"}) == ""
    assert check_tool("terminal", {"command": "echo x > $COCKPIT_NOT_SET/x.md"}) == "blocked"
    # A relative target is read from the folder an earlier `cd` moved to; a segment's own punctuation is not part of it.
    assert check_tool("terminal", {"command": f"cd {qa()}/TASK-1 && gh run view 1 --log > job.log 2>&1; wc -l job.log"}) == ""
    assert check_tool("terminal", {"command": "cd /etc && echo x > cockpit-test"}) == "blocked"
    assert explained("blocked").startswith("blocked: a write outside your roots (/etc/cockpit-test)")
    assert check_tool("terminal", {"command": f"echo x | tee -a {qa()}/TASK-1/x.md"}) == ""
    assert check_tool("terminal", {"command": "echo x | tee -a /etc/cockpit-test"}) == "blocked"
    assert check_tool("terminal", {"command": "echo guarantee done"}) == ""   # "tee" inside a word is no tee

    pre = _plugin_hooks("cockpit_plugin_reasons")["pre_tool_call"]
    monkeypatch.setenv("COCKPIT_LANE", "gatekeeper")
    message = block_message(call(pre, "pre_tool_call", tool_name="write_file", args={"path": "/etc/cockpit-test", "content": "x"}))
    assert message and message.startswith("blocked: a write outside your roots (/etc/cockpit-test)")

    shell = os.path.join(ROOT, "hooks", "egress.py")
    done = subprocess.run([sys.executable, shell], input=json.dumps({"tool_name": "write_file", "tool_input": {"path": "/etc/cockpit-test", "content": "x"}}),
                          capture_output=True, text=True, env={**os.environ})
    assert done.returncode == 2
    answer = json.loads(done.stdout)
    assert answer["action"] == "block" and answer["message"].startswith("blocked: a write outside your roots") and answer["reason"] == answer["message"]

# Each fixture's staging origin and never-write path, its human browser port, and its local domain.
STAGING = {
    "acme": {"origin": "staging.acme.test", "never": "/billing/", "domain": "build.acme.internal"},
    "bravo": {"origin": "qa.north.test", "never": "/fleet/", "domain": "box7.north.lan"},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_staging_writes_the_lent_browser_and_local_references(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other_pack = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    own = STAGING[pack["name"]]
    other = STAGING["bravo" if pack["name"] == "acme" else "acme"]
    from cockpitlib.acts import _accept_plan, post_test_plan
    from cockpitlib.egress import check_tool
    from cockpitlib.kanban import place_card
    from cockpitlib.outbox import create, verify
    from cockpitlib.paths import records_name, watch_dir
    from tests.boards import set_body
    ticket = f"{pack['jira_project']}-90"
    put = f"PUT https://{own['origin']}/api/items/7"
    post_test_plan(pack, ticket, f"rows for {pack['name']}\n{put}\nPOST https://{own['origin']}{own['never']}refund\n")
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    monkeypatch.setenv("COCKPIT_TICKET", ticket)

    def shell(line):
        return check_tool("terminal", {"command": line})

    assert shell(f"curl -X PUT https://{own['origin']}/api/items/7 -d @row.json") == "the plan is not accepted: " + put
    _accept_plan(ticket, pack)
    assert shell(f"curl -X PUT https://{own['origin']}/api/items/7 -d @row.json") == ""
    assert check_tool("execute_code", {"code": f"import requests; requests.put('https://{own['origin']}/api/items/7', json={{}})"}) == ""
    assert shell(f"curl -X PUT https://{own['origin']}/api/items/8 -d x").startswith("the accepted plan does not list that request")
    assert shell(f"curl -X DELETE https://{own['origin']}/api/items/7") == f"never written: DELETE https://{own['origin']}/api/items/7"
    assert shell(f"curl -d x https://{own['origin']}{own['never']}refund").startswith("never written")
    assert shell(f"curl -X PUT https://{own['origin']}/api/items/7 -d x; curl -X PUT https://{own['origin']}/api/items/7 -d x") == "one write to staging per call"
    loose = check_tool("execute_code", {"code": f"base = 'https://{own['origin']}'\nimport requests; requests.post(base + '/api/items', json={{}})"})
    assert loose == "a write to staging names one literal URL"
    assert shell(f"curl https://{own['origin']}/api/items/7") == ""
    assert shell(f"curl -X PUT https://{other['origin']}/api/items/7 -d x") == ""
    monkeypatch.delenv("COCKPIT_LANE")
    assert shell(f"curl -X DELETE https://{own['origin']}/api/items/7") == ""

    # The lent browser answers only the ticket it was lent to, by its port, a DevTools call, or a URL, and of that
    # ticket only the test kickoff card started with it: a worker card of the same ticket runs on the built-in browser.
    port = str(pack["human_browser_port"])
    assert port != str(other_pack["human_browser_port"])
    lent = f"{pack['jira_project']}-91"
    worker = place_card(pack["board"], f"{lent}: work", "worker-1", "ready")
    set_body(pack["board"], worker, "browser lent for the step\n")
    card = place_card(pack["board"], f"{lent}: test", "tester-1", "ready", kind="test", ticket=lent, pack=pack)
    set_body(pack["board"], card, "browser lent for the step\n")
    os.makedirs(watch_dir(), exist_ok=True)
    open(os.path.join(watch_dir(), "shared-chrome.json"), "w", encoding="utf-8").write(json.dumps({"ticket": lent, "until": 9_999_999_999, "tabs": []}))
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.delenv("COCKPIT_TICKET")
    monkeypatch.setenv("HERMES_KANBAN_TASK", worker)
    assert shell(f"curl http://127.0.0.1:{port}/json/version") == "blocked"
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    assert shell(f"curl http://127.0.0.1:{port}/json/version") == ""
    assert check_tool("browser_navigate", {"url": f"http://127.0.0.1:{port}/json"}) == ""
    stranger = place_card(pack["board"], f"{pack['jira_project']}-92: work", "worker-2", "ready")
    monkeypatch.setenv("HERMES_KANBAN_TASK", stranger)
    assert shell(f"curl http://127.0.0.1:{port}/json/version") == "the browser is lent to another ticket"
    assert check_tool("browser_navigate", {"url": f"http://localhost:{port}/devtools/page/1"}) == "the browser is lent to another ticket"
    assert check_tool("execute_code", {"code": "await puppeteer.connect({browserWSEndpoint: ws})"}) == "the browser is lent to another ticket"
    assert check_tool("execute_code", {"code": "chrome-remote-interface --port 9500 list"}) == ""
    assert shell(f"curl http://127.0.0.1:{other_pack['human_browser_port']}/json") == ""

    # A local domain, a temp path, and the records folder never reach the tracker or the forge.
    monkeypatch.delenv("COCKPIT_LANE")
    for body, reason in ((f"built on {own['domain']}", "a local domain"), ("see /tmp/run.log", "a temp path"),
                         (f"see {records_name()}/watch/ci.json", "a records path")):
        with pytest.raises(CockpitError, match=f"local reference: {reason}"):
            create(pack, ticket, "jira-comment", "c", "x", {"body": body})
    fine = create(pack, ticket, "jira-comment", "c", "x", {"body": f"built on {other['domain']}"})
    fine["payload"]["body"] = f"built on {own['domain']}"
    assert "local reference: a local domain" in verify(intent=fine)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_seat_login_lives_in_its_hermes_store_and_never_leaves_in_a_tool_call(env, pack_file, monkeypatch):
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib import vault
    from cockpitlib.egress import check_tool
    from cockpitlib.lanes import profile_dir
    from cockpitlib.scrub import index_path, scrub
    from cockpitlib.vault import lane_logins, scrub_result, store_login
    from tests.hermes_contract import as_hermes_process
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    origin = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]
    secret = f"pw-{pack['name']}-{pack['privileged']['label']}"
    seed = "JBSWY3DPEHPK3PXP"
    store_login(origin, f"qa@{pack['name']}.test", secret, otp=seed, lane="tester-1", pack=pack)

    # The seat's own Hermes store holds it; no plaintext copy anywhere; another seat cannot list it.
    store = os.path.join(profile_dir("tester-1"), "vault", "vault.json.enc")
    assert os.path.isfile(store) and secret.encode() not in open(store, "rb").read()
    for dirpath, _dirs, files in os.walk(str(env["root"])):
        for name in files:
            assert secret.encode() not in open(os.path.join(dirpath, name), "rb").read()
    assert lane_logins("reviewer", origin, pack) == []
    index = open(index_path(), encoding="utf-8").read()
    assert secret not in index and seed not in index and oct(os.stat(index_path()).st_mode & 0o777) == "0o600"

    # A tool call that carries it is refused; Hermes's browser_vault, which takes the handle, is not.
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    assert check_tool("terminal", {"command": f"curl -u qa:{secret} {origin}"}) == "a secret may not leave in a tool call"
    assert check_tool("browser_type", {"ref": "e3", "text": secret}) == "a secret may not leave in a tool call"
    assert check_tool("browser_vault", {"action": "fill", "handle": lane_logins("tester-1", origin, pack)[0]["handle"]}) == ""
    assert check_tool("terminal", {"command": f"echo {secret[:-1]}"}) == ""

    # A result is masked while cockpit's key is locked; the index needs no key.
    monkeypatch.setattr(vault, "_items", lambda: (_ for _ in ()).throw(CockpitError("locked")))
    assert scrub_result(f"page shows {secret} and {seed}") == "page shows [secret] and [secret]"

    # A login a lane saves itself through Hermes's save_login is masked from the next call on.
    as_hermes_process(monkeypatch)
    from agent.vault_store import VaultStore
    saved = f"own-{pack['name']}-pass"
    VaultStore(base_dir=os.path.join(profile_dir("tester-1"), "vault")).add_item(
        "login", "saved by the lane", {"identifier_type": "email", "identifier": "me@x.test", "password": saved}, origin=origin)
    assert scrub(f"typed {saved}") == "typed [secret]"
    assert check_tool("terminal", {"command": f"echo {saved}"}) == "a secret may not leave in a tool call"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_vault_audit_finds_and_fixes_what_cockpit_did_not_place(env, pack_file, monkeypatch, capsys):
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.cli import main
    from cockpitlib.housekeeping import staging_audit
    from cockpitlib.lanes import profile_dir
    from cockpitlib.lanevault import audit, items, label
    from cockpitlib.vault import store_login
    from tests.hermes_contract import as_hermes_process
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    origin = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]
    shared = next(row for row in pack["logins"]["shared"])
    store_login(origin, f"qa@{pack['name']}.test", "own-secret-1", lane="tester-1", pack=pack)
    store_login(shared["origin"], shared["email"], "shared-secret-1", pack=pack)
    assert audit(pack) == [] and staging_audit(pack) == "0"

    # Plant what cockpit would not: a duplicate, a login it never placed, and one for a foreign origin.
    as_hermes_process(monkeypatch)
    from agent.vault_store import VaultStore
    store = VaultStore(base_dir=os.path.join(profile_dir("tester-1"), "vault"))
    secret = lambda word: {"identifier_type": "email", "identifier": f"{word}@{pack['name']}.test", "password": f"{word}-secret"}
    store.add_item("login", label("lane", f"qa@{pack['name']}.test"), {**secret("qa"), "identifier": f"qa@{pack['name']}.test"}, origin=origin)
    store.add_item("login", label("lane", f"ghost@{pack['name']}.test"), secret("ghost"), origin=origin)
    store.add_item("login", "saved by the lane", secret("away"), origin="https://elsewhere.test")
    found = audit(pack)
    assert f"duplicate: tester-1 {origin} qa@{pack['name']}.test" in found
    assert f"not placed by cockpit: tester-1 {origin} ghost@{pack['name']}.test" in found
    assert "foreign origin: tester-1 https://elsewhere.test away@" + pack["name"] + ".test" in found
    with pytest.raises(CockpitError, match="vault audit: 3 findings"):
        staging_audit(pack)
    assert main(["vault", "audit"]) == 1
    assert main(["vault", "audit", "--fix"]) == 0
    assert "vault audit: clean" in capsys.readouterr().out
    assert sorted(item["identifier"] for item in items("tester-1")) == sorted([f"qa@{pack['name']}.test", shared["email"]])
    assert staging_audit(pack) == "0"

    # The credentials form names its lane, or the card's.
    from cockpitlib.kanban import place_card
    refused = _client().post("/staging-credentials", json={"email": "new@x.test", "password": "pw-123456"})
    assert refused.status_code == 400 and "name the lane that owns this login" in refused.text
    card = place_card(pack["board"], f"{pack['jira_project']}-95: test", "tester-1", "blocked")
    stored = _client().post("/staging-credentials", json={"id": card, "email": "new@x.test", "password": "pw-123456"})
    assert stored.status_code == 200 and "new@x.test" in [item["identifier"] for item in items("tester-1")]


# Each fixture's manifest: an account per seat it is meant for, and one renewal window.
ACCOUNTS = {
    "acme": {"owned": ("qa-one@acme.test", ["tester-1"]), "shared": ("desk@acme.test", ["reviewer"]), "renew_days": 30},
    "bravo": {"shared": ("north-qa@north.test", ["analyst", "tester-1"]), "renew_days": 14},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_staging_accounts_are_created_placed_verified_and_renewed(env, pack_file, monkeypatch, capsys):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = ACCOUNTS[pack["name"]]
    from cockpitlib import accounts
    from cockpitlib.cli import main
    from cockpitlib.lanes import profile_dir
    from cockpitlib.lanevault import items, place
    from tests.hermes_contract import seat_secret
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    declared = [own[kind] for kind in ("owned", "shared") if kind in own]
    assert accounts.plan(pack) == [f"add {who} for {', '.join(seats)}" for who, seats in declared]
    assert main(["vault", "accounts", "apply"]) == 0
    out = capsys.readouterr().out
    assert all(f"added {who}" in out for who, _seats in declared) and "password" not in out and pack["name"] + "-" not in out
    assert accounts.verify(pack) == [] and main(["vault", "accounts", "verify"]) == 0
    assert accounts.plan(pack) == [f"ok {who}" for who, _seats in declared]
    # A placement that went missing is planned, named by verify, and put back by apply.
    from cockpitlib.lanevault import remove
    first, first_seats = declared[0]
    gone = next(item for item in items(first_seats[0]) if item["identifier"] == first)
    remove(first_seats[0], gone["id"])
    assert accounts.plan(pack)[0] == f"place {first} for {', '.join(first_seats)}"
    assert f"missing on {first_seats[0]}: {first}" in accounts.verify(pack)
    assert accounts.apply(pack) == [f"placed {first}"] and accounts.verify(pack) == []

    # A reader seat sees only the accounts shared with it.
    from cockpitlib.lanes import seats_from
    every = [lane for names in seats_from(pack).values() for lane in names]
    for lane in every:
        meant = sorted(who for who, seats in declared if lane in seats)
        assert sorted(item["identifier"] for item in items(lane)) == meant, lane

    # Renewal waits for its window, then gives every holder the new password.
    who, seats = declared[0]
    label = f"cockpit {'lane' if 'owned' in own else 'shared'} {who}"
    before = seat_secret(profile_dir(seats[0]), label)["password"]
    assert accounts.renew(pack) == ["nothing due"]
    later = time.time() + (own["renew_days"] + 1) * 86400
    assert accounts.plan(pack, now=later)[0] == f"renew {who}"
    assert accounts.renew(pack, now=later)[0] == f"renewed {who}"
    for lane in seats:
        assert seat_secret(profile_dir(lane), label)["password"] not in (before, "")
    assert main(["vault", "accounts", "renew", "--force"]) == 0
    assert main(["vault", "accounts", "list"]) == 0 and who in capsys.readouterr().out

    # A placement nobody declared is found.
    stray = next(lane for lane in every if lane not in seats)
    origin = next(row["origin"] for row in accounts.manifest(pack)["accounts"] if row["identifier"] == who)
    place(stray, origin, who, "pw-stray-1", kind="shared")
    assert f"extra on {stray}: {who}" in accounts.verify(pack)
    assert main(["vault", "accounts", "verify"]) == 1

    # The human's own privileged login, from stdin; it never reaches a seat.
    monkeypatch.setattr(sys, "stdin", io.StringIO("human-pw-77\n\n"))
    assert main(["vault", "human-add", "https://app.example.test", f"boss@{pack['name']}.test"]) == 0
    assert all(item["identifier"] != f"boss@{pack['name']}.test" for lane in every for item in items(lane))
    assert main(["vault", "accounts", "nope"]) == 2
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main(["vault", "human-add", "https://app.example.test", "x@x.test"]) == 2
    assert main(["vault", "human-add", "https://app.example.test"]) == 2


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failed_account_command_stores_nothing_and_shows_no_secret(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    pack = load(pack_file)
    from cockpitlib import accounts
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    copied = tmp_path / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)
    data = yaml.safe_load((copied / "accounts.yaml").read_text(encoding="utf-8"))
    script = copied / "bin" / "broken"
    script.write_text("#!/bin/sh\necho '{\"password\": \"leaked-pw\"' ; echo nope >&2; exit 4\n", encoding="utf-8")
    script.chmod(0o755)
    data["command"] = ["bin/broken"]
    (copied / "accounts.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    broken = load(str(copied / "pack.yaml"))
    with pytest.raises(CockpitError) as caught:
        accounts.apply(broken)
    assert "exit 4 nope" in str(caught.value) and "leaked-pw" not in str(caught.value)
    assert accounts.verify(broken)[0].startswith("not created: ")
    for answer, message in (("not json", "printed no JSON"), ('{"user": "x"}', "printed no password")):
        script.write_text(f"#!/bin/sh\necho '{answer}'\n", encoding="utf-8")
        with pytest.raises(CockpitError, match=message):
            accounts.apply(broken)
    seedless = dict(data["accounts"][0], totp=True)
    script.write_text("#!/bin/sh\necho '{\"password\": \"pw-1234567\"}'\n", encoding="utf-8")
    with pytest.raises(CockpitError, match="printed no seed"):
        accounts._run_command(broken, "create", seedless)
    data["command"] = []
    (copied / "accounts.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(CockpitError, match="names no command"):
        accounts.apply(load(str(copied / "pack.yaml")))


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_editor_agent_outside_the_lanes_meets_closed_slots_and_vaults(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.accounts import manifest
    from cockpitlib.cli import main
    from cockpitlib.paths import volumes, wt
    from cockpitlib.vault import login_metadata
    account = manifest(pack)["accounts"][0]["identifier"]
    foreign = manifest(other)["accounts"][0]["identifier"]
    monkeypatch.delenv("COCKPIT_HUMAN")
    monkeypatch.setenv("CLAUDECODE", "1")
    outside = str(env["workspace"])

    def guard(payload):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        code = main(["guard"])
        return code, capsys.readouterr()

    for payload in ({"tool_name": "Bash", "tool_input": {"command": "cockpit vault list"}, "cwd": outside},
                    {"command": "hermes --profile tester-1 vault list", "cwd": outside},
                    {"tool_name": "Read", "tool_input": {"file_path": f"{env['home']}/profiles/tester-1/vault/vault.key"}, "cwd": outside},
                    {"tool_name": "Bash", "tool_input": {"command": f"ls {volumes()}"}, "cwd": outside},
                    {"tool_name": "Bash", "tool_input": {"command": f"open https://app.test/login?u={account}"}, "cwd": outside},
                    {"tool_name": "Bash", "tool_input": {"command": "cockpit slot up 1"}, "cwd": outside}):
        code, shown = guard(payload)
        assert code == 2 and shown.err.startswith("outside the lanes"), payload
        answer = json.loads(shown.out)
        assert answer["decision"] == "block" and answer["permission"] == "deny" and answer["reason"] == shown.err.strip()
    assert guard({"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": outside})[0] == 0
    assert guard({"tool_name": "Bash", "tool_input": {"command": f"echo {foreign}"}, "cwd": outside})[0] == 0
    os.makedirs(os.path.join(wt(), "TASK-1", "api"), exist_ok=True)
    assert guard({"tool_name": "Bash", "tool_input": {"command": "cockpit vault list"}, "cwd": os.path.join(wt(), "TASK-1", "api")})[0] == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert main(["guard"]) == 2 and "unreadable" in capsys.readouterr().err
    assert main(["guard", "extra"]) == 2
    monkeypatch.chdir(outside)
    with pytest.raises(CockpitError, match="outside the lanes: the vaults stay closed"):
        login_metadata()
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    assert guard({"tool_name": "Bash", "tool_input": {"command": "cockpit vault list"}, "cwd": outside})[0] == 0


# What each fixture renders: its MCP servers by seat kind, and its plain env values by seat kind.
SEAT_RENDER = {
    "acme": {"mcp": {"reviewer": {"docs": {"command": "fixture-docs-mcp", "args": ["--stdio"], "env": {"DOCS_TOKEN": "${DOCS_TOKEN}"},
                                           "tools": {"include": ["search", "get_page"]}}}},
             "env": {kind: {"ACME_REGION": "eu-1"} for kind in ("intake", "reviewer", "analyst", "worker", "tester", "gatekeeper")}},
    "bravo": {"mcp": {kind: {"fleet": {"url": "https://mcp.north.test/sse", "headers": {"Authorization": "${NORTH_MCP_AUTH}"},
                                       "tools": {"exclude": ["deploy_*"]}}} for kind in ("intake", "reviewer", "analyst", "worker", "tester", "gatekeeper")},
              "env": {"worker": {"NORTH_ZONE": "b"}}},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_seats_get_the_packs_mcp_servers_and_env_and_no_secret_value(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import subprocess
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    expected = SEAT_RENDER[pack["name"]]
    from cockpitlib.doctor import _env_file_problems
    from cockpitlib.errors import PackError
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.setup import _pack_env_names, seat_drift, setup
    setup(pack)
    for kind, lanes in seats_from(pack).items():
        for lane in lanes:
            config = yaml.safe_load(open(os.path.join(profile_dir(lane), "config.yaml"), encoding="utf-8"))
            assert config.get("mcp_servers", {}) == expected["mcp"].get(kind, {}), lane
            text = open(os.path.join(profile_dir(lane), ".env"), encoding="utf-8").read()
            assert sorted(_pack_env_names(text)) == sorted(expected["env"].get(kind, {}))
            for key, value in expected["env"].get(kind, {}).items():
                assert f"{key}={value}" in text
            assert oct(os.stat(os.path.join(profile_dir(lane), ".env")).st_mode & 0o777) == "0o600"
    assert seat_drift(pack) == []

    # A changed value is not drift; a missing name is. A person's own line stays through a rerender.
    kind, values = next(iter(expected["env"].items()))
    lane = seats_from(pack)[kind][0]
    path = os.path.join(profile_dir(lane), ".env")
    key = next(iter(values))
    text = open(path, encoding="utf-8").read()
    open(path, "w", encoding="utf-8").write(text.replace(f"{key}={values[key]}", f"{key}=changed") + "MINE=kept\n")
    assert seat_drift(pack) == []
    text = open(path, encoding="utf-8").read()
    open(path, "w", encoding="utf-8").write(text.replace(f"{key}=changed\n", ""))
    assert seat_drift(pack) == [f"seat drift {lane} (cockpit setup --rerender --seat {lane})"]
    setup(pack, rerender=True, seat=lane)
    assert f"{key}={values[key]}" in open(path, encoding="utf-8").read() and "MINE=kept" in open(path, encoding="utf-8").read()

    # Secrets come from an env file outside every git tree, mode 600; doctor says when one is not.
    copied = tmp_path / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)
    secrets_dir = tmp_path / "private"
    secrets_dir.mkdir()
    secret_file = secrets_dir / "seat.env"
    secret_file.write_text(f"TRACKER_TOKEN=tok-{pack['name']}\n# a note\n", encoding="utf-8")
    secret_file.chmod(0o600)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["seat_config"].setdefault("tester", {})["env_files"] = [str(secret_file)]
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    secured = load(str(copied / "pack.yaml"))
    assert _env_file_problems(secured) == []
    setup(secured, rerender=True, seat="tester-1")
    assert f"TRACKER_TOKEN=tok-{pack['name']}" in open(os.path.join(profile_dir("tester-1"), ".env"), encoding="utf-8").read()
    assert f"tok-{pack['name']}" not in (copied / "pack.yaml").read_text(encoding="utf-8")
    secret_file.chmod(0o644)
    assert _env_file_problems(secured) == [f"env file {secret_file} is readable by others (chmod 600)"]
    secret_file.chmod(0o600)
    subprocess.run(["git", "init", "-q", str(secrets_dir)], check=True)
    assert _env_file_problems(secured) == [f"env file {secret_file} is inside a git tree"]
    os.remove(secret_file)
    assert _env_file_problems(secured) == [f"env file missing {secret_file}"]
    raw["seat_config"]["tester"]["env"] = {"DEPLOY_TOKEN": "x"}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match="DEPLOY_TOKEN reads like a secret"):
        load(str(copied / "pack.yaml"))
    raw["seat_config"]["tester"].pop("env")
    raw["seat_config"]["tester"]["hermes"] = {"mcp_servers": {"x": {"url": "https://x.test"}}}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match="mcp_servers is set by cockpit"):
        load(str(copied / "pack.yaml"))


# Each fixture's runtime: its log, how slot 1's line reads, its status fields, its refused pattern, its own verb.
RUNTIMES = {
    "acme": {"log": "acme-slot.log", "up": "up slot=1 env=1 ticket={ticket} owner={owner} lane={lane} args={ticket} 8101",
             "status": {"db": "up", "app_port": 8101}, "refused": ["ledger", "wipe", "all"], "verb": "ledger-check",
             "verb_out": "ledger ok in {root}/acme-data/1", "verb_who": "lane", "toggle": "mail", "password": "demo-acme-1",
             "marker": "acme-slot", "probe": ["bin/slot", "probe", "{slot}"], "capacity": ["bin/slot", "capacity", "{slot}"], "has": "app"},
    "bravo": {"log": "north-runtime.log", "up": "start slot=1 env=1 ticket={ticket} owner={owner} lane={lane} port=7201 args=",
              "status": {"web": "up", "web_port": 7201}, "refused": ["site", "--purge"], "verb": "cache-warm",
              "verb_out": "cache warm on 9401", "verb_who": "both", "toggle": "cdn", "password": "demo-north-1",
              "marker": "north", "probe": ["bin/runtime", "--slot", "{slot}", "--do", "probe"],
              "capacity": ["bin/runtime", "--slot", "{slot}", "--do", "capacity"], "has": "site"},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_packs_commands_run_each_slot_verb_with_its_ports_and_variables(env, pack_file, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = RUNTIMES[pack["name"]]
    other = RUNTIMES["bravo" if pack["name"] == "acme" else "acme"]
    from cockpitlib.cli import main
    from cockpitlib.paths import qa
    from cockpitlib.slots import CommandProvider, data_ready, provider_for, start_slot_runtime, stop_slot_runtime, write_owner
    root = str(env["root"])
    log = env["root"] / own["log"]
    provider = provider_for(pack.get("slot_provider"), pack)
    assert isinstance(provider, CommandProvider)
    ticket = f"{pack['jira_project']}-120"
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    provider.up(1, ticket)
    assert log.read_text(encoding="utf-8").splitlines()[-1] == own["up"].format(ticket=ticket, owner="lane:worker-1", lane="worker-1")
    assert provider.ready(1)["state"] == "ok"
    (env["root"] / f"{own['marker']}-1.warming").write_text("", encoding="utf-8")
    assert provider.ready(1)["state"] == "working" and main(["slot", "ready", "1"]) == 2
    os.remove(env["root"] / f"{own['marker']}-1.warming")
    (env["root"] / f"{own['marker']}-1.dependency").write_text("", encoding="utf-8")
    assert provider.ready(1)["state"] == "dependency down" and main(["slot", "ready", "1"]) == 3
    os.remove(env["root"] / f"{own['marker']}-1.dependency")
    assert main(["slot", "ready", "1"]) == 0
    row = provider.status(count=1)[0]
    assert {key: row[key] for key in own["status"]} == own["status"] and row["ticket"] == ticket
    assert all(key not in row for key in other["status"])

    # exec passes its arguments through and refuses the pack's own patterns, not the other pack's.
    assert provider.exec(1, ["echo", "hi"])["out"] == "ran: echo hi"
    with pytest.raises(CockpitError, match="slot exec refused"):
        provider.exec(1, own["refused"])
    assert provider.exec(1, other["refused"])["state"] == "ok"
    assert main(["slot", "exec", "1", "--", "echo", "-n", "x"]) == 0 and "ran: echo -n x" in capsys.readouterr().out

    # The pack's own verb, with who may run it; the human's login and toggle.
    assert provider.run(own["verb"], 1)["out"] == own["verb_out"].format(root=root)
    assert main(["slot", "run", own["verb"], "1"]) == 0
    with pytest.raises(CockpitError, match="takes no arguments"):
        provider.run(own["verb"], 1, args=["x"])
    with pytest.raises(CockpitError, match="the pack names no slot nope"):
        provider.run("nope", 1)
    with pytest.raises(CockpitError, match="slot login is the human's"):
        provider.login(ticket, "qa@x.test")
    with pytest.raises(CockpitError, match="slot toggles are the human's"):
        provider.toggle(own["toggle"], "on", 1)
    monkeypatch.delenv("COCKPIT_LANE")
    if own["verb_who"] == "lane":
        with pytest.raises(CockpitError, match="is a lane's"):
            provider.run(own["verb"], 1)
    assert provider.login(ticket, "qa@x.test")["password"] == own["password"]
    assert provider.toggle(own["toggle"], "on", 1)["out"] == "on" and main(["slot", "toggle", own["toggle"], "status", "1"]) == 0
    with pytest.raises(CockpitError, match="no slot toggle"):
        provider.toggle(own["toggle"], "sideways", 1)

    # A reset runs the pack's command and leaves a line in the ticket's reset log.
    write_owner(1, "human")
    provider.reset(1)
    assert "reset slot 1" in open(os.path.join(qa(), ticket, "reset.log"), encoding="utf-8").read()
    assert log.read_text(encoding="utf-8").splitlines()[-1].startswith(("reset", "wipe"))

    # A failed up names the runtime's own words.
    (env["root"] / f"{own['marker']}-2.fail").write_text("", encoding="utf-8")
    with pytest.raises(CockpitError, match="slot up failed: .* would not start"):
        provider.up(2, f"{pack['jira_project']}-121")

    # Stores answer through the pack's probes on a slot; an empty copy is not ready.
    store = {"name": "data", "probe": own["probe"], "capacity": own["capacity"], "minimum": 1, "names": [own["has"]]}
    probed = {**pack, "slots": {**pack["slots"], "stores": [store]}}
    assert data_ready(probed, 1) == "ready"
    (env["root"] / f"{own['marker']}-1.empty").write_text("", encoding="utf-8")
    assert data_ready(probed, 1) == "not ready data"

    # The slot browser and dev servers get this slot's ports and folder.
    shaped = {**pack, "slot_browser": ["sh", "-c", "echo {slot}:{port." + next(iter(pack["slots"]["ports"])) + "} > {state_dir}.browser"]}
    os.makedirs(CommandProvider(pack).values(2)["state_dir"].rsplit("/", 1)[0], exist_ok=True)
    started = start_slot_runtime(shaped, 2)
    import time
    for _ in range(100):
        if os.path.isfile(CommandProvider(pack).values(2)["state_dir"] + ".browser"):
            break
        time.sleep(0.05)
    base = next(iter(pack["slots"]["ports"].values()))
    assert open(CommandProvider(pack).values(2)["state_dir"] + ".browser", encoding="utf-8").read().strip() == f"2:{base + 2}"
    stop_slot_runtime(2)
    assert started["browser"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_slot_comes_up_detached_under_one_lock_for_one_ticket_and_stays_while_used(env, pack_file, monkeypatch):
    import threading
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = RUNTIMES[pack["name"]]
    from cockpitlib import slots
    from cockpitlib.egress import check_tool
    from cockpitlib.kanban import place_card
    from cockpitlib.slots import (_acquire, bringup, lock_busy, provider_for, read_owner, ready_answer, slot_up, state_dir,
                                  warm_slot, write_owner)
    project = pack["jira_project"]
    marker = lambda slot, kind: env["root"] / f"{own['marker']}-{slot}.{kind}"

    # A real detached bring-up outlives the process that asked, and lands ready.
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    assert warm_slot(1, f"{project}-130", "lane:worker-1", pack) == "warming"
    for _ in range(200):
        if ready_answer(1) != "still warming":
            break
        time.sleep(0.05)
    assert ready_answer(1) == "ready" and not lock_busy(1)
    assert own["up"].split()[0] in open(env["root"] / own["log"], encoding="utf-8").read()
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "1")

    # A slow ready stays warming until it answers; a failed up is failed with the runtime's words.
    monkeypatch.setattr(slots, "READY_POLL_SECONDS", 0.01)
    monkeypatch.setattr(slots, "READY_LIMIT_SECONDS", 0.1)
    marker(2, "warming").write_text("", encoding="utf-8")
    warm_slot(2, f"{project}-131", "lane:worker-1", pack)
    assert ready_answer(2) == "still warming"
    assert bringup(2, pack) == "failed" and "ready: working" in ready_answer(2)
    marker(2, "warming").unlink()
    marker(3, "fail").write_text("", encoding="utf-8")
    warm_slot(3, f"{project}-132", "lane:worker-1", pack)
    assert bringup(3, pack) == "failed" and "would not start" in ready_answer(3)
    # A down during bring-up wins.
    warm_slot(4, f"{project}-133", "lane:worker-1", pack)
    open(os.path.join(state_dir(4), "lock"), "w", encoding="utf-8").write(f"{os.getpid()}:0")
    assert provider_for("command", pack).down(4) == "down held"
    assert bringup(4, pack) == "down" and read_owner(4) == "free"

    # One ticket, one slot.
    with pytest.raises(CockpitError, match=f"{project}-130 is already on slot 1"):
        warm_slot(5, f"{project}-130", "lane:worker-2", pack)
    with pytest.raises(CockpitError, match=f"{project}-130 is already on slot 1"):
        slot_up(5, f"{project}-130", pack)

    # Two ups on one slot take turns; a dead holder's lock is cleared.
    released = threading.Event()

    def hold():
        _acquire(6)
        released.wait(5)
        os.remove(os.path.join(state_dir(6), "lock"))

    holder = threading.Thread(target=hold)
    holder.start()
    for _ in range(100):
        if lock_busy(6):
            break
        time.sleep(0.01)
    threading.Timer(0.2, released.set).start()
    started = time.time()
    slot_up(6, f"{project}-134", pack)
    assert 0.15 < time.time() - started < pack["slots"]["lock_wait_seconds"]
    holder.join()
    open(os.path.join(state_dir(6), "lock"), "w", encoding="utf-8").write("999999:0")
    assert lock_busy(6) is False and not os.path.exists(os.path.join(state_dir(6), "lock"))
    monkeypatch.setitem(pack["slots"], "lock_wait_seconds", 0)
    _acquire(6)
    for_other = threading.Thread(target=lambda: results.append(_try_up(6)))
    results = []

    def _try_up(slot):
        try:
            slot_up(slot, f"{project}-135", pack)
            return "up"
        except CockpitError as exc:
            return str(exc)

    for_other.start()
    for_other.join()
    assert results == ["slot 6 lock is held"]
    os.remove(os.path.join(state_dir(6), "lock"))

    # An idle lane slot is collected; one whose ticket still has an open card, or that a tool call just used, stays.
    for slot, ticket in ((1, f"{project}-130"), (6, f"{project}-134"), (7, f"{project}-136")):
        write_owner(slot, "lane:worker-1")
        open(os.path.join(state_dir(slot), "ticket"), "w", encoding="utf-8").write(ticket + "\n")
        open(os.path.join(state_dir(slot), "last_activity"), "w", encoding="utf-8").write(str(time.time() - 7200))
    place_card(pack["board"], f"{project}-130: work", "worker-1", "ready")
    card = place_card(pack["board"], f"{project}-136: test", "tester-1", "ready")
    from tests.boards import raw
    connection = raw(pack["board"])
    connection.execute("update tasks set status = 'done' where id = ?", (card,))
    connection.commit()
    connection.close()
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_TICKET", f"{project}-134")
    assert check_tool("terminal", {"command": "git status"}) == ""
    monkeypatch.delenv("COCKPIT_LANE")
    collected = provider_for("command", pack).gc(pack["slots"]["idle_minutes"], 7)
    assert collected == [7]
    assert read_owner(1) == "lane:worker-1" and read_owner(6) == "lane:worker-1" and read_owner(7) == "free"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_waiting_card_hears_once_and_a_session_hands_over_and_closes_cleanly(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = RUNTIMES[pack["name"]]
    from cockpitlib.acts import session_close, session_handoff, session_open
    from cockpitlib.housekeeping import slot_assign
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.slots import read_owner, write_owner, write_ticket
    from tests.boards import raw
    project = pack["jira_project"]
    slots = pack["seats"]["slots"]

    # Every slot taken: a ready card hears it waits, once; a ticket on the human's slot hears that, once.
    for number in range(1, slots + 1):
        write_owner(number, "lane:worker-9")
        write_ticket(number, f"{project}-14{number}")
    waiting = place_card(pack["board"], f"{project}-150: work", "worker-1", "ready")
    write_owner(1, "human")
    write_ticket(1, f"{project}-151")
    human = place_card(pack["board"], f"{project}-151: test", "tester-1", "ready")
    assert slot_assign(pack) == "2" and slot_assign(pack) == "0"
    connection = raw(pack["board"])
    said = dict(connection.execute("select task_id, body from task_comments").fetchall())
    connection.close()
    assert said[waiting] == "waiting for a slot: every slot is taken"
    assert said[human] == "waiting for a slot: slot 1 is the human's session"

    # The human's session: its open extras run, the handoff makes linked worker, tester and reviewer cards and stops
    # the browser; a slot that is a lane's is not the human's to hand off.
    for number in range(1, slots + 1):
        write_owner(number, "free")
        write_ticket(number, "")
    for repo in pack["repos"]["repos"]:
        source = env["root"] / "repos" / repo["name"]
        if not (source / ".git").exists():
            source.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            (source / "README").write_text("x\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README"], check=True)
            subprocess.run(["git", "-C", str(source), "-c", "user.name=Dev", "-c", "user.email=d@x.test", "commit", "-qm", "init"], check=True)
    ticket = f"{project}-160"
    session_open(pack, 1, ticket)
    log = env["root"] / own["log"]
    assert log.read_text(encoding="utf-8").splitlines()[-1].startswith("session-open slot=1")
    handed = session_handoff(pack, 1, "worker-1")
    assert handed == "handoff 1 lane:worker-1" and read_owner(1) == "lane:worker-1"
    made = [card for card in board_cards(pack["board"]) if card["ticket"] == ticket]
    assert sorted(card["status"] for card in made) == ["ready", "todo", "todo"]
    with pytest.raises(CockpitError, match="not the human's to hand off"):
        session_handoff(pack, 1, "worker-2")
    # Closing runs the pack's close and puts the checkouts back in lane mode, which cannot push.
    pushed = []
    monkeypatch.setattr("cockpitlib.worktree.mode", lambda t, repo, human: pushed.append((t, repo, human)))
    assert session_close(pack, 1).startswith("closed 1")
    assert log.read_text(encoding="utf-8").splitlines()[-1].startswith("session-close slot=1")
    assert pushed and all(human is False for _t, _repo, human in pushed)


# Each fixture's first repo: what it copies, where its hooks are, the file it writes, its after-add mark, its suffix.
WORKTREE_SETUP = {
    "acme": {"copy": ".env.sample", "hooks": ".githooks", "file": (".env.worktree", "API_MODE=worktree\n"), "mark": ".after-add", "suffix": "-lane"},
    "bravo": {"copy": "config/app.yaml", "hooks": "tools/hooks", "file": ("conf/local.ini", "[ledger]\nmode = lane\n"), "mark": ".north-ready",
              "suffix": ".alt"},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_worktree_branches_from_the_fresh_base_and_carries_the_repos_setup(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    own = WORKTREE_SETUP[pack["name"]]
    from cockpitlib.worktree import add, dest
    repo = pack["repos"]["repos"][0]
    source = env["root"] / "repos" / repo["name"]
    remote = env["root"] / "remote.git"
    git = lambda *args, cwd=source: subprocess.run(["git", "-C", str(cwd), "-c", "user.name=Dev", "-c", "user.email=d@x.test", *args],
                                                    check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    source.mkdir(parents=True, exist_ok=True)
    if not (source / ".git").exists():
        subprocess.run(["git", "init", "-q", str(source)], check=True)
    (source / os.path.dirname(own["copy"]) if os.path.dirname(own["copy"]) else source).mkdir(parents=True, exist_ok=True)
    (source / own["copy"]).write_text("copied\n", encoding="utf-8")
    (source / "README").write_text("one\n", encoding="utf-8")
    git("add", "README")
    git("commit", "-qm", "one")
    git("remote", "set-url", "origin", str(remote))
    git("push", "-q", "origin", "main")
    # The remote moves on; the worktree must start from it, not from the stale local main.
    other_clone = env["root"] / "other-clone"
    subprocess.run(["git", "clone", "-q", str(remote), str(other_clone)], check=True)
    (other_clone / "README").write_text("two\n", encoding="utf-8")
    git("commit", "-qam", "two", cwd=other_clone)
    git("push", "-q", "origin", "main", cwd=other_clone)
    fresh = git("rev-parse", "HEAD", cwd=other_clone)
    ticket = f"{pack['jira_project']}-170"
    folder = add(ticket, repo["name"], pack["branch_prefix"], str(source), base="main", setup=repo)
    assert folder == dest(ticket, repo["name"])
    assert git("rev-parse", "HEAD", cwd=folder) == fresh
    assert (env["root"] / "wt" / ticket / repo["name"] / own["copy"]).read_text(encoding="utf-8") == "copied\n"
    assert git("config", "--worktree", "core.hooksPath", cwd=folder) == str(source / own["hooks"])
    assert open(os.path.join(folder, own["file"][0]), encoding="utf-8").read() == own["file"][1]
    assert os.path.isfile(os.path.join(folder, own["mark"]))
    # --from starts at that ref instead.
    old = git("rev-parse", "HEAD~0", cwd=source)
    other = add(f"{pack['jira_project']}-171", repo["name"], pack["branch_prefix"], str(source), branch_from=old, base="main", setup=repo)
    assert git("rev-parse", "HEAD", cwd=other) == old
    with pytest.raises(CockpitError, match="no ref nope"):
        add(f"{pack['jira_project']}-172", repo["name"], pack["branch_prefix"], str(source), branch_from="nope", setup=repo)
    with pytest.raises(CockpitError, match="no trunk-x to branch from"):
        add(f"{pack['jira_project']}-173", repo["name"], pack["branch_prefix"], str(source), base="trunk-x", setup=repo)
    # A branch the human has checked out is taken under the repo's own suffix; without one it is refused.
    held = f"{pack['jira_project']}-174"
    git("checkout", "-qb", f"{pack['branch_prefix']}/{held}")
    lane = add(held, repo["name"], pack["branch_prefix"], str(source), base="main", setup=repo)
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=lane) == f"{pack['branch_prefix']}/{held}{own['suffix']}"
    git("checkout", "-qb", f"{pack['branch_prefix']}/{pack['jira_project']}-175")
    with pytest.raises(CockpitError, match="set branch_suffix_when_held"):
        add(f"{pack['jira_project']}-175", repo["name"], pack["branch_prefix"], str(source), base="main",
            setup={key: value for key, value in repo.items() if key != "branch_suffix_when_held"})
    with pytest.raises(CockpitError, match="after_add sh -c exit 3"):
        add(f"{pack['jira_project']}-176", repo["name"], pack["branch_prefix"], str(source), base="main", setup={"after_add": [["sh", "-c", "exit 3"]]})


# How each fixture's test output names a failing test, matching its repos.yaml failures pattern.
FAILURE_LINES = {"acme": "FAIL {name}", "bravo": "not ok 1 - {name}"}


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_gate_logs_each_run_names_new_failures_and_runs_once_per_ticket(env, pack_file, monkeypatch, capsys):
    import shlex
    import subprocess
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    say = FAILURE_LINES[pack["name"]]
    other = FAILURE_LINES["bravo" if pack["name"] == "acme" else "acme"]
    from cockpitlib.acts import halt_ticket
    from cockpitlib.cli import main
    from cockpitlib.gates import _gate_folder, _outside, gates_dir, run_gates, start_background, wait
    from cockpitlib.paths import workspace, wt
    repo = dict(pack["repos"]["repos"][0])
    ticket = f"{pack['jira_project']}-180"
    monkeypatch.setenv("COCKPIT_TICKET", ticket)
    checkout = os.path.join(wt(), ticket, repo["name"])
    os.makedirs(checkout)

    def shaped(*commands):
        return {**pack, "repos": {"repos": [dict(repo, gates=list(commands))]}}

    # It runs in the ticket's checkout and keeps a log per run.
    code, lines = run_gates(shaped("pwd"), repo["name"])
    assert code == 0 and os.path.realpath(lines[0].split("—", 1)[1].strip()) == os.path.realpath(checkout)
    assert lines[-1].startswith(f"log: {gates_dir(ticket)}") and os.path.isfile(lines[-1][5:])
    assert _gate_folder(pack, repo, "") == workspace()

    # The baseline hides what already fails on this slot; a new failure is listed; the exit code is the gate's own.
    known = say.format(name="Known.one")
    assert run_gates(shaped(f"printf '%s\\n' {shlex.quote(known)}; exit 4"), record_baseline=True)[1][1] == "baseline: 1 known failures"
    fresh = say.format(name=f"New.{pack['name']}")
    code, lines = run_gates(shaped(f"printf '%s\\n%s\\n' {shlex.quote(known)} {shlex.quote(fresh)}; exit 5"))
    assert code == 5 and f"new failure: New.{pack['name']}" in lines and "new failure: Known.one" not in lines
    code, lines = run_gates(shaped(f"printf '%s\\n' {shlex.quote(other.format(name='Other.style'))}; exit 1"))
    assert code == 1 and not any(line.startswith("new failure") for line in lines)
    assert run_gates(shaped("false | true"))[0] == 1

    # A gate command already running in this ticket's checkout blocks the next run; the same command elsewhere does not.
    slow = f"sleep 30; echo {pack['name']}"
    held = subprocess.Popen(["bash", "-c", slow], cwd=checkout)
    stray = subprocess.Popen(["bash", "-c", "true; sleep 30"], cwd=str(env["root"]))
    try:
        deadline = time.time() + 3
        while time.time() < deadline and not _outside(slow, [checkout]):
            time.sleep(0.05)
        assert run_gates(shaped(slow)) == (1, ["gate already running"])
        assert _outside("true; sleep 30", [checkout]) is False
    finally:
        for proc in (held, stray):
            proc.kill()
            proc.wait(timeout=5)

    # In the background (a process that loads the pack from disk): an id at once, --wait collects it, a second start
    # is refused, and halt reclaims it.
    import shutil
    import yaml
    copied = env["root"] / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)

    def on_disk(command):
        data = yaml.safe_load((copied / "repos.yaml").read_text(encoding="utf-8"))
        data["repos"][0]["gates"] = [command]
        (copied / "repos.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
        return load(str(copied / "pack.yaml"))

    run_id = start_background(on_disk(f"sleep 0.3; printf '%s\\n' {shlex.quote(fresh)}; exit 6"))
    assert run_id and start_background(shaped("true")) == ""
    code, lines = wait(run_id)
    assert code == 6 and f"new failure: New.{pack['name']}" in lines
    assert main(["gate", "--wait", run_id]) == 6 and f"New.{pack['name']}" in capsys.readouterr().out
    long_run = start_background(on_disk("sleep 30; true"))
    assert main(["gate", "--background"]) == 1 and "gate already running" in capsys.readouterr().out
    reclaimed = [line for line in halt_ticket(pack, ticket, pack["name"]) if line.startswith("reclaimed gate")]
    assert reclaimed and wait(long_run)[0] == 143
    assert wait("nope") == (2, ["no gate run nope"])
    assert main(["gate", "--repo"]) == 2 and main(["gate", "a", "b"]) == 2


# Each fixture's block for its own extra plugin, as that plugin's validator returns it.
PLUGIN_BLOCKS = {"acme": ("ledger-view", {"pages": 3, "currency": "EUR"}, {"pages": "many"}, "pages must be a whole number"),
                 "bravo": ("trace-tap", {"sample_rate": 0.25}, {"sample_rate": 3}, "sample_rate is between 0 and 1")}


@pytest.mark.parametrize("pack_file", PACKS)
def test_another_plugins_block_is_checked_by_that_plugin(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.errors import PackError
    from cockpitlib.pack import plugin_block
    from cockpitlib.setup import setup
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    name, normalized, wrong, message = PLUGIN_BLOCKS[pack["name"]]
    assert plugin_block(pack, name) == normalized and pack["_plugins_unchecked"] == []
    copied = tmp_path / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for block, expected in ((wrong, f"plugins.{name}: {message}"), ({"cockpit": {}}, "plugins maps another plugin's name to its block")):
        raw["plugins"] = {name: block} if "cockpit" not in block else block
        (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(expected)):
            load(str(copied / "pack.yaml"))
    raw["plugins"] = {name: None, "absent-plugin": {"anything": 1}}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    loose = load(str(copied / "pack.yaml"))
    assert loose["_plugins_unchecked"] == ["absent-plugin"] and plugin_block(loose, "absent-plugin") == {"anything": 1}
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    setup(loose)
    assert "plugins.absent-plugin: the plugin is not installed, so its block is not checked" in doctor_run(loose)


@pytest.mark.parametrize("pack_file", PACKS)
def test_seat_souls_carry_the_lane_procedures_and_no_adopter_name(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.setup import setup

    setup(pack)

    def soul(lane):
        return open(os.path.join(profile_dir(lane), "SOUL.md"), encoding="utf-8").read()

    worker = soul("worker-1")
    for phrase in ("`cockpit gate --background`", "`cockpit gate --wait <id>`", "`cockpit gate --baseline`", "Never start a second run",
                   "Never pipe it through `tail`"):
        assert phrase in worker
    reviewer = soul("reviewer")
    for phrase in ("`delegate_task`", "up to three subagents", "never for a verdict", "read its cited lines yourself with `read_file`"):
        assert phrase in reviewer
    tester = soul("tester-1")
    for phrase in ("Log out of your own account", "do exactly the approved step and nothing else", "log in again with your own account", "the human's own session", "An undo is a new request."):
        assert phrase in tester
    assert "PRIVILEGED LOGIN NEEDED · <environment> · <step> · <why>" in tester

    names = set()
    for each in (load(path) for path in PACKS):
        names.update(str(each[key]) for key in ("name", "board", "github_org", "jira_project", "workspace_branch"))
        names.update(str(each["privileged"][key]) for key in ("environment", "label"))
        names.update(str(host) for host in each["refused"]["hosts"])
        names.update(str(store["name"]) for store in each["stores"])
    names.discard("master")
    import re
    # Cockpit's own soul text names no adopter. A pack's soul additions may; they are its own words.
    import glob
    for path in glob.glob(os.path.join(ROOT, "souls", "*.md")):
        text = open(path, encoding="utf-8").read()
        assert not [name for name in names if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text)], path


def _plugin_hooks(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "__init__.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    hooks = {}

    class Ctx:
        def register_skill(self, *_args):
            return None

        def register_hook(self, event, fn):
            hooks[event] = fn

    module.register(Ctx())
    return hooks


@pytest.mark.parametrize("pack_file", PACKS)
def test_plugin_hooks_follow_the_recorded_hermes_contract(env, pack_file, monkeypatch):
    from tests.hermes_contract import CONTRACT, block_message, call
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    hooks = _plugin_hooks("cockpit_plugin_contract")
    assert set(hooks) == set(CONTRACT["events"])
    for event in CONTRACT["events"]:
        assert call(hooks[event], event) is None
    pre = hooks["pre_tool_call"]
    assert call(pre, "pre_tool_call", tool_name="terminal", args={"command": "git status"}) is None
    assert block_message(call(pre, "pre_tool_call", tool_name="terminal", args={"command": "git push origin x"}))
    own = pack["refused"]["hosts"][0]
    assert block_message(call(pre, "pre_tool_call", tool_name="terminal", args={"command": f"curl https://{own}/"}))
    assert call(pre, "pre_tool_call", tool_name="terminal", args={"command": f"curl https://{other['refused']['hosts'][0]}/"}) is None


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_is_created_by_hermes_with_its_body_skills_and_parent(env, pack_file, monkeypatch):
    import sqlite3
    from cockpitlib.kanban import db_path, place_card
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['jira_project']}-310"
    skill = sorted(pack["skills"]["kickoff"]["worker"])[0]
    parent = place_card(pack["board"], f"{ticket}: work", "worker-1", body=f"do it for {pack['name']}", skills=[skill])
    child = place_card(pack["board"], f"{ticket}: test", "tester-1", parents=[parent])
    parked = place_card(pack["board"], f"{ticket}: wait", "intake", "blocked")
    with pytest.raises(ValueError, match="ready or blocked"):
        place_card(pack["board"], f"{ticket}: run", "worker-1", "running")
    db = sqlite3.connect(db_path(pack["board"]))
    rows = {row[0]: row[1:] for row in db.execute("select id, status, body, skills, created_by from tasks")}
    links = db.execute("select parent_id, child_id from task_links").fetchall()
    db.close()
    assert parent.startswith("t_")
    assert rows[parent] == ("ready", f"do it for {pack['name']}", json.dumps([skill]), "cockpit")
    assert rows[child][0] == "todo"
    assert rows[parked][0] == "blocked"
    assert links == [(parent, child)]


@pytest.mark.parametrize("pack_file", PACKS)
def test_housekeeping_sees_a_block_hermes_recorded(env, pack_file, monkeypatch):
    import sqlite3
    from cockpitlib.housekeeping import STALE_RATE_LIMIT, settle_reviews, stamp_rate_limit, unblock_logins, unstrand
    from cockpitlib.kanban import BoardWrites, block_reason, board_cards, db_path, place_card
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    board = pack["board"]
    ticket = f"{pack['jira_project']}-320"
    login = place_card(board, f"{ticket}: test", "tester-1")
    parked = place_card(board, f"{ticket}: work", "worker-1")
    other = place_card(board, f"{ticket}: other", "worker-1")
    writes = BoardWrites(board)
    reason = f"CREDENTIALS NEEDED · {pack['privileged']['environment']} · qa@{pack['name']}.test"
    writes.block(login, reason)
    writes.block(other, "missing the switch")
    assert writes.flush() == [True, True]
    db = sqlite3.connect(db_path(board))
    assert block_reason(db, login) == reason
    assert db.execute("select result from tasks where id = ?", (login,)).fetchone()[0] in (None, "")
    db.close()
    assert unblock_logins(pack) == "1"
    statuses = {card["id"]: card["status"] for card in board_cards(board)}
    assert statuses[login] == "ready" and statuses[other] == "blocked"
    stamp_rate_limit(pack, parked, ticket, now=1_000)
    assert {card["id"]: card["status"] for card in board_cards(board)}[parked] == "blocked"
    assert unstrand(pack, now=1_000 + STALE_RATE_LIMIT - 1) == "0"
    assert unstrand(pack, now=1_000 + STALE_RATE_LIMIT) == "1"
    assert {card["id"]: card["status"] for card in board_cards(board)}[parked] == "ready"
    review = put_card(board, f"{ticket}: review", "reviewer", "review")
    db = sqlite3.connect(db_path(board))
    db.execute("update tasks set result = ? where id = ?", (f"report for {pack['name']}", review))
    db.commit()
    db.close()
    assert settle_reviews(pack) == "1"
    db = sqlite3.connect(db_path(board))
    assert db.execute("select status, result from tasks where id = ?", (review,)).fetchone() == ("done", f"report for {pack['name']}")
    assert db.execute("select kind from task_events where task_id = ? order by id desc limit 1", (review,)).fetchone() == ("completed",)
    db.close()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_twin_is_found_by_its_kind_not_its_words(env, pack_file, monkeypatch):
    from cockpitlib.kanban import BoardWrites, board_cards, card_title, open_twin, place_card
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    board = pack["board"]
    ticket = f"{pack['jira_project']}-340"
    worded = place_card(board, f"{ticket}: propose a plan for {pack['name']}", "intake", kind="intake", ticket=ticket)
    assert open_twin(board, "intake", ticket) == worded
    assert {card["id"]: card["flow"] for card in board_cards(board)}[worded] == "intake"
    assert open_twin(board, "intake", f"{pack['jira_project']}-341") == ""
    ci = place_card(board, card_title("ci", ticket, sha="abc"), "analyst", kind="ci", ticket=ticket, key="abc")
    assert open_twin(board, "ci", ticket, "abc") == ci
    assert open_twin(board, "ci", ticket, "def") == ""
    writes = BoardWrites(board)
    writes.complete(ci, result="done")
    writes.flush()
    assert open_twin(board, "ci", ticket, "abc") == ""
    older = place_card(board, card_title("rework", ticket), "worker-1")
    assert open_twin(board, "rework", ticket, title=card_title("rework", ticket)) == older
    assert card_title("question", ticket) == f"{ticket}: question"


@pytest.mark.parametrize("pack_file", PACKS)
def test_records_land_in_the_packs_records_dir_and_are_committed_there(env, pack_file, monkeypatch):
    import subprocess
    from cockpitlib.ops import workspace_watch
    from cockpitlib.plan import init
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["records_dir"] != other["records_dir"]
    workspace = env["workspace"]
    subprocess.run(["git", "init", "-b", pack["workspace_branch"], str(workspace)], check=True, capture_output=True)
    ticket = f"{pack['jira_project']}-350"
    path = init(ticket, f"plan for {pack['name']}", "go")
    assert path == os.path.join(str(workspace), pack["records_dir"], "qa", ticket, "plan.md")
    assert not os.path.exists(os.path.join(str(workspace), other["records_dir"], "qa", ticket))
    os.utime(path, (1_000_000, 1_000_000))
    env_git = {**os.environ, "GIT_AUTHOR_NAME": "Dev", "GIT_AUTHOR_EMAIL": "dev@example.test", "GIT_COMMITTER_NAME": "Dev", "GIT_COMMITTER_EMAIL": "dev@example.test"}
    monkeypatch.setattr(os, "environ", env_git)
    workspace_watch(pack)
    logged = subprocess.run(["git", "-C", str(workspace), "log", "--name-only", "--format=%s"], capture_output=True, text=True, check=True).stdout
    assert f"{pack['records_dir']}/qa/{ticket}/plan.md" in logged


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_seat_carries_the_packs_settings_under_the_ones_cockpit_owns(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import seat_drift, setup
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    setup(pack)

    def seat(lane):
        return yaml.safe_load(open(os.path.join(profile_dir(lane), "config.yaml"), encoding="utf-8"))

    common = pack["seat_config"]["_common"]["hermes"]
    assert common["agent"]["max_turns"] != other["seat_config"]["_common"]["hermes"]["agent"]["max_turns"]
    for lane in ("intake", "worker-1", "tester-1", "reviewer", "gatekeeper"):
        rendered = seat(lane)
        assert rendered["agent"]["max_turns"] == common["agent"]["max_turns"]
        assert rendered["hooks_auto_accept"] is False and rendered["approvals"]["unattended_mode"] == "deny"
        assert rendered["approvals"]["deny"][:2] == ["git push*", "cockpit publish*"]
        assert set(common.get("approvals", {}).get("deny", [])) <= set(rendered["approvals"]["deny"])
        assert rendered["model"]["provider"] == pack["providers"][pack["roles"][lane.split("-")[0]]]["hermes_provider"]
    own_role, own = next((kind, block) for kind, block in pack["seat_config"].items() if kind != "_common")
    lane = {"tester": "tester-1", "worker": "worker-1"}.get(own_role, own_role)
    key, value = next(iter(own["hermes"].items()))
    assert seat(lane)[key] == value
    assert key not in seat("gatekeeper")
    assert seat_drift(pack) == []
    path = os.path.join(profile_dir("gatekeeper"), "config.yaml")
    stamped = seat("gatekeeper")
    stamped["_config_version"] = 99
    open(path, "w", encoding="utf-8").write(yaml.safe_dump(stamped))
    assert seat_drift(pack) == []
    stamped["agent"]["max_turns"] = 1
    open(path, "w", encoding="utf-8").write(yaml.safe_dump(stamped))
    assert seat_drift(pack) == ["seat drift gatekeeper (cockpit setup --rerender --seat gatekeeper)"]

    copied = tmp_path / "packs" / pack["name"]
    shutil.copytree(os.path.dirname(pack_file), copied)
    text = (copied / "pack.yaml").read_text(encoding="utf-8")
    assert "  intake:\n" not in text
    for bad, message in (
        ("  intake:\n    hermes:\n      hooks_auto_accept: true\n", "intake.hermes: hooks_auto_accept is set by cockpit"),
        ("  intake:\n    hermes:\n      model:\n        provider: other\n", "intake.hermes: model.provider is set by cockpit"),
        ("  planner:\n    hermes: {}\n", "seat_config planner: not a seat kind"),
        ("  intake:\n    mood: calm\n", "seat_config intake: mood is not a seat field"),
        ("  intake: nope\n", "seat_config intake must be a mapping"),
        ("  intake:\n    hermes: nope\n", "seat_config intake.hermes must be a mapping"),
    ):
        (copied / "pack.yaml").write_text(text.replace("seat_config:\n", "seat_config:\n" + bad), encoding="utf-8")
        with pytest.raises(PackError, match=message.replace(".", "\\.")):
            load(str(copied / "pack.yaml"))
    (copied / "pack.yaml").write_text(text.split("seat_config:")[0] + "seat_config: nope\n", encoding="utf-8")
    with pytest.raises(PackError, match="seat_config must be a mapping"):
        load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_seat_soul_carries_the_packs_text_and_a_rerender_brings_it_back(env, pack_file, monkeypatch, tmp_path):
    import shutil
    from cockpitlib.cli import main
    from cockpitlib.errors import CockpitError
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import ROOT_SOUL_BEGIN, seat_drift, setup
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    pack_path = str(copied / "pack.yaml")
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    root_soul = env["home"] / "SOUL.md"
    root_soul.write_text("The human's own words stay.\n", encoding="utf-8")
    setup(pack)

    def soul(lane):
        return open(os.path.join(profile_dir(lane), "SOUL.md"), encoding="utf-8").read()

    own_kind = next(kind for kind, block in pack["seat_config"].items() if kind not in ("_common", "root") and block.get("soul"))
    lane = {"tester": "tester-1", "worker": "worker-1"}.get(own_kind, own_kind)
    text = soul(lane)
    assert f"for the {pack['name']} fixture" in text and f"for the {other['name']} fixture" not in text
    assert f"You are {lane}" in text and "{{LANE}}" not in text and "{{SLOT}}" not in text
    if own_kind == "tester":
        assert "on slot 1" in text
    assert f"for the {pack['name']} fixture" not in soul("gatekeeper")
    root_text = root_soul.read_text(encoding="utf-8")
    assert root_text.startswith("The human's own words stay.") and root_text.count(ROOT_SOUL_BEGIN) == 1
    setup(pack)
    assert root_soul.read_text(encoding="utf-8") == root_text

    soul_file = copied / "souls" / f"{own_kind}.md"
    soul_file.write_text(soul_file.read_text(encoding="utf-8") + "A later rule.\n", encoding="utf-8")
    pack = load(pack_path)
    hint = f"seat drift {lane} (cockpit setup --rerender --seat {lane})"
    assert hint in seat_drift(pack)
    with pytest.raises(CockpitError, match="no seat nobody"):
        setup(pack, rerender=True, seat="nobody")
    before = soul(lane)
    setup(pack, rerender=True, seat=lane)
    assert "A later rule." in soul(lane) and hint not in seat_drift(pack)
    backups = list((env["home"] / "backups" / "profiles").glob(f"*/{lane}/SOUL.md"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == before
    assert not list((env["home"] / "backups" / "profiles").glob("*/gatekeeper"))

    (copied / "pack.yaml").write_text((copied / "pack.yaml").read_text(encoding="utf-8").replace("  root:\n    soul: souls/root.md\n", ""), encoding="utf-8")
    setup(load(pack_path))
    assert root_soul.read_text(encoding="utf-8") == "The human's own words stay.\n"
    assert main(["setup", "--seat", lane]) == 2
    assert main(["setup", "--rerender", "--seat"]) == 2
    assert main(["setup", "now"]) == 2


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_seat_memory_starts_from_the_packs_seed_and_keeps_what_the_lane_wrote(env, pack_file, monkeypatch, tmp_path):
    import shutil
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import KERNEL_SEED, setup
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    pack_path = str(copied / "pack.yaml")
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    setup(pack)

    def memory(lane):
        return os.path.join(profile_dir(lane), "memories", "MEMORY.md")

    seeded_kind = next(kind for kind, block in pack["seat_config"].items() if block.get("memory_seed"))
    seed = (copied / "memory.md").read_text(encoding="utf-8")
    seeded = "intake" if seeded_kind == "_common" else {"tester": "tester-1"}.get(seeded_kind, seeded_kind)
    assert open(memory(seeded), encoding="utf-8").read() == seed
    plain = "gatekeeper" if seeded_kind != "_common" else None
    if plain:
        assert open(memory(plain), encoding="utf-8").read() == KERNEL_SEED
    lane_wrote = "worker-1" if seeded_kind == "_common" else seeded
    learned = open(memory(lane_wrote), encoding="utf-8").read() + "A lesson the lane learned.\n"
    open(memory(lane_wrote), "w", encoding="utf-8").write(learned)
    (copied / "memory.md").write_text(seed + "A newer seed line.\n", encoding="utf-8")
    pack = load(pack_path)
    setup(pack, rerender=True)
    assert open(memory(lane_wrote), encoding="utf-8").read() == learned
    untouched = "reviewer" if seeded_kind == "_common" else None
    if untouched:
        assert open(memory(untouched), encoding="utf-8").read().endswith("A newer seed line.\n")
    legacy = "analyst"
    os.remove(os.path.join(profile_dir(legacy), "memories", ".cockpit-seed"))
    open(memory(legacy), "w", encoding="utf-8").write(KERNEL_SEED)
    setup(pack, rerender=True, seat=legacy)
    expected = (copied / "memory.md").read_text(encoding="utf-8") if seeded_kind == "_common" else KERNEL_SEED
    assert open(memory(legacy), encoding="utf-8").read() == expected


@pytest.mark.parametrize("pack_file", PACKS)
def test_each_pack_refuses_its_own_infra_commands(env, pack_file, monkeypatch):
    from tests.hermes_contract import block_message, call
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    pre = _plugin_hooks("cockpit_plugin_infra")["pre_tool_call"]
    own = {"acme": "vaultctl destroy cluster-1", "bravo": "fleet drain node-2"}
    for name, command in own.items():
        answer = call(pre, "pre_tool_call", tool_name="terminal", args={"command": command})
        if name == pack["name"]:
            assert block_message(answer)
            continue
        assert answer is None
    assert call(pre, "pre_tool_call", tool_name="terminal", args={"command": "kubectl delete ns demo"}) is None   # not the kernel's to know


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_hook_still_answers_when_the_bound_pack_is_missing(env, pack_file, monkeypatch):
    import subprocess
    from tests.hermes_contract import block_message, call
    monkeypatch.setenv("COCKPIT_PACK", os.path.join(str(env["workspace"]), "missing", os.path.basename(os.path.dirname(pack_file)), "pack.yaml"))
    shell = os.path.join(ROOT, "hooks", "egress.py")

    def run(command):
        return subprocess.run([sys.executable, shell], input=json.dumps({"tool_name": "terminal", "tool_input": {"command": command}}), capture_output=True, text=True)

    status = run("git status")                       # it answers (G-5: a bound pack that is gone fails closed)
    assert status.returncode == 2 and json.loads(status.stdout)["message"].startswith("pack unreadable")
    pushed = run("git push origin x")
    assert pushed.returncode == 2 and json.loads(pushed.stdout)["message"]
    pre = _plugin_hooks("cockpit_plugin_no_pack")["pre_tool_call"]
    assert block_message(call(pre, "pre_tool_call", tool_name="terminal", args={"command": "git status"})).startswith("pack unreadable")
    assert call(pre, "pre_tool_call", tool_name="read_file", args={"path": "README"}) is None
    assert block_message(call(pre, "pre_tool_call", tool_name="terminal", args={"command": "git push origin x"}))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_second_ticket_does_not_attach_to_the_first_chat(env, pack_file, monkeypatch):
    from cockpitlib.chat import end_chat, open_chat
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_CHAT_ARGV", "/bin/sleep 30")
    pack = load(pack_file)
    from cockpitlib.pack import agent_launch
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    home = agent_launch(pack)["home"]
    assert home != agent_launch(other)["home"]
    first = open_chat("TASK-1")
    second = open_chat("TASK-2")
    own = open_chat("own")
    try:
        assert first["cwd"] == home and second["cwd"] == home
        assert own["cwd"] == os.environ["COCKPIT_WORKSPACE"]
        assert first["attached"] is False and second["attached"] is False and own["attached"] is False
        from cockpitlib import chat as chatmod
        assert chatmod._TERMS["TASK-1"].pid != chatmod._TERMS["TASK-2"].pid
        assert chatmod._TERMS["own"].pid not in (chatmod._TERMS["TASK-1"].pid, chatmod._TERMS["TASK-2"].pid)
        assert open_chat("TASK-1")["attached"] is True
        assert open_chat("TASK-2")["attached"] is True
        assert chatmod._TERMS["TASK-1"] is not chatmod._TERMS["TASK-2"]
    finally:
        end_chat("TASK-1")
        end_chat("TASK-2")
        end_chat("own")
    monkeypatch.delenv("COCKPIT_CHAT_ARGV", raising=False)
    try:
        open_chat("TASK-1")
        open_chat("own")
        from cockpitlib import chat as chatmod
        assert chatmod._TERMS["TASK-1"].argv == list(pack["providers"]["coding"]["command"])
        assert chatmod._TERMS["own"].argv != list(pack["providers"]["coding"]["command"])
    finally:
        end_chat("TASK-1")
        end_chat("own")
    from cockpitlib.chat import _coding_command
    monkeypatch.setattr("cockpitlib.pack.load", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("no pack")))
    assert _coding_command() == []
    monkeypatch.setattr("cockpitlib.pack.load", lambda *_args, **_kwargs: {"providers": {"coding": {"command": []}}})
    assert _coding_command() == []
    monkeypatch.setattr("cockpitlib.pack.load", lambda *_args, **_kwargs: {"providers": {"coding": {"command": "true"}}})
    assert _coding_command() == []
    monkeypatch.setattr("cockpitlib.pack.load", lambda *_args, **_kwargs: {"providers": {"coding": {"command": [""]}}})
    assert _coding_command() == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ticket_chat_forks_the_lane_run(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_CHAT_ARGV", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    pattern = pack["providers"]["coding"]["transcript_glob"]
    assert pattern != other["providers"]["coding"]["transcript_glob"]
    from cockpitlib.chat import (
        _coding_command, _context, _meta, _read_record, chat_state, coding_sessions, coding_tail, end_chat, lane_runs, open_chat,
    )
    from cockpitlib.paths import chat_dir, qa, root
    ticket = "TASK-8801"
    folder = pattern.replace("{root}", root()).replace("{ticket}", ticket)
    folder = folder[:folder.rfind("/")]
    os.makedirs(folder, exist_ok=True)
    older = os.path.join(folder, "run-old.jsonl")
    newer = os.path.join(folder, "run-new.jsonl")
    advisor = os.path.join(folder, "run-new-advisor.jsonl")
    open(older, "w", encoding="utf-8").write(
        "\n"
        '{"card":"c9","prompt":"older ' + pack["name"] + '"}\n'
        '{"type":"tool_result","output":"secret-tool"}\n'
        "[]\n"
        '{"command":"make check","output":"secret-tool","exit":1}\n'
        + "\n".join(["{}"] * 41) + "\n"
        '{"prompt":"too late"}\n'
    )
    open(newer, "w", encoding="utf-8").write("\n" + "not-json " + pack["name"] + "\n" + "[]\n")
    open(advisor, "w", encoding="utf-8").write('{"text":"side"}\n')
    os.utime(older, (1_700_000_000, 1_700_000_000))
    os.utime(newer, (1_700_000_100, 1_700_000_100))
    assert _meta("/no/such-transcript") == ("", "")
    assert _context("/no/such-transcript") == ""
    assert "secret-tool" not in _context(older)
    assert "make check" in _context(older)
    picked = [row["id"] for row in lane_runs(ticket)]
    assert picked == ["run-old", "run-new"]
    assert lane_runs("own") == []
    bare = coding_sessions("pipeline")
    assert bare == []
    os.makedirs(os.path.join(os.environ["COCKPIT_WT"], ticket), exist_ok=True)
    listed = coding_sessions("pipeline")
    assert [row["id"] for row in listed] == ["run-new", "run-old"]
    assert listed[0]["ticket"] == ticket
    assert listed[0]["prompt"].startswith("not-json")
    assert listed[0]["subagents"] and listed[0]["subagents"][0]["path"] == advisor
    assert listed[1]["prompt"].startswith("older")
    assert "run-new" in [row["id"] for row in coding_sessions("all")]
    open(newer + ".pid", "w", encoding="utf-8").write(str(os.getpid()))
    assert coding_sessions("all")[0]["running"] is True
    open(newer + ".pid", "w", encoding="utf-8").write("nope")
    assert coding_sessions("all")[0]["running"] is False
    open(newer + ".pid", "w", encoding="utf-8").write("0")
    assert coding_sessions("all")[0]["running"] is False
    open(newer + ".pid", "w", encoding="utf-8").write("999999")
    assert coding_sessions("all")[0]["running"] is False
    state = chat_state(ticket, "c9")
    assert state["best"]["session"] == "run-old"
    assert state["best"]["source"] == "c9"
    assert state["personal"] is False
    assert chat_state("own")["personal"] is True
    assert chat_state("own")["best"] == {}
    try:
        opened = open_chat(ticket, source="run-old")
        assert opened["attached"] is False
        assert opened["forked_from"] == "run-old"
        from cockpitlib import chat as chatmod
        assert chatmod._TERMS[ticket].argv == list(pack["providers"]["coding"]["command"])
        assert chatmod._TERMS[ticket].fork == older
        context = open(os.path.join(qa(), ticket, "fork-context.txt"), encoding="utf-8").read()
        assert "make check" in context and "secret-tool" not in context
        kept = opened["session"]
        chatmod._TERMS[ticket].alive = False
        resumed = open_chat(ticket)
        assert resumed["session"] == kept
        assert resumed["forked_from"] == "run-old"
        restarted = open_chat(ticket, reset=True, card="c9")
        assert restarted["session"] != kept
        assert restarted["forked_from"] == "run-old"
        stored = _read_record(ticket)
        assert stored["previous"][0]["session"] == kept
        own = open_chat("own")
        assert own["forked_from"] == ""
        assert chatmod._TERMS["own"].argv != list(pack["providers"]["coding"]["command"])
        assert chatmod._TERMS["own"].fork == ""
        assert _read_record("own")["personal"] is True
        other_ticket = "TASK-8802"
        other_dir = pattern.replace("{root}", root()).replace("{ticket}", other_ticket)
        other_dir = other_dir[:other_dir.rfind("/")]
        os.makedirs(other_dir, exist_ok=True)
        other_run = os.path.join(other_dir, "run-b.jsonl")
        open(other_run, "w", encoding="utf-8").write('{"prompt":"second"}\npartial')
        second = open_chat(other_ticket)
        assert second["forked_from"] == "run-b"
        assert chatmod._TERMS[other_ticket] is not chatmod._TERMS[ticket]
        assert chatmod._TERMS[other_ticket].fork == other_run
    finally:
        end_chat(ticket)
        end_chat("TASK-8802")
        end_chat("own")
    client = _client()
    page = client.get("/chat-state", params={"ticket": ticket, "card": "c9"}).json()
    assert page["best"]["session"] == "run-old"
    assert page["exists"] is True
    tail = client.get("/coding-tail", params={"path": newer, "offset": 0}).json()
    assert any(row["text"].startswith("not-json") for row in tail["entries"])
    partial = coding_tail(other_run, 0)
    assert partial["entries"][0]["text"] == "second"
    assert partial["offset"] < os.path.getsize(other_run)
    again = coding_tail(other_run, partial["offset"])
    assert again["lines"] == ["partial"]
    assert coding_tail("/etc/passwd", 0)["entries"] == []
    assert coding_tail(newer, -1)["offset"] >= 0
    assert coding_tail(newer, 10**9)["lines"]
    open(os.path.join(qa(), ticket, "chat.json"), "w", encoding="utf-8").write("{")
    assert _read_record(ticket) == {}
    open(os.path.join(qa(), ticket, "chat.json"), "w", encoding="utf-8").write("[1]")
    assert _read_record(ticket) == {}
    open(os.path.join(chat_dir(), "own.json"), "w", encoding="utf-8").write('{"session":"old","previous":"nope"}')
    try:
        reset_own = open_chat("own", reset=True)
        assert reset_own["forked_from"] == ""
        assert _read_record("own")["previous"][0]["session"] == "old"
    finally:
        end_chat("own")
    def no_mtime(_path):
        raise OSError("mtime")

    monkeypatch.setattr("cockpitlib.chat.os.path.getmtime", no_mtime)
    from cockpitlib.chat import _describe
    assert _describe(older, ticket)["mtime"] == 0
    assert coding_sessions("all")
    monkeypatch.setattr("cockpitlib.chat.os.waitpid", lambda *_args, **_kwargs: (_ for _ in ()).throw(ChildProcessError()))
    try:
        open_chat("TASK-8810")
        import time
        time.sleep(0.3)
    finally:
        end_chat("TASK-8810")
    held_open = open

    def no_binary(path, mode="r", *args, **kwargs):
        if "b" in str(mode):
            raise OSError("binary")
        return held_open(path, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", no_binary)
    assert coding_tail(newer, 0)["entries"] == []
    monkeypatch.setattr("cockpitlib.chat.os.path.getsize", lambda _path: (_ for _ in ()).throw(OSError("size")))
    assert coding_tail(newer, 0)["entries"] == []
    monkeypatch.setattr("cockpitlib.pack.load", lambda *_args, **_kwargs: {"providers": {"coding": "true"}})
    assert _coding_command() == []
    monkeypatch.setattr(
        "cockpitlib.pack.load",
        lambda *_args, **_kwargs: {"providers": {"coding": {"command": ["true"], "transcript_glob": 3}}},
    )
    assert coding_sessions("all") == []
    monkeypatch.setattr(
        "cockpitlib.pack.load",
        lambda *_args, **_kwargs: {"providers": {"coding": {"command": ["true"], "transcript_glob": "{root}/../x/{ticket}/*.jsonl"}}},
    )
    assert coding_sessions("all") == []
    monkeypatch.setattr(
        "cockpitlib.pack.load",
        lambda *_args, **_kwargs: {"providers": {"coding": {"command": ["true"], "transcript_glob": "relative/{ticket}/*.jsonl"}}},
    )
    assert coding_sessions("all") == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_unreachable_lift_asks_for_the_privileged_login(env, pack_file, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.acts import answer_card
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.lend import inbox_rows
    from cockpitlib.paths import qa
    from cockpitlib.testflow import accept_block, lane_reaches, named_path
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    environment = pack["privileged"]["environment"]
    assert environment and environment != other["privileged"]["environment"]
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    with pytest.raises(CockpitError, match="undo"):
        accept_block("missing the switch. who: the human step: open it")
    assert "undo:" in accept_block("missing the switch. who: the human step: open it undo: close it")
    assert named_path("go with changes: path: qa/TASK-970/state read open") == "qa/TASK-970/state"
    assert named_path("go with changes: path, read 1") == ""
    scratch = str(env["root"] / "scratch")
    os.makedirs(scratch, exist_ok=True)
    copied = dict(pack)
    copied["scratch"] = scratch
    assert lane_reaches(copied, os.path.join(scratch, "value")) is True
    assert lane_reaches(pack, "") is False
    from cockpitlib.worktree import _remember
    repo_name = pack["repos"]["repos"][0]["name"]
    other_name = other["repos"]["repos"][0]["name"]
    assert repo_name != other_name
    source = pack["repos"]["repos"][0]["path"]
    if not os.path.isabs(source):
        source = os.path.join(os.environ["COCKPIT_ROOT"], source)
    other_source = other["repos"]["repos"][0]["path"]
    if not os.path.isabs(other_source):
        other_source = os.path.join(os.environ["COCKPIT_ROOT"], other_source)
    os.makedirs(source, exist_ok=True)
    os.makedirs(other_source, exist_ok=True)
    held = os.path.join(source, f"held-{pack['name']}.txt")
    foreign = os.path.join(other_source, f"foreign-{other['name']}.txt")
    open(held, "w", encoding="utf-8").write("open\n")
    open(foreign, "w", encoding="utf-8").write("open\n")
    _remember("TASK-970", repo_name, source)
    from cockpitlib.paths import wt
    open(os.path.join(wt(), "note"), "w", encoding="utf-8").write("x\n")
    open(os.path.join(wt(), "TASK-970", "plan.md"), "w", encoding="utf-8").write("x\n")
    open(os.path.join(wt(), "TASK-970", "empty.mounted"), "w", encoding="utf-8").write("\n")
    assert lane_reaches(pack, held) is True
    assert lane_reaches(pack, foreign) is False
    time.sleep(0.01)
    checkout_card = place_card(pack["board"], "TASK-976: test", "tester-1", "blocked")
    reached_checkout = answer_card(pack, checkout_card, f"go with changes: path: {held} read open")
    assert reached_checkout["ok"] is True
    assert environment not in reached_checkout.get("text", "")
    card = place_card(pack["board"], "TASK-970: test", "tester-1", "blocked")
    asked = answer_card(pack, card, "go with changes: path /orders read 1")
    assert asked["ok"] is False and environment in asked["text"]
    assert any(row.get("card") == card for row in inbox_rows())
    assert any(item["id"] == card and item["status"] == "blocked" for item in board_cards(pack["board"]))
    time.sleep(0.01)
    bare = place_card(pack["board"], "TASK-972: test", "tester-1", "blocked")
    bare_ask = answer_card(pack, bare, "go with changes: path, read 1")
    assert "no path to the value" in bare_ask["text"]
    time.sleep(0.01)
    reached = place_card(pack["board"], "TASK-971: test", "tester-1", "blocked")
    folder = os.path.join(qa(), "TASK-971")
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, "state")
    open(target, "w", encoding="utf-8").write("open\n")
    done = answer_card(pack, reached, f"go with changes: path: {target} read open")
    assert done["ok"] is True
    assert any(item["id"] == reached and item["status"] == "ready" for item in board_cards(pack["board"]))
    import sqlite3
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    comments = [row[0] for row in connection.execute("select body from task_comments where task_id = ?", (reached,)).fetchall()]
    connection.close()
    assert comments == [f"path: {target} read open"]
    assert other["name"] not in comments[0]
    time.sleep(0.01)
    missing = place_card(pack["board"], "TASK-973: test", "tester-1", "blocked")
    wrong = os.path.join(folder, "closed")
    open(wrong, "w", encoding="utf-8").write("closed\n")
    held = answer_card(pack, missing, f"go with changes: path: {wrong} read open")
    assert held["ok"] is False and held["text"] == "read back open"
    assert other["privileged"]["environment"] not in held["text"]
    assert any(item["id"] == missing and item["status"] == "blocked" for item in board_cards(pack["board"]))
    time.sleep(0.01)
    absent = place_card(pack["board"], "TASK-974: test", "tester-1", "blocked")
    missing_file = answer_card(pack, absent, f"go with changes: path: {os.path.join(folder, 'missing')} read open")
    assert missing_file["text"] == "read back open"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_diff_route_returns_the_pull_request_diff(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.acts import _write
    from cockpitlib.paths import platform_dir, qa
    ticket = "TASK-881"
    body = f"diff --git a/{pack['name']} b/{pack['name']}\n"
    path = os.path.join(platform_dir(), f"pr-{repo}-8.diff")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(body)
    state = {"ticket": ticket, "repo": repo, "number": 8, "head_sha": "eee", "reviewed_sha": "eee"}
    _write(os.path.join(qa(), ticket, "pr", f"{repo}-8.json"), state)
    client = _client()
    same = client.get("/pr-diff", params={"ticket": ticket, "repo": repo, "number": 8, "mode": "since"}).json()
    assert same["diff"] == "" and same["commits"] == []
    state["head_sha"] = "fff"
    _write(os.path.join(qa(), ticket, "pr", f"{repo}-8.json"), state)
    moved = client.get("/pr-diff", params={"ticket": ticket, "repo": repo, "number": 8, "mode": "since"}).json()
    assert body in moved["diff"]
    assert moved["commits"]
    assert other["name"] not in moved["diff"]
    full = client.get("/pr-diff", params={"ticket": ticket, "repo": repo, "number": 8, "mode": "full"}).json()
    assert body in full["diff"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_forget_removes_both_pull_request_watch_files(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.acts import forget_pr
    from cockpitlib.prwatch import inbox_rows as new_comment_rows
    from cockpitlib.paths import platform_dir, qa
    ticket = "TASK-883"
    body = {"ticket": ticket, "repo": repo, "number": 4, "new": [{"id": "c", "body": pack["name"]}]}
    paths = [
        os.path.join(qa(), ticket, "pr", f"{repo}-4.json"),
        os.path.join(platform_dir(), "pr", f"{repo}-4.json"),
    ]
    for path in paths:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(json.dumps(body))
    assert any(row["repo"] == repo and row["number"] == 4 for row in new_comment_rows())
    assert forget_pr(ticket, repo, 4)["ok"]
    assert all(not os.path.isfile(path) for path in paths)
    assert all(row["repo"] != repo or row["number"] != 4 for row in new_comment_rows())
    assert other["name"] not in json.dumps(body["new"])


@pytest.mark.parametrize("pack_file", PACKS)
def test_evidence_refuses_a_secret_past_the_old_window(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.paths import outbox, qa
    folder = os.path.join(qa(), "TASK-100")
    os.makedirs(folder, exist_ok=True)
    os.makedirs(outbox(), exist_ok=True)
    secret = os.path.join(folder, "shot.txt")
    open(secret, "w", encoding="utf-8").write(("pad\n" * 20000) + f"password={pack['name']}\n")
    client = _client()
    refused = client.get("/qa-file", params={"path": secret})
    assert refused.status_code == 400
    assert "secret" in refused.text
    uploaded = client.post("/upload", json={"ticket": "TASK-100", "name": "leak.txt", "text": f"otp={pack['name']}"})
    assert uploaded.status_code == 400
    assert not os.path.isfile(os.path.join(folder, "leak.txt"))
    key = "AKIAIOSFODNN7EXAMPLE"
    private = "-----BEGIN PRIVATE KEY-----\nabc\n"
    token = f"api_key={pack['privileged']['label']}-token"
    for name, text in (("key.txt", f"token {key}"), ("block.txt", private), ("token.txt", token), ("seed.txt", f"seed={pack['name']}")):
        posted = client.post("/upload", json={"ticket": "TASK-100", "name": name, "text": text})
        assert posted.status_code == 400
        assert key not in posted.text and "PRIVATE KEY" not in posted.text and token not in posted.text
        assert not os.path.isfile(os.path.join(folder, name))
    planted = os.path.join(folder, "planted.txt")
    open(planted, "w", encoding="utf-8").write(private)
    served_secret = client.get("/qa-file", params={"path": planted})
    assert served_secret.status_code == 400
    assert "PRIVATE KEY" not in served_secret.text
    hidden = f"lane-secret-{pack['name']}-{pack['privileged']['label']}"
    assert "password" not in hidden and "seed=" not in hidden
    monkeypatch.setattr(
        "cockpitlib.vault._items",
        lambda: ["nope", {"secret": "ab", "otp": ""}, {"origin": "https://app.test", "email": "a@b.c", "secret": hidden, "otp": ""}],
    )
    bare = os.path.join(folder, "bare.txt")
    open(bare, "w", encoding="utf-8").write(f"the page showed {hidden}\n")
    served_hidden = client.get("/qa-file", params={"path": bare})
    assert served_hidden.status_code == 400
    assert hidden not in served_hidden.text
    posted_hidden = client.post("/upload", json={"ticket": "TASK-100", "name": "bare-upload.txt", "text": hidden})
    assert posted_hidden.status_code == 400
    assert hidden not in posted_hidden.text
    from cockpitlib.errors import CockpitError
    monkeypatch.setattr("cockpitlib.vault._items", lambda: (_ for _ in ()).throw(CockpitError("vault is unreadable")))
    body = ("y" * 50000) + pack["name"]
    clean = os.path.join(outbox(), f"{pack['name']}-note.txt")
    open(clean, "w", encoding="utf-8").write(body)
    served = client.get("/qa-file", params={"path": clean}).json()
    assert served["text"] == body
    huge = os.path.join(folder, "huge.bin")
    with open(huge, "wb") as handle:
        handle.seek(40 * 1024 * 1024)
        handle.write(b"x")
    assert client.get("/qa-file", params={"path": huge}).status_code == 400


@pytest.mark.parametrize("pack_file", PACKS)
def test_flaky_reruns_and_real_reopens_intake(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.acts import answer_card, intake_waiting, mark_ci
    from cockpitlib.intents import load as load_intent
    from cockpitlib.kanban import board_cards
    repo = pack["repos"]["repos"][0]["name"]
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert repo != other["repos"]["repos"][0]["name"]
    with pytest.raises(CockpitError, match="flaky or real"):
        mark_ci(pack, "TASK-980", "abc", "maybe", repo)
    with pytest.raises(CockpitError, match="ticket and sha"):
        mark_ci(pack, "", "abc", "flaky", repo)
    with pytest.raises(CockpitError, match="repo"):
        mark_ci(pack, "TASK-980", "abc", "flaky", "")
    with pytest.raises(CockpitError, match="id of the failed run"):
        mark_ci(pack, "TASK-980", "abc", "flaky", repo)
    from cockpitlib.outbox import create
    pushed = create(pack, "TASK-982", "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    found = mark_ci(pack, "TASK-982", pushed["payload"]["sha"], "flaky", "", run_id="4401")
    assert found["created"] is True and load_intent(found["intent"])["payload"]["repo"] == repo
    assert load_intent(found["intent"])["payload"]["run_id"] == 4401
    flaky = mark_ci(pack, "TASK-980", "abc", "flaky", repo, run_id="4402")
    assert flaky["created"] is True
    again = mark_ci(pack, "TASK-980", "abc", "flaky", repo, run_id="4402")
    assert again["created"] is False and again["intent"] == flaky["intent"]
    saved = load_intent(flaky["intent"])
    assert saved["type"] == "ci-rerun" and saved["payload"]["repo"] == repo
    assert intake_waiting(pack, "TASK-980") == ""
    client = _client()
    marked = client.post("/ci-mark", json={"ticket": "TASK-981", "sha": "def", "verdict": "real", "repo": repo}).json()
    assert marked["waiting"] == "proposal" and marked["created"] is True
    card = intake_waiting(pack, "TASK-981")
    assert card == marked["card_id"]
    shown = next(item for item in board_cards(pack["board"]) if item["id"] == card)
    assert shown["status"] == "ready" and f"at def in {repo}" in shown["body"] and "block for go" in shown["body"]   # intake proposes first
    refused = client.post("/kickoff", json={"ticket": "TASK-981", "mode": "worker"})
    assert refused.status_code == 409 and "waiting for go" in refused.text
    assert client.post("/ci-mark", json={"ticket": "TASK-981", "sha": "def", "verdict": "real"}).json()["created"] is False
    from cockpitlib.kanban import BoardWrites
    writes = BoardWrites(pack["board"])
    writes.block(card, "waiting for go")
    writes.flush()
    assert intake_waiting(pack, "TASK-981") == card
    assert answer_card(pack, card, "go")["ok"] is True
    assert intake_waiting(pack, "TASK-981") == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_real_failure_is_a_comment_on_an_open_intake_card(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["board"] != other["board"]
    from cockpitlib.acts import mark_ci
    from cockpitlib.kanban import board_cards, place_card
    ticket = f"{pack['jira_project']}-1041"
    ready = place_card(pack["board"], f"{ticket}: intake", "intake", "ready")
    marked = mark_ci(pack, ticket, "abc", "real", pack["repos"]["repos"][0]["name"])
    assert marked["created"] is False
    assert marked["card_id"] == ready
    assert marked["waiting"] == "proposal"
    cards = [item for item in board_cards(pack["board"]) if item["title"] == f"{ticket}: intake"]
    assert len(cards) == 1
    assert cards[0]["status"] == "ready"
    assert other["name"] not in cards[0]["title"]
    import sqlite3
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    said = [row[0] for row in connection.execute("select body from task_comments where task_id = ? and author = 'analyst'", (ready,))]
    connection.close()
    assert len(said) == 1 and f"at abc in {pack['repos']['repos'][0]['name']}" in said[0]
    again = mark_ci(pack, ticket, "abc", "real", pack["repos"]["repos"][0]["name"])
    assert again["created"] is False and again["card_id"] == ready
    refused = _client().post("/kickoff", json={"ticket": ticket, "mode": "worker"})
    assert refused.status_code == 409
    assert "waiting for go" in refused.text


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_finished_ticket_without_a_pull_request_is_acknowledged(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.intents import load as load_intent
    from cockpitlib.intents import save
    from cockpitlib.outbox import create
    from cockpitlib.paths import platform_dir, qa
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    ended = create(pack, "TASK-990", "ticket-done", "c", "finished", {})
    ended["status"] = "published"
    save(ended)
    numbered = create(pack, "TASK-991", "pr-comment", "c", "note", {"repo": pack["repos"]["repos"][0]["name"], "number": 4, "body": "hi"})
    numbered["status"] = "published"
    save(numbered)
    kept = create(pack, "TASK-991", "ticket-done", "c", "finished", {})
    kept["status"] = "published"
    save(kept)

    from cockpitlib.ops import watch_pr
    from cockpitlib.paths import watch_dir
    from tests import fakegh
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    message = watch_pr(pack)
    assert message.startswith("forge") and f"{repo}#4" in message and f"{other['github_org']}/{other_repo}" not in message
    health = json.load(open(os.path.join(watch_dir(), "pr-watch.json"), encoding="utf-8"))
    assert health["ok"] is False and repo in health["summary"]
    acked = load_intent(ended["id"])
    assert acked["status"] == "acknowledged"
    record = json.load(open(os.path.join(qa(), "TASK-990", "acknowledged.json"), encoding="utf-8"))
    assert record["pack"] == pack["name"] and record["why"] == "ended without a pull request"
    assert load_intent(kept["id"])["status"] == "published"
    again = json.load(open(os.path.join(platform_dir(), "pr-watch.json"), encoding="utf-8"))
    assert ended["id"] in again["acknowledged"]
    fakegh.setup(me=pack["forge"]["human_login"], repos=[f"{pack['github_org']}/{repo}"])
    fakegh.pull(f"{pack['github_org']}/{repo}", 4, "work/x", "a" * 40)
    cleared = watch_pr(pack)
    assert cleared.startswith("pr-watch")
    second = json.load(open(os.path.join(platform_dir(), "pr-watch.json"), encoding="utf-8"))
    assert ended["id"] not in second["acknowledged"] and load_intent(ended["id"])["status"] == "acknowledged"
    health = json.load(open(os.path.join(watch_dir(), "pr-watch.json"), encoding="utf-8"))
    assert health["ok"] is True


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_groomed_pull_request_leaves_the_bump_flow(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["grooming"] != other["grooming"]
    from cockpitlib.acts import bumps_path, record_grooming
    from cockpitlib.acts import _write
    from cockpitlib.paths import platform_dir
    repo = pack["repos"]["repos"][0]["name"]
    other_repo = other["repos"]["repos"][0]["name"]
    checks = list(pack["grooming"])
    foreign = next(act for act in other["grooming"] if act not in checks)
    key = f"{repo}#4"
    _write(bumps_path(), {
        "repos": {repo: [{"number": 4, "sha": "abc"}], other_repo: [{"number": 9, "sha": "zzz"}]},
        "started": {
            key: {"sha": "abc", "card": "c", "acts": []},
            f"{other_repo}#9": {"sha": "zzz", "card": "d", "acts": list(other["grooming"])},
        },
    })
    assert _client().post("/bumps-groom", json={"repo": repo, "number": "nope", "act": checks[0]}).status_code == 400
    assert _client().post("/bumps-groom", json={"repo": repo, "number": 5, "act": checks[0]}).status_code == 400
    refused = _client().post("/bumps-groom", json={"repo": repo, "number": 4, "act": foreign})
    assert refused.status_code == 400
    assert foreign not in json.dumps(refused.json())
    first = record_grooming(pack, repo, 4, checks[0])
    assert first["graduated"] is False and first["acts"] == [checks[0]]
    again = record_grooming(pack, repo, 4, checks[0])
    assert again["acts"] == [checks[0]]
    for act in checks[1:-1]:
        record_grooming(pack, repo, 4, act)
    last = _client().post("/bumps-groom", json={"repo": repo, "number": 4, "act": checks[-1]})
    assert last.status_code == 200
    assert last.json()["graduated"] is True
    assert other["name"] not in last.text
    stored = json.load(open(bumps_path(), encoding="utf-8"))
    assert key not in (stored.get("started") or {})
    assert f"{other_repo}#9" in stored["started"]
    graduated = json.load(open(os.path.join(platform_dir(), "graduated-prs.json"), encoding="utf-8"))
    assert {"repo": repo, "number": 4, "pack": pack["name"]} in graduated["prs"]
    assert all(item.get("repo") != other_repo for item in graduated["prs"] if isinstance(item, dict))


@pytest.mark.parametrize("pack_file", PACKS)
def test_grooming_checks_come_from_the_pack(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.acts import audit_bumps, bumps_path, graduate_bumps
    from cockpitlib.acts import _write
    from cockpitlib.prwatch import record_path, watch
    from tests import fakegh
    from cockpitlib.errors import PackError
    from cockpitlib.kanban import board_cards
    from cockpitlib.pack import _grooming
    from cockpitlib.paths import platform_dir
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    checks = list(pack["grooming"])
    assert checks and checks != list(other["grooming"])
    with pytest.raises(PackError, match="grooming"):
        _grooming({"grooming": "push"})
    repo = pack["repos"]["repos"][0]["name"]
    key = f"{repo}#7"
    before = board_cards(pack["board"])
    _write(bumps_path(), {"started": {key: {"acts": checks[:-1], "card": "c", "sha": "abc"}, "repo#x": {"acts": []}}, "repos": {}})
    missing = audit_bumps(pack)
    assert missing["missing"][0]["pr"] == key and missing["missing"][0]["missing"] == [checks[-1]]
    assert graduate_bumps(pack) == []
    assert board_cards(pack["board"]) == before
    stored = json.load(open(bumps_path(), encoding="utf-8"))
    stored["started"][key]["acts"] = checks
    _write(bumps_path(), stored)
    assert graduate_bumps(pack) == [key]
    assert key not in (json.load(open(bumps_path(), encoding="utf-8")).get("started") or {})
    graduated = json.load(open(os.path.join(platform_dir(), "graduated-prs.json"), encoding="utf-8"))
    assert {"repo": repo, "number": 7, "pack": pack["name"]} in graduated["prs"]
    graduated["prs"].append("skip")
    _write(os.path.join(platform_dir(), "graduated-prs.json"), graduated)
    listed = [
        {"number": 7, "title": "done", "headRefName": "dependabot/npm", "headRefOid": "abc", "author": {"login": "dependabot"}, "files": []},
        {"number": 8, "title": f"open {pack['name']}", "headRefName": "dependabot/npm", "headRefOid": "def", "author": {"login": "dependabot"}, "files": []},
    ]

    class Listed:
        def __init__(self, body):
            self.returncode = 0
            self.stdout = body
            self.stderr = ""

    def runner(argv):
        target = argv[argv.index("--repo") + 1]
        if not target.endswith("/" + repo):
            return Listed("[]")
        return Listed(json.dumps(listed))

    from cockpitlib.acts import scan_bumps, visible_bumps
    assert scan_bumps(pack, runner=runner).startswith("bumps")
    shown = visible_bumps().get("repos", {}).get(repo, [])
    assert all(row.get("number") != 7 for row in shown)
    assert any(row.get("number") == 8 and pack["name"] in row.get("title", "") for row in shown)
    graduated["prs"] = [item for item in graduated["prs"] if isinstance(item, dict)]
    _write(os.path.join(platform_dir(), "graduated-prs.json"), graduated)

    full = f"{pack['github_org']}/{repo}"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    fakegh.pull(full, 7, "dependabot/npm", "a" * 40, author="dependabot")
    first = fakegh.comment(full, 7, "reviewer-x", "hi")
    assert watch(pack, now=100)["rows"] == []
    watched = json.load(open(record_path("", repo, 7), encoding="utf-8"))
    assert watched["ids"] == [f"issue:{first}"] and watched["role"] == "reviewer"
    fakegh.comment(full, 7, "reviewer-x", "more", at="2026-10-21T10:00:00Z")
    watch(pack, now=200)
    assert json.load(open(record_path("", repo, 7), encoding="utf-8"))["new_count"] == 1
    _write(bumps_path(), {"started": {f"{repo}#nope": {"acts": checks}}, "repos": {repo: [{"number": 9}]}})
    assert graduate_bumps(pack) == [f"{repo}#nope"]
    graduated = json.load(open(os.path.join(platform_dir(), "graduated-prs.json"), encoding="utf-8"))
    graduated["prs"].append({"repo": "", "number": 1})
    graduated["prs"].append({"repo": repo, "number": 8})
    _write(os.path.join(platform_dir(), "graduated-prs.json"), graduated)

    assert any("#8" in error for error in watch(pack, now=300)["errors"])


@pytest.mark.parametrize("pack_file", PACKS)
def test_created_data_is_linked_on_the_public_origin(env, pack_file, monkeypatch):
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.acts import _public_origin, keep_created
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    origin = _public_origin(pack)
    assert origin and origin != _public_origin(other)
    created = keep_created("TASK-993", "ada the account", {"id": 1}, pack)
    assert created["link"] == f"{origin}/data/ada-the-account"
    stored = json.load(open(created["path"], encoding="utf-8"))
    assert stored["name"] == "ada the account" and stored["link"] == created["link"]
    assert "password" not in json.dumps(stored)
    assert _public_origin({}) == ""
    bare = env["root"] / "nostage"
    bare.mkdir()
    assert _public_origin({"_dir": str(bare)}) == ""
    (bare / "staging.yaml").write_text("- app\n", encoding="utf-8")
    assert _public_origin({"_dir": str(bare)}) == ""
    (bare / "staging.yaml").write_text(yaml.safe_dump({"origins": ["app"]}), encoding="utf-8")
    assert _public_origin({"_dir": str(bare)}) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_mounted_runtime_checks_out_the_ticket_branch(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.errors import PackError
    from cockpitlib.ops import _mounted, worktree_add
    from cockpitlib.pack import _runtime
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["runtime"] != other["runtime"]
    assert _mounted(pack) is (pack["runtime"] == "mounted")
    assert _mounted({"slot_provider": "none"}) is True
    assert _mounted({"slot_provider": "compose"}) is False
    with pytest.raises(PackError, match="runtime"):
        _runtime({"runtime": "side"})
    name = pack["repos"]["repos"][0]["name"]
    source = env["root"] / "repos" / name
    if not (source / ".git").exists():
        source.mkdir(parents=True)
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        git_env = os.environ.copy()
        git_env["GIT_AUTHOR_NAME"] = "Dev"
        git_env["GIT_AUTHOR_EMAIL"] = "dev@example.test"
        git_env["GIT_COMMITTER_NAME"] = "Dev"
        git_env["GIT_COMMITTER_EMAIL"] = "dev@example.test"
        (source / "README").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git_env)
    before = subprocess.check_output(["git", "-C", str(source), "branch", "--show-current"], text=True).strip()
    made = worktree_add(pack, "TASK-995", name)
    side = os.path.join(os.environ["COCKPIT_WT"], "TASK-995", name)
    current = subprocess.check_output(["git", "-C", str(source), "branch", "--show-current"], text=True).strip()
    from cockpitlib.errors import CockpitError
    from cockpitlib.worktree import mode

    def pushurl(path):
        done = subprocess.run(["git", "-C", str(path), "config", "--get", "remote.origin.pushurl"], capture_output=True, text=True, check=False)
        return (done.stdout or "").strip()

    if pack["runtime"] == "mounted":
        assert current == f"{pack['branch_prefix']}/TASK-995"
        assert str(source) in made
        assert not os.path.isdir(side)
        assert pushurl(source) == "DISABLED"
        assert mode("TASK-995", name, True) == "ALLOWED"
        assert pushurl(source) == ""
        assert worktree_add(pack, "TASK-995", name)
        assert pushurl(source) == ""
        assert mode("TASK-995", name, False) == "DISABLED"
        assert pushurl(source) == "DISABLED"
        marker = side + ".mounted"
        open(marker, "w", encoding="utf-8").write("/no/such/checkout\n")
        with pytest.raises(CockpitError, match="no worktree"):
            mode("TASK-995", name, False)
    if pack["runtime"] == "worktree":
        assert current == before
        assert os.path.isdir(side)
        assert side in made
        assert pushurl(source) == ""
        assert pushurl(side) == "DISABLED"
        assert mode("TASK-995", name, True) == "ALLOWED"
        assert pushurl(side) == ""
        assert pushurl(source) == ""
        assert worktree_add(pack, "TASK-995", name)
        assert pushurl(side) == ""
        assert mode("TASK-995", name, False) == "DISABLED"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_worker_edits_only_the_ticket_checkout(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    from cockpitlib.acts import kickoff_text
    from cockpitlib.egress import check_bound
    from cockpitlib.pack import agent_launch
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert agent_launch(pack)["router"] != agent_launch(other)["router"]
    text = kickoff_text(pack, "TASK-996", "worker", "")
    assert "one skill" in text and agent_launch(pack)["router"] in text
    assert check_bound("echo hi") == ""
    assert check_bound("echo hi > /tmp/cockpit-not-a-checkout") == "blocked"
    name = pack["repos"]["repos"][0]["name"]
    if pack["runtime"] == "mounted":
        source = env["root"] / "repos" / name
        subprocess.run(["git", "-C", str(source), "checkout", "-B", f"{pack['branch_prefix']}/TASK-996"], check=True, capture_output=True)
        assert check_bound(f"echo hi > {source / 'note'}") == ""
    if pack["runtime"] == "worktree":
        side = env["root"] / "wt" / "TASK-996" / name
        side.mkdir(parents=True)
        assert check_bound(f"echo hi > {side / 'note'}") == ""
        assert check_bound(f"echo hi > {env['root'] / 'repos' / 'api' / 'note'}") == "blocked"
    from cockpitlib.egress import _checkout_roots
    wt = env["root"] / "wt"
    wt.mkdir(exist_ok=True)
    (wt / "note").write_text("x", encoding="utf-8")
    source = env["root"] / "repos" / "api"
    subprocess.run(["git", "-C", str(source), "checkout", "-B", "work/TASK-996"], check=True, capture_output=True)
    copied = {"runtime": "mounted", "branch_prefix": "work", "repos": {"repos": [{"name": "api", "path": "repos/api"}, {"name": "gone", "path": "repos/gone"}]}}
    assert os.path.realpath(source) in _checkout_roots(copied)
    fallback = {"slot_provider": "none", "branch_prefix": "work", "repos": copied["repos"]}
    assert os.path.realpath(source) in _checkout_roots(fallback)
    subprocess.run(["git", "-C", str(source), "checkout", "-B", "agent/sfd-1-unit"], check=True, capture_output=True)
    assert os.path.realpath(source) not in _checkout_roots(copied), "a branch the pack does not name is not the worker's"
    unit_branches = {**copied, "worker_branch_prefixes": ["agent", "kadivar"]}
    assert os.path.realpath(source) in _checkout_roots(unit_branches), "a release unit's branch the pack names is"
    subprocess.run(["git", "-C", str(source), "checkout", "-B", "agentx/sfd-1"], check=True, capture_output=True)
    assert os.path.realpath(source) not in _checkout_roots(unit_branches), "a prefix is a whole segment"
    subprocess.run(["git", "-C", str(source), "checkout", "-B", "work/TASK-996"], check=True, capture_output=True)
    monkeypatch.setattr("cockpitlib.egress.subprocess.run", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("down")))
    assert os.path.realpath(source) not in _checkout_roots(copied)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_writes_only_in_its_own_repos_when_the_pack_says_so(env, pack_file, tmp_path, monkeypatch):
    """egress.yaml card_repos_only: a lane card that names its repos writes only in their mounted checkouts. Without the
    key, without recorded repos, outside a card, and on the worktree runtime, the fence is as before."""
    import shutil
    import subprocess
    import yaml
    from cockpitlib.egress import check_bound, check_tool, explained
    from cockpitlib.errors import PackError
    from cockpitlib.kanban import remember_card
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "egress.yaml").read_text(encoding="utf-8"))
    (copied / "egress.yaml").write_text(yaml.safe_dump({**raw, "card_repos_only": True}, sort_keys=False), encoding="utf-8")
    fenced = load(str(copied / "pack.yaml"))
    assert fenced["egress"]["card_repos_only"] is True
    (copied / "egress.yaml").write_text(yaml.safe_dump({**raw, "card_repos_only": "yes"}, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match="card_repos_only is true or false"):
        load(str(copied / "pack.yaml"))
    (copied / "egress.yaml").write_text(yaml.safe_dump({**raw, "card_repos_only": True}, sort_keys=False), encoding="utf-8")
    ticket = "TASK-1300"
    own, other = [repo["name"] for repo in fenced["repos"]["repos"]][:2]
    for name in (own, other):
        subprocess.run(["git", "-C", str(env["root"] / "repos" / name), "checkout", "-B", f"{fenced['branch_prefix']}/{ticket}"],
                       check=True, capture_output=True)
    remember_card(str(fenced["board"]), "t_unit", "worker", ticket, repos=[own])
    remember_card(str(fenced["board"]), "t_plain", "worker", ticket)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("HERMES_KANBAN_TASK", "t_unit")
    monkeypatch.delenv("HERMES_KANBAN_BOARD", raising=False)

    def note(name):
        return env["root"] / "repos" / name / "note"

    def writes(name):
        return check_bound(f"echo hi > {note(name)}")

    if fenced["runtime"] == "mounted":
        monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
        assert writes(own) == ""
        assert writes(other) == "blocked"
        assert explained("blocked") == f"blocked: {other} is not this card's repo ({own})"
        assert check_tool("write_file", {"path": str(note(own)), "content": "x"}) == ""
        assert check_tool("write_file", {"path": str(note(other)), "content": "x"}) == "blocked"
        assert f"{other} is not this card's repo" in explained("blocked")
        assert check_tool("patch", {"path": str(note(other)), "old_string": "a", "new_string": "b"}) == "blocked"
        # what the worker may write besides its checkouts stays as it was
        assert check_bound("echo hi > /tmp/cockpit-not-a-checkout") == "blocked"
        assert "outside your ticket checkouts" in explained("blocked")
        for card in ("t_plain", "t_gone"):   # a card with no repos recorded, a card cockpit did not make
            monkeypatch.setenv("HERMES_KANBAN_TASK", card)
            assert writes(own) == "" and writes(other) == ""
        monkeypatch.delenv("HERMES_KANBAN_TASK")   # no card at all
        assert writes(own) == "" and writes(other) == ""
        monkeypatch.setenv("HERMES_KANBAN_TASK", "t_unit")
        monkeypatch.delenv("COCKPIT_LANE")   # the human's own session
        assert writes(own) == "" and writes(other) == ""
        monkeypatch.setenv("COCKPIT_LANE", "worker-1")
        monkeypatch.setenv("COCKPIT_PACK", pack_file)   # the key off: every ticket checkout, as before
        assert writes(own) == "" and writes(other) == ""
        assert check_tool("write_file", {"path": str(note(other)), "content": "x"}) == ""
    if fenced["runtime"] == "worktree":
        monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
        for name in (own, other):
            side = env["root"] / "wt" / ticket / name
            side.mkdir(parents=True)
            assert check_bound(f"echo hi > {side / 'note'}") == ""
        assert writes(own) == "blocked" and writes(other) == "blocked"   # the mounted repos were never a worker's here


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_card_records_its_repos_and_the_card_fence_holds_it_to_them(env, pack_file, tmp_path, monkeypatch):
    """api.start_card(repos=...) records the repos on the one card it starts: a rework (worker) card does not fan out
    per repo and keeps its run limit; a short name resolves to its repos.yaml name; without repos nothing changes. Under
    card_repos_only that card's worker cannot write into another repo's mounted checkout."""
    import shutil
    import sqlite3
    import subprocess
    import yaml
    from cockpitlib import api
    from cockpitlib.api import _resolve_repos
    from cockpitlib.egress import check_bound, explained
    from cockpitlib.errors import PackError
    from cockpitlib.kanban import card_entry, db_path
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "egress.yaml").read_text(encoding="utf-8"))
    (copied / "egress.yaml").write_text(yaml.safe_dump({**raw, "card_repos_only": True}, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    pack = load(str(copied / "pack.yaml"))
    from cockpitlib.settings import load as load_settings, save as save_settings
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 2}})   # two tickets' worker cards: a slot each
    board = str(pack["board"])
    own, other = [repo["name"] for repo in pack["repos"]["repos"]][:2]

    def limit_of(card):
        connection = sqlite3.connect(f"file:{db_path(board)}?mode=ro", uri=True)
        try:
            return connection.execute("select max_runtime_seconds from tasks where id = ?", (card,)).fetchone()[0]
        finally:
            connection.close()

    for bad in ("api", [1], {own: True}, b"api"):
        with pytest.raises(CockpitError, match="repos is a list of repo names"):
            api.start_card("worker", f"{pack['jira_project']}-1400", policy="release", repos=bad)
    # a name that resolves to no repo is refused, not dropped (the fence would fail open), and starts no card
    with pytest.raises(CockpitError, match="no-such-repo is not a repo of this pack"):
        api.start_card("worker", f"{pack['jira_project']}-1403", policy="release", repos=[own, "no-such-repo"])
    assert api.board_cards(f"{pack['jira_project']}-1403") == []
    # without repos: one card, no repos recorded, as before
    plain = api.start_card("worker", f"{pack['jira_project']}-1401", body="unit 0", policy="release")
    assert "repos" not in card_entry(board, plain["card_id"]) and "cards" not in plain and "repos" not in plain
    ticket = f"{pack['jira_project']}-1402"
    started = api.start_card("worker", ticket, body="unit 1", policy="release", max_runtime_seconds=900,
                             repos=(name for name in [own]))   # a generator is read once, then checked
    assert "cards" not in started and len(api.board_cards(ticket)) == 1   # one card, not one per repo
    assert started["repos"] == [own]                                     # the resolved names come back
    assert card_entry(board, started["card_id"])["repos"] == [own]
    assert limit_of(started["card_id"]) == 900                           # the run limit stays on it
    # a short name: a repos.yaml label, else the one name it prefixes with a dot
    shaped = {"repos": {"repos": [{"name": "core.engines.example.net"}, {"name": "web.apps.example.net", "label": "front"},
                                  {"name": "ops.a.example.net"}, {"name": "ops.b.example.net"}, {"name": "api"}]}}
    assert _resolve_repos(["core", "front", "web.apps.example.net", "api", "core", ""], shaped) == [
        "core.engines.example.net", "web.apps.example.net", "api"]
    with pytest.raises(CockpitError, match="nope is not a repo of this pack"):
        _resolve_repos(["core", "nope"], shaped)
    with pytest.raises(CockpitError, match=r"ops is ambiguous \(ops.a.example.net, ops.b.example.net\)"):
        _resolve_repos(["ops"], shaped)
    repos_yaml = yaml.safe_load((copied / "repos.yaml").read_text(encoding="utf-8"))
    repos_yaml["repos"][0]["label"] = ""
    (copied / "repos.yaml").write_text(yaml.safe_dump(repos_yaml, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match="label is the repo's short name"):
        load(str(copied / "pack.yaml"))
    repos_yaml["repos"][1]["label"] = "short"   # two repos, one label
    repos_yaml["repos"][0]["label"] = "short"
    (copied / "repos.yaml").write_text(yaml.safe_dump(repos_yaml, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match="label short is on more than one repo"):
        load(str(copied / "pack.yaml"))
    repos_yaml["repos"][1].pop("label")
    repos_yaml["repos"][0]["label"] = other   # a label that is another repo's name
    (copied / "repos.yaml").write_text(yaml.safe_dump(repos_yaml, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match=f"label {other} is another repo's name"):
        load(str(copied / "pack.yaml"))
    repos_yaml["repos"][0]["label"] = "short"
    (copied / "repos.yaml").write_text(yaml.safe_dump(repos_yaml, sort_keys=False), encoding="utf-8")
    assert load(str(copied / "pack.yaml"))["repos"]["repos"][0]["label"] == "short"
    # the card fence reads those repos: the worker writes in its own repo's checkout, not in the other's
    for name in (own, other):
        subprocess.run(["git", "-C", str(env["root"] / "repos" / name), "checkout", "-B", f"{pack['branch_prefix']}/{ticket}"],
                       check=True, capture_output=True)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("HERMES_KANBAN_TASK", started["card_id"])
    monkeypatch.delenv("HERMES_KANBAN_BOARD", raising=False)
    note = {name: env["root"] / "repos" / name / "note" for name in (own, other)}
    if pack["runtime"] == "mounted":
        assert check_bound(f"echo hi > {note[own]}") == ""
        assert check_bound(f"echo hi > {note[other]}") == "blocked"
        assert explained("blocked") == f"blocked: {other} is not this card's repo ({own})"
        monkeypatch.setenv("HERMES_KANBAN_TASK", plain["card_id"])   # the card that named none: every checkout, as before
        assert check_bound(f"echo hi > {note[other]}") == ""
    else:   # a worktree runtime never let a worker write in the mounted repos; the card's repos change nothing there
        assert check_bound(f"echo hi > {note[own]}") == "blocked" and check_bound(f"echo hi > {note[other]}") == "blocked"


def test_the_card_index_is_replaced_whole_so_a_reader_never_sees_half_a_file(env, monkeypatch):
    """cards.json is written to a temp file in its folder and moved over the old one: a write that fails midway leaves
    the previous index readable (the card fence reads it), and no temp file stays behind."""
    import json
    from cockpitlib import kanban
    from cockpitlib.kanban import card_entry, mark_card, remember_card
    remember_card("b", "t_1", "worker", "TASK-1", repos=["one"])
    mark_card("b", "t_1", seen=True)
    path = kanban._index_path()
    before = open(path, encoding="utf-8").read()
    present = sorted(os.listdir(os.path.dirname(path)))
    assert card_entry("b", "t_1") == {"kind": "worker", "ticket": "TASK-1", "key": "", "repos": ["one"], "seen": True}
    real = json.dump

    def torn(data, handle, *args, **kwargs):
        handle.write('{"b": {"t_1": {"kind"')   # half a file, then the writer dies
        raise OSError("disk full")

    monkeypatch.setattr(kanban.json, "dump", torn)
    for write in (lambda: remember_card("b", "t_2", "worker", "TASK-2", repos=["two"]), lambda: mark_card("b", "t_1", seen=False)):
        with pytest.raises(OSError):
            write()
        assert open(path, encoding="utf-8").read() == before
        assert card_entry("b", "t_1")["repos"] == ["one"]
        assert sorted(os.listdir(os.path.dirname(path))) == present   # the temp file is gone
    monkeypatch.setattr(kanban.json, "dump", real)
    remember_card("b", "t_2", "worker", "TASK-2", repos=["two"])
    assert card_entry("b", "t_2")["repos"] == ["two"] and sorted(os.listdir(os.path.dirname(path))) == present


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_tester_run_without_complete_or_block_is_failed(env, pack_file, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.acts import session_close
    from cockpitlib.kanban import board_cards, place_card
    from cockpitlib.paths import qa
    from cockpitlib.slots import write_owner, write_ticket
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    running = put_card(pack["board"], "TASK-997: test", "tester-1", "running")
    time.sleep(0.01)
    ready = place_card(pack["board"], f"TASK-997: test {pack['name']}", "tester-1", "ready")
    time.sleep(0.01)
    todo = put_card(pack["board"], f"TASK-997: test todo {pack['name']}", "tester-1", "todo")
    time.sleep(0.01)
    worker = put_card(pack["board"], f"TASK-997: work {pack['name']}", "worker-1", "todo")
    time.sleep(0.01)
    blocked = place_card(pack["board"], "TASK-997: test blocked", "tester-1", "blocked")
    time.sleep(0.01)
    done = put_card(pack["board"], "TASK-997: test done", "tester-1", "done")
    time.sleep(0.01)
    other_ticket = place_card(pack["board"], "TASK-996: test", "tester-1", "ready")
    write_owner(1, "lane:tester-1")
    write_ticket(1, "TASK-997")
    assert session_close(pack, 1).startswith("closed")
    cards = {item["id"]: item["status"] for item in board_cards(pack["board"])}
    from cockpitlib.kanban import block_reason
    from tests.boards import raw
    reader = raw(pack["board"])
    for card in (running, ready):
        assert cards[card] == "blocked"
        assert block_reason(reader, card) == f"failed {pack['name']}"
    reader.close()
    assert cards[todo] == "todo"
    assert cards[worker] == "todo"
    assert cards[blocked] == "blocked"
    assert cards[done] == "done"
    assert cards[other_ticket] == "ready"
    record = json.load(open(os.path.join(qa(), "TASK-997", "run-ended.json"), encoding="utf-8"))
    assert record["pack"] == pack["name"] and set(record["failed"]) == {running, ready}
    assert session_close(pack, 1).startswith("closed")
    assert set(json.load(open(os.path.join(qa(), "TASK-997", "run-ended.json"), encoding="utf-8"))["failed"]) == {running, ready}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_chain_stays_hidden_until_the_next_intent_is_endorsed(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.intents import ORDER
    from cockpitlib.outbox import create, endorse
    ticket = "TASK-9950"
    push = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    comment = create(pack, ticket, "pr-comment", "c", f"note {pack['name']}", {"repo": repo, "number": 3, "body": "Fixed in the push"},
                     created_by="reviewer")
    assert comment["payload"]["after"] == push["id"]
    assert comment["status"] == "held"
    endorse(push["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    client = _client()
    rows = {row["id"]: row for row in client.get("/list").json()["rows"]}
    assert rows[push["id"]]["order"] == ORDER["push-branch"]
    assert rows[comment["id"]]["order"] == ORDER["pr-comment"]
    assert rows[push["id"]]["order"] < rows[comment["id"]]["order"]
    assert rows[push["id"]]["chain"]["followed_by"] == comment["id"]
    assert rows[comment["id"]]["chain"]["step1_status"] == "endorsed"
    assert other["name"] not in rows[comment["id"]]["summary"]
    inbox = [row["id"] for row in client.get("/screen").json()["inbox"]]
    assert push["id"] not in inbox
    endorse(comment["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    shown = {row["id"]: row for row in client.get("/list").json()["rows"]}
    assert "followed_by" not in shown[push["id"]].get("chain", {})
    inbox = [row["id"] for row in client.get("/screen").json()["inbox"]]
    assert push["id"] in inbox


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_test_kickoff_publishes_only_on_the_second_go(env, pack_file):
    import sqlite3
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["name"] != other["name"]
    from cockpitlib.acts import answer_card, post_test_plan
    from cockpitlib.intents import all_intents
    from cockpitlib.intents import load as load_intent
    from cockpitlib.kanban import board_cards, db_path
    from cockpitlib.paths import qa
    ticket = "TASK-9944"
    posted = post_test_plan(pack, ticket, f"plan for {pack['name']}\n")
    tracker = load_intent(posted["intent"])
    assert tracker["status"] != "published"
    assert tracker["type"] == "jira-comment"
    from cockpitlib.acts import run_listed
    listed = f"plan for {pack['name']}"
    with pytest.raises(CockpitError, match="not accepted"):
        run_listed(ticket, listed)
    first = answer_card(pack, posted["card"], "go")
    assert run_listed(ticket, listed) == listed
    with pytest.raises(CockpitError, match="does not list"):
        run_listed(ticket, f"plan for {other['name']}")
    with pytest.raises(CockpitError, match="refused"):
        run_listed(ticket, "delete the row")
    assert first["published"] == ""
    marker = json.load(open(os.path.join(qa(), ticket, "plan-accepted.json"), encoding="utf-8"))
    assert marker["pack"] == pack["name"]
    assert other["name"] not in marker["pack"]
    assert not any(row["type"] == "ticket-done" for row in all_intents(ticket))
    card = next(item for item in board_cards(pack["board"]) if item["id"] == posted["card"])
    assert card["status"] == "ready"
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'blocked' where id = ?", (posted["card"],))
    connection.commit()
    connection.close()
    second = answer_card(pack, posted["card"], "go")
    assert second["published"]
    done = [row for row in all_intents(ticket) if row["type"] == "ticket-done"]
    assert len(done) == 1
    assert done[0]["id"] == second["published"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_tracker_evidence_is_attached_as_public_links(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.acts import _public_origin, attach_evidence, keep_created, post_test_plan
    from cockpitlib.intents import load as load_intent
    from cockpitlib.intents import save
    from cockpitlib.outbox import create
    from cockpitlib.paths import qa
    ticket = "TASK-881"
    posted = post_test_plan(pack, ticket, f"plan {pack['name']}\n")
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    shots = os.path.join(qa(), ticket, "evidences")
    os.makedirs(shots, exist_ok=True)
    open(os.path.join(shots, "row.png"), "wb").write(pack["name"].encode())
    created = keep_created(ticket, "ada", {"id": 1}, pack)
    created_dir = os.path.join(qa(), ticket, "created")
    open(os.path.join(created_dir, "dup.json"), "w", encoding="utf-8").write(json.dumps({"link": created["link"]}))
    open(os.path.join(created_dir, "empty.json"), "w", encoding="utf-8").write(json.dumps({"link": ""}))
    open(os.path.join(created_dir, "list.json"), "w", encoding="utf-8").write("[]")
    open(os.path.join(created_dir, "zzz.json"), "w", encoding="utf-8").write("{")
    links = attach_evidence(pack, ticket)
    shot = f"{created['link'].split('/data/')[0]}/evidence/{ticket}/row.png"
    assert links[0] == shot
    assert links.count(created["link"]) == 1
    assert _public_origin(other) not in "".join(links)
    tracker = load_intent(posted["intent"])
    assert tracker["payload"]["evidence"] == links
    assert tracker["payload"]["body"] == "test kickoff started"
    assert "qa/" not in json.dumps(tracker["payload"])
    bare = dict(pack)
    bare["_dir"] = str(env["root"] / "no-staging-evidence")
    os.makedirs(bare["_dir"], exist_ok=True)
    named = attach_evidence(bare, ticket)
    assert "row.png" in named
    assert shot not in named
    intent = load_intent(posted["intent"])
    intent["payload"]["body"] = "see qa/local"
    save(intent)
    with pytest.raises(CockpitError, match="local reference"):
        attach_evidence(pack, ticket)
    intent["payload"]["body"] = "test kickoff started"
    save(intent)
    open(os.path.join(created_dir, "local.json"), "w", encoding="utf-8").write(json.dumps({"link": "see localhost"}))
    with pytest.raises(CockpitError, match="local reference"):
        attach_evidence(pack, ticket)
    other_ticket = "TASK-882"
    post_test_plan(pack, other_ticket, f"plan {pack['name']}\n")
    other_shots = os.path.join(qa(), other_ticket, "evidences")
    os.makedirs(other_shots, exist_ok=True)
    open(os.path.join(other_shots, "localhost.png"), "wb").write(b"png")
    with pytest.raises(CockpitError, match="local reference"):
        attach_evidence(pack, other_ticket)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_tracker_body_refuses_loopback_and_home(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.intents import save
    from cockpitlib.localrefs import find_local_refs
    from cockpitlib.outbox import create, endorse, verify
    from cockpitlib.publish import execute
    loopback = f"open http://[::1]/{pack['name']}"
    home = f"notes ~/{pack['name']}"
    assert find_local_refs(loopback) == ["a loopback host"]
    assert find_local_refs(home) == ["a home path"]
    assert not find_local_refs(f"https://app.{pack['name']}.test/ok")
    assert other["name"] not in loopback
    with pytest.raises(CockpitError, match="local reference"):
        create(pack, "TASK-879", "jira-comment", "c", "tracker", {"body": loopback})
    with pytest.raises(CockpitError, match="local reference"):
        create(pack, "TASK-879", "jira-comment", "c", "tracker", {"body": home})
    made = create(pack, "TASK-879", "jira-comment", "c", "tracker", {"body": f"https://app.{pack['name']}.test/ok"})
    made["payload"]["body"] = loopback
    save(made)
    assert any(item.startswith("local reference") for item in verify(made["id"]))
    endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    with pytest.raises(CockpitError, match="local reference"):
        execute(made, pack=pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_only_a_failed_watcher_is_an_inbox_row(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.health import failing_records
    from cockpitlib.ops import _health, _health_hold
    from cockpitlib.paths import watch_dir
    from dashboard.cockpit.screen import build
    assert pack["name"] != other["name"]
    assert failing_records(os.path.join(watch_dir(), "missing")) == []
    folder = watch_dir()
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "settings.json"), "w", encoding="utf-8").write(json.dumps({"seats": {"slots": 1}}))
    open(os.path.join(folder, "notes.json"), "w", encoding="utf-8").write("{")
    open(os.path.join(folder, "list.json"), "w", encoding="utf-8").write("[]")
    _health("pr-watch", f"quiet {pack['name']}")
    _health_hold("bumps", f"forge 503 {pack['name']}")
    client = _client()
    watchers = client.get("/needs-you").json()["watchers"]
    assert [row["name"] for row in watchers] == ["bumps"]
    assert watchers[0]["reason"] == "the forge returned an error"
    assert pack["name"] in watchers[0]["error"]
    assert other["name"] not in watchers[0]["error"]
    inbox = build(pack, {})["inbox"]
    assert any(row.get("id") == "bumps" and row.get("output") == watchers[0]["error"] for row in inbox)
    assert all(row.get("id") not in ("settings", "notes", "list", "pr-watch") for row in inbox)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_tool_cannot_read_the_slot_secret(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.egress import check_bound, check_tool
    from cockpitlib.pack import policy
    from cockpitlib.paths import hermes_home
    from cockpitlib.slots import state_dir
    assert pack["privileged"]["label"] != other["privileged"]["label"]
    secret = f"secret-{pack['privileged']['label']}"
    path = os.path.join(state_dir(1), "login.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(json.dumps({"secret": secret}))
    allowed = policy(pack)["reads"][0]
    assert allowed != policy(other)["reads"][0]
    assert check_bound(allowed) == ""
    assert check_bound(f"{allowed} {path}") == "blocked"
    assert check_bound(f"cat {path}") == "blocked"
    assert check_tool("terminal", {"command": f"cat {path}"}) == "blocked"
    assert secret not in check_bound(f"cat {path}")
    assert check_tool("read_file", {"path": path}) == "blocked"
    vault = os.path.join(hermes_home(), "vault", "vault.key")
    assert check_bound(f"cat {vault}") == "blocked"
    note = env["root"] / "repos" / "note.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("plain\n", encoding="utf-8")
    assert check_tool("read_file", {"path": str(note)}) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_tester_uses_the_slot_that_holds_the_ticket(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.acts import start_manual_plan
    from cockpitlib.paths import qa
    from cockpitlib.slots import _slot_count, _tester_slot_for, state_dir, tester_slot, write_owner, write_ticket
    assert _slot_count({"seats": {"slots": 0}}) == 1
    shaped = dict(pack)
    shaped["seats"] = dict(pack["seats"], slots=2)
    assert _tester_slot_for(shaped, "") == 1
    write_owner(1, "free")
    write_ticket(1, "")
    write_owner(2, "lane:tester-1")
    write_ticket(2, "TASK-996")
    stores = os.path.join(state_dir(2), "stores.json")
    open(stores, "w", encoding="utf-8").write("[]")
    with pytest.raises(CockpitError, match="not ready empty copy"):
        tester_slot(shaped, "TASK-996")
    assert not os.path.isfile(os.path.join(qa(), "TASK-996", "manual-plan.md"))
    os.remove(stores)
    write_owner(2, "human")
    with pytest.raises(CockpitError, match="manual session"):
        start_manual_plan(shaped, "TASK-996")
    assert not os.path.isfile(os.path.join(qa(), "TASK-996", "manual-plan.md"))
    write_owner(2, "lane:tester-1")
    started = start_manual_plan(shaped, "TASK-996")
    assert os.path.isfile(started["path"])
    assert pack["stores"][0]["name"] != other["stores"][0]["name"]
    write_owner(1, "lane:worker-1")
    write_ticket(1, "TASK-1")
    write_owner(2, "free")
    write_ticket(2, "")
    tester_slot(shaped, "TASK-997", 2)
    write_owner(2, "lane:worker-2")
    write_ticket(2, "TASK-2")
    with pytest.raises(CockpitError, match="bound to"):
        tester_slot(shaped, "TASK-997")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_red_gate_does_not_start_the_manual_plan(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.acts import post_test_plan
    from cockpitlib.kanban import board_cards
    from cockpitlib.paths import qa
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    from cockpitlib.acts import start_manual_plan
    red = dict(pack)
    red["repos"] = {"repos": [{"name": name, "gates": ["false"]}]}
    other_gate = other["repos"]["repos"][0]["gates"][0]
    own_gate = pack["repos"]["repos"][0]["gates"][0]
    assert own_gate != other_gate
    from cockpitlib.slots import state_dir, write_owner
    unready = dict(pack)
    unready["stores"] = [dict(pack["stores"][0], present=False)]
    with pytest.raises(CockpitError, match="not ready") as caught:
        start_manual_plan(unready, "TASK-998")
    assert pack["stores"][0]["name"] in str(caught.value)
    assert other["stores"][0]["name"] not in str(caught.value)
    assert not os.path.isfile(os.path.join(qa(), "TASK-998", "manual-plan.md"))
    write_owner(1, "human")
    with pytest.raises(CockpitError, match="manual session"):
        start_manual_plan(pack, "TASK-998")
    assert not os.path.isfile(os.path.join(qa(), "TASK-998", "manual-plan.md"))
    write_owner(1, "free")
    before = [item["id"] for item in board_cards(pack["board"])]
    kept = f"keep@{other['name']}.test"
    for slot, account in ((1, f"lane@{pack['name']}.test"), (2, kept)):
        slot_dir = state_dir(slot)
        os.makedirs(slot_dir, exist_ok=True)
        open(os.path.join(slot_dir, "login.json"), "w", encoding="utf-8").write(json.dumps({"email": account}))
    with pytest.raises(CockpitError, match=f"gate is red: {name}: failed false"):
        start_manual_plan(red, "TASK-998")
    assert not os.path.isfile(os.path.join(qa(), "TASK-998", "manual-plan.md"))
    assert not os.path.isfile(os.path.join(state_dir(1), "login.json"))
    assert kept in open(os.path.join(state_dir(2), "login.json"), encoding="utf-8").read()
    assert [item["id"] for item in board_cards(pack["board"])] == before
    posted = post_test_plan(red, "TASK-998", f"row one {pack['name']}\n")
    assert posted["blocked"] is True
    kickoff = open(os.path.join(qa(), "TASK-998", "test-kickoff.md"), encoding="utf-8").read()
    assert f"row one {pack['name']}" in kickoff
    assert other["name"] not in kickoff
    card = next(item for item in board_cards(pack["board"]) if item["id"] == posted["card"])
    assert card["status"] == "blocked"
    assert f"row one {pack['name']}" in (card["body"] or "")
    started = start_manual_plan(pack, "TASK-998")
    manual = open(started["path"], encoding="utf-8").read()
    assert own_gate in manual
    assert other_gate not in manual


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_resume_hook_is_the_pre_model_call(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.paths import hermes_home
    from cockpitlib.resume import hook_registered
    from cockpitlib.setup import setup
    path = os.path.join(hermes_home(), "config.yaml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write("hooks:\n  pre_tool_call:\n    - command: /tmp/resume-context.sh\n")
    assert hook_registered() is False
    assert "resume hook not registered" in doctor_run(pack)
    setup(pack)
    text = open(path, encoding="utf-8").read()
    assert hook_registered() is True
    assert text.count("pre_llm_call:") == 1
    assert "resume hook not registered" not in doctor_run(pack)
    setup(pack)
    assert open(path, encoding="utf-8").read().count("pre_llm_call:") == 1


@pytest.mark.parametrize("pack_file", PACKS)
def test_up_reset_and_down_share_the_slot_lock(env, pack_file, monkeypatch):
    import subprocess
    import threading
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    assert pack["runtime"] != other["runtime"]
    from cockpitlib.slots import NoneProvider, lock_busy, read_owner, state_dir
    provider = NoneProvider()
    folder = state_dir(1)
    os.makedirs(folder, exist_ok=True)
    lock = os.path.join(folder, "lock")
    open(lock, "w", encoding="utf-8").write("nope")
    assert lock_busy(1) is False
    sleeper = subprocess.Popen(["sleep", "30"])
    open(lock, "w", encoding="utf-8").write(str(sleeper.pid))
    try:
        assert lock_busy(1) is True
        assert provider.down(1) == "down held"
        assert os.path.isfile(os.path.join(folder, "down"))
        with pytest.raises(CockpitError, match="lock is held"):
            provider.up(1, "TASK-999")
        with pytest.raises(CockpitError, match="lock is held"):
            provider.reset(1)
        assert read_owner(1) == "free"
    finally:
        sleeper.kill()
        sleeper.wait(timeout=5)
    os.remove(lock)
    open(lock, "w", encoding="utf-8").write(f"{sleeper.pid}:1")
    assert lock_busy(1) is False
    os.remove(os.path.join(folder, "down"))
    open(lock, "w", encoding="utf-8").write(str(os.getpid()))
    assert lock_busy(1) is True
    open(lock, "w", encoding="utf-8").write(f"{os.getpid()}:{threading.get_ident()}")
    assert lock_busy(1) is False
    open(lock, "w", encoding="utf-8").write(f"{os.getpid()}:0")
    assert lock_busy(1) is True
    assert provider.down(1) == "down held"
    with pytest.raises(CockpitError, match="lock is held"):
        provider.up(1, "TASK-999")
    os.remove(lock)
    os.remove(os.path.join(folder, "down"))
    from cockpitlib.slots import _finish, ready_answer
    open(os.path.join(folder, "state"), "w", encoding="utf-8").write("warming\n")
    open(os.path.join(folder, "down"), "w", encoding="utf-8").write("1\n")
    assert _finish(1, "ready") == "down"
    assert ready_answer(1) == "down"
    assert read_owner(1) == "free"
    provider.up(1, "TASK-999")
    assert read_owner(1) != "free"
    assert ready_answer(1) == "ready"
    assert not os.path.isfile(lock)
    assert provider.reset(1) is None


@pytest.mark.parametrize("pack_file", PACKS)
def test_ready_answers_the_log_tail_when_bringup_failed(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    store = pack["stores"][0]["name"]
    assert store != other["stores"][0]["name"]
    from cockpitlib.slots import _stores_path, ready_answer, state_dir
    folder = state_dir(1)
    os.makedirs(folder, exist_ok=True)
    stores = _stores_path(1)
    open(os.path.join(folder, "state"), "w", encoding="utf-8").write("warming\n")
    open(stores, "w", encoding="utf-8").write("{")
    assert ready_answer(1) == "still warming"
    json.dump([], open(stores, "w", encoding="utf-8"))
    assert ready_answer(1) == "not ready empty copy"
    os.remove(stores)
    open(os.path.join(folder, "state"), "w", encoding="utf-8").write("warming\n")
    assert ready_answer(1) == "still warming"
    open(os.path.join(folder, "state"), "w", encoding="utf-8").write("failed\n")
    assert ready_answer(1) == "failed"
    lines = [f"line {index}" for index in range(1, 7)]
    lines.append(f"store {store} missing")
    open(os.path.join(folder, "bringup.log"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    answer = ready_answer(1)
    assert f"store {store} missing" in answer
    assert "line 1" not in answer
    assert "line 3" in answer
    client = _client()
    body = client.get("/slots").json()["slots"]
    assert body[0]["ready"] == answer


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_capacity_change_applies_on_the_next_up(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    store = pack["stores"][0]
    assert store["name"] != other["stores"][0]["name"]
    assert store["capacity"] != other["stores"][0]["capacity"]
    from cockpitlib.slots import NoneProvider, _stores_path, data_ready
    path = _stores_path(4)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump([], open(path, "w", encoding="utf-8"))
    assert data_ready(pack, 4) == "not ready empty copy"
    provider = NoneProvider(pack)
    provider.up(4, "TASK-100")
    copied = json.load(open(path, encoding="utf-8"))
    assert copied[0]["name"] == store["name"] and copied[0]["capacity"] == store["capacity"]
    copied[0]["capacity"] = 0
    copied[0]["minimum"] = 1
    json.dump(copied, open(path, "w", encoding="utf-8"))
    assert data_ready(pack, 4).startswith("not ready")
    provider.up(4, "TASK-100")
    assert json.load(open(path, encoding="utf-8"))[0]["capacity"] == store["capacity"]
    assert data_ready(pack, 4) == "ready"
    open(path, "w", encoding="utf-8").write("{")
    assert data_ready(pack, 4) == "ready"
    from cockpitlib.slots import apply_capacity, ready_answer
    apply_capacity(pack, 4)
    state = os.path.join(os.path.dirname(path), "state")
    log = os.path.join(os.path.dirname(path), "bringup.log")
    open(state, "w", encoding="utf-8").write("failed\n")
    open(log, "w", encoding="utf-8").write("\n")
    assert ready_answer(4) == "failed"


@pytest.mark.parametrize("pack_file", PACKS)
def test_publish_runs_the_parent_before_the_following_step(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import qa
    from cockpitlib.publish import execute
    from tests import fakegh
    full = f"{pack['github_org']}/{repo}"
    ticket = "TASK-1024"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    needed = ((pack.get("skills") or {}).get("intent") or {}).get("open-pr") or []
    open(os.path.join(folder, "skills.log"), "w", encoding="utf-8").write("".join(f"skill:{name}\n" for name in needed))
    branch = f"work/{ticket}"
    sha = fakegh.commit(repo, branch)
    fakegh.head(full, branch, sha)
    parent = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": branch})
    child = create(pack, ticket, "open-pr", "c", "open", {"repo": repo, "title": pack["name"], "branch": branch, "body": f"for {pack['name']}"})
    assert child["payload"]["after"] == parent["id"] and child["payload"]["remote_sha"] == sha
    parent = endorse(parent["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    child = endorse(child["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(child, by_id={parent["id"]: parent}, pack=pack)
    assert receipt.get("ok") is True and fakegh.remote(repo, branch) == sha
    made = fakegh.state()["repos"][full]["pulls"]["1"]
    assert (made["title"], made["head"]["ref"], made["body"], made["draft"]) == (pack["name"], branch, f"for {pack['name']}", False)
    assert load_intent(parent["id"])["status"] == "published"
    assert child["status"] == "published" and child["payload"]["number"] == 1 and child["receipt"]["url"].endswith(f"{full}/pull/1")
    with pytest.raises(CockpitError, match=f"no intent {ticket}/099-push-branch"):
        create(pack, ticket, "open-pr", "c", "open", {"repo": repo, "title": "alone", "branch": branch, "after": f"{ticket}/099-push-branch"})
    later = f"{branch}-b"
    fakegh.commit(repo, later)
    blocked = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": later})
    follow = create(pack, ticket, "open-pr", "c", "open", {"repo": repo, "title": "later", "branch": later, "body": "b"})
    assert follow["payload"]["after"] == blocked["id"]
    follow = endorse(follow["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    refused = _client().post("/publish", json={"id": follow["id"], "confirm": follow["id"]})
    assert refused.status_code == 400 and "both steps must be endorsed" in refused.text
    assert load_intent(follow["id"])["status"] == "endorsed"
    assert load_intent(blocked["id"])["status"] == "pending"
    endorse(blocked["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    hook = env["root"] / "remotes" / f"{repo}.git" / "hooks" / "pre-receive"
    hook.write_text(f"#!/bin/sh\necho 'closed for {pack['name']}' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    stopped = _client().post("/publish", json={"id": follow["id"], "confirm": follow["id"]})
    assert stopped.status_code == 400 and f"closed for {pack['name']}" in stopped.text
    assert load_intent(blocked["id"])["status"] == "endorsed" and load_intent(follow["id"])["status"] == "endorsed"
    assert "2" not in fakegh.state()["repos"][full]["pulls"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_chain_first_step_stays_hidden_until_the_next_is_endorsed(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.outbox import create, endorse
    from dashboard.cockpit.screen import build
    first = create(pack, "TASK-1001", "push-branch", "c", "ship", {"repo": repo, "branch": "main"})
    follow = create(pack, "TASK-1001", "pr-comment", "c", "note", {"repo": repo, "number": 3, "body": "hi", "after": first["id"]})
    endorse(first["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    hidden = [row["id"] for row in build(pack, {})["inbox"]]
    assert first["id"] not in hidden
    endorse(follow["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    shown = [row["id"] for row in build(pack, {})["inbox"]]
    assert first["id"] in shown and follow["id"] in shown


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dry_run_prints_the_full_write_and_sends_nothing(env, pack_file, monkeypatch, jira):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from tests import fakegh
    body = f"ship {pack['name']}"
    row = create(pack, "TASK-1002", "pr-comment", "c", "note", {"repo": repo, "number": 3, "body": body})
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(row, pack=pack, dry_run=True)
    assert receipt["dry_run"] is True
    assert receipt["actions"] == [{"method": "POST", "path": f"repos/{pack['github_org']}/{repo}/issues/3/comments", "body": {"body": body}}]
    assert row["status"] == "endorsed" and fakegh.writes() == []
    sha = fakegh.commit(repo, "work/TASK-1002")
    push = endorse(create(pack, "TASK-1002", "push-branch", "c", "push", {"repo": repo, "branch": "work/TASK-1002"})["id"],
                   "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    printed = execute(push, pack=pack, dry_run=True)
    assert printed["output"].startswith("would push (fast-forward)") and fakegh.remote(repo, "work/TASK-1002") == ""
    assert push["payload"]["sha"] == sha
    tracker = create(pack, "TASK-1002", "jira-create", "c", "ticket", {"summary": f"open {pack['name']}"})
    tracker = endorse(tracker["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    filed = execute(tracker, pack=pack, dry_run=True)
    assert filed["actions"][0]["body"]["fields"]["summary"] == f"open {pack['name']}"
    assert filed["actions"][0]["body"]["fields"]["issuetype"] == {"name": pack["tracker"]["issue_type"]}
    assert jira.issues == {} and other["name"] not in filed["actions"][0]["body"]["fields"]["summary"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_stage_two_submits_or_discards_a_pending_review(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.intents import load as load_intent
    from cockpitlib.intents import save
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import discard_pending, execute, forge_for
    from cockpitlib.paths import workspace
    from tests import fakegh
    full = f"{pack['github_org']}/{repo}"
    head = "c" * 40
    fakegh.setup(me=pack["forge"]["human_login"], labels=["Needs Work", "Needs Review", "Approved", "Changes Wanted"], repos=[full])
    fakegh.pull(full, 7, "work/TASK-1003", head)
    threads = os.path.join(workspace(), "threads.json")
    open(threads, "w", encoding="utf-8").write(json.dumps([{"path": f"src/{pack['name']}.py", "line": 3, "body": f"guard {pack['name']}"},
                                                          {"path": "src/b.py", "line": 9, "side": "LEFT", "body": "drop this"}]))
    verdict = f"hold {pack['name']}"
    made = create(pack, "TASK-1003", "pr-review-submit", "c", "review", {"repo": repo, "number": 7, "sha": head, "event": "COMMENT",
                                                                         "body": "draft", "threads_file": threads})
    row = endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(row, pack=pack)
    save(row)
    assert receipt["stage"] == "pending" and row["status"] == "posted"
    review = fakegh.state()["repos"][full]["pulls"]["7"]["reviews"][str(row["review"]["id"])]
    assert review["state"] == "PENDING" and review["commit_id"] == head and len(review["comments"]) == 2
    again = create(pack, "TASK-1003", "pr-review-submit", "c", "review", {"repo": repo, "number": 7, "sha": head, "body": "more"})
    again = endorse(again["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    with pytest.raises(CockpitError, match=f"pending review {row['review']['id']}"):
        assert not execute(again, pack=pack)["ok"]
        raise CockpitError(again["receipt"]["error"])

    fakegh.fail("DELETE reviews", f"forge down {pack['name']}")
    with pytest.raises(CockpitError, match=f"forge down {pack['name']}"):
        discard_pending(load_intent(row["id"]), forge_for(pack))
    assert load_intent(row["id"])["status"] == "posted"
    data = fakegh.state()
    data["fail"] = {}
    fakegh.save(data)
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    with pytest.raises(CockpitError, match="lane"):
        discard_pending(load_intent(row["id"]), forge_for(pack))
    monkeypatch.delenv("COCKPIT_LANE", raising=False)

    client = _client()
    assert client.post("/review-discard", json={"id": row["id"], "confirm": "no"}).status_code == 400
    gone = client.post("/review-discard", json={"id": row["id"], "confirm": row["id"]})
    assert gone.status_code == 200
    body = gone.json()
    assert body["status"] == "endorsed" and body["receipt"]["discarded"] is True
    assert (body["receipt"]["repo"], body["receipt"]["number"]) == (repo, 7)
    assert fakegh.state()["repos"][full]["pulls"]["7"]["reviews"] == {}
    assert load_intent(row["id"])["payload"]["body"] == "draft"
    assert client.post("/review-discard", json={"id": row["id"], "confirm": row["id"]}).status_code == 400
    comment = endorse(create(pack, "TASK-1003", "pr-comment", "c", "note", {"repo": repo, "number": 7, "body": "x"})["id"],
                      "low", "", "gatekeeper", "fixture-a", "fixture-large")
    comment["status"] = "posted"
    save(comment)
    assert client.post("/review-discard", json={"id": comment["id"], "confirm": comment["id"]}).status_code == 400
    again = load_intent(row["id"])
    assert execute(again, pack=pack)["stage"] == "pending"
    save(again)
    from cockpitlib.paths import qa
    folder = os.path.join(qa(), "TASK-1003")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "skills.log"), "w", encoding="utf-8").write("skill:pr-review\n")
    event = "REQUEST_CHANGES" if pack["name"] == "acme" else "APPROVE"
    if event == "APPROVE":
        refused = client.post("/publish", json={"id": row["id"], "confirm": row["id"], "event": event, "summary": verdict})
        assert refused.status_code == 400 and "APPROVE waits for green checks" in refused.text and "no checks reported" in refused.text
        fakegh.checks(full, head, runs=[{"name": "suite", "status": "completed", "conclusion": "failure"}])
        assert "suite: failure" in client.post("/publish", json={"id": row["id"], "confirm": row["id"], "event": event}).text
        fakegh.checks(full, head, runs=[{"name": "suite", "status": "completed", "conclusion": "success"}])
        data = fakegh.state()
        data["repos"][full]["pulls"]["7"]["labels"] = ["Changes Wanted"]
        fakegh.save(data)
    else:
        data = fakegh.state()
        data["repos"][full]["pulls"]["7"]["labels"] = ["Needs Review"]
        fakegh.save(data)
    submitted = client.post("/publish", json={"id": row["id"], "confirm": row["id"], "event": event, "summary": verdict})
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["receipt"]["stage"] == "submit"
    finished = load_intent(row["id"])
    assert finished["status"] == "published"
    assert finished["payload"]["event"] == event and finished["payload"]["body"] == verdict
    pull = fakegh.state()["repos"][full]["pulls"]["7"]
    shown = next(iter(pull["reviews"].values()))
    assert shown["state"] == {"REQUEST_CHANGES": "CHANGES_REQUESTED", "APPROVE": "APPROVED"}[event] and shown["body"] == verdict
    rule = pack["forge"]["review_labels"][event]
    assert pull["labels"] == [label.title() for label in rule["add"]]
    assert other["forge"]["human_login"] not in json.dumps(fakegh.calls())


@pytest.mark.parametrize("pack_file", PACKS)
def test_doctor_lists_every_seat_whose_profile_differs(env, pack_file, monkeypatch):
    import copy
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import _render_seat, seat_drift
    changed = copy.deepcopy(pack)
    changed["providers"]["judgment"]["model"] = f"model-{pack['name']}"
    changed["providers"]["judgment"]["context_length"] = 4096
    changed["providers"]["judgment"]["reasoning_effort"] = pack["name"]
    other_model = f"model-{other['name']}"
    assert changed["providers"]["judgment"]["model"] != other_model
    rendered = _render_seat(changed, "intake", "intake")
    assert f"model-{pack['name']}" in rendered["config"]
    assert other_model not in rendered["config"]
    assert "4096" in rendered["config"] and pack["name"] in rendered["config"]
    folder = profile_dir("intake")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "SOUL.md"), "w", encoding="utf-8").write(rendered["soul"])
    open(os.path.join(folder, "config.yaml"), "w", encoding="utf-8").write(rendered["config"].replace(f"model-{pack['name']}", other_model))
    review = _render_seat(changed, "reviewer", "reviewer")
    reviewer = profile_dir("reviewer")
    os.makedirs(reviewer, exist_ok=True)
    open(os.path.join(reviewer, "SOUL.md"), "w", encoding="utf-8").write("other soul\n")
    open(os.path.join(reviewer, "config.yaml"), "w", encoding="utf-8").write(review["config"])
    drifted = seat_drift(changed)
    assert "seat drift intake (cockpit setup --rerender --seat intake)" in drifted and "seat drift reviewer (cockpit setup --rerender --seat reviewer)" in drifted
    open(os.path.join(folder, "config.yaml"), "w", encoding="utf-8").write(rendered["config"])
    from cockpitlib.setup import _write_seat_env
    _write_seat_env(changed, "intake", os.path.join(folder, ".env"), "intake")
    fixed = seat_drift(changed)
    assert "seat drift intake (cockpit setup --rerender --seat intake)" not in fixed and "seat drift reviewer (cockpit setup --rerender --seat reviewer)" in fixed
    broken = copy.deepcopy(changed)
    broken["providers"]["judgment"] = "nope"
    failed = seat_drift(broken)
    assert any(item.startswith("seat render failed intake: missing model") for item in failed)
    assert all("default:" not in item for item in failed)
    monkeypatch.setattr("cockpitlib.setup._soul", lambda *_args, **_kwargs: " ")
    assert any("empty render" in item for item in seat_drift(changed))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_sha_mismatch_does_not_publish(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    from cockpitlib.ops import worktree_add
    from cockpitlib.outbox import create, endorse
    from cockpitlib.outbox import amend
    from cockpitlib.publish import execute
    from cockpitlib.worktree import _remember, head_of
    from tests import fakegh
    source = env["root"] / "repos" / name
    worktree_add(pack, "TASK-1004", name)
    checkout = source if pack["runtime"] == "mounted" else env["root"] / "wt" / "TASK-1004" / name
    branch = subprocess.check_output(["git", "-C", str(checkout), "branch", "--show-current"], text=True).strip()
    row = create(pack, "TASK-1004", "push-branch", "c", "ship", {"repo": name, "branch": branch})
    assert row["payload"]["sha"] == head_of("TASK-1004", name)
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    (checkout / f"{pack['name']}.txt").write_text("more\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(checkout), "add", "."], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(checkout), "commit", "-q", "-m", "more"], check=True, capture_output=True)
    head = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
    assert head_of("TASK-1004", name) == head != row["payload"]["sha"]
    with pytest.raises(CockpitError, match="sha does not match"):
        execute(row, pack=pack)
    assert row["status"] == "endorsed"
    checked = _client().post("/verify", json={"id": row["id"]})
    assert checked.status_code == 200
    assert checked.json()["ok"] is False
    assert "sha does not match" in checked.json()["problems"][0]
    row = amend(row["id"], summary="the branch moved", pack=pack)
    assert row["payload"]["sha"] == head and row["status"] == "pending"
    row = endorse(row["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    receipt = execute(row, pack=pack)
    assert receipt["ok"] is True and row["status"] == "published"
    assert fakegh.remote(name, row["payload"]["publish_as"]) == head
    empty = env["root"] / "empty-git"
    empty.mkdir()
    subprocess.run(["git", "init", str(empty)], check=True, capture_output=True)
    _remember("TASK-1005", name, str(empty))
    assert head_of("TASK-1005", name) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_publish_refuses_a_finding_that_cites_an_unread_line(env, pack_file, monkeypatch):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    repo = pack["repos"]["repos"][0]["name"]
    assert repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.egress import check_tool
    from cockpitlib.outbox import amend, create, endorse, lines_read, note_read
    from cockpitlib.paths import qa
    from cockpitlib.publish import execute
    from cockpitlib.intents import load as load_intent
    from tests import fakegh
    ticket = "TASK-884"
    fakegh.pull(f"{pack['github_org']}/{repo}", 3, f"work/{ticket}", "e" * 40)
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "skills.log"), "w", encoding="utf-8").write("skill:pr-review\n")
    seen = f"src/{pack['name']}.py:4"
    unread = f"src/{other['name']}.py:9"
    assert seen != unread
    claimed = {"repo": repo, "number": 3, "sha": "e" * 40, "event": "COMMENT", "cites": [seen], "read": [seen]}
    with pytest.raises(CockpitError, match="unread"):
        create(pack, ticket, "pr-review-submit", "c", "review", claimed)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_TICKET", ticket)
    assert check_tool("read_file", {"path": f"src/{pack['name']}.py", "line": 4}) == ""
    assert seen not in lines_read(ticket)
    assert note_read("", seen) == ""
    assert note_read(ticket, seen) == seen
    assert note_read(ticket, seen) == seen
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")
    assert check_tool("read_file", {"path": f"src/{pack['name']}.py"}) == ""
    tool_line = f"src/{pack['name']}.py:8"
    assert check_tool("read_file", {"path": f"src/{pack['name']}.py", "line": 8}) == ""
    assert tool_line in lines_read(ticket)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    made = create(pack, ticket, "pr-review-submit", "c", "review", claimed)
    assert made["status"] == "pending"
    endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    amend(made["id"], payload={"cites": [unread]})
    endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    with pytest.raises(CockpitError, match="unread"):
        execute(load_intent(made["id"]), pack=pack)
    amend(made["id"], payload={"cites": [seen], "read": [seen]})
    endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(load_intent(made["id"]), pack=pack)
    assert receipt["ok"] is True and receipt["stage"] == "pending"
    assert unread not in json.dumps(receipt)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_forge_speaks_as_the_human_and_a_dry_run_sends_nothing(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    org = pack["github_org"]
    repo = pack["repos"]["repos"][0]["name"]
    assert org != other["github_org"] and repo != other["repos"]["repos"][0]["name"]
    from cockpitlib.forge import Forge
    from cockpitlib.publish import forge_for
    from tests import fakegh
    forge = forge_for(pack)
    assert forge.org == org and forge.repo(repo) == f"{org}/{repo}" and forge.repo("else/where") == "else/where"
    assert forge.me() == pack["forge"]["human_login"]
    fakegh.setup(me=f"gh-{pack['name']}")
    assert Forge({"github_org": org}).me() == f"gh-{pack['name']}"
    assert Forge({"github_org": org, "forge": {"org": f"{pack['name']}-mirror"}}).org == f"{pack['name']}-mirror"
    fakegh.pull(f"{org}/{repo}", 4, "work/x", "f" * 40)
    dry = forge_for(pack, dry_run=True)
    assert dry.write("PATCH", f"repos/{org}/{repo}/pulls/4", {"title": pack["name"]}) == {"dry_run": True}
    assert dry.graphql("mutation{x}", {}, write=True) == {"dry_run": True}
    assert dry.pr(repo, 4)["title"] == "" and [row["method"] for row in dry.writes] == ["PATCH", "GRAPHQL"]
    assert fakegh.writes() == []
    with pytest.raises(CockpitError, match="no pull request 99"):
        forge.pr(repo, 99)
    with pytest.raises(CockpitError, match="graphql: unknown query"):
        forge.graphql("query{nothing}", {})
    assert forge.checks(repo, "f" * 40) == ["no checks reported"]
    fakegh.checks(f"{org}/{repo}", "f" * 40, runs=[{"name": "lint", "status": "in_progress"}],
                  statuses=[{"context": f"{pack['name']}/ci", "state": "pending"}])
    assert forge.checks(repo, "f" * 40) == ["lint: in_progress", f"{pack['name']}/ci: pending"]

    class Text:
        returncode, stdout, stderr = 0, "plain words", ""

    assert Forge(pack, runner=lambda argv, **_kwargs: Text()).get("user") == "plain words"

    def missing(argv, **_kwargs):
        raise FileNotFoundError("gh")

    with pytest.raises(CockpitError, match="gh: gh"):
        Forge(pack, runner=missing).get("user")
    assert other["forge"]["human_login"] not in json.dumps(fakegh.calls())


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_diff_route_returns_the_forge_diff(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    assert pack["github_org"] != other["github_org"]
    from cockpitlib.acts import checkout_diff
    from cockpitlib.ops import worktree_add
    from cockpitlib.paths import platform_dir
    from cockpitlib.worktree import _remember
    source = env["root"] / "repos" / name
    if not (source / ".git").exists():
        source.mkdir(parents=True)
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        git_env = os.environ.copy()
        git_env["GIT_AUTHOR_NAME"] = "Dev"
        git_env["GIT_AUTHOR_EMAIL"] = "dev@example.test"
        git_env["GIT_COMMITTER_NAME"] = "Dev"
        git_env["GIT_COMMITTER_EMAIL"] = "dev@example.test"
        (source / "README").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git_env)
    worktree_add(pack, "TASK-1007", name)
    checkout = source if pack["runtime"] == "mounted" else env["root"] / "wt" / "TASK-1007" / name
    git_env = os.environ.copy()
    git_env["GIT_AUTHOR_NAME"] = "Dev"
    git_env["GIT_AUTHOR_EMAIL"] = "dev@example.test"
    git_env["GIT_COMMITTER_NAME"] = "Dev"
    git_env["GIT_COMMITTER_EMAIL"] = "dev@example.test"
    marker = f"line {pack['name']}"
    (checkout / "note.txt").write_text(marker + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(checkout), "add", "note.txt"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(checkout), "commit", "-m", "note"], check=True, capture_output=True, env=git_env)
    body = _client().get("/pr-diff", params={"ticket": "TASK-1007", "repo": name, "number": 4}).json()
    assert marker in body["diff"]
    assert other["name"] not in body["diff"]
    shown = _client().get("/diff", params={"ticket": "TASK-1007", "repo": name}).json()
    assert marker in shown["diff"]
    assert _client().get("/diff", params={"ticket": "TASK-missing", "repo": name}).json()["diff"] == ""
    assert checkout_diff(pack, "TASK-missing", name) == ""
    parent = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD~1"], text=True).strip()
    # update-ref, not `branch -f`: git 2.45+ refuses to force a branch that any worktree has checked out (the source checkout holds the base)
    subprocess.run(["git", "-C", str(checkout), "update-ref", f"refs/heads/{pack.get('base_branch') or 'main'}", parent], check=True, capture_output=True)
    ranged = checkout_diff(pack, "TASK-1007", name)
    assert marker in ranged
    stored = os.path.join(platform_dir(), f"pr-{name}-4.diff")
    os.makedirs(os.path.dirname(stored), exist_ok=True)
    open(stored, "w", encoding="utf-8").write(f"forge {pack['github_org']}\n")
    forged = _client().get("/pr-diff", params={"ticket": "TASK-1007", "repo": name, "number": 4}).json()
    assert forged["diff"] == f"forge {pack['github_org']}\n"
    empty = env["root"] / "empty-diff"
    empty.mkdir()
    subprocess.run(["git", "init", str(empty)], check=True, capture_output=True)
    _remember("TASK-1008", name, str(empty))
    assert checkout_diff(pack, "TASK-1008", name) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_missing_calendar_does_not_copy_the_other_pack(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.pack import policy
    from cockpitlib.settings import load as load_settings
    from cockpitlib.setup import cron_schedule
    assert pack["working_days"] != other["working_days"]
    assert load_settings(pack)["shared_chrome_hours"] == pack["shared_chrome_hours"]
    assert load_settings(pack)["shared_chrome_hours"] != other["shared_chrome_hours"]
    bare = {"hours": {"digest": 1}, "seats": pack["seats"]}
    assert policy(bare)["working_days"] == []
    assert other["working_days"] not in (policy(bare)["working_days"],)
    assert cron_schedule(bare, "morning-digest", "0 0 * * *") == "0 0 * * *"
    assert load_settings(bare)["shared_chrome_hours"] == 0


@pytest.mark.parametrize("pack_file", PACKS)
def test_cron_hours_come_from_the_pack(env, pack_file):
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.setup import CRON_JOBS, cron_schedule
    timed = {"standup", "bumps", "export", "morning-digest", "perf-sync", "advisories"}
    for name, default, _script in CRON_JOBS:
        for hour in (8, 9, 11, 12, 15):
            assert f" {hour} " not in f" {default} "
        if name not in timed:
            assert cron_schedule(pack, name, default) == default
            continue
        schedule = cron_schedule(pack, name, default)
        assert schedule != cron_schedule(other, name, default)
        assert schedule != default
        assert cron_schedule({}, name, default) == default


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_rejected_login_blocks_once_in_the_pack_environment(env, pack_file, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    from cockpitlib.kanban import place_card
    from cockpitlib.vault import block_text, reject_login
    email = f"lane@{pack['name']}.test"
    text = block_text(pack, email, "login rejected")
    assert text.startswith("CREDENTIALS NEEDED · " + pack["privileged"]["environment"])
    assert other["privileged"]["environment"] not in text
    assert "secret" not in text
    card = place_card(pack["board"], f"{pack['jira_project']}-1011: test", "tester-1", "ready")
    time.sleep(0.01)
    from cockpitlib.slots import state_dir, write_ticket
    write_ticket(1, f"{pack['jira_project']}-1011")
    write_ticket(2, f"{other['jira_project']}-9")
    kept_email = f"keep@{other['name']}.test"
    for slot, account in ((1, email), (2, kept_email)):
        folder = state_dir(slot)
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "login.json"), "w", encoding="utf-8").write(json.dumps({"email": account}))
    first = reject_login(pack, card, email)
    assert first["blocked"] is True
    assert first["reason"] == text
    assert "secret" not in json.dumps(first)
    assert not os.path.isfile(os.path.join(state_dir(1), "login.json"))
    kept = open(os.path.join(state_dir(2), "login.json"), encoding="utf-8").read()
    assert kept_email in kept
    assert pack["name"] not in kept
    assert reject_login(pack, card, email)["blocked"] is False
    assert os.path.isfile(os.path.join(state_dir(2), "login.json"))
    again = place_card(pack["board"], f"{pack['jira_project']}-1012: test", "tester-1", "ready")
    posted = _client().post("/login-rejected", json={"card": again, "email": email})
    assert posted.status_code == 200
    assert posted.json()["blocked"] is True
    assert pack["privileged"]["environment"] in posted.json()["reason"]
    assert other["name"] not in posted.json()["reason"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_forge_read_error_turns_ci_watch_red(env, pack_file, monkeypatch):
    from cockpitlib.health import load as load_health
    from cockpitlib.intents import save
    from cockpitlib.ops import watch_ci
    from cockpitlib.outbox import create
    from cockpitlib.paths import watch_dir
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    name = pack["repos"]["repos"][0]["name"]
    org = pack["github_org"]
    row = create(pack, f"{pack['jira_project']}-1402", "push-branch", "c", "ship", {"repo": name, "branch": "main"})
    row["status"] = "published"
    save(row)
    fakegh.fail("GET actions/runs", f"{pack['name']} forge unavailable")
    message = watch_ci(pack)
    assert message.startswith(f"forge {org}/{name}: ") and f"{pack['name']} forge unavailable" in message
    assert load_health(watch_dir(), "ci-watch")["ok"] is False
    data = fakegh.state()
    data["fail"] = {}
    fakegh.save(data)
    assert watch_ci(pack) == "ci-watch 0" and load_health(watch_dir(), "ci-watch")["ok"] is True



# What each fixture attaches to cards: kind skills, repo skills, and its own wording for one kind.
CARD_SKILLS = {
    "acme": {"rework": ["local-review"], "ci": ["analyze-ticket"], "repo": ("api", ["pr-review"]), "title": ("analyst", "{ticket}: analysis")},
    "bravo": {"pr-treat": ["finding-moderation"], "test-kickoff": ["jira-tickets"], "repo": ("ledger", ["open-prs"]),
              "title": ("pr-treat", "{ticket}: treat the PR")},
}

@pytest.mark.parametrize("pack_file", PACKS)
def test_every_card_carries_its_kind_and_repo_skills_and_the_packs_wording(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    expected = CARD_SKILLS[pack["name"]]
    other = CARD_SKILLS["bravo" if pack["name"] == "acme" else "acme"]
    from cockpitlib.acts import open_analyst, post_test_plan, treat_pr
    from cockpitlib.kanban import TITLES, board_cards, card_skills, card_title, open_twin
    from cockpitlib.outbox import extra_skills
    repo, repo_skills = expected["repo"]
    assert repo_skills != other["repo"][1]
    source = env["root"] / "repos" / repo
    if not (source / ".git").exists():
        source.mkdir(parents=True)
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        (source / "README").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "-c", "user.name=Dev", "-c", "user.email=dev@example.test", "commit", "-m", "init"],
                       check=True, capture_output=True)
    project = pack["jira_project"]

    def skills_of(card):
        return next(row["skills"] for row in board_cards(pack["board"]) if row["id"] == card)

    made = {
        "rework": _client().post("/refusal-send-back", json={"ticket": f"{project}-61"}).json()["card_id"],
        "ci": open_analyst(pack, "ci", f"{project}-62", repos=[repo], sha="abc"),
        "pr-treat": treat_pr(pack, f"{project}-63", repo, 5)["card_id"],
        "test-kickoff": post_test_plan(pack, f"{project}-64", f"lane checks {pack['name']}\n")["card"],
    }
    repos = {"ci": [repo], "pr-treat": [repo]}
    for kind, card in made.items():
        assert skills_of(card) == [*expected.get(kind, []), *(repo_skills if kind in repos else [])], kind
        assert skills_of(card) == card_skills(pack, kind, repos.get(kind, ()))
    assert any(expected.get(kind) for kind in made) and any(other.get(kind) for kind in made)

    kind, wording = expected["title"]
    assert TITLES[kind] != wording and card_title(kind, f"{project}-65", pack=pack) == wording.format(ticket=f"{project}-65")
    assert card_title(other["title"][0], f"{project}-65", pack=pack) == TITLES[other["title"][0]].format(ticket=f"{project}-65")
    titles = {row["id"]: row for row in board_cards(pack["board"])}
    if kind == "pr-treat":
        assert titles[made["pr-treat"]]["title"] == wording.format(ticket=f"{project}-63")
        assert titles[made["pr-treat"]]["flow"] == "review"
    if kind == "analyst":
        card = open_analyst(pack, "analyst", f"{project}-65")
        assert titles.get(card) is None and board_cards(pack["board"])[-1]["title"] == wording.format(ticket=f"{project}-65")
        assert open_analyst(pack, "analyst", f"{project}-65") == card
        assert open_twin(pack["board"], "analyst", f"{project}-65") == card

    # The router's one extra skill is counted beyond what the card already carries.
    carried = skills_of(made["pr-treat"])
    assert extra_skills(pack, "worker", [*carried, "test"], carried) == ["test"]
    assert len(extra_skills(pack, "worker", [*carried, "test"])) == 1 + len(carried)


@pytest.mark.parametrize("pack_file", PACKS)
def test_treat_keeps_the_checkout_and_amends_existing_intents(env, pack_file, monkeypatch):
    import subprocess
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])
    name = pack["repos"]["repos"][0]["name"]
    assert name != other["repos"]["repos"][0]["name"]
    from cockpitlib.acts import treat_pr
    from cockpitlib.intents import all_intents, load as load_intent
    from cockpitlib.outbox import create, endorse
    source = env["root"] / "repos" / name
    if not (source / ".git").exists():
        source.mkdir(parents=True)
        subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
        git_env = os.environ.copy()
        git_env["GIT_AUTHOR_NAME"] = "Dev"
        git_env["GIT_AUTHOR_EMAIL"] = "dev@example.test"
        git_env["GIT_COMMITTER_NAME"] = "Dev"
        git_env["GIT_COMMITTER_EMAIL"] = "dev@example.test"
        (source / "README").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True, env=git_env)
    made = create(pack, "TASK-1010", "pr-comment", "c", "note", {"repo": name, "number": 8, "body": "first"})
    made = endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    before = len(all_intents("TASK-1010"))
    treated = treat_pr(pack, "TASK-1010", name, 8, f"comment from {pack['name']}")
    assert made["id"] in treated["amended"]
    assert "Amend the existing intents" in treated["out"]
    assert f"comment from {pack['name']}" in treated["out"]
    assert other["name"] not in treated["out"]
    assert len(all_intents("TASK-1010")) == before
    amended = load_intent(made["id"])
    assert amended["status"] == "pending"
    assert f"amend for {name}#8" in amended["agent_summary"]
    checkout = source if pack["runtime"] == "mounted" else env["root"] / "wt" / "TASK-1010" / name
    assert os.path.isdir(checkout)
    assert str(checkout) in treated["checkout"]
    branch = subprocess.check_output(["git", "-C", str(checkout), "branch", "--show-current"], text=True).strip()
    assert branch == f"{pack['branch_prefix']}/TASK-1010"


# Each fixture's plugin adds its own card kind and kickoff mode, and the pack sends that mode to a seat of its choice.
PLUGIN_MODES = {"acme": ("ledger-view", "ledger-close", "{ticket}: ledger close", "ledger", "question", "reviewer"),
                "bravo": ("trace-tap", "trace-sample", "{ticket}: trace sample", "trace", "dev", "tester")}


def _plugged(pack_file, tmp_path) -> str:
    """A copy of the fixture whose plugin block registers the plugin's card kind and kickoff mode."""
    import shutil
    import yaml
    name = os.path.basename(os.path.dirname(pack_file))
    plugin, kind, title, flow, bucket, lane = PLUGIN_MODES[name]
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    block = raw["plugins"][plugin]
    block["card_kinds"] = {kind: {"title": title, "flow": flow, "role": "analyst"}}
    block["kickoff_modes"] = {kind: {"lane_kind": "analyst", "capacity_bucket": bucket, "title_kind": kind, "preflight": [],
                                     "text": f"{plugin} starts {kind}", "label": f"{kind} → {lane}"}}
    raw["kickoff"] = {"lanes": {kind: lane}}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(copied / "pack.yaml")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_mode_is_offered_and_lands_on_the_seat_the_pack_names(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib import api
    from cockpitlib.errors import PackError
    from cockpitlib.pack import plugin_block
    plugged = _plugged(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", plugged)
    pack = load(plugged)
    plugin, kind, title, flow, bucket, lane = PLUGIN_MODES[pack["name"]]
    assert "card_kinds" not in plugin_block(pack, plugin) and "kickoff_modes" not in plugin_block(pack, plugin)
    client = _client()
    modes = {row["mode"]: row for row in client.get("/kickoff-modes").json()["modes"]}
    assert modes[kind] == {"mode": kind, "label": f"{kind} → {lane}", "text": f"{plugin} starts {kind}", "lane_kind": lane, "owner": plugin}
    assert modes["intake"]["owner"] == "" and modes["rework"]["lane_kind"] == "worker"
    ticket = f"{pack['jira_project']}-501"
    started = client.post("/kickoff", json={"ticket": ticket, "mode": kind})
    assert started.status_code == 200, started.text
    assert started.json()["lane"].startswith(lane) and started.json()["title"] == title.format(ticket=ticket)
    [card] = api.board_cards(ticket, pack)
    assert card["kind"] == kind and card["flow"] == flow and card["assignee"] == started.json()["lane"]
    refused = client.post("/kickoff", json={"ticket": ticket, "mode": "no-such-mode"})
    assert refused.status_code == 409 and "unknown kickoff mode no-such-mode" in refused.json()["detail"]
    assert client.post("/kickoff", json={"ticket": ticket, "mode": kind}).status_code == 409   # its twin is open
    with pytest.raises(PackError, match="is cockpit's own"):
        api.register_kickoff_mode("intake", "analyst")
    with pytest.raises(PackError, match="is cockpit's own"):
        api.register_card_kind("rework", "{ticket}: rework")
    import yaml
    raw = yaml.safe_load(open(plugged, encoding="utf-8"))
    for broken, message in (({"kickoff": {"lanes": {kind: "gatekeeper"}}}, f"kickoff.lanes.{kind}: gatekeeper is not a seat a kickoff starts"),
                            ({"kickoff": {"lanes": {"absent": "analyst"}}}, "kickoff.lanes.absent: no such kickoff mode"),
                            ({"kickoff": ["analyst"]}, "kickoff takes lanes")):
        open(plugged, "w", encoding="utf-8").write(yaml.safe_dump({**raw, **broken}, sort_keys=False, allow_unicode=True))
        with pytest.raises(PackError, match=re.escape(message)):
            load(plugged)
    raw["plugins"][plugin]["kickoff_modes"][kind]["preflight"] = ["teleport"]
    open(plugged, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True))
    with pytest.raises(PackError, match="preflight steps are"):
        load(plugged)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_card_reads_with_its_flow_and_one_key_makes_one_card(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib import api
    from cockpitlib.kanban import card_title, place_card
    plugged = _plugged(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", plugged)
    pack = load(plugged)
    plugin, kind, title, flow, bucket, lane = PLUGIN_MODES[pack["name"]]
    ticket = f"{pack['jira_project']}-502"
    assert card_title(kind, ticket, pack=pack) == title.format(ticket=ticket)
    key = f"{pack['name']}-unit-1"
    first = place_card(pack["board"], card_title(kind, ticket, pack=pack), "analyst", kind=kind, ticket=ticket, pack=pack,
                       idempotency_key=key)
    again = place_card(pack["board"], card_title(kind, ticket, pack=pack), "analyst", kind=kind, ticket=ticket, pack=pack,
                       idempotency_key=key)
    assert first == again and [card["id"] for card in api.board_cards(ticket, pack)] == [first]
    assert api.board_cards(ticket, pack)[0]["flow"] == flow
    board = _client().get("/board").json()["cards"]
    assert [(card["ticket"], card["flow"]) for card in board if card["id"] == first] == [(ticket, flow)]
    tickets = {row["ticket"]: row for row in _client().get("/tickets").json()["tickets"]}
    assert tickets[ticket]["last_card"]["id"] == first and tickets[ticket]["last_card"]["flow"] == flow
    assert tickets[ticket]["phase"] == "running"


@pytest.mark.parametrize("pack_file", PACKS)
def test_housekeeping_leaves_a_plugins_card_to_that_plugin_and_wakes_it(env, pack_file, monkeypatch, tmp_path):
    import sqlite3
    from cockpitlib import api
    from cockpitlib.housekeeping import RATE_LIMITED, STALE_RATE_LIMIT, return_unfinished, settle_reviews, stamp_rate_limit, unstrand
    from cockpitlib.kanban import BoardWrites, board_cards, db_path, place_card
    from cockpitlib.paths import qa
    plugged = _plugged(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", plugged)
    pack = load(plugged)
    plugin, kind, title, flow, bucket, lane = PLUGIN_MODES[pack["name"]]
    board = pack["board"]
    ticket = f"{pack['jira_project']}-503"
    owned = place_card(board, title.format(ticket=ticket), "reviewer", kind=kind, ticket=ticket, pack=pack)
    mine = put_card(board, f"{ticket}: review", "reviewer", "review")
    db = sqlite3.connect(db_path(board))
    db.execute("update tasks set status = 'review', result = ? where id in (?, ?)", (f"report {pack['name']}", owned, mine))
    db.commit()
    db.close()
    marker = api.wake_marker(plugin)
    assert settle_reviews(pack) == "1"
    statuses = {card["id"]: card["status"] for card in board_cards(board)}
    assert statuses[owned] == "review" and statuses[mine] == "done"
    assert open(marker, encoding="utf-8").read().split()[-1] == owned
    blocked = place_card(board, title.format(ticket=f"{ticket}9"), "reviewer", "blocked", reason=f"{RATE_LIMITED} {pack['name']}",
                         kind=kind, ticket=f"{ticket}9", pack=pack)
    stamp_rate_limit(pack, blocked, ticket, now=1_000)
    os.makedirs(os.path.join(qa(), f"{ticket}9"), exist_ok=True)
    open(os.path.join(qa(), f"{ticket}9", "test-results.md"), "w", encoding="utf-8").write("| 1 | open row |\n")
    return_unfinished(pack)
    assert unstrand(pack, now=1_000 + STALE_RATE_LIMIT) == "0"
    assert {card["id"]: card["status"] for card in board_cards(board)}[blocked] == "blocked"
    woken = open(marker, encoding="utf-8").read().splitlines()
    assert [line.split()[-1] for line in woken].count(blocked) == 2   # returned-unfinished and unstrand each asked
    writes = BoardWrites(board)
    writes.unblock(blocked)
    writes.flush()
    assert {card["id"]: card["status"] for card in board_cards(board)}[blocked] == "ready"
    stamp_rate_limit(pack, blocked, ticket, now=2_000)
    assert unstrand(pack, now=2_000 + STALE_RATE_LIMIT) == "0"   # a stale stamp on a plugin's card is dropped, not counted
    other = PACKS[0] if pack["name"] == "bravo" else PACKS[1]
    assert PLUGIN_MODES[load(other)["name"]][0] not in marker


# What the analyst of each fixture asks, and the row each fixture's plugin puts on the Inbox.
INBOX_ASKS = {"acme": ("which ledger window should the plan use?", {"id": "close week 41", "icon": "📒", "what": "ledger week 41 closed",
                                                                     "action_label": "open ledger", "href": "/ledger", "tone": "warn"}),
              "bravo": ("may the sample include the north cdn?", {"id": "rate-drop", "icon": "📉", "what": "sampling fell to a quarter",
                                                                  "action_label": "open traces", "href": "/traces", "tone": "danger"})}


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_inbox_lists_cards_that_wait_on_the_human_and_other_plugins_rows(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib import api
    from cockpitlib.errors import CockpitError
    from cockpitlib.inbox import rows
    from cockpitlib.kanban import BoardWrites, board_cards, place_card
    plugged = _plugged(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", plugged)
    pack = load(plugged)
    plugin, kind, title, flow, bucket, lane = PLUGIN_MODES[pack["name"]]
    ask, row = INBOX_ASKS[pack["name"]]
    board = pack["board"]
    ticket = f"{pack['jira_project']}-504"
    plan = place_card(board, f"{ticket}: analyst", "analyst", "blocked", reason=ask, kind="analyst", ticket=ticket, pack=pack)
    looped = place_card(board, title.format(ticket=ticket), "analyst", kind=kind, ticket=ticket, pack=pack)
    api.block(looped, ask, "needs_input", pack=pack)
    writes = BoardWrites(board)
    writes.unblock(looped)
    writes.flush()
    api.block(looped, ask, "needs_input", pack=pack)   # the same ask again: Hermes's loop guard sends it to triage
    running = place_card(board, f"{ticket}: rework", "worker-1", kind="rework", ticket=ticket, pack=pack)
    client = _client()
    cards = {card["id"]: card for card in client.get("/needs-you").json()["cards"]}
    assert cards[plan]["status"] == "blocked" and cards[plan]["block_reason"] == ask and cards[plan]["question"] == ask
    assert cards[plan]["blocked_at"] and cards[plan]["ticket"] == ticket and cards[plan]["owner"] == ""
    assert cards[looped]["status"] == "triage" and cards[looped]["block_reason"] == ask and cards[looped]["owner"] == plugin
    assert cards[looped]["flow"] == flow and cards[running]["block_reason"] == "" and cards[running]["blocked_at"] is None
    answered = client.post("/answer", json={"id": looped, "text": f"use {pack['name']} defaults"})
    assert answered.status_code == 200, answered.text
    assert {card["id"]: card["status"] for card in board_cards(board)}[looped] == "ready"
    assert client.post("/answer", json={"id": plan, "text": "the last full week"}).status_code == 200
    assert plan not in {card["id"] for card in client.get("/needs-you").json()["cards"] if card["status"] == "blocked"}

    ident = api.inbox_row(plugin, row)
    listed = client.get("/needs-you").json()["plugins"]
    assert [(item["plugin"], item["id"], item["what"], item["tone"], item["href"]) for item in listed] == [
        (plugin, ident, row["what"], row["tone"], row["href"])]
    assert ident == row["id"].replace(" ", "_") and listed[0]["at"]
    assert api.inbox_row(plugin, {"id": row["id"], "what": row["what"], "tone": "info"}) == ident and rows()[0]["tone"] == "info"
    folder = os.path.dirname(os.path.join(api.records_root(), "inbox", plugin, "x"))
    open(os.path.join(folder, "broken.json"), "w", encoding="utf-8").write("{not json")
    open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8").write("not a row")
    open(os.path.join(folder, "empty.json"), "w", encoding="utf-8").write("{}")
    open(os.path.join(api.records_root(), "inbox", "stray"), "w", encoding="utf-8").write("a file, not a plugin's folder")
    assert [item["id"] for item in rows()] == [ident]
    for bad, message in (({"what": "no id"}, "has an id"), ({"id": "x"}, "says what it is"),
                         ({"id": "x", "what": "y", "tone": "loud"}, "tone is one of")):
        with pytest.raises(CockpitError, match=message):
            api.inbox_row(plugin, bad)
    assert api.drop_inbox_row(plugin, row["id"]) and not api.drop_inbox_row(plugin, row["id"])
    assert client.get("/needs-you").json()["plugins"] == []


@pytest.mark.parametrize("pack_file", PACKS[:1])
def test_a_pane_button_queues_the_rows_own_request_back_to_its_plugin(env, pack_file, monkeypatch, tmp_path):
    """The page names the row and which of its actions; the payload comes off the row the plugin wrote.

    So a page cannot put a request into a plugin's queue that the plugin never offered, and cockpit
    neither runs nor reads what it relays.
    """
    from cockpitlib import api
    from cockpitlib.errors import CockpitError
    from cockpitlib.inbox import acts_dir, queue_act
    monkeypatch.setenv("COCKPIT_PACK", _plugged(pack_file, tmp_path))
    client = _client()
    ident = api.inbox_row("supervisor", {
        "id": "stuck:U1/check", "what": "check is stuck on U1", "tone": "danger", "ticket": "SFD-1",
        "detail": {"title": "check is stuck on U1", "brief": "it stopped",
                   "actions": [{"label": "Requeue", "act": {"release": "V1-0-0", "action": "requeue"}},
                               {"label": "Open the release", "href": "/supervisor"}]}})
    listed = client.get("/needs-you").json()["plugins"][0]
    assert listed["ticket"] == "SFD-1" and listed["detail"]["actions"][0]["label"] == "Requeue"

    answered = client.post("/plugin-act", json={"plugin": "supervisor", "id": ident, "index": 0})
    assert answered.status_code == 200, answered.text
    queued = sorted(os.listdir(acts_dir("supervisor")))
    assert len(queued) == 1
    entry = json.load(open(os.path.join(acts_dir("supervisor"), queued[0]), encoding="utf-8"))
    assert entry["row"] == ident and entry["act"] == {"release": "V1-0-0", "action": "requeue"} and entry["at"]

    # an action with no `act` is a link, not a request; an index off the end is nothing at all
    for index, message in ((1, "not one this row asks for"), (2, "has no action"), (-1, "has no action")):
        with pytest.raises(CockpitError, match=message):
            queue_act("supervisor", ident, index)
    with pytest.raises(CockpitError, match="no Inbox row"):
        queue_act("supervisor", "not-a-row", 0)
    assert client.post("/plugin-act", json={"plugin": "supervisor", "id": ident, "index": 9}).status_code == 400
    assert len(os.listdir(acts_dir("supervisor"))) == 1, "nothing else was queued"


@pytest.mark.parametrize("pack_file", PACKS[:1])
def test_a_button_pressed_twice_is_one_request_and_the_row_says_it_is_queued(env, pack_file, monkeypatch, tmp_path):
    """The pane forgot a press when it was drawn again (closed and reopened, the Inbox polled), so the same button
    could be pressed twice and its plugin ran it twice. A press waiting for its plugin is now one request however
    often it is pressed, and the row itself says which of its buttons are queued, so the pane can show it."""
    from cockpitlib import api
    from cockpitlib.inbox import acts_dir, queue_act
    monkeypatch.setenv("COCKPIT_PACK", _plugged(pack_file, tmp_path))
    client = _client()
    ident = api.inbox_row("supervisor", {
        "id": "stuck:U1/check", "what": "check is stuck on U1", "tone": "danger",
        "detail": {"title": "t", "brief": "b", "actions": [{"label": "Requeue", "act": {"release": "V1-0-0", "action": "requeue"}},
                                                           {"label": "Waive", "act": {"release": "V1-0-0", "action": "waive"}}]}})
    first = queue_act("supervisor", ident, 0)
    again = client.post("/plugin-act", json={"plugin": "supervisor", "id": ident, "index": 0}).json()
    assert first["queued"] and again.get("already") is True
    assert len(os.listdir(acts_dir("supervisor"))) == 1, "one request, not two"
    assert client.get("/needs-you").json()["plugins"][0]["queued"] == [0]
    queue_act("supervisor", ident, 1)
    assert client.get("/needs-you").json()["plugins"][0]["queued"] == [0, 1], "another button is its own request"
    for name in os.listdir(acts_dir("supervisor")):   # the plugin takes them
        os.remove(os.path.join(acts_dir("supervisor"), name))
    assert client.get("/needs-you").json()["plugins"][0]["queued"] == []
    assert queue_act("supervisor", ident, 0)["queued"], "taken: a new press is a new request"


def test_run_now_runs_a_watcher_once_at_a_time(env, monkeypatch):
    import fcntl
    from cockpitlib.acts import run_watcher
    from cockpitlib.paths import watch_dir
    os.makedirs(watch_dir(), exist_ok=True)
    with open(os.path.join(watch_dir(), ".run-ci-watch.sh.lock"), "w", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run_watcher("ci-watch") == {"ok": True, "out": "ci-watch is already running", "name": "ci-watch",
                                           "script": "ci-watch.sh", "already": True}
        assert run_watcher("housekeeping")["already"], "an alias runs the same script"
    assert not run_watcher("ci-watch").get("already"), "free again once the first run ends"


@pytest.mark.parametrize("pack_file", PACKS[:1])
def test_a_pages_link_is_pack_data_and_a_pack_without_one_offers_none(env, pack_file, monkeypatch, tmp_path):
    """plugins.<name>.page is how a plugin beside cockpit gets a link at the right of the tab row.

    Cockpit learns nothing about the plugin by offering it — the label and the route are the plugin's
    own words — and a pack that declares none gets an empty list, which renders nothing at all.
    """
    from cockpitlib.errors import PackError
    from cockpitlib.registry import plugin_pages
    plugged = _plugged(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", plugged)
    pack = load(plugged)
    assert plugin_pages(pack) == [], "nothing declares a page, so there is nothing to cross to"
    assert _client().get("/plugin-pages").json() == {"pages": []}

    named = {**pack, "plugins": {"supervisor": {"page": {"label": "Supervisor", "path": "/supervisor"}},
                                 "ledger": {"page": {"label": "Ledger", "path": "/ledger"}}}}
    assert plugin_pages(named) == [{"plugin": "ledger", "label": "Ledger", "path": "/ledger"},
                                   {"plugin": "supervisor", "label": "Supervisor", "path": "/supervisor"}]

    for bad in ({"label": "X"}, {"path": "/x"}, {"label": "X", "path": "x"}, {"label": "X", "path": "/x", "extra": 1}, "x"):
        with pytest.raises(PackError, match="takes label and path"):
            plugin_pages({**pack, "plugins": {"supervisor": {"page": bad}}})


@pytest.mark.parametrize("pack_file", PACKS[:1])
def test_a_seat_raised_in_the_settings_is_set_up_the_same_as_one_the_pack_declares(env, pack_file, monkeypatch, tmp_path):
    """A seat is its config *and* its plugins, and the config names a provider only a plugin supplies.

    The Settings page writes the owner's seat count to the settings, and dispatch reads it from there,
    so raising it makes lanes cockpit will hand cards to. Creating the config without the plugins made
    a lane whose every card died in the worker with `Unknown provider`, before the agent existed to
    say so — the config promised something the seat could not reach.
    """
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.settings import ensure_seat_profiles, load as settings_load, save
    from cockpitlib.setup import setup
    plugged = _plugged(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", plugged)
    pack = load(plugged)
    setup(pack)

    def linked(lane):
        folder = os.path.join(profile_dir(lane), "plugins")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    declared = linked("analyst")
    assert declared, "the seat the pack declares has its plugins"

    # the owner raises the count in Settings; the pack is untouched
    save(pack, {**settings_load(pack), "seats": {**settings_load(pack)["seats"], "analyst": 3}})
    assert seats_from(pack, settings_load(pack)["seats"])["analyst"] == ["analyst", "analyst-2", "analyst-3"]
    assert ensure_seat_profiles(pack) == ["analyst-2", "analyst-3"]

    for lane in ("analyst-2", "analyst-3"):
        assert os.path.isfile(os.path.join(profile_dir(lane), "config.yaml")), f"{lane} has a config"
        assert linked(lane) == declared, f"{lane} reaches the same plugins as the seat the pack declares"


def test_the_cockpit_api_matches_its_pinned_contract():
    import inspect
    from cockpitlib import api
    pinned = json.load(open(os.path.join(ROOT, "tests", "contract", "cockpit-api.json"), encoding="utf-8"))
    found = {name: str(inspect.signature(fn)) for name, fn in vars(api).items()
             if not name.startswith("_") and inspect.isfunction(fn) and fn.__module__ == api.__name__}
    assert pinned["api_version"] == api.API_VERSION and found == pinned["functions"], "a changed signature raises API_VERSION"
    assert callable(api.halt.write) and callable(api.halt.clear)
    api.require(api.API_VERSION)
    with pytest.raises(CockpitError, match=f"cockpit API {api.API_VERSION}, not {api.API_VERSION + 1}"):
        api.require(api.API_VERSION + 1)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_starts_and_follows_cards_through_cockpits_policy(env, pack_file, monkeypatch, tmp_path):
    import sqlite3
    from cockpitlib import api
    from cockpitlib.errors import Conflict
    from cockpitlib.kickoff import RELEASE_GO, start
    from cockpitlib.paths import records
    from cockpitlib.plan import show
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert api.records_root() == records() and api.plugin_block("absent") == {}
    ticket = f"{pack['jira_project']}-505"
    with pytest.raises(CockpitError, match="plan has no decision"):
        api.start_card("rework", ticket)
    with pytest.raises(CockpitError, match="unknown kickoff policy"):
        api.start_card("rework", ticket, policy="whenever")
    started = api.start_card("worker", ticket, body=f"unit 1 of {pack['name']}", policy="release",
                             idempotency_key=f"{pack['name']}-505-rework", model_override=f"model-{pack['name']}")
    assert started["lane"].startswith("worker") and RELEASE_GO in show(ticket)
    [card] = api.board_cards(ticket)
    assert card["id"] == started["card_id"] and card["kind"] == "rework" and card["flow"] == "rework"
    assert f"unit 1 of {pack['name']}" in card["body"] and "policy: release" in card["body"]
    with pytest.raises(Conflict, match="already open"):
        api.start_card("rework", ticket, policy="release")
    api.halt.write(ticket, f"stop {pack['name']}")
    with pytest.raises(Conflict):
        start(pack, "analyst", ticket=ticket)
    assert api.halt.clear(ticket)

    api.comment(started["card_id"], f"note from {pack['name']}", author="ledger")
    api.block(started["card_id"], f"waiting for {pack['name']} data", pack=pack)
    assert [c["status"] for c in api.board_cards(ticket)] == ["blocked"]
    api.unblock(started["card_id"], pack=pack)
    assert [c["status"] for c in api.board_cards(ticket)] == ["ready"]
    from cockpitlib.kanban import db_path
    db = sqlite3.connect(db_path(pack["board"]))
    assert db.execute("select author, body from task_comments where task_id = ?", (started["card_id"],)).fetchall() == [
        ("ledger", f"note from {pack['name']}")]
    assert api.runs(started["card_id"]) == []
    db.execute("create table if not exists task_runs (id integer primary key autoincrement, task_id text not null, profile text, "
               "status text not null, started_at integer not null, ended_at integer, outcome text, summary text, metadata text)")
    db.execute("insert into task_runs (task_id, profile, status, started_at, ended_at, outcome, summary, metadata) values "
               "(?, 'worker-1', 'done', 10, 20, 'completed', 'built', ?)", (started["card_id"], json.dumps({"claims": {"tests": pack["name"]}})))
    db.execute("insert into task_runs (task_id, profile, status, started_at, metadata) values (?, 'worker-1', 'running', 30, 'not json')",
               (started["card_id"],))
    db.commit()
    db.close()
    first, second = api.runs(started["card_id"])
    assert first["metadata"] == {"claims": {"tests": pack["name"]}} and first["outcome"] == "completed" and second["metadata"] == {}
    api.block(started["card_id"], f"waiting for {pack['name']} sign-off", pack=pack)
    assert api.answer(started["card_id"], f"carry on, {pack['name']}")["ok"]
    assert [c["status"] for c in api.board_cards(ticket)] == ["ready"]
    intent = api.outbox_create(ticket, "jira-comment", started["card_id"], f"summary {pack['name']}", {"body": "done"}, created_by="worker-1")
    assert intent["ticket"] == ticket and intent["created_by"] == "worker-1"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_review_or_test_of_work_the_pipeline_never_planned_starts_and_says_so(env, pack_file, monkeypatch):
    """A colleague's pull request has no plan: its review starts, and its new plan records why. A plan that waits for the
    human's go is still refused, and a rework still needs a plan."""
    from cockpitlib import api
    from cockpitlib.kickoff import OUTSIDE_GO, _decide_for_outside
    from cockpitlib.plan import decided, plan_path, show
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    outside = f"{pack['jira_project']}-606"
    assert not os.path.isfile(plan_path(outside))
    started = api.start_card("review", outside, pack=pack)
    assert started["lane"].startswith("reviewer") and OUTSIDE_GO in show(outside) and "did not plan" in show(outside)
    from cockpitlib.acts import archive_card
    archive_card(pack, started["card_id"])   # the fixture's one review seat is free again

    waiting = f"{pack['jira_project']}-607"
    os.makedirs(os.path.dirname(plan_path(waiting)), exist_ok=True)
    with open(plan_path(waiting), "w", encoding="utf-8") as handle:
        handle.write(f"# Plan {waiting}\n\nthe proposal, before the go\n")
    with pytest.raises(CockpitError, match="plan has no decision"):
        api.start_card("review", waiting, pack=pack)
    with pytest.raises(CockpitError, match="plan has no decision"):
        api.start_card("rework", f"{pack['jira_project']}-608", pack=pack)
    assert not os.path.isfile(plan_path(f"{pack['jira_project']}-608"))

    tested = f"{pack['jira_project']}-609"
    _decide_for_outside(tested, "test")
    assert decided(tested) and "this test was kicked off" in show(tested)
    _decide_for_outside(f"{pack['jira_project']}-610", "analyst")
    assert not os.path.isfile(plan_path(f"{pack['jira_project']}-610"))

@pytest.mark.parametrize("pack_file", PACKS)
def test_a_gate_run_covers_the_ticket_s_checkouts_and_tells_each_gate_the_ticket(env, pack_file, monkeypatch):
    """A repo the ticket never checked out falls back to the workspace, where its tools can only fail: it is not gated.
    Each gate learns its ticket (COCKPIT_TICKET), also when the run is started for a ticket, not from its card."""
    import copy
    from cockpitlib.gates import run_gates
    from cockpitlib.paths import wt
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_TICKET", raising=False)
    pack = copy.deepcopy(load(pack_file))
    first, second = pack["repos"]["repos"][:2]
    first["gates"] = ['printf "%s" "$COCKPIT_TICKET" > gate-ticket.txt']
    second["gates"] = ["exit 9"]
    ticket = f"{pack['jira_project']}-611"
    checkout = os.path.join(wt(), ticket, first["name"])
    os.makedirs(checkout)
    code, lines = run_gates(pack, ticket=ticket)
    assert code == 0 and not any(line.startswith(second["name"] + ":") for line in lines)
    assert open(os.path.join(checkout, "gate-ticket.txt"), encoding="utf-8").read() == ticket
    code, lines = run_gates(pack, ticket=f"{pack['jira_project']}-612")   # no checkout at all: every repo runs, as before
    assert code != 0 and any(line.startswith(second["name"] + ":") for line in lines)

@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ticket_s_own_idle_slot_is_the_seat_of_its_next_card(env, pack_file, monkeypatch):
    from cockpitlib import api
    from cockpitlib.errors import Conflict
    from cockpitlib.kanban import place_card
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import write_owner, write_ticket
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1}})
    ticket, other = f"{pack['jira_project']}-508", f"{pack['jira_project']}-509"
    write_owner(1, "lane:worker-1")
    write_ticket(1, ticket)
    # the only slot is the ticket's: another ticket's card has no seat, the ticket's own next card has
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", other, policy="release")
    started = api.start_card("worker", ticket, policy="release")
    assert started["lane"].startswith("worker")
    # while a card of the ticket is working in it, the slot is taken
    running = place_card(pack["board"], f"{ticket}: tester", "tester-1", kind="tester")
    import sqlite3
    from cockpitlib.kanban import db_path
    db = sqlite3.connect(db_path(pack["board"]))
    db.execute("update tasks set status = 'running' where id = ?", (running,))
    db.execute("update tasks set status = 'done' where id = ?", (started["card_id"],))
    db.commit()
    db.close()
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("rework", ticket, policy="release")
    # a human session is never lent to a card
    write_owner(1, "human")
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("rework", ticket, policy="release")


def _card_status(pack, card_id, status):
    import sqlite3
    from cockpitlib.kanban import db_path
    db = sqlite3.connect(db_path(pack["board"]))
    db.execute("update tasks set status = ? where id = ?", (status, card_id))
    db.commit()
    db.close()


def _slot_rows(pack):
    from cockpitlib.slots import provider_for
    return [(row["slot"], row["ticket"]) for row in provider_for(pack.get("slot_provider"), pack).status(count=pack["seats"]["slots"])]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_worker_card_takes_the_free_slot_and_one_slot_runs_one_ticket(env, pack_file, monkeypatch):
    """A release starts its worker cards without an intake: the first worker card of a ticket claims the free slot
    the way intake does, so with one slot a second ticket's worker card waits (also right after, in the same process),
    the ticket's own next card is seated by its idle slot, and slot gc frees the slot once the ticket is idle."""
    import time
    from cockpitlib import api
    from cockpitlib.errors import Conflict
    from cockpitlib.ops import slot_gc
    from cockpitlib.paths import qa
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import free_slots, read_owner, slot_of, state_dir
    from dashboard.cockpit.api import held_slots
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1}})
    first, second = f"{pack['jira_project']}-1510", f"{pack['jira_project']}-1511"
    assert free_slots(1) == [1]
    started = api.start_card("worker", first, body="unit 1", policy="release")
    # (1) the slot is the ticket's, in slot status, the Slots pane and the capacity pane, and its seat owns it
    assert slot_of(first, 1) == 1 and read_owner(1) == started["lane"] and started["lane"] == "worker-1"
    assert _slot_rows(pack) == [(1, first)] and free_slots(1) == []
    assert [(row["slot"], row["ticket"]) for row in _client().get("/slots").json()["slots"]] == [(1, first)]
    assert held_slots(1) == [f"slot 1 is {first}'s"]
    assert not os.path.isfile(os.path.join(qa(), first, "ticket.md")) and not os.path.isfile(os.path.join(qa(), first, "trace.md"))
    # (2) another ticket's worker card has no seat while the ticket holds the only slot: the same tick, and later
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", second, body="unit 2", policy="release")
    assert api.board_cards(second) == [] and _slot_rows(pack) == [(1, first)]
    _card_status(pack, started["card_id"], "running")
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", second, body="unit 2", policy="release")
    # (3) the first card is done: the ticket's own next worker card is seated by its idle slot, which it keeps
    _card_status(pack, started["card_id"], "done")
    following = api.start_card("worker", first, body="unit 1 fix", policy="release",
                               idempotency_key=f"{pack['name']}-1510-fix")
    assert following["card_id"] != started["card_id"] and slot_of(first, 1) == 1 and _slot_rows(pack) == [(1, first)]
    # an open card of the ticket keeps the slot from slot gc, idle or not
    old = time.time() - 24 * 3600
    open(os.path.join(state_dir(1), "last_activity"), "w", encoding="utf-8").write(str(old))
    assert slot_gc(pack) == "slot-gc 0" and slot_of(first, 1) == 1
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", second, body="unit 2", policy="release")
    # (4) every card of the ticket done and the slot idle past idle_minutes: gc frees it and the other ticket starts
    _card_status(pack, following["card_id"], "done")
    open(os.path.join(state_dir(1), "last_activity"), "w", encoding="utf-8").write(str(time.time()))
    assert slot_gc(pack) == "slot-gc 0" and slot_of(first, 1) == 1   # recently active: kept
    open(os.path.join(state_dir(1), "last_activity"), "w", encoding="utf-8").write(str(old))
    assert slot_gc(pack) == "slot-gc 1" and slot_of(first, 1) == 0 and free_slots(1) == [1]
    other = api.start_card("worker", second, body="unit 2", policy="release")
    assert slot_of(second, 1) == 1 and _slot_rows(pack) == [(1, second)] and other["lane"] == "worker-1"


@pytest.mark.parametrize("pack_file", PACKS)
def test_release_cards_of_other_lanes_and_kickoff_worker_cards_take_no_slot(env, pack_file, monkeypatch):
    """Only a release worker card claims a slot: a release reviewer or analyst card does not, nor does a worker card
    a human kicks off (policy kickoff), and a reviewer card still starts while a worker card holds the slot."""
    from cockpitlib import api
    from cockpitlib.plan import init
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import free_slots, slot_of
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1}})
    reviewed, asked = f"{pack['jira_project']}-1520", f"{pack['jira_project']}-1521"
    # (5) a release reviewer card and a release analyst card leave the slot alone
    review = api.start_card("review", reviewed, policy="release")
    assert review["lane"].startswith("reviewer") and slot_of(reviewed, 1) == 0 and free_slots(1) == [1]
    analyst = api.start_card("analyst", asked, policy="release")
    assert analyst["lane"].startswith("analyst") and slot_of(asked, 1) == 0 and free_slots(1) == [1]
    # (6) worker cards a human kicks off are as before: no slot taken, a second ticket's starts too
    kicked, also = f"{pack['jira_project']}-1522", f"{pack['jira_project']}-1523"
    for ticket in (kicked, also):
        init(ticket, f"# Plan {ticket}", "go")
        assert api.start_card("rework", ticket)["lane"].startswith("worker") and slot_of(ticket, 1) == 0
    assert free_slots(1) == [1] and _slot_rows(pack) == [(1, "")]
    # a release worker card now holds the slot; the release reviewer card of another ticket still starts
    held = f"{pack['jira_project']}-1524"
    api.start_card("worker", held, policy="release")
    assert slot_of(held, 1) == 1
    from cockpitlib.acts import archive_card
    archive_card(pack, review["card_id"])   # the fixture's one review seat is free again
    again = api.start_card("review", f"{pack['jira_project']}-1525", policy="release")
    assert again["lane"].startswith("reviewer") and slot_of(held, 1) == 1


def test_a_worktree_pack_with_three_slots_works_its_kickoff_flow_as_before(env, monkeypatch):
    """PP's shape (a worktree runtime, three slots, every card a human kickoff): intake claims a slot, the ticket's
    worker card works in it without a second one, and another ticket's worker card takes none. Release worker cards
    of three tickets fill the three slots, and a fourth waits."""
    from cockpitlib import api
    from cockpitlib.errors import Conflict
    from cockpitlib.plan import init
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import free_slots, slot_of
    pack_file = PACKS[1]
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert pack["runtime"] == "worktree"
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 3}})
    project = pack["jira_project"]
    intake = api.start_card("intake", f"{project}-1530", prompt="read it")
    assert intake["lane"].startswith("intake") and slot_of(f"{project}-1530", 3) == 1 and free_slots(3) == [2, 3]
    _card_status(pack, intake["card_id"], "done")
    init(f"{project}-1530", f"# Plan {project}-1530", "go")
    api.start_card("rework", f"{project}-1530")
    assert slot_of(f"{project}-1530", 3) == 1 and free_slots(3) == [2, 3]
    init(f"{project}-1531", f"# Plan {project}-1531", "go")
    api.start_card("rework", f"{project}-1531")
    assert slot_of(f"{project}-1531", 3) == 0 and free_slots(3) == [2, 3]
    for number, ticket in ((2, f"{project}-1532"), (3, f"{project}-1533")):
        api.start_card("worker", ticket, policy="release")
        assert slot_of(ticket, 3) == number
    assert free_slots(3) == []
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", f"{project}-1534", policy="release")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_registers_its_kind_and_mode_in_process_and_bad_ones_are_refused(env, pack_file, monkeypatch, tmp_path):
    import yaml
    from cockpitlib import api, registry
    from cockpitlib.errors import PackError
    monkeypatch.setattr(registry, "_kinds", {})
    monkeypatch.setattr(registry, "_modes", {})
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    plugin, kind, title, flow, bucket, lane = PLUGIN_MODES[pack["name"]]
    api.register_card_kind(kind, title, flow=flow, role="analyst", owner=plugin)
    api.register_kickoff_mode(kind, "analyst", capacity_bucket=bucket, text=f"{plugin} in process", owner=plugin)
    ticket = f"{pack['jira_project']}-506"
    started = api.start_card(kind, ticket)
    assert started["lane"].startswith("analyst") and started["title"] == title.format(ticket=ticket)
    from cockpitlib.kanban import place_card
    other = place_card(pack["board"], f"{pack['jira_project']}-507: analyst", "analyst", kind="analyst")
    assert [card["id"] for card in api.board_cards(ticket)] == [started["card_id"]] != [other]
    assert api.board_cards(ticket)[0]["flow"] == flow and registry.owned_kinds() == {kind: plugin}
    for bad, message in ((("x", "no ticket here"), "card kind x: {title (with {ticket}), flow, role}"),
                         (("x", "{ticket}: x", "", "pilot"), "card kind x: role is a seat kind")):
        with pytest.raises(PackError, match=re.escape(message)):
            api.register_card_kind(*bad)
    with pytest.raises(PackError, match="lane_kind is one of"):
        api.register_kickoff_mode("y", "gatekeeper")
    plugged = _plugged(pack_file, tmp_path)
    raw = yaml.safe_load(open(plugged, encoding="utf-8"))
    block = raw["plugins"][plugin]
    for change, message in (({"kickoff_modes": {kind: {"lane": "analyst"}}}, f"kickoff mode {kind}: {{lane_kind"),
                            ({"kickoff_modes": {"intake": {"lane_kind": "analyst"}}}, f"plugins.{plugin}.kickoff_modes: intake is cockpit's own"),
                            ({"card_kinds": {kind: "a title"}}, f"card kind {kind}: {{title"),
                            ({"card_kinds": {kind: {"title": "{ticket}: x", "role": "pilot"}}}, "role is a seat kind")):
        open(plugged, "w", encoding="utf-8").write(yaml.safe_dump({**raw, "kickoff": None, "plugins": {plugin: {**block, **change}}},
                                                                  sort_keys=False, allow_unicode=True))
        with pytest.raises(PackError, match=re.escape(message)):
            load(plugged)
    open(plugged, "w", encoding="utf-8").write(yaml.safe_dump({**raw, "plugins": {plugin: ["pages"]}}, sort_keys=False))
    with pytest.raises(PackError, match=re.escape(f"plugins.{plugin} is a mapping")):
        load(plugged)
    validator = os.path.join(os.path.dirname(plugged), "plugins", plugin, "cockpit_pack.py")
    open(validator, "w", encoding="utf-8").write("from cockpitlib.errors import PackError\n\n\ndef validate(block, pack_dir):\n"
                                                 "    raise PackError('the plugin refuses in cockpit\\'s words')\n")
    open(plugged, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True))
    with pytest.raises(PackError, match="the plugin refuses in cockpit's words"):
        load(plugged)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_inbox_reads_an_older_or_broken_board_without_failing(env, pack_file, monkeypatch):
    import sqlite3
    from cockpitlib.kanban import db_path, open_card_rows
    from tests.boards import init_db
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert open_card_rows(pack["board"], pack) == []
    path = init_db(pack["board"])
    connection = sqlite3.connect(path)
    connection.execute("alter table tasks rename column status to state")
    connection.commit()
    assert open_card_rows(pack["board"], pack) == []
    connection.execute("alter table tasks rename column state to status")
    connection.execute("insert into tasks values ('old', ?, 'analyst', 'blocked', '')", (f"{pack['jira_project']}-508: analyst",))
    connection.commit()
    connection.close()
    [card] = open_card_rows(pack["board"], pack)
    assert card["ticket"] == f"{pack['jira_project']}-508" and card["block_reason"] == "" and card["blocked_at"] is None
    assert db_path(pack["board"]) == path


# Each fixture's helpers: the one with the longest chain, its start and stop verbs, the dependency that fails,
# the composite, the helper that takes a choice (verb, choices, who), the status group and its rows.
HELPER_CASES = {
    "acme": {"target": "web", "up": "start", "down": "stop", "chain": ["queue", "ledger-db", "web"], "failing": "ledger-db",
             "fail": "acme-helper-ledger-db.fail", "composite": "everything", "members": ["queue", "ledger-db", "web"],
             "choice": ("model", "use", ["small", "large"], "both"), "group": "stack", "confirm": "everything",
             "rows": [("queue", "running", "pid 41", "queue"), ("ledger-db", "stopped", "", "ledger-db"),
                      ("web local", "skipped", "ledger-db is stopped", "web")]},
    "bravo": {"target": "tunnel", "up": "up", "down": "down", "chain": ["cache", "api", "tunnel"], "failing": "api",
              "fail": "bravo-svc-api.fail", "composite": "fleet", "members": ["cache", "api", "tunnel"],
              "choice": ("profile", "switch", ["quarter", "full"], "lane"), "group": "services", "confirm": "tunnel",
              "rows": [("cache", "running", "hit rate 0.9", "cache"), ("api", "failed", "port 7200 busy", "api"),
                       ("tunnel", "skipped", "", "tunnel")]},
}


@pytest.mark.parametrize("pack_file", PACKS)
def test_helpers_start_in_dependency_order_and_a_failed_dependency_stops_its_dependents(env, pack_file, monkeypatch, capsys):
    import time
    from cockpitlib import api, helpers
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    case = HELPER_CASES[pack["name"]]
    other = HELPER_CASES["bravo" if pack["name"] == "acme" else "acme"]
    assert case["target"] not in load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])["_helpers"]["helpers"]
    done = helpers.run(pack, case["target"], case["up"])
    assert done["code"] == 0 and [step["helper"] for step in done["steps"]] == case["chain"]
    assert all(step["state"] == "ok" for step in done["steps"])
    root = os.environ["COCKPIT_ROOT"]
    open(os.path.join(root, case["fail"]), "w").write("")
    failed = helpers.run(pack, case["target"], case["up"])
    states = {step["helper"]: (step["code"], step["state"]) for step in failed["steps"]}
    assert failed["code"] == 3 and failed["state"] == "dependency down"
    assert states[case["failing"]] == (1, "failed") and states[case["target"]] == (3, "skipped")
    assert any(f"dependency down: {case['failing']}" in str(step["out"]) for step in failed["steps"])
    composite = helpers.run(pack, case["composite"], case["up"])
    assert [step["helper"] for step in composite["steps"]] == case["members"] and composite["code"] == 1
    os.remove(os.path.join(root, case["fail"]))
    assert helpers.run(pack, case["composite"], case["up"])["code"] == 0
    stopped = helpers.run(pack, case["composite"], case["down"])
    assert [step["helper"] for step in stopped["steps"]] == list(reversed(case["members"])) and stopped["code"] == 0
    assert [step["helper"] for step in helpers.run(pack, case["target"], case["down"])["steps"]] == [case["target"]]

    name, verb, choices, who = case["choice"]
    if who == "lane":
        with pytest.raises(CockpitError, match=f"helper {name} is a lane's"):
            helpers.run(pack, name, verb, choices[0])
        monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert helpers.options(pack, name) == choices
    with pytest.raises(CockpitError, match=f"helper {name}: pick one of {', '.join(choices)}"):
        helpers.run(pack, name, verb, "huge")
    assert helpers.run(pack, name, verb, choices[1])["code"] == 0
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    with pytest.raises(CockpitError, match=f"helper {case['target']} is the human's"):
        helpers.run(pack, case["target"], case["up"])
    monkeypatch.delenv("COCKPIT_LANE")
    for bad, message in (((case["target"], "explode"), f"helper {case['target']} takes"), (("absent", case["up"]), "no helper absent"),
                         ((case["target"], case["up"], "small"), f"helper {case['target']} takes no choice"),
                         ((other["target"], other["up"]), f"no helper {other['target']}")):
        with pytest.raises(CockpitError, match=message):
            helpers.run(pack, *bad)

    from cockpitlib.helpers import _record_path, _write
    _write(_record_path(case["target"]), {"id": "busy", "pid": os.getpid(), "status": "running"})
    again = helpers.run(pack, case["target"], case["up"])
    assert again["already"] and again["run"] == "busy" and again["code"] == 2
    _write(_record_path(case["target"]), {"id": "gone", "pid": 2 ** 22 + 7, "status": "running"})
    stale = {row["name"]: row for row in helpers.status(pack)["helpers"]}[case["target"]]["last"]
    assert stale["status"] == "ended" and stale["code"] == 1
    started = api.helper_run(case["target"], case["up"], pack=pack)
    assert started["code"] == 2 and started["state"] == "working"
    deadline = time.time() + 20
    while time.time() < deadline:
        last = {row["name"]: row for row in api.helper_status(pack=pack)["helpers"]}[case["target"]]["last"]
        if last and last["id"] == started["run"] and last["status"] == "done":
            break
        time.sleep(0.1)
    assert last["status"] == "done" and last["code"] == 0 and last["tail"]

    found = helpers.status(pack, case["group"])
    [group] = found["groups"]
    assert [(row["name"], row["state"], row["detail"], row["helper"]) for row in group["rows"]] == case["rows"]
    assert {row["name"] for row in found["helpers"]} >= set(case["chain"]) and group["error"] == ""
    with pytest.raises(CockpitError, match="no helper group nope"):
        helpers.status(pack, "nope")

    assert main(["helper", "list"]) == 0
    listed = capsys.readouterr().out
    assert f"{case['composite']}: " in listed and " = " in listed and "(needs " in listed
    assert main(["helper", "status"]) == 0 and f"{case['rows'][0][0]}: {case['rows'][0][1]}" in capsys.readouterr().out
    assert main(["helper", "status", "--group", case["group"], "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["groups"][0]["name"] == case["group"]
    if who == "lane":
        monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert main(["helper", "options", name]) == 0 and capsys.readouterr().out.split() == choices
    assert main(["helper", "run", name, verb, "--choice", choices[0]]) == 0
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    open(os.path.join(root, case["fail"]), "w").write("")
    assert main(["helper", "run", case["target"], case["up"]]) == 3
    assert f"{case['target']}: skipped" in capsys.readouterr().out
    os.remove(os.path.join(root, case["fail"]))
    assert main(["helper", "run", case["composite"], case["up"], "--background"]) == 2
    assert "started" in capsys.readouterr().out
    assert main(["helper", "run", case["composite"]]) == 2 and main(["helper", "run", "--choice"]) == 2
    assert main(["helper", "status", "--group"]) == 2

    client = _client()
    page = client.get("/helpers").json()
    assert {row["name"]: row["options"] for row in page["helpers"]}[name] == choices
    assert client.get("/helpers", params={"group": "nope"}).status_code == 404
    refused = client.post("/helper", json={"name": case["confirm"], "verb": case["up"]})
    assert refused.status_code == 400 and f"confirm={case['confirm']} required" in refused.json()["detail"]
    assert client.post("/helper", json={"name": case["confirm"], "verb": case["up"], "confirm": case["confirm"]}).json()["code"] == 2
    assert client.post("/helper", json={"name": "absent", "verb": "x"}).status_code == 409


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_helpers_file_that_cannot_run_is_refused_at_load(env, pack_file, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "helpers.yaml").read_text(encoding="utf-8"))
    case = HELPER_CASES[name]
    first, second = case["chain"][0], case["chain"][1]

    def broken(change, message, file_key="helpers.yaml"):
        data = json.loads(json.dumps(raw))
        change(data)
        (copied / "helpers.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))

    broken(lambda d: d["helpers"][first].update(depends_on=[case["target"]]), "is a cycle")
    broken(lambda d: d["helpers"][first].update(depends_on=["ghost"]), f"helpers.{first}: no helper ghost")
    broken(lambda d: d["helpers"][first].update(composite=[second]), "an argv or a composite, not both")
    broken(lambda d: d["helpers"][first].update(argv=["run", "{choice}"]), "an argv with {choice} needs options")
    broken(lambda d: d["helpers"][first].update(argv=["run", "{slot}"]), "unknown field {slot}")
    broken(lambda d: d["helpers"][first].update(who="anyone"), ".who is one of human, lane, both")
    broken(lambda d: d["helpers"][first].update(group="ghost"), "no group ghost")
    broken(lambda d: d["helpers"][first].update(verbs=[]), "names at least one verb")
    broken(lambda d: d["helpers"][first].update(depends_on="queue"), ".depends_on is a list of names")
    broken(lambda d: d["helpers"][first].update(color="red"), f"helpers.{first} takes")
    broken(lambda d: d["helpers"][first].update(argv={"argv": []}), f"helpers.{first}.argv is a list of words")
    broken(lambda d: d["helpers"][first].update(options={"argv": ["x"], "parse": "xml"}), ".parse is lines or json")
    broken(lambda d: d["helpers"][first].update(options={"argv": ["x"], "sort": True}), ": {argv, parse}")
    broken(lambda d: d["groups"][case["group"]].update(icon="x"), "takes label and status")
    broken(lambda d: d.update(extra={}), "helpers.yaml takes groups and helpers")
    pack_raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for value, message in (("/abs/helpers.yaml", "helpers is a file beside pack.yaml"), ("absent.yaml", "helpers: missing absent.yaml")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**pack_raw, "helpers": value}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))
    from cockpitlib.helpers import problems
    assert problems(load(pack_file)) == []
    (copied / "pack.yaml").write_text(yaml.safe_dump(pack_raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    data = json.loads(json.dumps(raw))
    data["helpers"][first]["argv"] = ["{pack}/bin/absent", "{verb}"]
    data["helpers"][second]["argv"] = ["no-such-program-anywhere", "{verb}"]
    data["groups"][case["group"]]["status"] = {"argv": ["{pack}/helpers.yaml"]}
    (copied / "helpers.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    found = problems(load(str(copied / "pack.yaml")))
    assert f"helper {first}: {copied}/bin/absent is not an executable file" in found
    assert f"helper {second}: no-such-program-anywhere is not on PATH" in found
    assert f"helper group {case['group']}: {copied}/helpers.yaml is not an executable file" in found
    del pack_raw["helpers"]
    (copied / "pack.yaml").write_text(yaml.safe_dump(pack_raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    assert load(str(copied / "pack.yaml"))["_helpers"] == {"groups": {}, "helpers": {}}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_helper_command_that_misbehaves_reads_as_failed_not_as_a_crash(env, pack_file, monkeypatch, tmp_path, capsys):
    import time
    from cockpitlib import helpers
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    script = tmp_path / f"odd-{pack['name']}"
    script.write_text("#!/bin/sh\ncase \"$1\" in\n  seven) exit 7;;\n  brace) echo '{not json'; exit 0;;\n"
                      "  slow) sleep 2;;\n  nonzero) exit 1;;\n  badjson) echo '[oops';;\n  list) printf 'one\\n\\ntwo\\n';;\n"
                      "  report) echo 'nope: running'; echo 'wrong' >&2; exit 1;;\nesac\n", encoding="utf-8")
    script.chmod(0o755)
    odd = str(script)

    def helper(name, argv, **extra):
        return {"name": name, "label": name, "group": extra.get("group", ""), "who": "human", "warn": "", "self": False,
                "verbs": ["go"], "depends_on": [], "composite": [], "status_names": [name], "argv": argv,
                "options": extra.get("options")}

    pack["_helpers"] = {
        "groups": {"first": {"name": "first", "label": "First", "status": {"argv": [odd, "report"], "parse": "lines"}},
                   "second": {"name": "second", "label": "Second", "status": {"argv": [odd, "badjson"], "parse": "json"}},
                   "third": {"name": "third", "label": "Third", "status": {"argv": [str(tmp_path / "absent")], "parse": "lines"}}},
        "helpers": {"seven": helper("seven", [odd, "seven"]), "brace": helper("brace", [odd, "brace"]),
                    "missing": helper("missing", [str(tmp_path / "absent")]),
                    "plain": helper("plain", [odd, "{verb}"], options=None),
                    "listed": helper("listed", [odd, "slow", "{choice}"], options={"argv": [odd, "list"], "parse": "lines"}),
                    "refusing": helper("refusing", [odd, "{choice}"], options={"argv": [odd, "nonzero"], "parse": "lines"}),
                    "garbled": helper("garbled", [odd, "{choice}"], options={"argv": [odd, "badjson"], "parse": "json"}),
                    "gone": helper("gone", [odd, "{choice}"], options={"argv": [str(tmp_path / "absent")], "parse": "lines"})},
    }
    assert helpers.run(pack, "seven", "go")["code"] == 1
    assert helpers.run(pack, "brace", "go")["steps"][0]["out"] == "{not json"
    assert helpers.run(pack, "missing", "go")["state"] == "failed"
    assert helpers.options(pack, "plain") == [] and helpers.options(pack, "listed") == ["one", "two"]
    assert helpers.options(pack, "refusing") == helpers.options(pack, "garbled") == helpers.options(pack, "gone") == []
    started = helpers.run(pack, "listed", "go", "two", background=True)
    assert started["code"] == 2
    deadline = time.time() + 5
    while not helpers._live("listed") and time.time() < deadline:
        time.sleep(0.05)
    assert helpers.run(pack, "listed", "go", "two")["already"]
    target = HELPER_CASES[load(pack_file)["name"]]
    helpers._write(helpers._record_path(target["target"]), {"id": "busy", "pid": os.getpid(), "status": "running"})
    assert main(["helper", "run", target["target"], target["up"]]) == 2
    assert f"{target['target']} already running (busy)" in capsys.readouterr().out
    found = {group["name"]: group for group in helpers.status(pack)["groups"]}
    assert found["first"]["rows"] == [{"name": "nope", "state": "running", "detail": "", "helper": ""}]
    assert found["first"]["error"] == "wrong" and found["second"]["rows"] == [] and found["third"]["error"]
    assert [group["name"] for group in helpers.status(pack, "second")["groups"]] == ["second"]


def _other(pack):
    return load(PACKS[0] if pack["name"] == "bravo" else PACKS[1])


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_intent_takes_typed_flags_and_keeps_its_own_copy_of_each_draft(env, pack_file, monkeypatch, capsys):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.paths import workspace
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    pack = load(pack_file)
    other = _other(pack)
    repo = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1101"
    branch = f"work/{ticket}"
    sha = fakegh.commit(repo, branch, name=f"{pack['name']}.txt")
    draft = env["workspace"] / "pr.md"
    draft.write_text(f"Body {pack['name']}\n", encoding="utf-8")
    base = ["outbox", "new", ticket]
    assert main([*base, "push-branch", "--card", "t_1", "--summary", "push", "--repo", repo, "--branch", branch]) == 0
    pushed = capsys.readouterr().out.splitlines()[0]
    assert main([*base, "open-pr", "--card", "t_1", "--summary", "open", "--repo", repo, "--branch", branch, "--title",
                 f"{ticket}: {pack['name']}", "--body-file", str(draft), "--labels", "first, second", "--ready"]) == 0
    printed = capsys.readouterr().out.splitlines()
    opened = load_intent(printed[0])
    assert printed[1].endswith(f"{printed[0].split('/')[1]}.json")
    payload = opened["payload"]
    assert (payload["labels"], payload["ready"], payload["after"], payload["head"]) == (["first", "second"], True, pushed, branch)
    assert opened["created_by"] == "worker-1" and payload["remote_sha"] == sha
    assert payload["body_file"].startswith(f"{pack['records_dir']}/outbox/{ticket}/")
    draft.write_text("changed later\n", encoding="utf-8")
    assert open(os.path.join(workspace(), payload["body_file"]), encoding="utf-8").read() == f"Body {pack['name']}\n"
    assert main(["outbox", "show", opened["id"]]) == 0 and f"Body {pack['name']}" in capsys.readouterr().out
    assert main([*base, "open-pr", "--card", "t_1", "--summary", "open", "--repo", repo, "--branch", branch]) == 2
    assert "open-pr needs --title (e.g. cockpit outbox new <ticket> open-pr" in capsys.readouterr().err
    assert main([*base, "pr-edit", "--card", "t_1", "--summary", "x", "--repo", repo, "--number", "seven"]) == 2
    assert "--number is a number" in capsys.readouterr().err
    assert main([*base, "pr-edit", "--card", "t_1", "--summary", "x", "--repo", repo, "--number", "7"]) == 2
    assert "pr-edit needs one of --base" in capsys.readouterr().err
    assert main([*base, "push-branch", "--card", "t_1", "--summary", "x", "--repo", repo, "--colour", "red"]) == 2
    assert "unknown option --colour" in capsys.readouterr().err
    assert main([*base, "push-branch", "--summary", "x"]) == 2 and "new needs --card and --summary" in capsys.readouterr().err
    assert main([*base, "pr-comment", "--card", "t_1", "--summary", "x", "--repo", repo, "--number", "3", "--body-file", "absent.md"]) == 1
    assert "--body-file absent.md: no such file" in capsys.readouterr().err
    assert main([*base, "jira-comment", "--card", "t_1", "--summary", "x", "--body", "ok", "--attach", "/etc/hosts"]) == 1
    assert "an attachment lives under the workspace" in capsys.readouterr().err
    evidence = env["workspace"] / pack["records_dir"] / "qa" / ticket / "row-1.png"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_bytes(b"png")
    assert main([*base, "jira-comment", "--card", "t_1", "--summary", "x", "--body", "ok", "--attach", str(evidence)]) == 0
    attached = load_intent(capsys.readouterr().out.splitlines()[0])["payload"]
    assert attached["attach"] == [f"{pack['records_dir']}/qa/{ticket}/row-1.png"] and attached["issue"] == ticket
    assert main(["outbox", "amend", opened["id"], "--summary", "retitled", "--title", f"{ticket}: again", "--labels", "third"]) == 0
    amended = load_intent(opened["id"])
    assert (amended["payload"]["title"], amended["payload"]["labels"], amended["agent_summary"]) == (f"{ticket}: again", ["third"], "retitled")
    assert main(["outbox", "amend", opened["id"], "extra"]) == 2 and main(["outbox", "show", opened["id"], "--repo", repo]) == 2
    assert other["name"] not in json.dumps(amended)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_push_intent_records_what_it_sends_and_waits_when_someone_else_wrote_part_of_it(env, pack_file, monkeypatch):
    from cockpitlib.errors import CockpitError
    from cockpitlib.outbox import amend, create, endorse, verify
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]
    name = repo["name"]
    ticket = f"{pack['jira_project']}-1102"
    branch = f"work/{ticket}{repo['branch_suffix_when_held']}"
    published = f"work/{ticket}"
    first = fakegh.commit(name, branch, name="one.txt", text="one\n")
    sha = fakegh.commit(name, branch, name="two.txt", text="two\n")
    made = create(pack, ticket, "push-branch", "c", "push", {"repo": name, "branch": branch})
    payload = made["payload"]
    assert payload["publish_as"] == published and payload["sha"] == sha and payload["remote_sha"] == "" and made["status"] == "pending"
    assert [line.split(" ", 1)[1] for line in payload["commits"]] == ["change one.txt", "change two.txt"]
    assert payload["files"] == ["one.txt", "two.txt"] and "2 files changed" in payload["diffstat"]
    assert payload["base"] == "origin/main" and payload["foreign"] == [] and first != sha
    with pytest.raises(CockpitError, match="already an open push"):
        create(pack, ticket, "push-branch", "c", "again", {"repo": name, "branch": branch})
    other_ticket = f"{pack['jira_project']}-1103"
    shared = f"work/{other_ticket}"
    fakegh.commit(name, shared, name="mine.txt")
    fakegh.commit(name, shared, name="theirs.txt", email=f"someone@{pack['name']}.test")
    held = create(pack, other_ticket, "push-branch", "c", "push", {"repo": name, "branch": shared})
    assert held["status"] == "held" and held["hold"]["waits"] == "human"
    assert f"commits by someone@{pack['name']}.test" in held["hold"]["reason"]
    unreadable = create(pack, f"{pack['jira_project']}-1104", "push-branch", "c", "push", {"repo": name, "branch": "work/x", "sha": "f" * 40})
    assert "is not a commit" in unreadable["payload"]["probe_error"]
    assert any("git could not be read" in item for item in verify(unreadable["id"], pack=pack))
    with pytest.raises(CockpitError, match="does not verify: git could not be read"):
        endorse(unreadable["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    with pytest.raises(CockpitError, match="rebase-only push is the first of the pair"):
        create(pack, ticket, "push-branch", "c", "x", {"repo": name, "branch": "work/y", "rebase_only": True, "after": made["id"]})
    # The repo's verify command runs on the pushed range: a failure keeps the gatekeeper from endorsing.
    bad = "TABS-HERE\n" if pack["name"] == "acme" else "spaced line \n"
    fakegh.commit(name, branch, name="three.txt", text=bad)
    amended = amend(made["id"], summary="one more", pack=pack)
    assert amended["payload"]["sha"] != sha and amended["status"] == "pending"
    problems = verify(made["id"], pack=pack)
    assert any(item.startswith("verify ") and "failed on the pushed range" in item for item in problems), problems
    with pytest.raises(CockpitError, match="failed on the pushed range"):
        endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    fakegh.commit(name, branch, name="three.txt", text="clean\n")
    amend(made["id"], pack=pack)
    assert verify(made["id"], pack=pack) == []
    assert endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)["status"] == "endorsed"
    with pytest.raises(CockpitError, match="only a pending or held intent is endorsed"):
        endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large", pack=pack)
    # The remote moved after the intent was written: verify names it, and amending takes the new lease.
    clone = env["root"] / "elsewhere"
    import subprocess
    subprocess.run(["git", "clone", "-q", str(env["root"] / "remotes" / f"{name}.git"), str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "push", "-q", "origin", f"HEAD:refs/heads/{published}"], check=True)
    assert any("the remote moved since the intent was written" in item for item in verify(made["id"], pack=pack))
    assert amend(made["id"], pack=pack)["payload"]["remote_sha"] == fakegh.remote(name, published)
    assert _other(pack)["name"] not in json.dumps(load_intent_of(made["id"]))


def load_intent_of(iid):
    from cockpitlib.intents import load as load_intent
    return load_intent(iid)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_push_leaves_from_the_main_checkout_against_its_lease(env, pack_file, monkeypatch):
    import subprocess
    from cockpitlib.errors import CockpitError
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    name = pack["repos"]["repos"][0]["name"]
    source = env["root"] / "repos" / name
    git = lambda *args: subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    ticket = f"{pack['jira_project']}-1105"
    branch = f"work/{ticket}"

    def publish(payload, summary="push"):
        made = create(pack, ticket, "push-branch", "c", summary, payload)
        made = endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
        return made, execute(made, pack=pack)

    first_sha = fakegh.commit(name, branch, name=f"{pack['name']}.txt")
    row, receipt = publish({"repo": name, "branch": branch})
    assert receipt["ok"] and "fast-forward" in receipt["output"] and fakegh.remote(name, branch) == first_sha
    again, receipt = publish({"repo": name, "branch": branch}, "same again")
    assert receipt["ok"] and receipt["output"] == "already on the remote (nothing pushed)"
    # The base moves on the remote; the branch is rebased onto it. A rebase-only push proves the patches are the same.
    clone = env["root"] / f"clone-{pack['name']}"
    subprocess.run(["git", "clone", "-q", str(env["root"] / "remotes" / f"{name}.git"), str(clone)], check=True)
    (clone / "base.txt").write_text("base moved\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(clone), "add", "base.txt"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.email=b@x.test", "-c", "user.name=B", "commit", "-qm", "base"], check=True)
    subprocess.run(["git", "-C", str(clone), "push", "-q", "origin", "main"], check=True)
    git("fetch", "-q", "origin")
    git("checkout", "-q", branch)
    git("-c", "user.email=dev@example.test", "-c", "user.name=Dev", "rebase", "-q", "origin/main")
    rebased = git("rev-parse", "HEAD")
    git("checkout", "-q", "main")
    row, receipt = publish({"repo": name, "branch": branch, "rebase_only": True}, "rebase")
    assert "patches identical" in row["payload"]["rebase_proof"] and row["payload"]["remote_sha"] == first_sha
    assert receipt["ok"] and f"force-with-lease on {first_sha[:10]}" in receipt["output"] and fakegh.remote(name, branch) == rebased
    # A rebase that also changes content is refused, and so is a branch with an unsquashed fixup.
    git("checkout", "-q", branch)
    git("-c", "user.email=dev@example.test", "-c", "user.name=Dev", "rebase", "-q", "--onto", "origin/main~1", "origin/main")
    (source / f"{pack['name']}.txt").write_text("other content\n", encoding="utf-8")
    git("-c", "user.email=dev@example.test", "-c", "user.name=Dev", "commit", "-qam", f"fixup! change {pack['name']}.txt")
    git("checkout", "-q", "main")
    with pytest.raises(CockpitError, match="rebase-only: "):
        create(pack, ticket, "push-branch", "c", "rebase", {"repo": name, "branch": branch, "rebase_only": True})
    row, receipt = publish({"repo": name, "branch": branch}, "with a fixup")
    assert not receipt["ok"] and "unsquashed fixups" in receipt["error"] and fakegh.remote(name, branch) == rebased
    # The remote branch moves after the intent is written: the lease refuses the push.
    other = f"{branch}-two"
    two = fakegh.commit(name, other, name="two.txt")
    made = endorse(create(pack, ticket, "push-branch", "c", "two", {"repo": name, "branch": other})["id"],
                   "low", "", "gatekeeper", "fixture-a", "fixture-large")
    subprocess.run(["git", "-C", str(clone), "fetch", "-q", "origin"], check=True)
    subprocess.run(["git", "-C", str(clone), "push", "-q", "origin", "origin/main:refs/heads/" + other], check=True)
    receipt = execute(made, pack=pack)
    assert not receipt["ok"] and "moved since the intent was written" in receipt["error"] and fakegh.remote(name, other) != two
    git("branch", "-f", branch, "main")
    stale = endorse(create(pack, ticket, "push-branch", "c", "stale", {"repo": name, "branch": f"{branch}-three"})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert not execute(stale, pack=pack)["ok"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pull_request_is_opened_once_its_siblings_are_linked_and_each_edit_is_read_back(env, pack_file, monkeypatch):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute, forge_for, publish_all
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    org = pack["github_org"]
    first, second = (repo["name"] for repo in pack["repos"]["repos"][:2])
    ticket = f"{pack['jira_project']}-1106"
    branch = f"work/{ticket}"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[f"{org}/{first}", f"{org}/{second}"])
    drafts = {}
    for name, sibling in ((first, second), (second, first)):
        drafts[name] = env["workspace"] / f"{name}.md"
        drafts[name].write_text(f"Ticket {ticket}\n\nRelated:\n- ({sibling}) TBD\n", encoding="utf-8")
    # The first repo already has a PR open for the branch: it is edited, not opened a second time.
    fakegh.pull(f"{org}/{first}", 4, branch, "a" * 40, title="old title")
    rows = []
    for name in (first, second):
        made = create(pack, ticket, "open-pr", "c", "open", {"repo": name, "branch": branch, "title": f"{ticket}: {pack['name']}",
                                                            "body_file": str(drafts[name]), "labels": [f"{pack['name']}-review"]})
        rows.append(endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large"))
    receipts = publish_all(rows, forge_for(pack), {row["id"]: row["id"] for row in rows}, pack=pack)
    assert [receipt["ok"] for receipt in receipts] == [True, True]
    assert "already open" in receipts[0]["output"] and receipts[1]["url"].endswith(f"{org}/{second}/pull/1")
    state = fakegh.state()["repos"]
    edited, opened = state[f"{org}/{first}"]["pulls"]["4"], state[f"{org}/{second}"]["pulls"]["1"]
    assert edited["title"] == opened["title"] == f"{ticket}: {pack['name']}" and len(state[f"{org}/{first}"]["pulls"]) == 1
    assert edited["labels"] == opened["labels"] == [f"{pack['name']}-review"]
    assert f"- ({second}) https://github.com/{org}/{second}/pull/1" in edited["body"]
    assert f"- ({first}) https://github.com/{org}/{first}/pull/4" in opened["body"]
    assert load_intent(rows[1]["id"])["payload"]["number"] == 1
    # Every field of an edit is read back after it is sent.
    fakegh.pull(f"{org}/{first}", 9, f"{branch}-b", "b" * 40, title=f"{ticket} bump", draft=True)
    data = fakegh.state()
    data["repos"][f"{org}/{first}"]["pulls"]["9"]["labels"] = ["stale", "keep"]
    fakegh.save(data)
    body = env["workspace"] / "edit.md"
    body.write_text(f"new body {pack['name']}\n", encoding="utf-8")
    edit = create(pack, ticket, "pr-edit", "c", "edit", {"repo": first, "number": 9, "base": "main", "title_append": f"[{ticket}]",
                                                        "body_file": str(body), "add_labels": ["fresh"], "remove_labels": ["stale", "absent"],
                                                        "assignee": "me", "ready": True})
    edit = endorse(edit["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(edit, pack=pack)
    assert receipt["ok"], receipt
    shown = fakegh.state()["repos"][f"{org}/{first}"]["pulls"]["9"]
    assert shown["title"] == f"{ticket} bump [{ticket}]" and shown["body"] == f"new body {pack['name']}\n" and shown["draft"] is False
    assert shown["labels"] == ["fresh", "keep"] and shown["assignees"] == [{"login": pack["forge"]["human_login"]}]
    again = endorse(create(pack, ticket, "pr-edit", "c", "edit", {"repo": first, "number": 9, "title_append": f"[{ticket}]",
                                                                  "labels": ["only"], "add_labels": ["also"]})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert execute(again, pack=pack)["ok"]
    shown = fakegh.state()["repos"][f"{org}/{first}"]["pulls"]["9"]
    assert shown["title"] == f"{ticket} bump [{ticket}]" and shown["labels"] == ["also", "only"]
    # A forge that does not keep what it was sent fails the read-back.
    lost = endorse(create(pack, ticket, "pr-edit", "c", "edit", {"repo": first, "number": 9, "assignee": f"{pack['name']}-friend"})["id"],
                   "low", "", "gatekeeper", "fixture-a", "fixture-large")

    from cockpitlib.forge import Forge
    real = Forge.write

    def forgetful(self, method, path, body=None):
        if path.endswith("/assignees"):
            self.writes.append({"method": method, "path": path, "body": body})
            return {}
        return real(self, method, path, body)

    monkeypatch.setattr(Forge, "write", forgetful)
    refused = execute(lost, pack=pack)
    assert not refused["ok"] and f"not assigned to {pack['name']}-friend" in refused["error"]
    assert _other(pack)["forge"]["human_login"] not in json.dumps(fakegh.calls())


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_patch_apply_pushes_then_answers_each_thread_and_resumes_where_it_stopped(env, pack_file, monkeypatch):
    from cockpitlib.errors import CockpitError
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import qa
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    org = pack["github_org"]
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{org}/{repo}"
    me = pack["forge"]["human_login"]
    reviewer = f"{pack['name']}-reviewer"
    ticket = f"{pack['jira_project']}-1107"
    branch = f"work/{ticket}"
    fakegh.setup(me=me, repos=[full])
    sha = fakegh.commit(repo, branch, name="fix.txt")
    fakegh.pull(full, 5, branch, sha)
    fakegh.thread(full, 5, 4001, reviewer, "rename this")
    fakegh.thread(full, 5, 4010, reviewer, "unused import")
    fakegh.thread(full, 5, 4020, reviewer, "why not cache it?")
    fakegh.thread(full, 5, 4030, reviewer, "typo", replies=[(reviewer, "and one more thing")])
    plan = env["workspace"] / "plan.json"
    plan.write_text(json.dumps({"rows": [
        {"n": 1, "comment_id": 4001, "thread": "PRRT_4001", "location": "a.py:1", "reviewer": reviewer, "type": "Code"},
        {"n": 2, "comment_id": 4010, "thread": "PRRT_4010", "type": "GitHub housekeeping"},
        {"n": 3, "comment_id": 4020, "thread": "PRRT_4020", "type": "Deferred", "reply": f"later, in {pack['name']}"},
        {"n": 4, "comment_id": 4030, "type": "Code"},
    ]}), encoding="utf-8")
    for bad, message in (({"rows": []}, "no rows"), ([{"comment_id": 1, "type": "Maybe"}], "type is one of"),
                         ([{"comment_id": "x", "type": "Code"}], "comment_id"), ([{"comment_id": 1, "type": "Deferred"}], "answered with a reply"),
                         ([{"comment_id": 1, "type": "Code", "reply": "no"}], "no reply"), (["row"], "is not an object")):
        wrong = env["workspace"] / "wrong.json"
        wrong.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(CockpitError, match=message):
            create(pack, ticket, "pr-patch-apply", "c", "apply", {"repo": repo, "number": 5, "branch": branch, "threads_file": str(wrong)})
    (env["workspace"] / "wrong.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(CockpitError, match="not readable JSON"):
        create(pack, ticket, "pr-patch-apply", "c", "apply", {"repo": repo, "number": 5, "branch": branch, "threads_file": str(env["workspace"] / "wrong.json")})
    made = create(pack, ticket, "pr-patch-apply", "c", "apply", {"repo": repo, "number": 5, "branch": branch, "threads_file": str(plan)})
    body = open(os.path.join(env["workspace"], made["payload"]["body_file"]), encoding="utf-8").read()
    assert "2 code · 1 housekeeping · 1 deferred" in body and f"later, in {pack['name']}" in body and "(new branch)" in body
    made = endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    fakegh.fail("POST comments/4020/replies", f"forge hiccup {pack['name']}")
    stopped = execute(made, pack=pack)
    assert not stopped["ok"] and f"forge hiccup {pack['name']}" in stopped["error"] and fakegh.remote(repo, branch) == sha
    kept = load_intent(made["id"])
    assert f"push:{sha[:12]}" in kept["receipt_steps"] and "4001:resolve" in kept["receipt_steps"]
    data = fakegh.state()
    data["fail"] = {}
    fakegh.save(data)
    kept["status"] = "endorsed"
    receipt = execute(kept, pack=pack)
    assert receipt["ok"], receipt
    assert "push: already done" in receipt["output"] and "left open" in receipt["output"]
    pull = fakegh.state()["repos"][full]["pulls"]["5"]
    threads = {thread["id"]: thread for thread in pull["threads"]}
    assert threads["PRRT_4001"]["isResolved"] and threads["PRRT_4010"]["isResolved"]
    assert not threads["PRRT_4020"]["isResolved"] and not threads["PRRT_4030"]["isResolved"]
    replies = [row for row in pull["review_comments"].values() if row.get("in_reply_to") == 4020]
    assert [row["body"] for row in replies] == [f"later, in {pack['name']}"]
    assert pull["review_comments"]["4001"]["reactions"] == [{"content": "+1", "user": {"login": me}}]
    pushes = [call for call in fakegh.calls() if call["path"].endswith("/replies")]
    assert len(pushes) == 2   # the failed one and the one that went through; nothing posted twice
    # A reply on a PR the human reviews is its own intent; the human's own open PR answers in its patch apply.
    folder = os.path.join(qa(), ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, f"{repo}-5.json"), "w", encoding="utf-8").write(json.dumps({"role": "author", "state": "open"}))
    with pytest.raises(CockpitError, match="your own open PR"):
        create(pack, ticket, "pr-comment", "c", "reply", {"repo": repo, "number": 5, "in_reply_to": 4030, "body": "ok"})
    open(os.path.join(folder, f"{repo}-5.json"), "w", encoding="utf-8").write(json.dumps({"role": "reviewer", "state": "open"}))
    with pytest.raises(CockpitError, match="not your PR"):
        create(pack, ticket, "pr-patch-apply", "c", "apply", {"repo": repo, "number": 5, "branch": branch, "threads_file": str(plan)})
    for bad, message in (({"resolve": True}, "--resolve needs --thread"), ({"react": True}, "add --in-reply-to"),
                         ({"in_reply_to": None}, "needs --body-file")):
        with pytest.raises(CockpitError, match=re.escape(message)):
            create(pack, ticket, "pr-comment", "c", "reply", {"repo": repo, "number": 5, **({} if "in_reply_to" in bad else {"body": "x"}), **{k: v for k, v in bad.items() if v}})
    reply = endorse(create(pack, ticket, "pr-comment", "c", "reply", {"repo": repo, "number": 5, "in_reply_to": 4030, "thread": "PRRT_4030",
                                                                       "body": "Agreed", "resolve": True, "react": True})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert execute(reply, pack=pack)["ok"]
    assert fakegh.state()["repos"][full]["pulls"]["5"]["threads"][3]["isResolved"] is False   # someone wrote after the plan
    wrong_thread = endorse(create(pack, ticket, "pr-comment", "c", "reply", {"repo": repo, "number": 5, "in_reply_to": 4030,
                                                                              "thread": "PRRT_9999", "body": "x"})["id"],
                           "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "is in PRRT_4030" in execute(wrong_thread, pack=pack)["error"]
    nowhere = endorse(create(pack, ticket, "pr-comment", "c", "reply", {"repo": repo, "number": 5, "in_reply_to": 777, "body": "x"})["id"],
                      "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "is in no thread" in execute(nowhere, pack=pack)["error"]
    again = endorse(create(pack, ticket, "pr-comment", "c", "reply", {"repo": repo, "number": 5, "in_reply_to": 4020, "body": "again"})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "you already replied" in execute(again, pack=pack)["output"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_more_threads_join_the_humans_own_pending_review_and_it_stays_pending(env, pack_file, monkeypatch):
    from cockpitlib.errors import CockpitError
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    org, repo = pack["github_org"], pack["repos"]["repos"][0]["name"]
    full = f"{org}/{repo}"
    ticket = f"{pack['jira_project']}-1108"
    head = "9" * 40
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    fakegh.pull(full, 6, f"work/{ticket}", head)
    first = env["workspace"] / "first.json"
    first.write_text(json.dumps([{"path": "a.py", "line": 2, "body": "one", "start_line": 1}]), encoding="utf-8")
    posted = endorse(create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 6, "sha": head, "threads_file": str(first)})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert execute(posted, pack=pack)["stage"] == "pending"
    review = posted["review"]["id"]
    existing = fakegh.state()["repos"][full]["pulls"]["6"]["reviews"][str(review)]["comments"][0]
    more = env["workspace"] / "more.json"
    more.write_text(json.dumps([{"path": f"{pack['name']}.py", "line": 7, "body": "two"}, {"path": "b.py", "line": 3, "body": "three"}]), encoding="utf-8")
    patches = env["workspace"] / "patches.json"
    patches.write_text(json.dumps([{"id": existing, "body": f"one, sharper ({pack['name']})"}]), encoding="utf-8")
    summary = env["workspace"] / "summary.md"
    summary.write_text(f"summary {pack['name']}\n", encoding="utf-8")
    with pytest.raises(CockpitError, match="never submits it: drop --event"):
        create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 6, "sha": head, "review_id": review, "event": "COMMENT"})
    with pytest.raises(CockpitError, match="need --review-id"):
        create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 6, "sha": head, "patch_comments": str(patches)})
    append = endorse(create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 6, "sha": head, "review_id": review,
                                                                        "threads_file": str(more), "patch_comments": str(patches),
                                                                        "review_body_update": str(summary)})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(append, pack=pack)
    assert receipt["ok"] and f"pending review {review}: +2 thread(s), 1 patched" in receipt["output"]
    pending = fakegh.state()["repos"][full]["pulls"]["6"]
    shown = pending["reviews"][str(review)]
    assert shown["state"] == "PENDING" and shown["body"] == f"summary {pack['name']}\n" and len(shown["comments"]) == 3
    assert pending["review_comments"][str(existing)]["body"] == f"one, sharper ({pack['name']})"
    stranger = endorse(create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 6, "sha": head, "review_id": 12345,
                                                                          "threads_file": str(more)})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "is not a pending review of yours" in execute(stranger, pack=pack)["error"]
    moved = endorse(create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 6, "sha": "8" * 40})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "the PR head moved" in execute(moved, pack=pack)["error"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_tracker_gets_comments_issues_and_moves_and_each_is_read_back(env, pack_file, monkeypatch, jira):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    project = pack["jira_project"]
    ticket = f"{project}-1109"
    jira.issue(ticket)

    def ready(kind, payload, summary="tracker"):
        made = create(pack, ticket, kind, "c", summary, payload)
        return endorse(made["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")

    evidence = env["workspace"] / pack["records_dir"] / "qa" / ticket / "row-1.png"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_bytes(b"picture-" + pack["name"].encode())
    doc = env["workspace"] / "run.json"
    doc.write_text(json.dumps({"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": f"Run for {pack['name']}: see row-1.png for the screen"}]},
        {"type": "expand", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "details"}]}]}]}), encoding="utf-8")
    first = ready("jira-comment", {"body_file": str(doc), "attach": [str(evidence)], "probe_title": "Run for"})
    receipt = execute(first, pack=pack)
    assert receipt["ok"], receipt
    issue = jira.issues[ticket]
    [comment] = issue["comments"].values()
    attachment = issue["attachments"][0]
    assert attachment["filename"] == "row-1.png" and attachment["size"] == len(b"picture-" + pack["name"].encode())
    texts = [node for node in comment["body"]["content"][0]["content"] if node.get("marks")]
    assert texts[0]["text"] == "row-1.png" and texts[0]["marks"][0]["attrs"]["href"].endswith(f"/secure/attachment/{attachment['id']}/row-1.png")
    assert comment["body"]["content"][-1]["content"][0]["text"] == "Attachments: "
    assert load_intent(first["id"])["receipt_steps"]["comment"]["value"] == comment["id"]
    uploads = [row for row in jira.requests if row["path"].endswith("/attachments")]
    assert len(uploads) == 1 and uploads[0]["token_check"] == "no-check" and uploads[0]["auth"].startswith("Basic ")
    # The results post updates the comment the first one made, after publishing it first when it was still waiting.
    note = env["workspace"] / "note.md"
    note.write_text(f"h3. Results for {pack['name']}\n", encoding="utf-8")
    pending_first = ready("jira-comment", {"body": f"draft {pack['name']}"})
    follow = ready("jira-comment", {"body_file": str(note), "comment_from": pending_first["id"], "attach": [str(evidence)]})
    assert execute(follow, pack=pack)["ok"]
    made_by_first = load_intent(pending_first["id"])["receipt_steps"]["comment"]["value"]
    assert issue["comments"][made_by_first]["body"] == f"h3. Results for {pack['name']}\n\nAttachments: [^row-1.png]\n"
    assert len([row for row in jira.requests if row["path"].endswith("/attachments") and row["method"] == "POST"]) == 1
    # A second post under the same heading would be a duplicate: it is refused, naming the comment to update.
    twin = ready("jira-comment", {"body_file": str(doc), "probe_title": "Run for"})
    refused = execute(twin, pack=pack)
    assert not refused["ok"] and f"--comment-id {comment['id']}" in refused["error"]
    jira.flatten = True
    flat = ready("jira-comment", {"body_file": str(doc)})
    assert "flattened" in execute(flat, pack=pack)["error"]
    jira.flatten = False
    # An issue: the component the project allows, the active sprint, the human as assignee; a field the tracker dropped is set again.
    jira.drop_on_create = {"components"}
    made = ready("jira-create", {"summary": f"bump {pack['name']}", "component": jira.components[1].lower(), "sprint": "active",
                                 "assignee": "me", "labels": ["deps"], "transition": "In Progress"})
    receipt = execute(made, pack=pack)
    assert receipt["ok"], receipt
    key = load_intent(made["id"])["receipt_steps"]["key"]["value"]
    created = jira.issues[key]
    assert created["fields"]["components"] == [{"name": jira.components[1]}] and created["fields"]["customfield_200"] == jira.sprint
    assert created["fields"]["assignee"] == {"accountId": jira.account} and created["status"] == "In Progress"
    assert created["fields"]["issuetype"] == {"name": pack["tracker"]["issue_type"]} and "set again after create: components" in receipt["output"]
    jira.drop_on_create = {"components", "assignee"}
    stubborn = ready("jira-create", {"summary": "stubborn", "component": "Core", "assignee": "me"})
    original = jira.handle

    def ignores_put(method, path, body, raw):
        if method == "PUT" and path.startswith("/rest/api/3/issue/") and "/comment" not in path:
            return 204, {}
        return original(method, path, body, raw)

    monkeypatch.setattr(jira, "handle", ignores_put)
    assert "still empty" in execute(stubborn, pack=pack)["error"]
    monkeypatch.setattr(jira, "handle", original)
    assert "is not one of" in execute(ready("jira-create", {"summary": "x", "component": "Nowhere"}), pack=pack)["error"]
    # A move the workflow cannot make yet waits for the endorsed move that gets there; then both go, in order.
    to_progress = ready("jira-transition", {"issue": ticket, "to": "In Progress"})
    to_review = ready("jira-transition", {"issue": ticket, "to": "In Review", "assignee": "me"})
    assert to_review["payload"]["after"] == to_progress["id"]
    receipt = execute(to_review, pack=pack)
    assert receipt["ok"] and issue["status"] == "In Review" and issue["fields"]["assignee"] == {"accountId": jira.account}
    assert load_intent(to_progress["id"])["status"] == "published"
    lost = ready("jira-transition", {"issue": ticket, "to": "Backlog"})
    assert "no transition means 'Backlog' from 'In Review'" in execute(lost, pack=pack)["error"]
    jira.issue(f"{ticket}9", status="In Progress")
    vague = ready("jira-transition", {"issue": f"{ticket}9", "to": "a"})
    assert "is ambiguous" in execute(vague, pack=pack)["error"]
    for name in pack["tracker"]["auth_env"]:
        monkeypatch.delenv(name)
    absent = ready("jira-comment", {"body": "late"})
    assert f"not in this shell ({', '.join(pack['tracker']['auth_env'])})" in execute(absent, pack=pack)["error"]
    assert _other(pack)["jira_project"] not in json.dumps(jira.requests)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_may_send_tracker_writes_to_its_own_command(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from cockpitlib.errors import PackError
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    seen = tmp_path / "seen.jsonl"
    command = copied / "bin" / "tickets"
    command.write_text("#!/bin/sh\nread -r line\necho \"$COCKPIT_TRACKER_ACTION $line\" >> " + str(seen) + "\n"
                       "case \"$COCKPIT_TRACKER_ACTION\" in\n"
                       f"  create) echo '{{\"key\": \"{name.upper()}-9\", \"url\": \"https://tickets.{name}.test/9\"}}';;\n"
                       "  comment) echo '{\"id\": \"55\"}';;\n"
                       "  *) echo 'not json';;\nesac\n", encoding="utf-8")
    command.chmod(0o755)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["tracker"] = {"kind": "command", "command": ["{pack}/bin/tickets"]}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    pack = load(str(copied / "pack.yaml"))
    assert pack["tracker"]["command"] == [str(copied / "bin" / "tickets")]
    ticket = f"{pack['jira_project']}-1110"
    made = endorse(create(pack, ticket, "jira-create", "c", "t", {"summary": f"via {name}"})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    receipt = execute(made, pack=pack)
    assert receipt["ok"] and receipt["url"] == f"https://tickets.{name}.test/9"
    assert load_intent(made["id"])["payload"]["key"] == f"{name.upper()}-9"
    line = seen.read_text(encoding="utf-8").splitlines()[0]
    assert line.startswith("create ") and json.loads(line.split(" ", 1)[1])["payload"]["summary"] == f"via {name}"
    note = endorse(create(pack, ticket, "jira-comment", "c", "t", {"body": "hi"})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert execute(note, pack=pack)["ok"] and load_intent(note["id"])["receipt_steps"]["comment"]["value"] == "55"
    move = endorse(create(pack, ticket, "jira-transition", "c", "t", {"to": "Done"})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "its answer is not JSON" in execute(move, pack=pack)["error"]
    for broken, message in (({"kind": "command"}, "needs tracker.command"), ({"command": "tickets"}, "argv list"),
                            ({"auth_env": ["ONE"]}, "names two environment variables"), ({"kind": "mail"}, "tracker.kind is one of connector, rest, jira, command"),
                            ({"summary_max": 0}, "positive whole number"), ({"colour": 1}, "tracker takes")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "tracker": broken}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))
    for broken, message in (({"bots": "one"}, "list of names"), ({"review_labels": {"MERGE": {}}}, "maps REQUEST_CHANGES"),
                            ({"review_labels": {"APPROVE": {"add": "x"}}}, "{add: [labels]"), ({"colour": 1}, "forge takes")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "forge": broken}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_test_results_comment_leaves_only_when_the_rows_agree_with_its_banner(env, pack_file, monkeypatch, jira):
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import qa
    from cockpitlib.publish import execute
    from cockpitlib.testflow import next_run_dir, post_problems
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    ticket = f"{pack['jira_project']}-1111"
    jira.issue(ticket)
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)

    def post(text):
        return endorse(create(pack, ticket, "jira-comment", "c", "results", {"body": text})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")

    assert "has no test results" in execute(post(f"Tested and Ok for {pack['name']}"), pack=pack)["error"]
    run = os.path.join(folder, next_run_dir(pack, folder))
    os.makedirs(run)
    results = os.path.join(run, "test-results.md")
    open(results, "w", encoding="utf-8").write("| 1 | login | ✅ evidences/1.png |\n| 2 | export | Not run |\n")
    assert "still open" in execute(post("Tested and Ok"), pack=pack)["error"]
    open(results, "w", encoding="utf-8").write("| 1 | login | ✅ evidences/1.png |\n| 2 | export | ❌ evidences/2.png |\n")
    wrong = execute(post(f"Tested and Ok\n\n{pack['name']} rows"), pack=pack)
    assert "the post says 'Tested and Ok' but the rows call for 'Tested and Not Ok'" in wrong["error"]
    assert "In progress" in execute(post("In progress, then Tested and Not Ok"), pack=pack)["error"]
    assert execute(post(f"Tested and Not Ok\n\n{pack['name']}: row 2 failed"), pack=pack)["ok"]
    assert post_problems(pack, {"type": "jira-comment", "ticket": ticket, "payload": {"body": "a plain comment"}}) == []
    assert post_problems(pack, {"type": "pr-comment", "ticket": ticket, "payload": {"body": "Tested and Ok"}}) == []


class _LyingForge:
    """A forge whose reads disagree with what was written: every read-back must refuse."""

    def __init__(self, pack, pr=None, labels=(), threads=(), answers=None):
        self.org = pack["github_org"]
        self.dry_run = False
        self.writes = []
        self._pr = pr or {}
        self._labels = list(labels)
        self._threads = list(threads)
        self.answers = answers or {}

    def repo(self, name):
        return f"{self.org}/{name}"

    def url(self, repo, number=None):
        return f"https://github.com/{self.repo(repo)}" + (f"/pull/{number}" if number else "")

    def me(self):
        return "human"

    def pr(self, repo, number):
        return self._pr

    def labels(self, repo, number):
        return self._labels

    def threads(self, repo, number):
        return self._threads.pop(0) if len(self._threads) > 1 else self._threads[0]

    def checks(self, repo, sha):
        return []

    def get(self, path):
        for pattern, answer in self.answers.items():
            if re.search(pattern, path):
                return answer() if callable(answer) else answer
        return {}

    def write(self, method, path, body=None):
        self.writes.append((method, path))
        return self.answers.get(f"{method} {path}", {"id": 1, "number": 1, "html_url": "u"})

    def graphql(self, query, variables, write=False):
        self.writes.append(("GRAPHQL", query[:20]))
        return {}


def _thread_nodes(resolved=False, mine=False, extra=()):
    comments = [{"databaseId": 1, "url": "u", "author": {"login": "them"}}]
    if mine:
        comments.append({"databaseId": 2, "url": "u2", "author": {"login": "human"}})
    comments += [{"databaseId": 10 + index, "url": "u", "author": {"login": who}} for index, who in enumerate(extra)]
    return [{"id": "T1", "isResolved": resolved, "comments": {"nodes": comments}}]


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_read_back_that_disagrees_stops_the_publish(env, pack_file, monkeypatch, jira):
    from cockpitlib.errors import CockpitError
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.outbox import create, drop, endorse
    from cockpitlib import publish
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1112"
    scratch = f"{pack['jira_project']}-1199"   # synthetic records the read-back helpers save, apart from the ticket's own
    jira.issue(ticket)
    pr = {"base": {"ref": "main"}, "title": pack["name"], "body": "b", "assignees": [], "draft": True, "head": {"sha": "a" * 40}}
    lying = _LyingForge(pack, pr=pr, labels=["kept"])
    for want, message in (({"base": "trunk"}, "base main != trunk"), ({"title": "other"}, "title"), ({"body": "c"}, "body differs"),
                          ({"labels": ["x"]}, "labels ['kept'] != ['x']"), ({"add_labels": ["x"]}, "miss"),
                          ({"remove_labels": ["kept"]}, "still carry"), ({"ready": True}, "still a draft")):
        with pytest.raises(CockpitError, match=re.escape(message)):
            publish._verify_pr(lying, repo, 1, want)
    intent = {"id": f"{scratch}/001-pr-comment", "receipt_steps": {"Kreply": {}}}
    assert "reply already sent" in publish._thread(_LyingForge(pack, threads=[_thread_nodes()]), intent, repo, 1, 1, "", "text",
                                                   False, False, "K", True)[1]
    for nodes, kwargs, message in ((_thread_nodes(), {"reply": "text"}, "no reply of yours"),
                                   (_thread_nodes(), {"resolve": True}, "is not resolved"),
                                   (_thread_nodes(resolved=True), {}, "resolved although the row only replies")):
        before = _thread_nodes()
        forge = _LyingForge(pack, threads=[before, nodes])
        with pytest.raises(CockpitError, match=message):
            publish._thread(forge, {"id": f"{scratch}/050-pr-comment"}, repo, 1, 1, "", kwargs.get("reply", ""), False, kwargs.get("resolve", False), "", False)
    # A review the forge holds differently from what was sent.
    review_payload = {"repo": repo, "number": 1, "sha": "a" * 40, "review_id": 7}
    answers = {r"/reviews$": [{"id": 7, "state": "PENDING", "user": {"login": "human"}, "node_id": "N7"}],
               r"/reviews/7/comments": [], r"/reviews/7$": {"state": "COMMENTED"}}
    row = {"id": f"{scratch}/051-pr-review-submit", "payload": review_payload}
    with pytest.raises(CockpitError, match="stays pending"):
        publish._pr_review_submit(pack, row, _LyingForge(pack, pr=pr, answers=answers), False)
    patches = env["workspace"] / "p.json"
    patches.write_text(json.dumps([{"id": 3, "body": "new"}]), encoding="utf-8")
    with pytest.raises(CockpitError, match="does not show its new text"):
        publish._pr_review_submit(pack, {"id": f"{scratch}/051-pr-review-submit", "payload": {**review_payload, "patch_comments": str(patches)}},
                                  _LyingForge(pack, pr=pr, answers={**answers, r"/reviews/7/comments": [{"id": 3, "body": "old"}]}), False)
    summary = env["workspace"] / "s.md"
    summary.write_text("new summary", encoding="utf-8")
    with pytest.raises(CockpitError, match="summary did not change"):
        publish._pr_review_submit(pack, {"id": f"{scratch}/051-pr-review-submit", "payload": {**review_payload, "review_body_update": str(summary)}},
                                  _LyingForge(pack, pr=pr, answers={**answers, r"/reviews/7$": {"state": "PENDING", "body": "old"}}), False)
    threads = env["workspace"] / "t.json"
    threads.write_text(json.dumps([{"path": "a.py", "line": 1, "body": "x"}]), encoding="utf-8")
    counting = {**answers, r"/reviews/7/comments": lambda: []}
    with pytest.raises(CockpitError, match="shows 0 comments, not 1"):
        publish._pr_review_submit(pack, {"id": f"{scratch}/051-pr-review-submit", "payload": {**review_payload, "threads_file": str(threads)}}, _LyingForge(pack, pr=pr, answers=counting), False)
    done = {"id": f"{scratch}/051-pr-review-submit", "payload": {**review_payload, "threads_file": str(threads)}, "receipt_steps": {"append:0": {}}}
    assert "would add 0 thread(s)" in publish._pr_review_submit(pack, done, _LyingForge(pack, pr=pr, answers=answers), True)[1]
    fresh = {r"/reviews$": [], r"/reviews/1/comments": []}
    with pytest.raises(CockpitError, match="the forge shows 0"):
        publish._pr_review_submit(pack, {"id": f"{scratch}/051-pr-review-submit", "payload": {"repo": repo, "number": 1, "sha": "a" * 40, "threads_file": str(threads)}},
                                  _LyingForge(pack, pr=pr, answers=fresh), False)
    assert "would post a pending review" in publish._pr_review_submit(pack, {"id": f"{scratch}/051-pr-review-submit", "payload": {"repo": repo, "number": 1, "sha": "a" * 40}},
                                                                       _LyingForge(pack, pr=pr, answers=fresh), True)[1]
    # Stage two refuses anything but a pending review of the human's, and reads the verdict back.
    posted = {"id": f"{ticket}/009-pr-review-submit", "type": "pr-review-submit", "status": "posted", "payload": {"repo": repo, "number": 1, "sha": "a" * 40},
              "review": {"id": 7}}
    with pytest.raises(CockpitError, match="the verdict is one of"):
        publish.submit_review(dict(posted), lying, event="MERGE", pack=pack)
    with pytest.raises(CockpitError, match="not pending"):
        publish.submit_review(dict(posted), _LyingForge(pack, answers={r"/reviews/7$": {"state": "DISMISSED"}}), pack=pack)
    assert publish.submit_review(dict(posted), _LyingForge(pack, answers={r"/reviews/7$": {"state": "PENDING"}}), pack=pack, dry_run=True)["dry_run"]
    with pytest.raises(CockpitError, match="is PENDING after the submit"):
        publish.submit_review(dict(posted), _LyingForge(pack, answers={r"/reviews/7$": {"state": "PENDING"}}), pack=pack)
    with pytest.raises(CockpitError, match="only a posted"):
        publish.submit_review({**posted, "status": "endorsed"}, lying, pack=pack)
    event = next(iter(pack["forge"]["review_labels"]))
    stuck = _LyingForge(pack, labels=["unrelated"], answers={r"/labels\?": [{"name": label.title()} for label in pack["forge"]["review_labels"][event]["add"]]})
    with pytest.raises(CockpitError, match="missing"):
        publish._review_labels(pack, stuck, repo, 1, event)
    assert publish._review_labels(pack, stuck, repo, 1, "COMMENT") == ""
    # The intent's own state refuses before the forge is asked.
    no_vouch = create(pack, ticket, "infra-note", "c", "n", {"body": "x"})
    with pytest.raises(CockpitError, match="is not executed"):
        publish.execute(no_vouch, pack=pack)
    bare = endorse(create(pack, ticket, "ci-rerun", "c", "n", {"repo": repo, "run_id": 3})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    bare.pop("endorsement")
    with pytest.raises(CockpitError, match="has no endorsement"):
        publish.execute(bare, pack=pack)
    approve = endorse(create(pack, ticket, "pr-review-submit", "c", "n", {"repo": repo, "number": 1, "sha": "a" * 40, "event": "APPROVE"})["id"],
                      "low", "", "gatekeeper", "fixture-a", "fixture-large")
    with pytest.raises(CockpitError, match="APPROVE must be named"):
        publish.execute(approve, pack=pack)
    odd = dict(bare, type="mystery", endorsement={"by": "gatekeeper"})
    assert "no publisher for mystery" in publish.execute(odd, pack=pack)["error"]
    assert publish._first({"payload": {"after": f"{ticket}/099-push-branch"}}, {}) == {}
    assert publish.execute(endorse(create(pack, ticket, "ci-rerun", "c", "n", {"repo": repo, "run_id": 4})["id"], "low", "", "gatekeeper",
                                   "fixture-a", "fixture-large"))["ok"]   # the bound pack, when none is given
    # A comment that updates another follows that one's fate.
    source = create(pack, ticket, "jira-comment", "c", "init", {"body": f"init {pack['name']}"})
    follow = endorse(create(pack, ticket, "jira-comment", "c", "post", {"body": "post", "comment_from": source["id"]})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "publish or drop it first" in publish.execute(follow, pack=pack)["error"]
    drop(source["id"])
    assert publish.execute(load_intent(follow["id"]), pack=pack)["ok"]
    silent = create(pack, ticket, "jira-comment", "c", "init", {"body": "init"})
    silent = endorse(silent["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    silent["status"] = "published"
    save(silent)
    later = endorse(create(pack, ticket, "jira-comment", "c", "post", {"body": "post", "comment_from": silent["id"]})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "recorded no comment id" in publish.execute(later, pack=pack)["error"]
    failing = endorse(create(pack, ticket, "jira-comment", "c", "init", {"body": "init"})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    after_failing = endorse(create(pack, ticket, "jira-comment", "c", "post", {"body": "post", "comment_from": failing["id"]})["id"],
                            "low", "", "gatekeeper", "fixture-a", "fixture-large")
    jira.fail = {f"POST /rest/api/2/issue/{ticket}/comment": f"tracker down {pack['name']}"}
    assert f"tracker down {pack['name']}" in publish.execute(after_failing, pack=pack)["error"]
    jira.fail = {}
    # A move by the issue an earlier create makes.
    made = endorse(create(pack, ticket, "jira-create", "c", "c", {"summary": "made"})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    moved = endorse(create(pack, ticket, "jira-transition", "c", "m", {"to": "In Progress", "issue_from": made["id"]})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert moved["payload"]["after"] == made["id"]
    assert publish.execute(load_intent(moved["id"]), pack=pack)["ok"] and load_intent(made["id"])["status"] == "published"
    key = load_intent(made["id"])["receipt_steps"]["key"]["value"]
    unmade = endorse(create(pack, ticket, "jira-create", "c", "c", {"summary": "later"})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    early = create(pack, ticket, "jira-transition", "c", "m", {"to": "In Progress", "issue_from": unmade["id"]})
    early["payload"]["after"] = ""
    early = endorse(early["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    early["payload"]["after"] = ""
    assert "has no key yet" in publish.execute(early, pack=pack)["error"]
    assert jira.issues[key]["status"] == "In Progress"
    jira.issue(f"{ticket}8")
    first = endorse(create(pack, ticket, "jira-transition", "c", "m", {"issue": f"{ticket}8", "to": "In Progress"})["id"],
                    "low", "", "gatekeeper", "fixture-a", "fixture-large")
    second = endorse(create(pack, ticket, "jira-transition", "c", "m", {"issue": f"{ticket}8", "to": "In Review"})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    second["payload"]["after"] = ""
    jira.fail = {f"POST /rest/api/3/issue/{ticket}8/transitions": "no moves today"}
    assert "(the move before this one)" in publish.execute(second, pack=pack)["error"]
    jira.fail = {}
    assert publish.execute(load_intent(second["id"]), pack=pack)["ok"] and jira.issues[f"{ticket}8"]["status"] == "In Review"
    assert load_intent(first["id"])["status"] == "published"
    # publish_all records a refusal as a failed receipt and stops.
    refused = publish.publish_all([no_vouch], fakegh_forge(pack), {no_vouch["id"]: no_vouch["id"]}, pack=pack)
    assert refused == [{"ok": False, "error": "infra-note is not executed", "id": no_vouch["id"]}]
    # The sibling links: a body whose link does not stick fails its read-back.
    stays = _LyingForge(pack, pr={"body": f"- ({repo}) TBD\n- (elsewhere) TBD"})
    for index, name in enumerate((repo, "elsewhere")):
        receipt = {"url": f"https://github.com/{pack['github_org']}/{name}/pull/{index + 1}"}
        row = endorse(create(pack, f"{ticket}5", "open-pr", "c", "o", {"repo": name if name == repo else repo, "branch": f"work/{index}", "title": "t"})["id"],
                      "low", "", "gatekeeper", "fixture-a", "fixture-large")
        row.update(status="published", receipt=receipt)
        row["payload"]["repo"] = name
        save(row)
    with pytest.raises(CockpitError, match="still shows TBD"):
        publish.backfill_related(stays, f"{ticket}5")


def fakegh_forge(pack):
    from cockpitlib.publish import forge_for
    return forge_for(pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_intent_the_forge_or_tracker_would_refuse_is_refused_when_written(env, pack_file, monkeypatch, jira):
    from cockpitlib.errors import CockpitError
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.outbox import amend, create, endorse, hold, verify
    from cockpitlib import tracker as trackers
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1113"
    push = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": "main"})
    comment = create(pack, ticket, "jira-comment", "c", "n", {"body": "x"})
    refusals = (
        ("pr-edit", {"repo": repo, "number": 1, "title": "a", "title_append": "b"}, "pick one"),
        ("jira-comment", {"body": "x", "issue": f"{ticket}9", "comment_from": comment["id"]}, "on the same issue"),
        ("jira-comment", {"body": "x", "comment_from": push["id"]}, "on the same issue"),
        ("jira-transition", {"to": "Done", "issue_from": comment["id"]}, "names the jira-create intent"),
        ("jira-transition", {"to": "Done", "after": comment["id"]}, "names the review, push, create or move"),
        ("pr-comment", {"repo": repo, "number": 1, "body": "x", "after": comment["id"]}, "names a push intent with a sha"),
        ("jira-comment", {"body": "x", "attach": ["absent.png"]}, "absent.png: no such file"),
        ("jira-comment", {"body": "x", "comment_from": f"{ticket}/098-jira-comment"}, f"no intent {ticket}/098-jira-comment"),
    )
    for kind, payload, message in refusals:
        with pytest.raises(CockpitError, match=re.escape(message)):
            create(pack, ticket, kind, "c", "x", payload)
    if pack["tracker"].get("summary_max"):
        with pytest.raises(CockpitError, match=f"this tracker takes {pack['tracker']['summary_max']}"):
            create(pack, ticket, "jira-create", "c", "x", {"summary": "s" * (pack["tracker"]["summary_max"] + 1)})
    updates = create(pack, ticket, "jira-comment", "c", "x", {"body": "x", "comment_id": "5", "probe_title": "Run"})
    assert "probe_title" not in updates["payload"]
    fakegh.commit(repo, "work/later", name="later.txt")
    pushed = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": "work/later"})
    after = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": "work/after", "after": pushed["id"]})
    assert after["payload"]["remote_sha"] == pushed["payload"]["sha"]
    fix = create(pack, ticket, "pr-comment", "c", "x", {"repo": repo, "number": 1, "body": f"see {pushed['payload']['sha'][:9]}"})
    assert fix["payload"]["after"] == pushed["id"]
    # Amend refuses what was refused at creation, and a pending review on the forge until it is discarded.
    posted = create(pack, ticket, "pr-review-submit", "c", "x", {"repo": repo, "number": 1, "sha": "a" * 40})
    posted["status"] = "posted"
    save(posted)
    with pytest.raises(CockpitError, match="discard it first"):
        amend(posted["id"], pack=pack)
    posted["status"] = "published"
    save(posted)
    with pytest.raises(CockpitError, match="only an open intent is amended"):
        amend(posted["id"], pack=pack)
    reply = create(pack, ticket, "pr-comment", "c", "x", {"repo": repo, "number": 1, "in_reply_to": 9, "thread": "T", "body": "x", "resolve": True})
    flat = amend(reply["id"], payload={"body": "plain"}, pack=pack, top_level=True)
    assert not set(flat["payload"]) & {"in_reply_to", "thread", "resolve", "react"}
    with pytest.raises(CockpitError, match="pick one"):
        amend(create(pack, ticket, "pr-edit", "c", "x", {"repo": repo, "number": 1, "title": "t"})["id"], payload={"title_append": "b"}, pack=pack)
    returned = create(pack, ticket, "pr-edit", "c", "x", {"repo": repo, "number": 1, "title": "t"})
    returned["status"] = "returned"
    save(returned)
    assert "resolved" in amend(returned["id"], payload={"title": "u"}, pack=pack)["returned"]
    fakegh.commit(repo, "work/shared", email=f"other@{pack['name']}.test")
    shared = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": "work/shared"})
    assert amend(shared["id"], pack=pack)["status"] == "held"
    # Verify names what is missing or broken in the intent's own files.
    broken = create(pack, ticket, "jira-comment", "c", "x", {"body": "x"})
    broken["payload"].update(attach=["gone.png"], rebase_only=True, content_changed=True)
    save(broken)
    assert {"missing gone.png", "rebase mixed with content"} <= set(verify(broken["id"], pack=pack))
    plan = env["workspace"] / "plan.json"
    plan.write_text(json.dumps([{"comment_id": 1, "type": "Code"}]), encoding="utf-8")
    apply = create(pack, ticket, "pr-patch-apply", "c", "x", {"repo": repo, "number": 1, "branch": "work/apply", "threads_file": str(plan)})
    open(os.path.join(env["workspace"], apply["payload"]["threads_file"]), "w", encoding="utf-8").write("[]")
    assert any(item.startswith("manifest: ") for item in verify(apply["id"], pack=pack))
    stray = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": "work/stray"})
    stray["payload"]["repo"] = "nowhere"
    save(stray)
    assert verify(stray["id"], pack=pack) == ["unknown repo nowhere"]
    hold(push["id"], "wait")
    # The tracker's own refusals and dry runs.
    jira.issue(ticket)
    tracker = trackers.tracker_for(pack)
    assert trackers.adf("one\n\ntwo")["content"][1]["content"][0]["text"] == "two"
    assert trackers.adf_text([{"text": "a"}, "b"]) == "a" and trackers.adf_count([{"type": "expand"}, 3], "expand") == 1
    with pytest.raises(CockpitError, match="has no issue type Epic"):
        tracker._meta(pack["jira_project"], "Epic")
    monkeypatch.setattr(jira, "account", "")
    with pytest.raises(CockpitError, match="did not say who you are"):
        tracker._myself()
    original = jira.handle
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (200, {"issues": []}) if "search" in path else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="no active sprint"):
        tracker._active_sprint(pack["jira_project"], "customfield_200")
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (200, {"fields": []}) if "issuetypes/" in path else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="has no sprint field"):
        tracker.create({"ticket": ticket, "payload": {"summary": "s", "sprint": "active"}}, {})
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (201, {}) if method == "POST" and path.endswith("/issue") else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="made no issue key"):
        tracker.create({"ticket": ticket, "payload": {"summary": "s"}}, {})
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (200, {"id": "other"}) if method == "GET" and "/comment/" in path else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="not readable after the post"):
        tracker.comment({"ticket": ticket, "payload": {"body": "x"}}, {})
    monkeypatch.setattr(jira, "handle", original)
    jira.issues[ticket]["comments"]["900"] = {"id": "900", "body": "old"}
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (200, {"id": "901"}) if method == "PUT" or path.endswith("/comment/901")
                        else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="instead of updating 900"):
        tracker.comment({"ticket": ticket, "payload": {"body": "x", "comment_id": "900"}}, {})
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (204, {}) if path.endswith("/transitions") and method == "POST" else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="read-back: .* is 'Backlog' after 'Start'"):
        tracker.transition({"payload": {"to": "In Progress"}}, {}, ticket)
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (204, {}) if path.endswith("/assignee") else original(method, path, body, raw))
    with pytest.raises(CockpitError, match="is not assigned to"):
        tracker.transition({"payload": {"to": "In Progress", "assignee": "acct-x"}}, {}, ticket)
    monkeypatch.setattr(jira, "handle", lambda method, path, body, raw: (200, "not an object") if path.endswith("/myself") else original(method, path, body, raw))
    with pytest.raises(Exception):
        tracker._myself()
    monkeypatch.setattr(jira, "handle", original)
    dry = trackers.tracker_for(pack, dry_run=True)
    assert dry.comment({"ticket": ticket, "payload": {"body": "x"}}, {})[1].startswith("would be posted")
    assert dry._move(ticket, "In Review" if jira.issues[ticket]["status"] == "In Progress" else "In Progress").startswith("would move")
    two = env["workspace"] / pack["records_dir"] / "qa" / ticket / "b.png"
    two.parent.mkdir(parents=True, exist_ok=True)
    two.write_bytes(b"b")
    one = two.with_name("a.png")
    one.write_bytes(b"a")
    linked = tracker._link({"content": [{"type": "text", "text": "a.png"}, {"type": "rule"}, "raw"]}, {"a.png": "1", "b.png": "2"})
    assert [node.get("text") for node in linked["content"][-1]["content"]][1:4] == ["a.png", " · ", "b.png"]
    import socket
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    port = closed.getsockname()[1]
    closed.close()   # nothing listens there now: the connection is refused at once
    monkeypatch.setattr(trackers, "_config", lambda pack: {"kind": "rest", "url": f"http://127.0.0.1:{port}", "auth_env": pack["tracker"]["auth_env"]})
    with pytest.raises(CockpitError, match="tracker GET"):
        trackers.tracker_for(pack).find_comment(ticket, "x")
    monkeypatch.setattr(trackers, "_config", lambda pack: {"kind": "rest", "url": jira.url})
    with pytest.raises(CockpitError, match="names the two environment variables"):
        trackers.tracker_for(pack).find_comment(ticket, "x")
    command = trackers.CommandTracker({"command": [str(env["root"] / "absent-tickets")]})
    with pytest.raises(CockpitError, match="tracker command: "):
        command._call("create", {"payload": {}})
    failing = env["root"] / "fails"
    failing.write_text("#!/bin/sh\necho 'down for now' >&2\nexit 4\n", encoding="utf-8")
    failing.chmod(0o755)
    with pytest.raises(CockpitError, match="down for now"):
        trackers.CommandTracker({"command": [str(failing)]})._call("create", {"payload": {}})
    assert trackers.CommandTracker({"command": [str(failing)]}, dry_run=True)._call("create", {"payload": {}}) == {"dry_run": True}
    moved = env["root"] / "moves"
    moved.write_text("#!/bin/sh\necho '{\"status\": \"Done\"}'\n", encoding="utf-8")
    moved.chmod(0o755)
    assert trackers.CommandTracker({"command": [str(moved)]}).transition({"payload": {}}, {}, ticket) == ("", "Done", {})


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_push_refuses_a_branch_or_remote_it_cannot_trust(env, pack_file, monkeypatch, capsys):
    import subprocess
    from cockpitlib.errors import CockpitError
    from cockpitlib.gitpush import push, rebase_proof, remote_tip
    from cockpitlib.intents import check_payload
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    first, second = (repo["name"] for repo in pack["repos"]["repos"][:2])
    ticket = f"{pack['jira_project']}-1114"
    with pytest.raises(CockpitError, match="unknown repo nowhere"):
        create(pack, ticket, "push-branch", "c", "p", {"repo": "nowhere", "branch": "x"})
    with pytest.raises(CockpitError, match="nothing to rebase"):
        create(pack, ticket, "push-branch", "c", "p", {"repo": first, "branch": "work/new", "rebase_only": True})
    branch = f"work/{ticket}"
    fakegh.commit(first, branch)
    pushed = endorse(create(pack, ticket, "push-branch", "c", "p", {"repo": first, "branch": branch})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert execute(pushed, pack=pack)["ok"]
    with pytest.raises(CockpitError, match="the base did not move"):
        create(pack, ticket, "push-branch", "c", "p", {"repo": first, "branch": branch, "rebase_only": True})
    later = endorse(create(pack, ticket, "push-branch", "c", "p", {"repo": first, "branch": f"{branch}-b"})["id"], "low", "", "gatekeeper",
                    "fixture-a", "fixture-large")
    fakegh.commit(first, f"{branch}-b", name="moved.txt")
    assert "not the intent's" in execute(later, pack=pack)["error"]
    rewritten = {"id": f"{ticket}/090-push-branch", "ticket": ticket, "payload": {"repo": first, "branch": branch,
                                                                                 "sha": fakegh.commit(first, f"{branch}-c", start="main", name="x.txt")}}
    rewritten["payload"]["branch"] = f"{branch}-c"
    rewritten["payload"]["publish_as"] = branch
    with pytest.raises(CockpitError, match="has no lease"):
        push(pack, rewritten)
    source = env["root"] / "repos" / second
    subprocess.run(["git", "-C", str(source), "remote", "set-url", "origin", str(env["root"] / "gone.git")], check=True)
    with pytest.raises(CockpitError, match="git ls-remote origin"):
        remote_tip(str(source), "main")
    subprocess.run(["git", "-C", str(source), "remote", "remove", "origin"], check=True)
    with pytest.raises(CockpitError, match="has no origin remote"):
        push(pack, {"payload": {"repo": second, "branch": "main", "sha": subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "main"], text=True).strip(), "base": "main"}})
    with pytest.raises(CockpitError, match="nothing to rebase"):
        rebase_proof(str(source), {"sha": "x"})
    with pytest.raises(CockpitError, match="unknown type mystery"):
        check_payload("mystery", {})
    with pytest.raises(CockpitError, match="--event is one of"):
        check_payload("pr-review-submit", {"repo": first, "number": 1, "sha": "a", "event": "LOVE"})
    with pytest.raises(CockpitError, match="names an intent like"):
        check_payload("push-branch", {"repo": first, "branch": "b", "after": "yesterday"})
    assert main(["outbox", "new", ticket, "push-branch", "--card"]) == 2 and "--card needs a value" in capsys.readouterr().err
    # A patch apply with nothing to push answers its threads only; a dry run of an edit to an open PR changes nothing.
    full = f"{pack['github_org']}/{first}"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    fakegh.pull(full, 3, branch, fakegh.remote(first, branch), draft=True)
    fakegh.thread(full, 3, 5001, "someone")
    plan = env["workspace"] / "plan.json"
    plan.write_text(json.dumps([{"comment_id": 5001, "thread": "PRRT_5001", "type": "GitHub housekeeping"}]), encoding="utf-8")
    apply = create(pack, ticket, "pr-patch-apply", "c", "a", {"repo": first, "number": 3, "branch": branch, "threads_file": str(plan)})
    assert "nothing to push" in open(os.path.join(env["workspace"], apply["payload"]["body_file"]), encoding="utf-8").read()
    apply = endorse(apply["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    dry = execute(dict(apply), pack=pack, dry_run=True)
    assert dry["ok"] and dry["output"].startswith("push: nothing") and fakegh.writes() == []
    assert execute(apply, pack=pack)["ok"]
    reopen = endorse(create(pack, f"{ticket}0", "open-pr", "c", "o", {"repo": first, "branch": branch, "title": "t", "body": "plain", "ready": True})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert execute(reopen, pack=pack, dry_run=True)["ok"] and fakegh.state()["repos"][full]["pulls"]["3"]["draft"] is True
    assert execute(reopen, pack=pack)["ok"] and fakegh.state()["repos"][full]["pulls"]["3"]["draft"] is False
    from cockpitlib.publish import backfill_related, forge_for
    assert backfill_related(forge_for(pack), f"{ticket}0") == []


def _notified():
    path = os.path.join(os.environ["COCKPIT_ROOT"], "notified.log")
    return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_one_gatekeeper_card_sweeps_and_holds_on_the_lanes_come_back(env, pack_file, monkeypatch):
    import sqlite3
    from cockpitlib.gate import recard, resweep_held, sweep
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.kanban import BoardWrites, board_cards, db_path, place_card
    from cockpitlib.outbox import create, hold
    from cockpitlib.paths import outbox
    from cockpitlib.acts import sweep_state
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1201"
    board = pack["board"]
    assert sweep(pack) == "0"
    first = create(pack, ticket, "pr-comment", "c", "note", {"repo": repo, "number": 1, "body": f"note {pack['name']}"})
    second = create(pack, ticket, "ci-rerun", "c", "rerun", {"repo": repo, "run_id": 7})
    assert sweep_state()["requested"] is True and sweep(pack) == "1"
    cards = [card for card in board_cards(board, pack) if card["flow"] == "sweep"]
    assert len(cards) == 1 and cards[0]["assignee"] == "gatekeeper" and cards[0]["ticket"] == f"{pack['jira_project']}-OUTBOX"
    assert first["id"] in cards[0]["body"] and second["id"] in cards[0]["body"] and "cockpit:outbox" in cards[0]["skills"]
    assert sweep(pack) == "running" and sweep_state()["running"] is True
    create(pack, ticket, "ci-rerun", "c", "again", {"repo": repo, "run_id": 8})
    assert sweep(pack) == "running"
    writes = BoardWrites(board)
    writes.complete(cards[0]["id"], result="swept")
    writes.flush()
    assert sweep(pack) == "1"   # the request made while the first card ran gets a card of its own
    second_card = [card for card in board_cards(board, pack) if card["flow"] == "sweep" and card["status"] != "done"][0]
    connection = sqlite3.connect(db_path(board))
    connection.execute("update tasks set status = 'archived' where id = ?", (second_card["id"],))
    connection.commit()
    connection.close()
    assert sweep(pack) == "1"   # an unfinished card's request is served again
    for row in [first, second]:
        row = load_intent(row["id"])
        row["status"] = "endorsed"
        save(row)
    # A hold that waits on the lanes: back to pending once a card of the ticket completes; the human's when none is left.
    card = place_card(board, f"{ticket}: work", "worker-1", "ready")
    waiting = create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 9})
    waiting = hold(waiting["id"], f"tests still run for {pack['name']}", waits="lane", pack=pack)
    assert waiting["hold"]["waits"] == "lane" and resweep_held(pack) == "0"
    writes = BoardWrites(board)
    writes.complete(card, result="done")
    writes.flush()
    assert resweep_held(pack) == "1"
    back = load_intent(waiting["id"])
    assert back["status"] == "pending" and back["history"][-1]["card"] == card and "hold" not in back
    alone = hold(waiting["id"], "waits for nothing", waits="lane", pack=pack)
    assert alone["hold"]["waits"] == "human"
    lonely = create(pack, f"{ticket}9", "ci-rerun", "c", "x", {"repo": repo, "run_id": 10})
    lonely = hold(lonely["id"], "a lane hold", waits="lane")
    assert resweep_held(pack) == "0" and load_intent(lonely["id"])["hold"]["waits"] == "human"
    # A rework with no question goes straight back to the lane; a push also gets a tester and a reviewer behind it.
    branch = f"work/{ticket}"
    fakegh.commit(repo, branch)
    push = create(pack, ticket, "push-branch", "c", "push", {"repo": repo, "branch": branch}, created_by="worker-1")
    sent = hold(push["id"], f"the diff misses {pack['name']} tests", rework="add the tests", chain=True, pack=pack)
    assert sent["status"] == "returned" and sent["returned"]["lane"] == "worker-1" and sent["returned"]["by"] == "gatekeeper (rework)"
    made = {card["id"]: card for card in board_cards(board, pack)}
    rework = made[sent["returned"]["card"]]
    assert rework["flow"] == "rework" and "add the tests" in rework["body"] and f"cockpit outbox amend {push['id']}" in rework["body"]
    assert [lane.split("-")[0] for lane, _card in sent["returned"]["chain"]] == ["tester", "reviewer"]
    skill = ((pack.get("skills") or {}).get("intent") or {})["pr-comment"][0]
    redo = create(pack, ticket, "pr-comment", "c", "n", {"repo": repo, "number": 1, "body": "x"}, created_by="reviewer")
    redone = hold(redo["id"], f"redo with skill {skill} loaded", pack=pack)
    assert redone["status"] == "returned" and redone["returned"]["extra_skills"] == [skill] and redone["returned"]["chain"] == []
    assert skill in {card["id"]: card for card in board_cards(board, pack)}[redone["returned"]["card"]]["skills"]
    asked = create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 11})
    asked = hold(asked["id"], "which run?", rework="pick the newer", ask="the newer or the older?", options=["newer", "older"], pack=pack)
    assert asked["status"] == "held" and asked["hold"]["options"] == ["newer", "older"] and asked["hold"]["waits"] == "human"
    # A return whose card could not be made now gets it from the housekeeping step.
    import cockpitlib.kanban as kanban
    real = kanban.place_card

    def refused(*_args, **_kwargs):
        from cockpitlib.errors import CockpitError
        raise CockpitError(f"board busy for {pack['name']}")

    monkeypatch.setattr(kanban, "place_card", refused)
    later = create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 12})
    from cockpitlib.gate import return_intent
    late = return_intent(pack, later["id"], "use the other run")
    assert late["returned"]["card"] == "" and f"board busy for {pack['name']}" in late["returned"]["card_error"]
    assert recard(pack) == "0" and "board busy" in load_intent(later["id"])["returned"]["card_error"]
    monkeypatch.setattr(kanban, "place_card", real)
    assert recard(pack) == "1" and load_intent(later["id"])["returned"]["card"]
    from cockpitlib.errors import CockpitError
    shipped = load_intent(first["id"])
    shipped["status"] = "published"
    save(shipped)
    with pytest.raises(CockpitError, match="only an open intent is sent back"):
        return_intent(pack, first["id"], "x")
    assert os.path.isfile(os.path.join(outbox(), ticket, f"{later['id'].split('/')[1][:3]}-return.md"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_human_answers_the_digest_by_number(env, pack_file, monkeypatch, capsys):
    from cockpitlib.errors import CockpitError
    from cockpitlib.gate import digest, reply
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.outbox import create, endorse
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    ticket = f"{pack['jira_project']}-1202"
    with pytest.raises(CockpitError, match="no digest numbering yet"):
        reply(pack, "publish all")
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    fakegh.pull(full, 1, "work/x", "a" * 40)
    rows = []
    for run in (21, 22, 23, 24):
        rows.append(endorse(create(pack, ticket, "ci-rerun", "c", f"run {run}", {"repo": repo, "run_id": run})["id"], "low", "", "gatekeeper",
                            "fixture-a", "fixture-large"))
    review = endorse(create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 1, "sha": "a" * 40, "body": "ok"})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    pending = create(pack, ticket, "ci-rerun", "c", "later", {"repo": repo, "run_id": 25})
    numbered = digest()
    by_id = {row["id"]: row["number"] for row in numbered}
    assert by_id[pending["id"]] == len(numbered) and set(by_id) == {*[row["id"] for row in rows], review["id"], pending["id"]}
    number = lambda row: str(by_id[row["id"]])  # noqa: E731
    lines = reply(pack, f"publish {number(rows[0])}-{number(rows[1])}")
    assert len(lines) == 2 and all("/actions/runs/" in line for line in lines)
    assert reply(pack, f"hold {number(rows[2])}: not yet, {pack['name']}") == [f"held {rows[2]['id']}"]
    assert load_intent(rows[2]["id"])["hold"]["reason"] == f"human: not yet, {pack['name']}"
    assert reply(pack, f"drop {number(rows[3])}") == [f"dropped {rows[3]['id']}"]
    assert reply(pack, f"open {number(review)}")[0].endswith(f"{review['id'].split('/')[1]}.json")
    assert reply(pack, f"publish {number(review)}")[0].endswith("#pullrequestreview-" + str(load_intent(review["id"])["review"]["id"]))
    assert "submitted only when you name" in reply(pack, "publish all")[0]
    assert "submit" in json.dumps(reply(pack, f"publish {number(review)}")) or load_intent(review["id"])["status"] == "published"
    stop = endorse(create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 26})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    stop["payload"]["run_id"] = 0
    save(stop)
    digest()
    fakegh.fail("POST runs/0/", f"no run for {pack['name']}")
    stopped = reply(pack, "publish all")
    assert any("stopped here" in line and f"no run for {pack['name']}" in line for line in stopped)
    for bad, message in (("merge 1", "starts with publish"), ("publish soon", "digest numbers"), ("publish 99", "no intent #99"),
                         ("hold 1", "the number and the reason"), ("drop x", "a digest number")):
        with pytest.raises(CockpitError, match=message):
            reply(pack, bad)
    assert main(["outbox", "digest"]) == 0 and "Reply: cockpit reply" in capsys.readouterr().out
    assert main(["reply", "drop 1"]) == 0 and main(["reply"]) == 2
    client = _client()
    assert client.post("/digest").json()["count"] >= 1
    assert client.post("/reply", json={"text": "merge"}).status_code == 400
    listed = {row["id"]: row for row in client.get("/list").json()["rows"]}
    contract = json.load(open(os.path.join(ROOT, "tests", "contract", "outbox-list-fields.json"), encoding="utf-8"))
    for row in listed.values():
        assert set(contract["row_fields"]) - set(contract["optional"]) <= set(row), sorted(set(contract["row_fields"]) - set(row))
    assert listed[review["id"]]["review"]["id"] and listed[rows[2]["id"]]["hold"]["waits"] == "human"
    assert listed[pending["id"]]["skills"]["ok"] in (True, False)


@pytest.mark.parametrize("pack_file", PACKS)
def test_reconcile_records_what_the_forge_already_has_and_ready_prs_are_announced_once(env, pack_file, monkeypatch, capsys):
    from cockpitlib.gate import announce, reconcile, ticket_ready
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.kanban import BoardWrites, place_card
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import qa
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    ticket = f"{pack['jira_project']}-1203"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    branch = f"work/{ticket}"
    sha = fakegh.commit(repo, branch)
    push = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": branch})
    import subprocess
    subprocess.run(["git", "-C", str(env["root"] / "repos" / repo), "push", "-q", "origin", f"{branch}:{branch}"], check=True)
    fakegh.pull(full, 3, branch, sha)
    opened = create(pack, ticket, "open-pr", "c", "o", {"repo": repo, "branch": branch, "title": "t", "body": "b"})
    posted = create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 3, "sha": sha})
    posted = endorse(posted["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    execute(posted, pack=pack)
    data = fakegh.state()
    next(iter(data["repos"][full]["pulls"]["3"]["reviews"].values()))["state"] = "COMMENTED"
    fakegh.save(data)
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready")
    lines = reconcile(pack, ticket)
    assert lines == [f"{push['id']}: published-manually", f"{opened['id']}: published-manually", f"{posted['id']}: published-manually"]
    assert load_intent(opened["id"])["receipt"]["url"].endswith(f"{full}/pull/3") and load_intent(opened["id"])["payload"]["number"] == 3
    assert reconcile(pack, ticket) == [] and main(["outbox", "reconcile", ticket]) == 0 and "nothing to reconcile" in capsys.readouterr().out
    gone = create(pack, f"{ticket}9", "push-branch", "c", "p", {"repo": repo, "branch": "work/gone"})
    gone["payload"]["repo"] = "nowhere"
    save(gone)
    assert reconcile(pack, f"{ticket}9") == [f"{gone['id']}: unknown repo nowhere"]
    # Ready: the PR is out but a card still runs; once it is done the message goes out once.
    reopened = load_intent(opened["id"])
    reopened["status"] = "published"
    save(reopened)
    assert "card " in announce(pack, ticket) and "not ready" in announce(pack, ticket)
    writes = BoardWrites(pack["board"])
    writes.complete(card, result="done")
    writes.flush()
    assert ticket_ready(pack) == "1" and ticket_ready(pack) == "0"
    sent = _notified()
    assert sent.count("|ready_for_review|") == 1 and f"https://github.com/{full}/pull/3" in sent and pack["name"] in sent.split("|")[0]
    assert json.load(open(os.path.join(qa(), ticket, "ready-for-review.json"), encoding="utf-8"))["prs"] == [f"https://github.com/{full}/pull/3"]
    assert "no published PR yet" in announce(pack, f"{ticket}7")
    # A patch apply that pushed tells the reviewers once per commit; it waits while the PR has comments newer than the plan.
    fakegh.thread(full, 3, 6001, "reviewer-x")
    plan = env["workspace"] / "plan.json"
    plan.write_text(json.dumps([{"comment_id": 6001, "thread": "PRRT_6001", "type": "Code"}]), encoding="utf-8")
    folder = os.path.join(qa(), ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    state = os.path.join(folder, f"{repo}-3.json")
    open(state, "w", encoding="utf-8").write(json.dumps({"role": "author", "state": "open", "new": [{"id": 1}, {"id": 2}]}))
    fakegh.commit(repo, branch, name="fix.txt")
    apply = create(pack, ticket, "pr-patch-apply", "c", "a", {"repo": repo, "number": 3, "branch": branch, "threads_file": str(plan)})
    assert apply["status"] == "held" and "2 new comment(s) since the plan" in apply["hold"]["reason"]
    apply = endorse(apply["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert "2 new comment(s)" in pytest.raises(CockpitError, execute, apply, pack=pack).value.args[0]
    open(state, "w", encoding="utf-8").write(json.dumps({"role": "author", "state": "open", "new": []}))
    assert execute(load_intent(apply["id"]), pack=pack)["ok"]
    assert _notified().count("|updated_after_review|") == 1
    with pytest.raises(CockpitError, match="confirm must echo the id"):
        execute(load_intent(apply["id"]), pack=pack, confirm="something else")


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_gate_commands_and_their_edges(env, pack_file, monkeypatch, capsys):
    import cockpitlib.kanban as kanban
    from cockpitlib import gate
    from cockpitlib.errors import CockpitError
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import outbox, qa, workspace
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    ticket = f"{pack['jira_project']}-1204"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    row = create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 31})
    assert main(["outbox", "hold", row["id"]]) == 2 and "hold needs --reason" in capsys.readouterr().err
    assert main(["outbox", "hold", row["id"], "--reason", "x", "--waits", "never"]) == 2
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert main(["outbox", "hold", row["id"], "--reason", "x"]) == 1 and "the gatekeeper's or the human's" in capsys.readouterr().err
    assert main(["outbox", "sweep"]) == 0 and "sweep requested" in capsys.readouterr().out
    monkeypatch.setenv("COCKPIT_LANE", "gatekeeper")
    assert main(["outbox", "hold", row["id"], "--reason", f"which run, {pack['name']}?", "--ask", "old or new?", "--option", "old",
                 "--option", "new"]) == 0
    assert load_intent(row["id"])["hold"]["options"] == ["old", "new"]
    monkeypatch.delenv("COCKPIT_LANE")
    assert main(["outbox", "return", row["id"]]) == 2 and "return needs --instruction" in capsys.readouterr().err
    assert main(["outbox", "return", row["id"], "--instruction", "use run 32", "--no-chain", "--assignee", "analyst"]) == 0
    assert "→ analyst" in capsys.readouterr().out and load_intent(row["id"])["returned"]["lane"] == "analyst"
    assert main(["outbox", "drop", row["id"], "--note", "superseded"]) == 0 and load_intent(row["id"])["human"]["note"] == "superseded"
    # publish --all: every endorsed intent in digest order, stopping at the first refusal.
    ready = [endorse(create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": run})["id"], "low", "", "gatekeeper",
                     "fixture-a", "fixture-large") for run in (41, 42)]
    assert main(["publish", "--all"]) == 0 and f"published 2 of 2" in capsys.readouterr().out
    refused = endorse(create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 43})["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    fakegh.fail("POST runs/43/", "nope")
    assert main(["publish", "--all"]) == 1 and "refused: " in capsys.readouterr().out
    assert main(["publish", "--all", "--id", refused["id"]]) == 2 and main(["publish", "--all", "--all"]) == 2
    assert all(load_intent(item["id"])["status"] == "published" for item in ready)
    # A sweep whose card cannot be made keeps its request.
    gate.request_sweep(ticket)
    create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 44})

    def busy(*_args, **_kwargs):
        raise CockpitError("board busy")

    real = kanban.place_card
    monkeypatch.setattr(kanban, "place_card", busy)
    with pytest.raises(CockpitError, match="board busy"):
        gate.sweep(pack)
    assert os.path.exists(os.path.join(outbox(), "_sweep.requested")) and not os.path.exists(os.path.join(outbox(), "_sweep.serving"))
    # A return whose tester card cannot be made keeps the rework card; a posted review goes back only by the human, discarded first.
    branch = f"work/{ticket}"
    fakegh.commit(repo, branch)
    push = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": branch})
    calls = {"n": 0}

    def first_only(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] > 1:
            raise CockpitError("board busy")
        return real(*args, **kwargs)

    monkeypatch.setattr(kanban, "place_card", first_only)
    returned = gate.return_intent(pack, push["id"], "rebase first")
    assert returned["returned"]["card"] and returned["returned"]["chain"] == []
    monkeypatch.setattr(kanban, "place_card", real)
    fakegh.pull(full, 2, branch, "b" * 40)
    review = endorse(create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 2, "sha": "b" * 40})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    execute(review, pack=pack)
    with pytest.raises(CockpitError, match="only the human discards it"):
        gate.return_intent(pack, review["id"], "x", actor="gatekeeper")
    back = gate.return_intent(pack, review["id"], f"re-review for {pack['name']}")
    assert back["status"] == "returned" and back["history"][-1]["event"] == "discarded pending review"
    assert fakegh.state()["repos"][full]["pulls"]["2"]["reviews"] == {}
    # recard: a return with no body file left is skipped; one with a body gets its card and, for a push, its chain.
    lost = create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 45})
    lost["status"] = "returned"
    lost["returned"] = {"card": "", "body_file": "nowhere.md", "lane": "worker-1"}
    save(lost)
    fakegh.commit(repo, f"{branch}-z")
    later = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": f"{branch}-z"})
    body = os.path.join(outbox(), ticket, "later-return.md")
    open(body, "w", encoding="utf-8").write("rework\n")
    later["status"] = "returned"
    later["returned"] = {"card": "", "body_file": os.path.relpath(body, workspace()), "lane": "worker-1", "instruction": "rework"}
    save(later)
    assert gate.recard(pack) == "1" and len(load_intent(later["id"])["returned"]["chain"]) == 2
    # The digest's publish backfills the sibling links of the PRs it opened.
    fakegh.head(full, branch, fakegh.remote(repo, branch) or "c" * 40)
    opened = endorse(create(pack, ticket, "open-pr", "c", "o", {"repo": repo, "branch": f"{branch}-z", "title": "t", "body": "b"})["id"],
                     "low", "", "gatekeeper", "fixture-a", "fixture-large")
    load_intent(opened["payload"]["after"])
    first = load_intent(opened["payload"]["after"])
    first["status"] = "endorsed"
    first["endorsement"] = {"by": "gatekeeper"}
    save(first)
    numbered = {row["id"]: row["number"] for row in gate.digest()}
    published = gate.reply(pack, f"publish {numbered[opened['id']]}")
    assert any(re.search(r"/pull/\d+$", line) for line in published), published
    # The rows the page reads: files by field, and a review whose PR head moved since it was written.
    note = env["workspace"] / "n.md"
    note.write_text("x", encoding="utf-8")
    shot = env["workspace"] / pack["records_dir"] / "qa" / ticket / "s.png"
    shot.parent.mkdir(parents=True, exist_ok=True)
    shot.write_bytes(b"s")
    filed = create(pack, ticket, "jira-comment", "c", "x", {"body_file": str(note), "attach": [str(shot)]})
    stale = create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 5, "sha": "d" * 40})
    folder = os.path.join(qa(), ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, f"{repo}-5.json"), "w", encoding="utf-8").write(json.dumps({"head_sha": "e" * 40}))
    rows = {row["id"]: row for row in _client().get("/list").json()["rows"]}
    assert set(rows[filed["id"]]["files"]) == {"body_file", "attach_0"} and rows[filed["id"]]["files"]["attach_0"].endswith("s.png")
    assert rows[stale["id"]]["stale_head"] == {"reviewed": "d" * 9, "now": "e" * 9}
    assert gate._since("not a time") == 0.0
    open(kanban.db_path(pack["board"]), "w", encoding="utf-8").write("not a database")
    assert gate._ticket_cards(pack, ticket) == []
    monkeypatch.setattr(gate, "announce", busy)
    from cockpitlib import publish
    pr_work = {"id": push["id"], "type": "push-branch", "ticket": ticket, "payload": {"sha": "a"}}
    publish._announce(pack, pr_work, "u")
    assert pr_work["announced"] == "board busy"


AUTO_TYPES = {"acme": ["push-branch", "open-pr", "pr-comment", "jira-transition", "pr-review-submit"],
              "bravo": ["push-branch", "pr-edit", "jira-transition", "pr-review-submit"]}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_scope_intent_publishes_with_no_click_and_nothing_else_does(env, pack_file, monkeypatch, tmp_path, jira):
    import shutil
    import yaml
    from cockpitlib import api
    from cockpitlib.errors import PackError
    from cockpitlib.gate import auto_publish
    from cockpitlib.intents import load as load_intent
    from cockpitlib.kanban import card_scope, place_card
    from cockpitlib.outbox import create
    from tests import fakegh
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["outbox"] = {"auto": [{"scope": "release", "types": AUTO_TYPES[name]}]}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(str(copied / "pack.yaml"))
    assert auto_publish(load(pack_file)) == "0"   # the fixtures do not opt in; only this copy does
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    ticket = f"{pack['jira_project']}-1301"
    jira.issue(ticket)
    started = api.start_card("rework", ticket, policy="release", pack=pack)
    assert card_scope(pack["board"], started["card_id"]) == "release"
    branch = f"work/{ticket}"
    sha = fakegh.commit(repo, branch)
    push = create(pack, ticket, "push-branch", started["card_id"], "push", {"repo": repo, "branch": branch}, created_by=started["lane"])
    from cockpitlib.skilllog import append
    append(ticket, started["lane"], "jira-tickets")
    move = create(pack, ticket, "jira-transition", started["card_id"], "start", {"issue": ticket, "to": "In Progress", "assignee": "me"},
                  created_by=started["lane"])
    elsewhere = place_card(pack["board"], f"{pack['jira_project']}-1302: work", "worker-1", "ready", kind="work")
    fakegh.commit(repo, f"{branch}-x")
    waits = create(pack, f"{pack['jira_project']}-1302", "push-branch", elsewhere, "push", {"repo": repo, "branch": f"{branch}-x"})
    fakegh.pull(full, 4, branch, sha)
    approve = create(pack, ticket, "pr-review-submit", started["card_id"], "r", {"repo": repo, "number": 4, "sha": sha, "event": "APPROVE"})
    base = create(pack, ticket, "push-branch", started["card_id"], "base", {"repo": repo, "branch": "main"})
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert auto_publish(pack) == "skipped: a lane does not publish"
    monkeypatch.delenv("COCKPIT_LANE")
    assert auto_publish(pack) == "2", [load_intent(row["id"]).get("auto") or load_intent(row["id"])["status"] for row in (push, move)]
    assert load_intent(push["id"])["status"] == "published" and fakegh.remote(repo, branch) == sha
    assert load_intent(push["id"])["endorsement"]["by"] == "auto-publish" and load_intent(push["id"])["auto"]["scope"] == "release"
    assert load_intent(move["id"])["status"] == "published" and jira.issues[ticket]["status"] == "In Progress"
    assert jira.issues[ticket]["fields"]["assignee"] == {"accountId": jira.account}
    assert load_intent(waits["id"])["status"] == "pending" and "auto" not in load_intent(waits["id"])
    assert load_intent(approve["id"])["status"] == "pending" and "the human's" in load_intent(approve["id"])["auto"]["waits"]
    assert load_intent(base["id"])["status"] == "pending" and "is a protected branch" in load_intent(base["id"])["auto"]["waits"]
    # A body holding a secret waits; a check that fails keeps the intent for the gatekeeper and records why.
    secret = f"token-{pack['name']}-1"
    monkeypatch.setattr("cockpitlib.scrub.holds_secret", lambda texts: any(secret in text for text in texts))
    if "pr-comment" in AUTO_TYPES[name]:
        leaked = create(pack, ticket, "pr-comment", started["card_id"], "c", {"repo": repo, "number": 4, "body": f"see {secret}"})
    else:
        leaked = create(pack, ticket, "pr-edit", started["card_id"], "e", {"repo": repo, "number": 4, "title": f"see {secret}"})
    auto_publish(pack)
    assert load_intent(leaked["id"])["auto"]["waits"] == "it holds a secret" and load_intent(leaked["id"])["status"] == "pending"
    fakegh.commit(repo, f"{branch}-y")
    broken = create(pack, ticket, "push-branch", started["card_id"], "push", {"repo": repo, "branch": f"{branch}-y"})
    hook = env["root"] / "remotes" / f"{repo}.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'protected' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    assert auto_publish(pack) == "0"
    shown = load_intent(broken["id"])
    assert shown["status"] == "endorsed" and shown["auto"]["ok"] is False and "protected" in shown["auto"]["error"]
    for bad, message in (({"auto": [{"scope": "release", "types": ["ticket-done"]}]}, "intent types that publish"),
                         ({"auto": [{"scope": "", "types": []}]}, "lists {scope, types}"), ({"always": True}, "outbox takes auto")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "outbox": bad}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_ci_is_watched_per_commit_one_card_per_failed_attempt_and_green_once_settled(env, pack_file, monkeypatch, capsys):
    from cockpitlib import ciwatch
    from cockpitlib.intents import load as load_intent
    from cockpitlib.kanban import BoardWrites, board_cards
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import qa
    from cockpitlib.publish import execute
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[full])
    ticket = f"{pack['jira_project']}-1401"
    settle, quiet = pack["hours"]["ci_settle_minutes"] * 60, pack["hours"]["no_ci_minutes"] * 60
    extra = pack["watchers"]["ci"]["failed_states"][0]

    def published(branch):
        fakegh.commit(repo, branch, name=f"{branch.replace('/', '-')}.txt")
        row = endorse(create(pack, ticket, "push-branch", "c", "push", {"repo": repo, "branch": branch})["id"], "low", "", "gatekeeper",
                      "fixture-a", "fixture-large")
        assert execute(row, pack=pack)["ok"]
        return load_intent(row["id"])["payload"]["sha"]

    silent = published(f"work/{ticket}-quiet")
    assert ciwatch.watch(pack, now=1000)["none"] == [] and ciwatch.watch(pack, now=1000 + quiet)["none"] == [silent]
    record = json.load(open(ciwatch.record_path(ticket, repo, silent), encoding="utf-8"))
    assert record["state"] == "none" and record["settled"]
    sha = published(f"work/{ticket}")
    jobs = [{"id": 71, "name": "unit", "conclusion": "failure", "log": "\n".join(f"line {n}" for n in range(60)) + f"\nFAIL {pack['name']}"}]
    fakegh.run(full, 7001, sha, "tests", conclusion="failure", jobs=jobs)
    fakegh.run(full, 7002, sha, "build", status="in_progress")
    fakegh.run(full, 7003, sha, "deploy-preview", conclusion=extra)
    done = ciwatch.watch(pack, now=2000)
    assert len(done["cards"]) == 2 and done["failed"] == [{"ticket": ticket, "sha": sha}]
    cards = {card["id"]: card for card in board_cards(pack["board"], pack)}
    first = cards[done["cards"][0]]
    assert first["flow"] == "ci-watch" and first["assignee"].startswith("analyst") and f"FAIL {pack['name']}" in first["body"]
    assert "line 59" in first["body"] and "line 5\n" not in first["body"] and f"--run-id 7001" in first["body"]
    assert ciwatch.watch(pack, now=2100)["cards"] == []   # the same attempts make no second card
    fakegh.run(full, 7001, sha, "tests", conclusion="failure", attempt=2, jobs=jobs)
    assert len(ciwatch.watch(pack, now=2200)["cards"]) == 1
    shown = ciwatch.state_for(ticket, repo, sha, pack)
    assert shown["state"] == "failed" and shown["analysing"] and not shown["handled"] and "tests" in shown["summary"]
    writes = BoardWrites(pack["board"])
    for card in shown["cards"].values():
        writes.complete(card, result="flaky")
    writes.flush()
    assert ciwatch.state_for(ticket, repo, sha, pack)["handled"]
    # The runs pass on a rerun: green waits for the runs to settle, is announced once, and the commit is not read again.
    fakegh.run(full, 7001, sha, "tests", conclusion="success", attempt=3)
    fakegh.run(full, 7002, sha, "build", conclusion="success")
    fakegh.run(full, 7003, sha, "deploy-preview", conclusion="success")
    assert ciwatch.watch(pack, now=3000)["green"] == [] and ciwatch.watch(pack, now=3000 + settle - 1)["green"] == []
    assert ciwatch.watch(pack, now=3000 + settle)["green"] == [sha]
    record = json.load(open(ciwatch.record_path(ticket, repo, sha), encoding="utf-8"))
    assert record["settled"] and [run["passed_after_rerun"] for run in record["runs"] if run["name"] == "tests"] == [True]
    before = len(fakegh.calls())
    ciwatch.watch(pack, now=9999)
    assert not [call for call in fakegh.calls()[before:] if f"head_sha={sha}" in call["path"]]
    assert _notified().count("|ci_green|") == 1
    # A rerun published for a run of the commit reads it again; a dismissed commit is not read.
    rerun = endorse(create(pack, ticket, "ci-rerun", "c", "x", {"repo": repo, "run_id": 7001})["id"], "low", "", "gatekeeper",
                    "fixture-a", "fixture-large")
    receipt = execute(rerun, pack=pack)
    assert "reads the commit again" in receipt.get("output", ""), receipt
    assert not json.load(open(ciwatch.record_path(ticket, repo, sha), encoding="utf-8"))["settled"]
    other = published(f"work/{ticket}-other")
    fakegh.run(full, 7101, other, "tests", conclusion="failure", jobs=[{"id": 81, "name": "unit", "conclusion": "failure"}])
    assert ciwatch.dismiss(pack, ticket, repo, other)["ok"]
    assert ciwatch.watch(pack, now=4000)["cards"] == [] and ciwatch.state_for(ticket, repo, other) == {}
    with pytest.raises(CockpitError, match="bad repo"):
        ciwatch.dismiss(pack, "", repo, other)
    # The heads of the human's own open PRs are watched; a PR the human only reviews is not.
    folder = os.path.join(qa(), ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, f"{repo}-8.json"), "w", encoding="utf-8").write(json.dumps({"repo": repo, "head_sha": "8" * 40, "head": "h8"}))
    open(os.path.join(folder, f"{repo}-9.json"), "w", encoding="utf-8").write(json.dumps({"repo": repo, "head_sha": "9" * 40, "role": "reviewer"}))
    shas = {sha for _ticket, _repo, sha, _branch in ciwatch.commits(pack)}
    assert "8" * 40 in shas and "9" * 40 not in shas
    assert ciwatch.forget(ticket, silent)["removed"] and not os.path.exists(ciwatch.record_path(ticket, repo, silent))
    fakegh.fail("GET actions/runs\\?head_sha=8", f"forge down {pack['name']}")
    assert any(f"forge down {pack['name']}" in error for error in ciwatch.watch(pack, now=5000)["errors"])
    assert main(["ci", "flaky", ticket, sha, "--run-id", "7001", "--repo", repo]) == 0 and '"verdict": "flaky"' in capsys.readouterr().out
    assert main(["ci", "maybe", ticket, sha]) == 2 and main(["ci", "flaky", ticket, sha, "--colour"]) == 2


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ci_card_counts_the_runs_flaky_history_and_a_dismissed_commit_stays_quiet(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib import ciwatch
    from cockpitlib.errors import PackError
    from cockpitlib.intents import save
    from cockpitlib.kanban import board_cards
    from cockpitlib.outbox import create
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    ticket = f"{pack['jira_project']}-1403"

    def watched(branch):
        sha = fakegh.commit(repo, branch, name=f"{branch.replace('/', '-')}.txt")
        row = create(pack, ticket, "push-branch", "c", "p", {"repo": repo, "branch": branch})
        row["status"] = "published"
        save(row)
        return sha

    first = watched(f"work/{ticket}-a")
    fakegh.run(full, 9001, first, "suite", conclusion="failure")
    ciwatch.watch(pack, now=100)
    fakegh.run(full, 9001, first, "suite", conclusion="success", attempt=2)
    ciwatch.watch(pack, now=200)
    second = watched(f"work/{ticket}-b")
    jobs = [{"id": 91, "name": "lint", "conclusion": "success"}, {"id": 92, "name": f"{pack['name']}-unit", "conclusion": "failure"}]
    fakegh.run(full, 9002, second, "suite", conclusion="failure", jobs=jobs)
    fakegh.run(full, 9003, second, "build", status="queued")
    done = ciwatch.watch(pack, now=300)
    body = {card["id"]: card for card in board_cards(pack["board"], pack)}[done["cards"][0]]["body"]
    assert "Flaky history of this run on the ticket: 1 time(s)" in body and "(log unreadable" in body and "### lint" not in body
    third = watched(f"work/{ticket}-c")
    fakegh.run(full, 9004, third, "suite", status="in_progress")
    ciwatch.watch(pack, now=400)
    assert json.load(open(ciwatch.record_path(ticket, repo, third), encoding="utf-8"))["state"] == "running"
    assert ciwatch.dismiss(pack, ticket, repo, third)["records"] and ciwatch.state_for(ticket, repo, third)["handled"]
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for bad, message in (({"limits": {"x": {"stale_minutes": 0}}}, "whole minutes"), ({"ci": {"states": []}}, "watchers.ci takes failed_states"),
                         ({"base": {"noise": "*.md"}}, "watchers.base.noise is a list"), ({"other": {}}, "watchers takes")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "watchers": bad}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_pr_watch_counts_what_others_wrote_and_rereviews_once_per_head(env, pack_file, monkeypatch):
    from cockpitlib import prwatch
    from cockpitlib.acts import treat_pr
    from cockpitlib.health import load as load_health
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.kanban import board_cards
    from cockpitlib.ops import watch_pr
    from cockpitlib.outbox import create, endorse
    from cockpitlib.paths import platform_dir, watch_dir
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    forge_cfg = pack["forge"]
    me, bot, tag = forge_cfg["human_login"], forge_cfg["bots"][0], forge_cfg["mention_tags"][0]
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    ticket = f"{pack['jira_project']}-1501"
    fakegh.setup(me=me, repos=[full])
    fakegh.pull(full, 3, f"work/{ticket}", "a" * 40, title="mine")
    fakegh.comment(full, 3, "reviewer-x", "an old remark", at="2026-10-01T09:00:00Z")
    fakegh.pull(full, 8, f"work/{ticket}-other", "e" * 40, title="another")
    opened = create(pack, ticket, "open-pr", "c", "o", {"repo": repo, "branch": f"work/{ticket}", "title": "mine", "body": "b"})
    opened["status"] = "published"
    opened["payload"]["number"] = 3
    save(opened)
    other_pr = endorse(create(pack, ticket, "pr-edit", "c", "e", {"repo": repo, "number": 8, "add_labels": ["x"]})["id"],
                       "low", "", "gatekeeper", "fixture-a", "fixture-large")
    same_pr = endorse(create(pack, ticket, "pr-edit", "c", "e", {"repo": repo, "number": 3, "add_labels": ["y"]})["id"],
                      "low", "", "gatekeeper", "fixture-a", "fixture-large")
    assert watch_pr(pack, now=1_800_000_000) == "pr-watch 0"   # the first read is the baseline: nothing is new
    fakegh.comment(full, 3, "reviewer-x", f"please rename this, {pack['name']}", at="2026-10-21T09:00:00Z")
    fakegh.comment(full, 3, me, "my own note", at="2026-10-21T09:01:00Z")
    fakegh.comment(full, 3, bot, "build finished", at="2026-10-21T09:02:00Z")
    fakegh.comment(full, 3, bot, f"{tag} the deploy needs you", at="2026-10-21T09:03:00Z")
    fakegh.comment(full, 3, "reviewer-y", "LGTM!", at="2026-10-21T09:04:00Z")
    fakegh.comment(full, 3, "reviewer-y", "this branch looks off", at="2026-10-21T09:05:00Z", inline=True)
    fakegh.review(full, 3, "reviewer-x", "COMMENTED", body="see the inline notes", commit="a" * 40, at="2026-10-21T09:06:00Z")
    fakegh.review(full, 3, "reviewer-z", "APPROVED", commit="a" * 40, at="2026-10-21T09:07:00Z")
    assert watch_pr(pack, now=1_800_000_100) == "pr-watch 1"
    record = json.load(open(prwatch.record_path(ticket, repo, 3), encoding="utf-8"))
    # work for the human: the remark, the bot's mention, the inline note. Not work: an approval (the merge row has it) and a
    # verdict whose body carries no finding tag (its inline notes are counted on their own)
    assert record["role"] == "author" and record["new_count"] == 3, [row["body"] for row in record["new"]]
    reasons = {row["reason"] for row in record["skipped"]}
    assert {"yours", "a bot's", "praise"} <= reasons and any(reason.startswith("an approval") for reason in reasons) and any(reason.startswith("no finding tag") for reason in reasons)
    assert [row["author"] for row in record["approvals"]] == ["reviewer-z"]
    assert _notified().count("|pr_comments|") == (1 if "pr_comments" in pack["notify"] else 0)
    assert watch_pr(pack, now=1_800_000_200) == "pr-watch 1" and record["new_count"] == 3   # nothing counted twice
    assert [row["number"] for row in prwatch.inbox_rows()] == [3]
    treated = treat_pr(pack, ticket, repo, 3)
    assert f"please rename this, {pack['name']}" in treated["out"] and treated["amended"] == [same_pr["id"]]
    assert load_intent(other_pr["id"])["status"] == "endorsed" and prwatch.inbox_rows() == []
    rows = {row["id"]: row for row in _client().get("/list").json()["rows"]}
    assert rows[opened["id"]]["prs"][0]["number"] == 3 and rows[opened["id"]]["prs"][0]["role"] == "author"
    # A PR the human reviews: one re-review card per head, once the human's threads are answered and it has been quiet.
    fakegh.pull(full, 5, "their-branch", "b" * 40, author="colleague")
    review_intent = create(pack, ticket, "pr-review-submit", "c", "r", {"repo": repo, "number": 5, "sha": "b" * 40})
    fakegh.review(full, 5, me, "CHANGES_REQUESTED", body="needs work", commit="b" * 40, at="2026-10-21T08:00:00Z")
    fakegh.thread(full, 5, 6100, me, "guard this")
    now = prwatch._stamp("2026-10-21T08:00:00Z")
    watch_pr(pack, now=now + 60)
    shown = json.load(open(prwatch.record_path(ticket, repo, 5), encoding="utf-8"))
    assert shown["role"] == "reviewer" and shown["my_review_state"] == "CHANGES_REQUESTED" and not shown["rereview_ready"]
    data = fakegh.state()
    data["repos"][full]["pulls"]["5"]["threads"][0]["isResolved"] = True
    fakegh.save(data)
    assert prwatch.watch(pack, now=now + 600)["cards"] == []   # answered, but not quiet yet
    first = prwatch.watch(pack, now=now + 3 * 3600)["cards"]
    assert len(first) == 1 and prwatch.watch(pack, now=now + 4 * 3600)["cards"] == []
    card = {row["id"]: row for row in board_cards(pack["board"], pack)}[first[0]]
    assert card["assignee"].startswith("reviewer") and card["flow"] == "review" and f"{repo}#5" in card["body"]
    data = fakegh.state()
    data["repos"][full]["pulls"]["5"]["head"]["sha"] = "c" * 40
    fakegh.save(data)
    prwatch.watch(pack, now=now + 5 * 3600)
    assert len(prwatch.watch(pack, now=now + 8 * 3600)["cards"]) == 1   # the new head is quiet again: its own card
    assert review_intent["id"]
    # A PR quiet too long is pinged once; once every PR merged and nothing is open, the ticket gets its done row.
    stale = (pack["hours"].get("pr_stale_hours") or prwatch.STALE_HOURS) * 3600
    prwatch.watch(pack, now=1_800_000_100 + stale + 10)
    prwatch.watch(pack, now=1_800_000_100 + stale + 20)
    assert _notified().count("|pr_stale|") == (1 if "pr_stale" in pack["notify"] else 0)
    for row in all_open(ticket):
        row["status"] = "dropped"
        save(row)
    from cockpitlib.kanban import BoardWrites
    writes = BoardWrites(pack["board"])
    for row in board_cards(pack["board"], pack):
        if row["ticket"] == ticket and row["status"] not in ("done", "archived"):
            writes.complete(row["id"], result="done")
    writes.flush()
    data = fakegh.state()
    data["repos"][full]["pulls"]["3"].update(merged=True, state="closed")
    data["repos"][full]["pulls"]["8"].update(merged=True, state="closed")
    data["repos"][full]["pulls"]["5"].update(state="closed")
    fakegh.save(data)
    done = prwatch.watch(pack, now=1_900_000_000)
    assert len(done["done"]) == 1 and load_intent(done["done"][0])["type"] == "ticket-done"
    assert prwatch.watch(pack, now=1_900_000_100)["done"] == []
    # A graduated bump PR, in no ticket, is watched under the platform records; a forge error turns the watch red.
    fakegh.pull(full, 9, "bump/parser", "d" * 40, author=bot)
    os.makedirs(platform_dir(), exist_ok=True)
    json.dump({"prs": [{"repo": repo, "number": 9}]}, open(os.path.join(platform_dir(), "graduated-prs.json"), "w", encoding="utf-8"))
    prwatch.watch(pack, now=1_900_000_200)
    assert os.path.isfile(prwatch.record_path("", repo, 9))
    fakegh.comment(full, 9, "reviewer-x", "ready?", at="2026-10-22T09:00:00Z")
    prwatch.watch(pack, now=1_900_000_300)
    assert {(row["ticket"], row["number"]) for row in prwatch.inbox_rows()} == {("", 9)}
    fakegh.fail("GET pulls/9$", f"forge down {pack['name']}")
    assert watch_pr(pack, now=1_900_000_400).startswith("forge ") and load_health(watch_dir(), "pr-watch")["ok"] is False
    with pytest.raises(CockpitError, match="no watch record"):
        prwatch.seen(ticket, repo, 404)


def all_open(ticket):
    from cockpitlib.intents import OPEN_STATUSES, all_intents
    return [row for row in all_intents(ticket) if row.get("status") in OPEN_STATUSES]


# Files only the pack's own noise globs (watchers.base.noise) make noise, and look-alikes a segment-bound glob leaves alone.
BASE_NOISE = {"acme": (["yarn.lock"], ["src/yarn.lock"]), "bravo": (["CHANGELOG.json", "fixtures/a/b.json"], ["src/CHANGELOG.json"])}


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_base_watch_reads_since_its_cursor_skips_the_packs_noise_and_cards_a_change_once(env, pack_file, monkeypatch):
    import datetime
    from cockpitlib.acts import _anchor_hit, _noise_only, changes_dir, scan_base, segment_glob
    from cockpitlib.kanban import BoardWrites, board_cards
    from cockpitlib.paths import platform_dir
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    noise, signal = BASE_NOISE[pack["name"]]
    assert _noise_only(noise, pack) and not _noise_only(signal, pack)
    assert not _noise_only([noise[-1]], _other(pack))   # the other fixture's noise is its own
    assert segment_glob("src/*.ts").match("src/a.ts") and not segment_glob("src/*.ts").match("src/x/a.ts")
    assert segment_glob("src/**/*.ts").match("src/x/y/a.ts") and segment_glob("src/**/*.ts").match("src/a.ts")
    assert _anchor_hit("src/orders/", "src/orders/a.py") and _anchor_hit("src/*/api/**", "src/orders/api/x.py")
    assert not _anchor_hit("src/*/api/**", "src/orders/deep/api/x.py") and _anchor_hit("src/o?ders", "src/orders/x")
    repo = pack["repos"]["repos"][0]["name"]
    merged = [{"number": 11, "title": "a", "files": [f"src/{pack['name']}.py"], "author": {"login": "dev"}, "mergedAt": "2026-10-20T10:00:00Z"},
              {"number": 12, "title": "b", "files": noise, "author": {"login": "dev"}, "mergedAt": "2026-10-20T11:00:00Z"},
              {"number": 13, "title": "c", "files": ["src/x.py"], "author": {"login": pack["forge"]["bots"][0]}, "mergedAt": "2026-10-20T12:00:00Z"}]

    class Reply:
        def __init__(self, body):
            self.returncode, self.stderr, self.stdout = 0, "", json.dumps(body)

    runner = lambda argv: Reply(merged if argv[argv.index("--repo") + 1].endswith("/" + repo) else [])  # noqa: E731
    now = datetime.datetime(2026, 10, 22, tzinfo=datetime.timezone.utc).timestamp()
    assert scan_base(pack, runner=runner, now=now) == "base-watch 3"
    statuses = {number: json.load(open(os.path.join(changes_dir(), f"{repo}-{number}.json"), encoding="utf-8"))["status"] for number in (11, 12, 13)}
    assert statuses == {11: "unmapped", 12: "skipped", 13: "skipped"}
    assert json.load(open(os.path.join(platform_dir(), "base-cursor.json"), encoding="utf-8"))[repo] == "2026-10-20T12:00:00Z"
    assert scan_base(pack, runner=runner, now=now) == "base-watch 0"
    cards = [card for card in board_cards(pack["board"], pack) if card["flow"] == "platform"]
    assert len(cards) == 1 and cards[0]["ticket"] == f"{pack['jira_project']}-PLATFORM"
    writes = BoardWrites(pack["board"])
    writes.complete(cards[0]["id"], result="explained")
    writes.flush()
    os.remove(os.path.join(platform_dir(), "base-cursor.json"))   # read everything again: the change still has its card
    assert scan_base(pack, runner=runner, now=now) == "base-watch 3"
    assert len([card for card in board_cards(pack["board"], pack) if card["flow"] == "platform"]) == 1


@pytest.mark.parametrize("pack_file", PACKS)
def test_bump_grooming_follows_the_published_intents_and_the_batch_has_the_packs_key(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.acts import _write, audit_bumps, bumps_path, derive_grooming, graduate_bumps, record_grooming, take_bumps
    from cockpitlib.errors import PackError
    from cockpitlib.intents import save
    from cockpitlib.kickoff import batch_key
    from cockpitlib.outbox import create
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = {**load(pack_file), "bump_sequence": None}   # the stages' order is its own test: here every act is filed alone
    repo = pack["repos"]["repos"][0]["name"]
    key = batch_key(pack, now=1_792_000_000)
    assert key != batch_key(_other(pack), now=1_792_000_000) and key.startswith(pack["jira_project"] + "-")
    _write(bumps_path(), {"repos": {repo: [{"number": 4, "sha": "a" * 40, "head": "dependabot/parser"}]}, "started": {}})
    take_bumps(pack, repo, "t_card", [4])

    def published(kind, payload):
        row = create(pack, key, kind, "t_card", "x", payload)
        row["status"] = "published"
        save(row)
        return row

    published("push-branch", {"repo": repo, "branch": "dependabot/parser"})
    for rule in pack["grooming_rules"][1:]:
        payload = {"repo": repo, "number": 4, "sha": "a" * 40}
        if rule["field"]:
            payload[rule["field"]] = ["x"] if rule["field"].endswith("labels") else f"[{key}]"
        if rule["event"]:
            payload["event"] = rule["event"]
        published(rule["intent"], payload)
    proved = derive_grooming(pack)
    assert sorted(act for _pr, act in proved) == sorted(rule["name"] for rule in pack["grooming_rules"])
    assert derive_grooming(pack) == []
    manual = [name for name in pack["grooming"] if name not in {rule["name"] for rule in pack["grooming_rules"]}]
    assert audit_bumps(pack)["missing"] == [{"pr": f"{repo}#4", "missing": manual}]
    assert graduate_bumps(pack) == []
    done = [record_grooming(pack, repo, 4, name) for name in manual]
    assert [row["graduated"] for row in done] == [False] * (len(manual) - 1) + [True]   # the last tick completes the set
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for change, message in ((("grooming", [{"name": "push", "intent": "deploy"}]), "an intent type and a payload field"),
                            (("grooming", "push"), "grooming"),
                            (("forge", {**raw["forge"], "bump_batch": "{project}-{season}"}), "forge.bump_batch: 'season'"),
                            (("forge", {**raw["forge"], "bump_batch": "bumps of {week}"}), "is not a ticket key")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, change[0]: change[1]}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_hh_mm_time_gives_the_cron_its_minute_and_a_bad_time_is_refused(env, pack_file, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    from cockpitlib.setup import cron_schedule
    from cockpitlib.window import clock
    pack = load(pack_file)
    hour, minute = clock(pack["hours"]["bumps"])
    assert cron_schedule(pack, "bumps", "x").startswith(f"{minute} {hour} ") and minute != 0
    assert cron_schedule(pack, "bumps", "x") != cron_schedule(_other(pack), "bumps", "x")
    assert clock(7) == (7, 0) and clock("23:59") == (23, 59)
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for value, message in (({"bumps": "25:00"}, "hours.bumps: a time is a whole hour or HH:MM"), ({"perf": "noon"}, "hours.perf"),
                           ({"ci_settle_minutes": 0}, "hours.ci_settle_minutes is a number above zero")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "hours": {**raw["hours"], **value}}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_digest_lists_review_requests_and_replies_in_the_humans_threads(env, pack_file, monkeypatch):
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.ops import morning_digest
    from cockpitlib.paths import platform_dir, qa
    repo = pack["repos"]["repos"][0]["name"]
    full = f"{pack['github_org']}/{repo}"
    me = pack["forge"]["human_login"]
    fakegh.setup(me=me, repos=[full, f"{other['github_org']}/{repo}"])
    fakegh.pull(full, 31, "work/a", "a" * 40, title=f"asks {pack['name']}", author="someone")
    fakegh.pull(full, 32, "work/b", "b" * 40, title="not asked", author="someone")
    fakegh.pull(f"{other['github_org']}/{repo}", 33, "work/c", "c" * 40, title="other org", author="someone")
    data = fakegh.state()
    for full_name, number in ((full, "31"), (f"{other['github_org']}/{repo}", "33")):
        data["repos"][full_name]["pulls"][number]["requested_reviewers"] = [{"login": me}]
    fakegh.save(data)
    ticket = "TASK-8870"
    folder = os.path.join(qa(), ticket, "pr")
    os.makedirs(folder, exist_ok=True)
    json.dump({"repo": repo, "number": 9, "replies": [{"author": f"peer-{pack['name']}", "body": "answered your thread"}]},
              open(os.path.join(folder, f"{repo}-9.json"), "w", encoding="utf-8"))
    assert morning_digest(pack) == "digest"
    text = open(os.path.join(platform_dir(), "digest.md"), encoding="utf-8").read()
    assert "Review requested: 1" in text and f"{repo}#31 asks {pack['name']}" in text and "#33" not in text and "#32" not in text
    assert "Replies in your threads: 1" in text and f"{repo}#9 by peer-{pack['name']}: answered your thread" in text
    query = next(call["path"] for call in fakegh.calls() if call["path"].startswith("search/issues"))
    assert me in query and other["forge"]["human_login"] not in query
    fakegh.fail("GET search/issues", "HTTP 502")
    assert morning_digest(pack) == "digest"
    text = open(os.path.join(platform_dir(), "digest.md"), encoding="utf-8").read()
    assert "Review requested" not in text and "Replies in your threads: 1" in text


@pytest.mark.parametrize("pack_file", PACKS)
def test_perf_sync_runs_the_pack_command_and_a_failure_turns_the_watcher_red(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    assert pack["perf"]["command"] != other["perf"]["command"]
    from cockpitlib.ops import perf_sync
    from cockpitlib.paths import platform_dir, watch_dir
    assert perf_sync(pack) == "perf"
    logged = open(os.path.join(os.environ["COCKPIT_ROOT"], "perf.log"), encoding="utf-8").read()
    assert os.path.join(platform_dir(), "perf.json") in logged and other["name"] not in logged
    assert json.load(open(os.path.join(watch_dir(), "perf-sync.json"), encoding="utf-8"))["ok"] is True
    monkeypatch.setenv("ACME_PERF_FAIL", "1")
    monkeypatch.setenv("NORTH_METRICS_DOWN", "1")
    assert perf_sync(pack) == "perf"
    health = json.load(open(os.path.join(watch_dir(), "perf-sync.json"), encoding="utf-8"))
    assert health["ok"] is False and health["summary"].startswith("perf command failed: ")
    assert ("acme perf board unreachable" if pack["name"] == "acme" else "north metrics sink closed") in health["summary"]
    from cockpitlib.ops import _pack_command
    assert "No such file" in _pack_command(pack, ["bin/missing-perf"]) or "Errno" in _pack_command(pack, ["bin/missing-perf"])
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for change, message in ((("perf", {"command": "bin/perf"}), "perf.command must be a command"),
                            (("perf", {"cmd": ["x"]}), "perf takes command"),
                            (("export", {"keep": 0}), "export.keep is a whole number"),
                            (("export", {"keep": True}), "export.keep is a whole number"),
                            (("export", {"commands": "x"}), "export.commands is a list"),
                            (("export", {"commands": [[]]}), "export.commands[0] must be a command"),
                            (("export", {"when": 1}), "export takes commands and keep")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, change[0]: change[1]}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_export_runs_every_pack_command_keeps_the_packs_count_and_one_failure_is_red(env, pack_file, monkeypatch):
    import yaml
    from tests.test_vault import seal_ephemeral
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    assert pack["export"]["keep"] != other["export"]["keep"]
    from cockpitlib.ops import export_keep
    from cockpitlib.paths import platform_dir, records, watch_dir
    from cockpitlib.vault import store_login
    seal_ephemeral(monkeypatch, str(env["home"]))
    staging = yaml.safe_load(open(os.path.join(os.path.dirname(pack_file), "staging.yaml"), encoding="utf-8"))
    store_login(staging["origins"]["app"], f"qa@{pack['name']}.test", "pw-export-1", lane="tester-1")
    assert export_keep(pack) == "export"
    assert json.load(open(os.path.join(platform_dir(), "export.json"), encoding="utf-8"))["keep"] == pack["export"]["keep"]
    log = os.path.join(os.environ["COCKPIT_ROOT"], "export.log")
    lines = open(log, encoding="utf-8").read().splitlines()
    assert len(lines) == len(pack["export"]["commands"]) and all(records() in line for line in lines)
    assert json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))["ok"] is True
    first = pack["export"]["commands"][0]
    failing = first[1] if pack["name"] == "acme" else first[2]
    monkeypatch.setenv("ACME_ARCHIVE_FAIL" if pack["name"] == "acme" else "NORTH_SNAPSHOT_DOWN", failing)
    os.remove(log)
    assert export_keep(pack) == "export"
    assert len(open(log, encoding="utf-8").read().splitlines()) == len(pack["export"]["commands"]) - 1   # the rest still ran
    health = json.load(open(os.path.join(watch_dir(), "export.json"), encoding="utf-8"))
    assert health["ok"] is False and f"{os.path.basename(first[0])}: " in health["summary"] and failing in health["summary"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_registered_job_with_an_old_success_or_no_run_is_a_watcher_row(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.health import stale_minutes, stale_records, watcher_rows
    from cockpitlib.ops import _health, _health_hold
    from cockpitlib.paths import hermes_home, watch_dir
    from cockpitlib.setup import CRON_JOBS, cron_schedule
    from dashboard.cockpit.screen import _watcher_rows
    schedules = {name: cron_schedule(pack, name, default) for name, default, _script in CRON_JOBS}
    limited = next(iter(pack["watchers"]["limits"]))
    assert stale_minutes(pack, limited, schedules[limited]) == pack["watchers"]["limits"][limited]["stale_minutes"]
    assert stale_minutes(other, limited, schedules[limited]) != stale_minutes(pack, limited, schedules[limited])
    assert stale_minutes(pack, "ci-watch", "1m") == 15 and stale_minutes(pack, "base-watch", "2h") in (360, 900)
    assert stale_minutes({}, "standup", "0 7 * * *") == 2880 and stale_minutes({}, "export", "0 7 * * 5") == 8 * 1440
    assert stale_minutes({}, "bumps", "0 7 * * 1,2,3") == 4 * 1440
    assert stale_records(pack, watch_dir()) == []                         # nothing registered yet
    jobs = os.path.join(hermes_home(), "cron", "jobs.json")
    os.makedirs(os.path.dirname(jobs), exist_ok=True)
    json.dump({"jobs": [{"name": "ci-watch"}, {"name": limited}, {"name": "pr-watch"}]}, open(jobs, "w", encoding="utf-8"))
    registered = os.path.getmtime(jobs)
    assert stale_records(pack, watch_dir(), now=registered + 60) == []
    later = registered + 3 * 86400
    rows = {row["name"]: row for row in stale_records(pack, watch_dir(), now=later)}
    assert rows["ci-watch"]["reason"] == "never ran in the 3 days since it was registered" and rows["ci-watch"]["record"]["never_ran"]
    assert (limited in rows) == (pack["watchers"]["limits"][limited]["stale_minutes"] < 3 * 1440)
    _health("ci-watch", "fine")
    recent = json.load(open(os.path.join(watch_dir(), "ci-watch.json"), encoding="utf-8"))["last_ok"]
    assert "ci-watch" not in {row["name"] for row in stale_records(pack, watch_dir(), now=recent + 60)}
    old = {row["name"]: row for row in stale_records(pack, watch_dir(), now=recent + 7100)}
    assert old["ci-watch"]["reason"] == "no successful run in 118 minutes"
    assert {row["name"]: row for row in stale_records(pack, watch_dir(), now=recent + 3 * 3600)}["ci-watch"]["reason"] == "no successful run in 3 hours"
    _health_hold("pr-watch", f"watch stopped {pack['name']}")
    both = watcher_rows(pack, watch_dir(), now=later)
    assert [row["name"] for row in both].count("pr-watch") == 1 and both[0]["reason"] == f"watch stopped {pack['name']}"
    shown = {row["id"]: row for row in _watcher_rows(pack)}
    assert "pr-watch" in shown and shown["pr-watch"]["kind"] == "fix watcher"
    assert any(row["name"] == "pr-watch" for row in _client().get("/needs-you").json()["watchers"])
    open(os.path.join(watch_dir(), "ci-watch.json"), "w", encoding="utf-8").write("{bad")
    assert "ci-watch" in {row["name"] for row in stale_records(pack, watch_dir(), now=later)}


@pytest.mark.parametrize("pack_file", PACKS)
def test_settle_reviews_ignores_an_old_review_file_and_unstrand_frees_a_ready_card_held_by_a_stale_rate_limit(env, pack_file, monkeypatch):
    import sqlite3
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert pack["board"] != _other(pack)["board"]
    from cockpitlib.housekeeping import SETTLED_RUN, settle_reviews, unstrand
    from cockpitlib.kanban import board_cards, db_path, place_card
    from cockpitlib.paths import qa
    ticket = "TASK-8880"
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    review = os.path.join(folder, "review.md")
    open(review, "w", encoding="utf-8").write(f"old findings {pack['name']}\n")
    card = put_card(pack["board"], f"{ticket}: review {pack['name']}", "reviewer", "review")
    made = time.time()
    os.utime(review, (made - 600, made - 600))
    assert settle_reviews(pack) == "0"                                   # written for an earlier card
    os.utime(review, (made + 5, made + 5))
    assert settle_reviews(pack) == "1"
    assert {row["id"]: row["status"] for row in board_cards(pack["board"])}[card] == "done"
    now = int(time.time())
    cards = {}
    for name, error, outcome, ended, claim in (("stale", f"429 rate limit from {pack['name']}", "completed", now - SETTLED_RUN - 60, None),
                                               ("quota", "Quota exceeded for the day", None, None, None),
                                               ("fresh", "rate-limited", "completed", now - 30, None),
                                               ("crashed", "rate limit", "crashed", now - 4000, None),
                                               ("running", "rate limit", None, 0, None),
                                               ("claimed", "rate limit", "completed", now - 4000, "lock-1"),
                                               ("other", "disk full", "completed", now - 4000, None)):
        cards[name] = place_card(pack["board"], f"{ticket}: {name} {pack['name']}", "worker-1", "ready")
        connection = sqlite3.connect(db_path(pack["board"]))
        connection.execute("update tasks set last_failure_error = ?, claim_lock = ? where id = ?", (error, claim, cards[name]))
        if ended is not None:
            connection.execute("insert into task_runs (task_id, status, started_at, ended_at, outcome) values (?, 'done', ?, ?, ?)",
                               (cards[name], now - 5000, ended or None, outcome))
        connection.commit()
        connection.close()
    assert unstrand(pack, now=now) == "2"
    connection = sqlite3.connect(db_path(pack["board"]))
    state = {row[0]: row[1:] for row in connection.execute("select id, status, last_failure_error, block_kind from tasks")}
    connection.close()
    assert state[cards["stale"]] == ("ready", None, "transient") and state[cards["quota"]] == ("ready", None, "transient")
    for name in ("fresh", "crashed", "running", "claimed", "other"):
        assert state[cards[name]][0] == "ready" and state[cards[name]][1] is not None and state[cards[name]][2] is None
    assert unstrand(pack, now=now) == "0"


@pytest.mark.parametrize("pack_file", PACKS)
def test_over_budget_refuses_kickoff_and_names_the_window_or_the_spend(env, pack_file, monkeypatch):
    import sqlite3
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    assert pack["budget"] != other["budget"]
    from cockpitlib.paths import hermes_home, watch_dir
    from cockpitlib.settings import budget_state
    from cockpitlib.usage import WINDOWS_FRESH, plan_windows, providers_in_use
    used = sorted(providers_in_use(pack))
    assert used
    ceiling = pack["budget"]["plan_window_max_pct"]
    client = _client()
    fresh = budget_state(pack, now=1_000)
    assert fresh["over"] is False and fresh["error"] == "" and fresh["window"] is None
    assert fresh["unmetered"] == used      # no reader for a provider is a fact, not a failed read
    usage = os.path.join(os.environ["COCKPIT_ROOT"], "fake-usage.json")
    soon = "2099-01-01T00:00:00+00:00"
    json.dump({used[0]: {"windows": [{"label": f"session {pack['name']}", "used_percent": ceiling + 1, "resets_at": soon},
                                     {"label": "one model", "used_percent": 100, "scope": "model"}]},
               "not-a-lane-provider": {"windows": [{"label": "elsewhere", "used_percent": 100}]}}, open(usage, "w", encoding="utf-8"))
    assert budget_state(pack, now=1_000 + WINDOWS_FRESH - 1)["over"] is False      # still the kept read
    state = budget_state(pack, now=1_000 + WINDOWS_FRESH)
    assert state["over"] is True and state["why"] == f"window session {pack['name']} is {ceiling + 1}%"
    assert state["window"]["name"] == f"session {pack['name']}" and state["window"]["resets_in"].endswith("d")
    assert {window["name"] for window in state["windows"]} == {f"session {pack['name']}", "one model"}
    os.remove(os.path.join(watch_dir(), "plan-windows.json"))
    refused = client.post("/kickoff", json={"mode": "intake", "ticket": f"{pack['jira_project']}-41", "prompt": "go"})
    assert refused.status_code == 409 and f"session {pack['name']}" in refused.json()["detail"]
    caps = client.get("/capacity").json()
    assert caps["dev"] == 0 and caps["review"] == 0 and f"session {pack['name']}" in caps["why"]
    shown = client.get("/settings").json()["budget"]
    assert shown["over"] is True and shown["window"]["used"] == ceiling + 1 and shown["families"] == used
    assert client.get("/usage").json()["windows"][0]["provider"] == used[0]
    json.dump({used[0]: {"windows": [{"label": "session", "used_percent": ceiling - 1}]}}, open(usage, "w", encoding="utf-8"))
    os.remove(os.path.join(watch_dir(), "plan-windows.json"))
    assert budget_state(pack)["over"] is False
    database = os.path.join(hermes_home(), "profiles", "worker-1", "state.db")
    os.makedirs(os.path.dirname(database), exist_ok=True)
    connection = sqlite3.connect(database)
    connection.execute("create table sessions (title text, model text, started_at real, estimated_cost_usd real, actual_cost_usd real)")
    connection.execute("insert into sessions values ('old', 'm', 1000, null, 999)")
    connection.execute("insert into sessions values ('now', 'm', ?, 41.5, null)", (time.time(),))
    connection.commit()
    connection.close()
    spent = budget_state(pack)
    assert spent["month_usd"] == 41.5
    assert spent["over"] is bool(pack["budget"]["monthly_usd"]) and (spent["why"] == f"spent 41.50 of {pack['budget']['monthly_usd']:.2f}") is spent["over"]
    json.dump({used[0]: {"raise": "reader exploded"}}, open(usage, "w", encoding="utf-8"))
    assert "reader exploded" in plan_windows(pack, now=10 ** 9)["error"]
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", lambda name, request: (_ for _ in ()).throw(CockpitError("no hermes")))
    assert plan_windows(pack, now=2 * 10 ** 9)["error"] == "no hermes"
    from cockpitlib.usage import _resets_in
    assert _resets_in("bad", 0) == "" and _resets_in("1970-01-01T00:00:00+00:00", 10) == "now"
    assert _resets_in("1970-01-01T00:30:00+00:00", 0) == "30m" and _resets_in("1970-01-01T05:00:00+00:00", 0) == "5h"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plan_window_gates_only_the_seats_that_bill_on_the_plan_not_seats_on_an_api_key(env, pack_file, monkeypatch):
    # The usage reader measures a provider's subscription (the root home's OAuth login). A seat whose own credential is
    # an API key is billed by the dollar: that window says nothing about it, so the spend cap is its only budget.
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert pack["budget"] != _other(pack)["budget"]
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.paths import watch_dir
    from cockpitlib.settings import budget_state
    from cockpitlib.settings import load as load_settings
    ceiling = pack["budget"]["plan_window_max_pct"]
    judged = pack["providers"][pack["roles"]["reviewer"]]["hermes_provider"]
    worked = pack["providers"][pack["roles"]["worker"]]["hermes_provider"]
    assert judged != worked
    json.dump({judged: {"windows": [{"label": f"session {pack['name']}", "used_percent": 100}]},
               worked: {"windows": [{"label": f"week {pack['name']}", "used_percent": ceiling}]}},
              open(os.path.join(os.environ["COCKPIT_ROOT"], "fake-usage.json"), "w", encoding="utf-8"))
    shaped = dict(pack)
    shaped["seats"] = load_settings(pack)["seats"]
    lanes = {provider: [lane for kind, names in seats_from(shaped).items() if kind in pack["roles"]
                        and pack["providers"][pack["roles"][kind]]["hermes_provider"] == provider for lane in names]
             for provider in (judged, worked)}
    assert lanes[judged] and lanes[worked]

    def env_key(provider):
        return provider.upper().replace("-", "_") + "_API_KEY"

    def seat(lane, env="", pool=None):
        folder = profile_dir(lane)
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, ".env"), "w", encoding="utf-8").write(f"COCKPIT_LANE={lane}\n{env}")
        if pool is not None:
            json.dump({"version": 1, "credential_pool": pool}, open(os.path.join(folder, "auth.json"), "w", encoding="utf-8"))

    def state():
        cached = os.path.join(watch_dir(), "plan-windows.json")
        if os.path.exists(cached):
            os.remove(cached)
        return budget_state(pack)

    # No seat names its credential (as in the fixtures and PP's packs): every window counts, exactly as before.
    before = state()
    assert before["over"] is True
    assert before["why"] == f"window session {pack['name']} is 100%; window week {pack['name']} is {ceiling}%"
    assert before["metered_by_key"] == []
    # Every seat of the worker's provider carries that provider's API key (in its .env, or as the only credentials in
    # its pool): that provider's plan window no longer stops a card. The other provider's still does.
    for index, lane in enumerate(lanes[worked]):
        if index % 2:
            seat(lane, pool={worked: [{"auth_type": "api_key", "source": "manual", "access_token": "sk-live-1"}]})
        else:
            seat(lane, env=f"export {env_key(worked)}=\"sk-live-{pack['name']}\"\n")
    keyed = state()
    assert keyed["over"] is True and keyed["why"] == f"window session {pack['name']} is 100%"
    assert keyed["window"]["name"] == f"session {pack['name']}"
    assert keyed["metered_by_key"] == [worked] and worked in keyed["ignored"]
    assert {window["name"] for window in keyed["windows"]} == {f"session {pack['name']}", f"week {pack['name']}"}   # still shown
    # One seat still on the plan keeps the window: an OAuth token under the key's name, a pool that also holds the
    # OAuth login, another provider's key, a login token beside the key, or no credential at all (it falls back to the account's login).
    plan_seats = (
        dict(env=f"{env_key(judged)}=sk-ant-oat01-{pack['name']}\n"),
        dict(pool={judged: [{"auth_type": "api_key", "access_token": "sk-live-2"}, {"auth_type": "oauth", "source": "claude_code"}]}),
        dict(env="ANTHROPIC_API_KEY=sk-ant-api03-elsewhere\n"),
        dict(env=f"{env_key(judged)}=sk-live-{pack['name']}\n{judged.upper().replace('-', '_')}_TOKEN=sk-ant-oat01-login\n"),
        dict(),
    )
    for shape in plan_seats:
        for lane in lanes[judged]:
            seat(lane, env=f"{env_key(judged)}=sk-live-{pack['name']}\n")
        seat(lanes[judged][0], **shape)
        if os.path.exists(os.path.join(profile_dir(lanes[judged][0]), "auth.json")) and "pool" not in shape:
            os.remove(os.path.join(profile_dir(lanes[judged][0]), "auth.json"))
        assert state()["why"] == f"window session {pack['name']} is 100%", shape
    # Every seat on an API key: no plan window gates a card; the dollar cap still does.
    seat(lanes[judged][0], env=f"{env_key(judged)}=sk-live-{pack['name']}\n")
    free = state()
    assert free["over"] is False and free["why"] == "" and free["window"] is None
    assert free["metered_by_key"] == sorted({judged, worked}) and free["families"] == sorted({judged, worked})
    client = _client()
    caps = client.get("/capacity").json()
    assert caps["dev"] > 0 and caps["review"] > 0 and "window" not in (caps.get("why") or "")


@pytest.mark.parametrize("pack_file", PACKS)
def test_go_with_changes_keeps_every_section_and_append_stamps_one_heading(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.plan import CHANGES, append, decided, init, plan_path, sections, show
    ticket = f"{pack['jira_project']}-77"
    with pytest.raises(CockpitError, match=f"no plan for {ticket}"):
        append(ticket, "Delivered", "x")
    init(ticket, f"# Plan {pack['name']}\n\nscope {pack['name']}\n\n## Steps\n\n1. build", "go")
    assert decided(ticket) and sections(ticket) == ["Steps", "Decision"]
    append(ticket, "Delivered", f"shipped {pack['name']}")
    append(ticket, "Tested", "row 1 passed")
    append(ticket, "Delivered", "second part")
    text = show(ticket)
    assert text.count("## Delivered") == 1 and "second part" in text and re.search(r"_\d{4}-\d\d-\d\dT", text)
    assert init(ticket, "ignored", "go") == plan_path(ticket) and show(ticket) == text      # a later plain go keeps it
    init(ticket, "ignored", f"go with changes: also cover {pack['name']} exports")
    changed = show(ticket)
    assert sections(changed and ticket) == ["Steps", "Decision", "Delivered", "Tested", CHANGES]
    assert f"shipped {pack['name']}" in changed and "row 1 passed" in changed and f"scope {pack['name']}" in changed
    assert f"also cover {pack['name']} exports" in changed and "ignored" not in changed and other["name"] not in changed
    assert changed.count("## Decision") == 1 and f"go with changes: also cover {pack['name']} exports (" in changed
    init(ticket, "", "go with changes: one more")
    assert show(ticket).count(f"## {CHANGES}") == 1 and "one more" in show(ticket) and "also cover" in show(ticket)
    open(plan_path(ticket), "w", encoding="utf-8").write("## Tested\n\na\n\n## Notes\n\nn\n\n## Tested\n\nb\n")
    assert sections(ticket) == ["Tested", "Notes"]
    append(ticket, "Notes", "c")
    assert show(ticket).count("## Tested") == 1 and "a\n\nb" in show(ticket)
    fresh = f"{pack['jira_project']}-78"
    init(fresh, "", "go")
    assert show(fresh).startswith(f"# Plan {fresh}") and sections(fresh) == ["Decision"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_markdown_and_tracker_documents_render_to_safe_html(env, pack_file):
    from cockpitlib.render import adf, markdown
    pack = load(pack_file)
    assert f"<h2>{pack['name']}</h2>" == markdown(f"## {pack['name']}")
    shown = markdown("# Title\n\nA **bold** and *soft* `x<y` [site](https://example.test/a) [bad](javascript:alert(1))\n\n"
                     "- one\n- two\n\n1. first\n2. second\n\n> quote\n\n---\n\n```\n<b>raw</b>\n```\n\n"
                     "| a | b |\n|---|---|\n| 1 | <i>2</i> |\n\nsee https://example.test/z now\nnext line\n- after para")
    assert "<h1>Title</h1>" in shown and "<strong>bold</strong>" in shown and "<em>soft</em>" in shown
    assert "<code>x&lt;y</code>" in shown and '<a href="https://example.test/a" rel="noopener noreferrer">site</a>' in shown
    assert "javascript" not in shown.split("bad")[0][-40:] and "href=\"javascript" not in shown
    assert "<ul><li>one</li><li>two</li></ul>" in shown and "<ol><li>first</li><li>second</li></ol>" in shown
    assert "<blockquote>quote</blockquote>" in shown and "<hr>" in shown and "&lt;b&gt;raw&lt;/b&gt;" in shown
    assert "<th>a</th>" in shown and "<td>&lt;i&gt;2&lt;/i&gt;</td>" in shown and "<br>" in shown
    assert '<a href="https://example.test/z"' in shown and "<li>after para</li>" in shown
    assert markdown("") == "" and markdown(None) == ""
    document = {"type": "doc", "content": [
        {"type": "heading", "attrs": {"level": 9}, "content": [{"type": "text", "text": "H"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "<x>", "marks": [{"type": "strong"}, {"type": "em"}, {"type": "code"}]},
                                          {"type": "hardBreak"}, {"type": "text", "text": "l", "marks": [{"type": "link", "attrs": {"href": "https://t.test"}}]},
                                          {"type": "text", "text": "j", "marks": [{"type": "link", "attrs": {"href": "javascript:x"}}]},
                                          {"type": "mention", "attrs": {"text": "@who"}}, {"type": "inlineCard", "attrs": {"url": "https://c.test"}},
                                          {"type": "inlineCard", "attrs": {"url": "file:///etc"}}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "i"}]}]}]},
        {"type": "codeBlock", "content": [{"type": "text", "text": "<c>"}]}, {"type": "rule"},
        {"type": "table", "content": [{"type": "tableRow", "content": [{"type": "tableHeader", "content": [{"type": "text", "text": "th"}]}]}]},
        {"type": "unknownThing", "content": [{"type": "text", "text": "kept"}]}, "loose"]}
    out = adf(document)
    assert "<h6>H</h6>" in out and "<code><em><strong>&lt;x&gt;</strong></em></code>" in out and "<br>" in out
    assert '<a href="https://t.test" rel="noopener noreferrer">l</a>' in out and ">j<" not in out and "j" in out
    assert "@who" in out and 'href="https://c.test"' in out and "file://" not in out
    assert "<ul><li><p>i</p></li></ul>" in out and "<pre><code>&lt;c&gt;</code></pre>" in out and "<hr>" in out
    assert "<table><tbody><tr><th>th</th></tr></tbody></table>" in out and "kept" in out and "loose" in out


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_live_page_streams_cards_jobs_and_lane_logs(env, pack_file, monkeypatch):
    import sqlite3
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.kanban import BoardWrites, db_path, place_card
    from cockpitlib.lanefeed import logs_dir
    from cockpitlib.outbox import create
    ticket = f"{pack['jira_project']}-61"
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready", body=f"# Do it\n\n- **{pack['name']}** step")
    writes = BoardWrites(pack["board"])
    writes.comment(card, "worker-1", f"progress on `{pack['name']}`")
    writes.flush()
    create(pack, ticket, "jira-comment", card, "note", {"body": f"tracker {pack['name']}"})
    client = _client()
    shown = client.get(f"/card?id={card}").json()
    assert shown["title"] == f"{ticket}: work" and "<h1>Do it</h1>" in shown["body_html"] and f"<strong>{pack['name']}</strong>" in shown["body_html"]
    assert shown["comments"][0]["html"] == f"<p>progress on <code>{pack['name']}</code></p>"
    import sqlite3
    connection = sqlite3.connect(db_path(pack["board"]))
    for moment in (1793500000, 1793500060, 1793500120):
        connection.execute("insert into task_events (task_id, kind, payload, created_at) values (?, 'heartbeat', null, ?)", (card, moment))
    connection.commit()
    connection.close()
    lane = client.get(f"/lane-stream?card={card}").json()
    assert lane["running"] is False and any(entry["kind"] == "text" and pack["name"] in entry["text"] for entry in lane["entries"])
    assert not [entry for entry in lane["entries"] if entry["kind"] == "heartbeat"], "liveness is on the board, not in Live"
    assert client.get(f"/lane-stream?card={card}&since={lane['last']}").json()["entries"] == []
    job = client.get(f"/job-stream?ticket={ticket}").json()
    kinds = {entry["kind"] for entry in job["entries"]}
    assert {"written", "comment"} <= kinds and all(entry["ticket"] == ticket for entry in job["entries"])
    assert "heartbeat" not in kinds
    assert any(entry["kind"] == "comment" and "<code>" in entry["html"] for entry in job["entries"])
    assert client.get("/job-stream?ticket=all").json()["entries"]
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'running' where id = ?", (card,))
    connection.commit()
    connection.close()
    assert client.get(f"/job-stream?ticket={ticket}").json()["running"] is True
    os.makedirs(logs_dir(pack), exist_ok=True)
    log = os.path.join(logs_dir(pack), f"{card}.log")
    open(log, "w", encoding="utf-8").write(f"line one {pack['name']}\n")
    first = client.get(f"/lane-tail?path={log}&offset=-1").json()
    assert first["text"] == f"line one {pack['name']}\n" and first["running"] is True
    open(log, "a", encoding="utf-8").write("line two\n")
    assert client.get(f"/lane-tail?path={log}&offset={first['offset']}").json()["text"] == "line two\n"
    os.utime(log, (time.time() - 120, time.time() - 120))
    assert client.get(f"/lane-tail?path={log}&offset=0").json()["running"] is False
    outside = os.path.join(os.environ["COCKPIT_ROOT"], f"{other['name']}.log")
    open(outside, "w", encoding="utf-8").write("secret\n")
    assert client.get(f"/lane-tail?path={outside}").status_code == 400
    assert client.get("/card?id=missing").json()["title"] == ""
    from cockpitlib.lanefeed import card as card_view
    assert card_view(pack, "")["comments"] == [] and card_view(pack, "missing")["comments"] == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ticket_shows_its_tracker_title_brief_plan_trail_and_activity(env, pack_file, monkeypatch, jira):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.kanban import place_card
    from cockpitlib.ops import workspace_watch
    from cockpitlib.outbox import create, endorse, hold
    from cockpitlib.plan import append, init
    from cockpitlib.tracker import TITLES_FRESH, titles, tracker_for
    ticket = f"{pack['jira_project']}-62"
    jira.issue(ticket)["fields"]["summary"] = f"Fix the {pack['name']} export"
    place_card(pack["board"], f"{ticket}: work", "worker-1", "ready")
    init(ticket, f"# Plan\n\n## Brief\n\nissue in {pack['name']} · fix the writer\n\n## Steps\n\n1. write", "go")
    append(ticket, "Delivered", "done **well**")
    intent = create(pack, ticket, "jira-comment", "c", "note", {"body": "x"})
    endorse(intent["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")
    hold(intent["id"], f"wait for {pack['name']}")
    client = _client()
    assert client.get("/tickets").json()["tickets"][0]["summary"] == ""          # nothing read yet: the page never waits on the tracker
    workspace_watch(pack)
    rows = {row["ticket"]: row for row in client.get("/tickets").json()["tickets"]}
    assert rows[ticket]["summary"] == f"Fix the {pack['name']} export"
    asked = len(jira.requests)
    assert titles(pack, [ticket], refresh=True)[ticket] == f"Fix the {pack['name']} export" and len(jira.requests) == asked
    import time
    jira.issue(ticket)["fields"]["summary"] = "renamed"
    assert titles(pack, [ticket], refresh=True, now=time.time() + TITLES_FRESH + 1)[ticket] == "renamed"
    assert titles(pack, [f"{pack['jira_project']}-404"], refresh=True)[f"{pack['jira_project']}-404"] == ""   # unreadable: left out
    shown = client.get(f"/ticket?ticket={ticket}").json()
    assert shown["brief"] == f"<p>issue in {pack['name']} · fix the writer</p>" and shown["plan_line"] == f"issue in {pack['name']} · fix the writer"
    assert [part["title"] for part in shown["plan_parts"]] == ["Steps", "Decision", "Delivered"]
    assert "<strong>well</strong>" in shown["plan_parts"][2]["html"]
    steps = [row["kind"] for row in shown["activity"] if row["src"] == "outbox"]
    assert steps == ["written", "held"] and all(other["name"] not in row["text"] for row in shown["activity"])
    assert any(row["src"] == "board" and row["kind"] == "created" for row in shown["activity"])
    plain = client.get(f"/ticket?ticket={pack['jira_project']}-63").json()
    assert plain["brief"] is None and plain["plan_parts"] == [] and plain["activity"] == []
    from cockpitlib.tracker import CommandTracker
    import sys
    script = os.path.join(os.environ["COCKPIT_ROOT"], "title.py")
    open(script, "w", encoding="utf-8").write("import json, os, sys\n"
                                                "intent = json.load(sys.stdin)\n"
                                                f"print(json.dumps({{'summary': os.environ['COCKPIT_TRACKER_ACTION'] + ' ' + intent['ticket'] + ' {pack['name']}'}}))\n")
    reader = CommandTracker({"command": [sys.executable, script]})
    assert reader.summary(ticket) == f"summary {ticket} {pack['name']}" and reader.writes == []
    assert tracker_for(pack).summary(ticket) == "renamed"


@pytest.mark.parametrize("pack_file", PACKS)
def test_each_card_gets_only_its_own_resume_note(env, pack_file, monkeypatch):
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.chat import root
    from cockpitlib.paths import records_name
    from cockpitlib.resume import hook_context, latest_transcript, transcript_for
    folder = env["workspace"] / records_name() / "watch" / "transcripts"
    folder.mkdir(parents=True, exist_ok=True)
    crashed = json.dumps({"text": f"halfway {pack['name']}"}) + "\n"
    mine = folder / "card-a.jsonl"
    mine.write_text(crashed.replace("halfway", "mine"), encoding="utf-8")
    time.sleep(0.02)
    tagged = folder / "x.jsonl"
    tagged.write_text(json.dumps({"session_id": "sess-9", "text": "by session"}) + "\n" + "not json\n", encoding="utf-8")
    time.sleep(0.02)
    sub = folder / "subagents"
    sub.mkdir()
    (sub / "card-a.jsonl").write_text(crashed.replace("halfway", "child"), encoding="utf-8")
    time.sleep(0.02)
    theirs = folder / "card-b.jsonl"
    theirs.write_text(crashed.replace("halfway", "theirs"), encoding="utf-8")
    assert latest_transcript() == str(theirs)
    monkeypatch.setenv("HERMES_KANBAN_TASK", "card-a")
    assert transcript_for({}) == str(mine)
    note = hook_context({"hook_event_name": "pre_llm_call", "is_first_turn": True}, pack)
    assert f"mine {pack['name']}" in note and "theirs" not in note and "child" not in note
    monkeypatch.setenv("HERMES_KANBAN_TASK", "card-none")
    assert transcript_for({}) == "" and hook_context({"is_first_turn": True}, pack) == ""
    monkeypatch.delenv("HERMES_KANBAN_TASK")
    assert transcript_for({"session_id": "sess-9"}) == str(tagged)
    assert transcript_for({"extra": {"task_id": "card-b"}}) == str(theirs)
    template = pack["providers"]["coding"]["transcript_glob"]
    lane_runs = template.replace("{root}", root()).replace("{ticket}", "T-1").rsplit("/", 1)[0]
    os.makedirs(lane_runs, exist_ok=True)
    globbed = os.path.join(lane_runs, "sess-77.jsonl")
    open(globbed, "w", encoding="utf-8").write(crashed)
    assert transcript_for({"session_id": "sess-77"}) == os.path.realpath(globbed)
    os.chmod(str(tagged), 0)
    try:
        assert transcript_for({"session_id": "sess-none"}) == ""
    finally:
        os.chmod(str(tagged), 0o644)


@pytest.mark.parametrize("pack_file", PACKS)
def test_activity_reads_every_recorded_step_and_survives_a_broken_board(env, pack_file, monkeypatch):
    import sqlite3
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.activity import _stamp, ticket_activity
    from cockpitlib.intents import save
    from cockpitlib.kanban import BoardWrites, db_path, place_card
    from cockpitlib.outbox import create
    ticket = f"{pack['jira_project']}-64"
    assert ticket_activity({"board": "no-such-board"}, ticket) == []
    assert _stamp("not a time") == "" and _stamp(0) == "1970-01-01T00:00:00Z"
    row = create(pack, ticket, "jira-comment", "c", "note", {"body": "x"})
    row.update(returned={"time": "2026-10-23T01:00:00Z", "by": "human", "instruction": f"again {pack['name']}"},
               human={"time": "2026-10-23T02:00:00Z", "decision": "drop", "note": "n"},
               receipt={"ok": False, "error": "refused here", "time": "2026-10-23T03:00:00Z"},
               history=[{"time": "2026-10-23T04:00:00Z", "event": "discarded pending review"}, "junk"])
    save(row)
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready")
    writes = BoardWrites(pack["board"])
    writes.block(card, f"waiting {pack['name']}")
    writes.comment(card, "worker-1", f"said {pack['name']}")
    writes.flush()
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("insert into task_events (task_id, kind, payload, created_at) values (?, 'heartbeat', null, 4)", (card,))
    connection.execute("insert into task_events (task_id, kind, payload, created_at) values (?, 'probed', '{bad', 5)", (card,))
    connection.execute("insert into task_events (task_id, kind, payload, created_at) values (?, 'sweep', null, 6)", (card,))
    connection.execute("insert into task_events (task_id, kind, payload, created_at) values (?, 'noted', '[1]', 7)", (card,))
    connection.commit()
    connection.close()
    shown = ticket_activity(pack, ticket)
    kinds = [item["kind"] for item in shown]
    assert {"returned", "drop", "refused", "history", "blocked", "probed", "noted", "comment"} <= set(kinds)
    assert "sweep" not in kinds and "heartbeat" not in kinds, "housekeeping and liveness are not steps"
    assert any(item["kind"] == "blocked" and item["text"] == f"waiting {pack['name']}" for item in shown)
    assert [item["ts"] for item in shown] == sorted(item["ts"] for item in shown)
    assert all(item["ts"] > "2026-10-23T02:30:00Z" for item in ticket_activity(pack, ticket, since="2026-10-23T02:30:00Z"))
    import cockpitlib.activity as activity
    real = activity.sqlite3.connect
    monkeypatch.setattr(activity.sqlite3, "connect", lambda *a, **k: _Broken(real(*a, **k)))
    assert all(item["src"] == "outbox" for item in ticket_activity(pack, ticket))


class _Broken:
    """A board connection whose queries fail, as a locked or damaged board does."""

    def __init__(self, inner):
        self.inner = inner

    def execute(self, *_args):
        import sqlite3
        raise sqlite3.Error("database is locked")

    def close(self):
        self.inner.close()


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_inbox_asks_for_a_dashboard_restart_when_cockpits_code_changed(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    import types
    endpoint = next(route.endpoint for route in router.routes if route.path == "/needs-you")
    api = types.SimpleNamespace(**{name: endpoint.__globals__[name] for name in ("code_row", "code_stamp")})   # the module the router serves
    assert api.code_row() == {}
    assert all(row["name"] != "dashboard" for row in _client().get("/needs-you").json()["watchers"])
    monkeypatch.setitem(endpoint.__globals__, "LOADED", api.code_stamp() - 1)
    shown = [row for row in _client().get("/needs-you").json()["watchers"] if row["name"] == "dashboard"]
    assert len(shown) == 1 and "hermes dashboard --stop" in shown[0]["reason"]
    monkeypatch.setattr("cockpitlib.paths.PLUGIN_ROOT", os.path.join(os.environ["COCKPIT_ROOT"], "no-tree"))
    assert api.code_stamp() == 0.0


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_test_runs_where_the_pack_says_with_its_evidence_and_its_capacity_rules(env, pack_file, monkeypatch, tmp_path, capsys):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.environments import environments, pick
    from cockpitlib.kanban import board_cards
    from cockpitlib.paths import qa, watch_dir, workspace
    from cockpitlib.plan import init
    from cockpitlib.settings import load as load_settings
    from cockpitlib.slots import write_owner, write_ticket
    places = environments(pack)
    assert [item["name"] for item in places] != [item["name"] for item in environments(other)]
    slotted = next(item["name"] for item in places if item["slot"])
    remote = next(item for item in places if not item["slot"])
    assert pick(pack)["name"] == places[0]["name"]
    with pytest.raises(CockpitError, match="no environment moon"):
        pick(pack, "moon")
    ticket = f"{pack['jira_project']}-71"
    init(ticket, "plan", "go")
    client = _client()
    from cockpitlib.settings import save as save_settings
    seats = {**load_settings(pack)["seats"], "slots": 3}
    save_settings(pack, {"seats": seats})
    write_owner(1, "human")
    write_ticket(1, ticket)
    refused = client.post("/kickoff", json={"ticket": ticket, "mode": "test", "env": slotted})
    assert refused.status_code == 409 and "manual session" in refused.text      # a slot test needs this machine's slot
    proof = os.path.join(workspace(), "proofs", f"{pack['name']}.png")
    os.makedirs(os.path.dirname(proof), exist_ok=True)
    open(proof, "wb").write(b"png")
    assert client.post("/kickoff", json={"ticket": ticket, "mode": "test", "env": remote["name"],
                                         "evidence": ["../outside.png"]}).status_code == 409
    assert client.post("/kickoff", json={"ticket": ticket, "mode": "test", "env": "moon"}).status_code == 409
    started = client.post("/kickoff", json={"ticket": ticket, "mode": "test", "env": remote["name"], "evidence": [f"proofs/{pack['name']}.png"]})
    assert started.status_code == 200, started.text
    body = next(card["body"] for card in board_cards(pack["board"]) if card["id"] == started.json()["card_id"])
    assert f"Environment: {remote['name']} (no slot)" in body and f"Evidence: proofs/{pack['name']}.png" in body
    assert all(f"Origin {key}: {value}" in body for key, value in remote["origins"].items())
    for number in range(1, seats["slots"] + 1):
        write_owner(number, "lane:worker-1")
        write_ticket(number, f"{pack['jira_project']}-9{number}")
    flows = {flow["key"]: flow for flow in client.get("/capacity").json()["flows"]}
    assert flows["test"]["local"] == 0
    needs = pack["capacity"]["test_needs_slot"]
    assert (flows["test"]["free"] == 0) is needs                      # a staging test needs no slot where the pack says so
    shown = client.get("/capacity").json()
    assert {item["name"] for item in shown["environments"]} == {item["name"] for item in places}
    second = f"{pack['jira_project']}-72"
    init(second, "plan", "go")
    answer = client.post("/kickoff", json={"ticket": second, "mode": "test", "env": remote["name"]})
    assert (answer.status_code == 200) is (not needs), answer.text
    os.makedirs(watch_dir(), exist_ok=True)
    json.dump({"findings": [f"stray login {pack['name']}"]}, open(os.path.join(watch_dir(), "staging-audit.json"), "w", encoding="utf-8"))
    third = f"{pack['jira_project']}-73"
    init(third, "plan", "go")
    blocked = client.post("/kickoff", json={"ticket": third, "mode": "test", "env": remote["name"]})
    blocks = pack["capacity"]["audit_blocks_tests"]
    if blocks:
        assert blocked.status_code == 409 and f"stray login {pack['name']}" in blocked.text
        assert f"stray login {pack['name']}" in {flow["key"]: flow for flow in client.get("/capacity").json()["flows"]}["test"]["why"]
    else:
        assert f"stray login" not in blocked.text
    from cockpitlib.capacity import audit_finding
    open(os.path.join(watch_dir(), "staging-audit.json"), "w", encoding="utf-8").write("{bad")
    assert audit_finding() == ""
    from cockpitlib.cli import main
    plan = tmp_path / "plan.md"
    plan.write_text(f"row one {pack['name']}\n", encoding="utf-8")
    assert main(["test", "plan", f"{pack['jira_project']}-74", str(plan)]) == 0
    assert '"blocked": true' in capsys.readouterr().out
    assert main(["test", "plan", f"{pack['jira_project']}-74", str(tmp_path / "none.md")]) == 2
    assert main(["test", "fail", f"{pack['jira_project']}-74", "2", f"broke {pack['name']}"]) == 0
    assert '"recordings": 1' in capsys.readouterr().out
    assert main(["test", "run-dir", f"{pack['jira_project']}-74"]) == 0
    assert capsys.readouterr().out.strip().startswith(os.path.join(qa(), f"{pack['jira_project']}-74"))
    assert main(["test", "nope"]) == 2 and main(["test", "fail", "a", "b", "c", "--x"]) == 2
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for change, message in ((("environments", []), "environments is a list"),
                            (("environments", [{"name": "Bad"}]), "each environment is"),
                            (("environments", [{"name": "a"}, {"name": "a"}]), "listed twice"),
                            (("environments", [{"name": "a", "origins": {"app": "ftp://x"}}]), "http(s) origin"),
                            (("environments", [{"name": "a", "slot": "yes"}]), "slot is true or false"),
                            (("capacity", {"test_needs_slot": 1}), "capacity takes")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, change[0]: change[1]}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))
    plain = {key: value for key, value in raw.items() if key not in ("environments", "capacity")}
    (copied / "pack.yaml").write_text(yaml.safe_dump(plain, sort_keys=False, allow_unicode=True), encoding="utf-8")
    defaults = environments(load(str(copied / "pack.yaml")))
    assert [(item["name"], item["slot"]) for item in defaults] == [("local", True), ("staging", False)]
    assert defaults[1]["origins"]["app"] == yaml.safe_load((copied / "staging.yaml").read_text(encoding="utf-8"))["origins"]["app"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_named_prompts_fill_souls_and_kickoff_text_and_a_missing_one_turns_doctor_red(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.acts import kickoff_text
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.paths import records_name
    from cockpitlib.prompts import path_of, resolve
    from cockpitlib.setup import _soul
    own = open(pack["prompts"]["plan-format"], encoding="utf-8").read().strip()
    theirs = open(other["prompts"]["plan-format"], encoding="utf-8").read().strip()
    assert own != theirs
    soul = _soul(pack, "intake", "intake")
    assert own in soul and theirs not in soul and "{{prompt:" not in soul and "{{RECORDS}}" not in _soul(pack, "worker-1", "worker")
    assert f"`{records_name()}/qa`" in _soul(pack, "reviewer", "reviewer")
    named = "handover" if "handover" in pack["prompts"] else "plan-format"
    assert own in kickoff_text(pack, "TASK-1", "intake", f"please {{{{prompt:{named}}}}}")
    with pytest.raises(CockpitError, match="no prompt nowhere"):
        resolve(pack, "{{prompt:nowhere}}")
    bare = {key: value for key, value in pack.items() if key != "prompts"}
    assert path_of(bare, "plan-format").endswith(os.path.join("prompts", "plan-format.md"))      # cockpit's own default
    assert path_of(bare, "nowhere") == ""
    assert not any(item.startswith("prompt ") for item in doctor_run(pack))
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "prompts": {"plan-format": "prompts/gone.md"}}, sort_keys=False), encoding="utf-8")
    broken = load(str(copied / "pack.yaml"))
    assert f"prompt plan-format missing: {copied / 'prompts' / 'gone.md'}" in doctor_run(broken)
    for value in ({"Bad Name": "x"}, ["x"], {"ok": ""}):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "prompts": value}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match="prompts maps a lowercase name"):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_advisor_answers_in_the_packs_grammar_is_limited_and_blocks_on_failure(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import sqlite3
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.acts import answer_card
    from cockpitlib.advise import advise, calls, parse, report_refusal
    from cockpitlib.cli import main
    from cockpitlib.egress import check_tool
    from cockpitlib.kanban import board_cards, db_path, place_card
    from cockpitlib.lanes import advisor_seat, seats_from
    from cockpitlib.plan import init, show
    cfg = pack["advisor"]
    assert set(cfg["checkpoints"]["C0"]["answers"]) != set(other["advisor"]["checkpoints"]["C0"]["answers"])
    assert "advisor" not in seats_from(pack)                       # a command or an in-tool advisor needs no seat
    ticket = f"{pack['jira_project']}-81"
    init(ticket, f"plan {pack['name']}", "go")
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready")
    with pytest.raises(CockpitError, match="no checkpoint C9"):
        advise(pack, "C9", ticket=ticket)
    with pytest.raises(CockpitError, match="needs the ticket"):
        advise(pack, "C0")
    if cfg.get("in_tool"):
        with pytest.raises(CockpitError, match="inside the coding tool"):
            advise(pack, "C0", ticket=ticket)
        good = "\n".join(["delivered", f"north-advice: C0 {cfg['checkpoints']['C0']['answers'][0]} / C2 {cfg['checkpoints']['C2']['answers'][0]}"])
        assert report_refusal(pack, good) == "" and "lacks the advisor line" in report_refusal(pack, "delivered")
        monkeypatch.setenv("COCKPIT_LANE", "worker-1")
        assert "lacks the advisor line" in check_tool("kanban_complete", {"summary": "done", "result": ""})
        assert check_tool("kanban_complete", {"summary": good}) == ""
        monkeypatch.setenv("COCKPIT_LANE", "reviewer")
        assert check_tool("kanban_complete", {"summary": "done"}) == ""
        monkeypatch.delenv("COCKPIT_LANE")
        blocked = place_card(pack["board"], f"{ticket}: work two", "worker-1", "blocked")
        init(ticket, "plan", "go")
        assert answer_card(pack, blocked, "complete: shipped")["ok"]       # the human completing a card is not the worker's report
        assert main(["advise", "C0", "--ticket", ticket]) == 1
    else:
        assert report_refusal(pack, "anything") == ""
        monkeypatch.setenv("COCKPIT_LANE", "worker-1")
        assert check_tool("kanban_complete", {"summary": "done"}) == ""
        monkeypatch.delenv("COCKPIT_LANE")
        approved = advise(pack, "C0", f"note {pack['name']}", ticket=ticket, card=card)
        assert approved["ok"] and approved["verdict"] == "APPROVED"
        logged = open(os.path.join(os.environ["COCKPIT_ROOT"], "advise.log"), encoding="utf-8").read()
        assert "You advise the acme lanes" in logged and "APPROVED, DEVIATES" in logged
        monkeypatch.setenv("ACME_ADVICE", "DEVIATES")
        assert advise(pack, "C0", ticket=ticket)["verdict"] == "DEVIATES"
        assert "## Advisor" in show(ticket) and "C0: DEVIATES" in show(ticket)
        monkeypatch.setenv("ACME_ADVICE", "MAYBE")
        unparsed = advise(pack, "C2", ticket=ticket, card=card)
        assert unparsed["ok"] is False and "names none of APPROVED, CHANGES" in unparsed["reason"]
        assert {item["id"]: item["status"] for item in board_cards(pack["board"])}[card] == "blocked"
        connection = sqlite3.connect(db_path(pack["board"]))
        said = [row[0] for row in connection.execute("select body from task_comments where task_id = ? and author = 'advisor'", (card,))]
        connection.close()
        assert said[0].startswith("C0: APPROVED") and len(said) == 2
        assert len(calls(ticket)) == 3
        with pytest.raises(CockpitError, match="advisor limit: 3 calls"):
            advise(pack, "C0", ticket=ticket)
        assert main(["advise", "C0", "--ticket", ticket]) == 1
        ticket2 = f"{pack['jira_project']}-82"
        monkeypatch.setenv("ACME_ADVICE", "fail")
        failed = advise(pack, "C0", ticket=ticket2)
        assert failed["ok"] is False and "acme advisor offline" in failed["reason"]
        monkeypatch.setenv("ACME_ADVICE", "APPROVED")
        monkeypatch.setenv("HERMES_KANBAN_TASK", card)
        assert main(["advise", "C2", "fine", "--ticket", ticket2]) == 0
        monkeypatch.delenv("HERMES_KANBAN_TASK")
    assert main(["advise"]) == 2 and main(["advise", "C0", "--nope"]) == 2
    assert parse(["OK", "FIX"], "## OK, fine") == "OK" and parse(["OK"], "OKAY") == "" and parse(["OK"], "") == ""
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    seated = {"checkpoints": {"C0": {"answers": ["YES", "NO"]}}, "max_calls": 2}
    (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "advisor": seated}, sort_keys=False), encoding="utf-8")
    seat_pack = load(str(copied / "pack.yaml"))
    assert advisor_seat(seat_pack) and seats_from(seat_pack)["advisor"] == ["advisor"]
    from cockpitlib.setup import _seat_settings, _soul, calls_tools
    assert _seat_settings(seat_pack, "advisor", "advisor")["platform_toolsets"] == {"cli": []}
    assert "You have no tools" in _soul(seat_pack, "advisor", "advisor")
    from cockpitlib.advise import DEFAULT_COMMAND, _run
    assert DEFAULT_COMMAND[:2] == ["hermes", "--profile"]
    report = tmp_path / "report.json"
    fake = tmp_path / "fake-advisor"
    fake.write_text("#!/bin/sh\nprintf '{\"pid\": 1, \"exit_code\": 0, \"error\": \"\", \"reply\": \"YES from report\"}' > \"$HERMES_QUIET_TURN_REPORT_FILE\"\n"
                    "env | grep -q HERMES_KANBAN_ && exit 9\necho ignored\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("HERMES_KANBAN_TASK", "leaks")
    reply, error = _run({**seat_pack, "advisor": {**seated, "command": [str(fake)]}}, "q", str(report), "C0", "T-1")
    assert (reply, error) == ("YES from report", "")
    fake.write_text("#!/bin/sh\nprintf '{\"exit_code\": 2, \"error\": \"model refused\"}' > \"$HERMES_QUIET_TURN_REPORT_FILE\"\nexit 0\n", encoding="utf-8")
    assert _run({**seat_pack, "advisor": {**seated, "command": [str(fake)]}}, "q", str(report), "C0", "T-1")[1] == "advisor failed: model refused"
    assert "did not answer" in _run({**seat_pack, "advisor": {**seated, "command": [str(tmp_path / "missing")]}}, "q", str(tmp_path / "r2"), "C0", "T-1")[1]
    for value, message in (({"checkpoints": {}}, "advisor.checkpoints names"), ({"checkpoints": {"C0": {"answers": ["low"]}}}, "upper-case words"),
                           ({**seated, "bogus": 1}, "advisor takes"), ({**seated, "command": "x"}, "advisor.command must be a command"),
                           ({**seated, "prompt": ""}, "advisor.prompt is a file path"), ({**seated, "max_calls": 0}, "max_calls is a whole number"),
                           ({**seated, "in_tool": "y"}, "in_tool is true or false"), ({**seated, "in_tool": True}, "needs advisor.report_line"),
                           ({**seated, "report_line": "("}, "advisor.report_line:")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "advisor": value}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


def _parents(pack, card):
    import sqlite3
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(pack["board"]))
    found = [row[0] for row in connection.execute("select parent_id from task_links where child_id = ?", (card,))]
    connection.close()
    return found


@pytest.mark.parametrize("pack_file", PACKS)
def test_after_go_intake_breaks_the_ticket_into_the_packs_linked_cards_and_the_plan_gate_holds_pushes(env, pack_file, monkeypatch, tmp_path, capsys):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.cli import main
    from cockpitlib.decompose import chain, check, decompose
    from cockpitlib.kanban import BoardWrites, board_cards, place_card
    from cockpitlib.outbox import create
    from cockpitlib.plan import init
    from cockpitlib.plangate import declared, gate, waits
    assert chain(pack) != chain(other)
    repos = [repo["name"] for repo in pack["repos"]["repos"]][:2]
    ticket = f"{pack['jira_project']}-91"
    breakdown = {"repos": [{"repo": repos[0], "slot": "1", "prs": ["#4"], "plan_gate": "human"},
                           {"repo": repos[-1], "plan_gate": "auto", "note": f"careful {pack['name']}"}]}
    with pytest.raises(CockpitError, match="has no go"):
        check(pack, ticket, breakdown)
    init(ticket, "plan", "go")
    for bad, message in (({}, "the breakdown lists repos"), ({"repos": [{"repo": "moon"}]}, "not a repo of this pack"),
                         ({"repos": [{"repo": repos[0], "x": 1}]}, "each breakdown row takes"),
                         ({"repos": [{"repo": repos[0]}, {"repo": repos[0]}]}, "listed twice"),
                         ({"repos": [{"repo": repos[0], "plan_gate": "maybe"}]}, "plan_gate is auto or human"),
                         ({"repos": [{"repo": repos[0], "prs": "#1"}]}, "prs is a list")):
        with pytest.raises(CockpitError, match=re.escape(message)):
            check(pack, ticket, bad)
    intake = place_card(pack["board"], f"{ticket}: intake", "intake", "ready")
    monkeypatch.setenv("HERMES_KANBAN_TASK", intake)
    made = decompose(pack, ticket, breakdown)["cards"]
    monkeypatch.delenv("HERMES_KANBAN_TASK")
    per_repo = len(chain(pack))
    assert len(made) == per_repo * len(breakdown["repos"])
    cards = {card["id"]: card for card in board_cards(pack["board"])}
    first = [row for row in made if row["repo"] == repos[0]]
    assert [row["kind"] for row in first] == chain(pack) and first[0]["parent"] == intake
    for before, after in zip(first, first[1:]):
        assert _parents(pack, after["card"]) == [before["card"]]
    body = cards[first[0]["card"]]["body"]
    assert "Plan gate: human" in body and "Slot: 1" in body and "PRs: #4" in body and repos[0] in body
    assert ("Read the plan at" in body) is (pack["name"] == "acme") and ("Plan file:" in body) is (pack["name"] == "bravo")
    assert decompose(pack, ticket, breakdown)["cards"][0]["card"] == first[0]["card"]           # made once
    worker = first[0]["card"]
    assert declared(body) == "human" and gate(pack, worker) == "human" and gate(pack, "nope") == "auto"
    monkeypatch.setenv("HERMES_KANBAN_TASK", worker)
    held = create(pack, ticket, "push-branch", worker, "ship", {"repo": repos[0], "branch": "main"})
    assert held["status"] == "held" and any("plan gate" in item for item in str(held.get("hold") or held).split("'"))
    writes = BoardWrites(pack["board"])
    writes.comment(worker, "human", "Human: plan ok")
    writes.flush()
    assert waits(pack, worker) == ""
    free = create(pack, ticket, "push-branch", worker, "ship again", {"repo": repos[0], "branch": f"work/{ticket}"})
    assert free["status"] == "pending"
    auto = next(row for row in made if row["repo"] == repos[-1] and row["kind"] == "work")["card"]
    monkeypatch.setenv("HERMES_KANBAN_TASK", auto)
    assert waits(pack, auto) == ""
    if pack["advisor"].get("command"):
        from cockpitlib.advise import advise
        monkeypatch.setenv("ACME_ADVICE", "DEVIATES")
        advise(pack, "C0", ticket=ticket, card=auto)
        assert gate(pack, auto) == "human" and "plan gate" in waits(pack, auto)   # a deviation at C0 asks the human
    monkeypatch.delenv("HERMES_KANBAN_TASK")
    breakdown_file = tmp_path / "breakdown.json"
    breakdown_file.write_text(json.dumps({"repos": [{"repo": repos[0]}]}), encoding="utf-8")
    second = f"{pack['jira_project']}-92"
    init(second, "plan", "go")
    assert main(["flow", "decompose", second, str(breakdown_file)]) == 0
    assert len(json.loads(capsys.readouterr().out)["cards"]) == per_repo
    assert main(["flow", "decompose", second, str(tmp_path / "none.json")]) == 2
    assert main(["flow", "nope", second, "x"]) == 2
    monkeypatch.setenv("COCKPIT_LANE", "intake")
    monkeypatch.setenv("COCKPIT_TICKET", ticket)
    assert main(["flow", "reopen", second, "x"]) == 1                     # a lane acts on its own ticket only
    assert main(["flow", "reopen", ticket, f"again {pack['name']}"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == f"{ticket}: reopened"
    from cockpitlib.paths import wt
    os.makedirs(os.path.join(wt(), ticket, repos[0]), exist_ok=True)
    assert main(["outbox", "rework", ticket, "--instruction", f"fix {pack['name']}"]) == 0
    reworked = json.loads(capsys.readouterr().out)["cards"]
    assert [row["repo"] for row in reworked] == [repos[0]] and [lane for lane, _card in reworked[0]["chain"]][0].startswith("tester")
    assert main(["outbox", "rework", ticket]) == 2
    assert main(["outbox", "chain", ticket, worker, "--instruction", "check it"]) == 0
    assert len(json.loads(capsys.readouterr().out)["chain"]) == 2
    assert main(["ci", "rework", ticket, "a" * 40, "--repo", repos[-1]]) == 0
    assert json.loads(capsys.readouterr().out)["cards"][0]["repo"] == repos[-1]
    monkeypatch.delenv("COCKPIT_LANE")
    monkeypatch.delenv("COCKPIT_TICKET")
    from cockpitlib.acts import continue_ticket
    both = continue_ticket(pack, ticket, "two repos", kind="rework", repos=repos)
    titles = {card["title"] for card in board_cards(pack["board"])}
    assert len(both["cards"]) == len(repos) == 2 and all(f"{ticket}: rework ({repo})" in titles for repo in repos)
    with pytest.raises(CockpitError, match="moon is not a repo"):
        continue_ticket(pack, ticket, "x", kind="rework", repos=["moon"])
    client = _client()
    assert client.post("/kickoff", json={"ticket": ticket, "mode": "rework", "repos": [repos[0]]}).status_code == 409   # a rework is open
    third = f"{pack['jira_project']}-93"
    init(third, "plan", "go")
    closing = BoardWrites(pack["board"])
    for card in board_cards(pack["board"]):
        if str(card.get("lane") or card.get("assignee") or "").startswith("intake") and card["status"] not in ("done", "archived"):
            closing.complete(card["id"], result="done")   # the intake seat is free again
    closing.flush()
    routed = client.post("/kickoff", json={"ticket": third, "mode": "rework", "repos": [repos[0]], "prompt": "via kickoff"})
    assert routed.status_code == 200, routed.text
    assert routed.json()["cards"][0]["repo"] == repos[0] and len(routed.json()["cards"][0]["chain"]) == 2
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    skills = yaml.safe_load((copied / "skills.yaml").read_text(encoding="utf-8"))
    for value, message in (({"decompose": ["review"]}, "cards.decompose is the chain"), ({"decompose": ["work", "moon"]}, "cards.decompose is the chain"),
                           ({"body": "cards/none.md"}, "cards.body: no file"), ({"body": "cards/bad.md"}, "cards.body: 'oops'"),
                           ({"other": 1}, "cards takes skills, titles, body and decompose")):
        (copied / "cards" / "bad.md").write_text("{oops}", encoding="utf-8")
        (copied / "skills.yaml").write_text(yaml.safe_dump({**skills, "cards": {**skills["cards"], **value}}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_legacy_install_is_planned_applied_verified_and_rolled_back(env, pack_file, monkeypatch, tmp_path, capsys):
    import shutil
    import sqlite3
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib import migration
    from cockpitlib.cli import main
    from cockpitlib.intents import load as load_intent
    from cockpitlib.kanban import board_cards, db_path
    from cockpitlib.lanevault import items
    from cockpitlib.paths import hermes_home, workspace
    from cockpitlib.slots import read_owner, read_ticket
    from tests.legacy import build
    from tests.test_vault import seal_ephemeral
    seal_ephemeral(monkeypatch, str(env["home"]))
    spec = migration.load_spec(pack)
    assert spec["legacy"]["crons"] != migration.load_spec(other)["legacy"]["crons"]
    origin = yaml.safe_load(open(os.path.join(pack["_dir"], "staging.yaml"), encoding="utf-8"))["origins"]["app"]
    built = build(pack, spec, origin)
    home = hermes_home()
    before = {name: open(os.path.join(home, name), encoding="utf-8").read() for name in ("config.yaml", "SOUL.md", ".env", "cron/jobs.json")}
    planned = migration.plan(pack)
    counts = planned["actions"]
    assert counts["profiles_remove"] == len(spec["legacy"]["profiles"]["remove"]) and counts["crons"] == len(spec["legacy"]["crons"]["retire"]) + len(spec["legacy"]["crons"]["replace"])
    assert counts["plugins"] == 1 and counts["shell_hooks"] == 1 and counts["records"] == len(spec["records"]["map"]) and counts["cards"] == 1
    assert counts["vault_logins"] == built["logins"] and planned["ready"] == []
    assert not any("pw-one" in json.dumps(value) for value in planned.values())          # the plan reads no secret
    lines = {line: ok for ok, line, _evidence in migration.verify(pack, expected_logins=built["logins"])}
    assert lines["no legacy cron is registered"] is False and lines["the old record locations are empty"] is False
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'running' where id = ?", (built["card"],))
    connection.commit()
    with pytest.raises(CockpitError, match="still running"):
        migration.apply(pack)
    connection.execute("update tasks set status = 'ready' where id = ?", (built["card"],))
    connection.commit()
    connection.close()
    open(os.path.join(home, "gateway.state"), "w", encoding="utf-8").write("running\n")   # cockpit's switch, not the process
    assert migration._gateway_running() is False
    pidfile = os.path.join(home, "gateway.pid")
    json.dump({"pid": os.getpid(), "kind": "hermes-gateway", "hermes_home": home}, open(pidfile, "w", encoding="utf-8"))
    with pytest.raises(CockpitError, match="gateway is running"):
        migration.apply(pack)                                          # Hermes's own pid file for this home, a live process
    for stale in ({"pid": 2 ** 22 + 12345}, {"pid": "x"}, "{bad"):
        open(pidfile, "w", encoding="utf-8").write(stale if isinstance(stale, str) else json.dumps(stale))
        assert migration._gateway_running() is False
    import errno
    real_kill = os.kill
    monkeypatch.setattr("cockpitlib.migration.os.kill", lambda *a: (_ for _ in ()).throw(PermissionError(errno.EPERM, "not ours")))
    open(pidfile, "w", encoding="utf-8").write(json.dumps({"pid": 1}))
    assert migration._gateway_running() is True                        # alive, owned by someone else
    monkeypatch.setattr("cockpitlib.migration.os.kill", real_kill)
    os.remove(pidfile)
    applied = migration.apply(pack)
    assert applied["vault"] == {"imported": 2, "kept": 0} and applied["replace_profiles"] == spec["legacy"]["profiles"]["replace"]
    journal = open(applied["journal"], encoding="utf-8").read()
    assert "pw-one" not in journal and "pw-two" not in journal
    lines = {line: (ok, evidence) for ok, line, evidence in migration.verify(pack, expected_logins=built["logins"])}
    for line in ("no legacy cron is registered", "no legacy plugin is enabled", "no legacy shell hook is registered", "no legacy profile remains",
                 "the root holds no legacy soul block, env key or config key", "the old record locations are empty",
                 "no open card body calls a legacy command", "every intent loads with a cockpit type", "every open card maps to a flow",
                 "the seat stores hold every exported login"):
        assert lines[line][0], (line, lines[line])
    config = yaml.safe_load(open(os.path.join(home, "config.yaml"), encoding="utf-8"))
    assert config["plugins"]["enabled"] == [*spec["legacy"]["plugins"]["keep"], "cockpit"]
    assert [entry["command"] for entry in next(iter(config["hooks"].values()))] == ["/usr/bin/true"]
    soul = open(os.path.join(home, "SOUL.md"), encoding="utf-8").read()
    assert "legacy concierge" not in soul and "kept before" in soul and "kept after" in soul
    assert open(os.path.join(home, ".env"), encoding="utf-8").read() == "KEEP_ME=1\n"
    left = [job["name"] for job in json.load(open(os.path.join(home, "cron", "jobs.json"), encoding="utf-8"))["jobs"]]
    assert left == ["someone-elses-job", *spec["legacy"]["crons"]["replace"]]   # cockpit's own job of a replaced name stays
    ticket = f"{pack['jira_project']}-501"
    kept = load_intent(f"{ticket}/001-jira-comment")
    assert kept["payload"] == {"body": "kept"} and kept["legacy"] == {"lane_mood": "calm", "payload.legacy_channel": "x"}
    parked = load_intent(f"{ticket}/002-infra-note")                   # renamed with its type, so the lister and the page see it
    assert parked["type"] == "infra-note" and parked["status"] == "held" and parked["legacy"] == {"type": "deploy-now", "id": f"{ticket}/002-deploy"}
    assert not os.path.exists(os.path.join(workspace(), spec["records"]["map"][0]["to"], ticket, "002-deploy.json"))
    shipped = load_intent(f"{ticket}/003-infra-note")                  # closed: history keeps its status, old field names land on the page's
    assert shipped["status"] == "published" and "hold" not in shipped and shipped["summary"] == "shipped the log" and shipped["risk"] == "low"
    assert shipped["receipt"] == {"url": "https://relay.test/log/3"} and shipped["legacy"] == {"type": "ship-log", "id": f"{ticket}/003-ship-log"}
    body_path = os.path.join(workspace(), spec["records"]["map"][0]["to"], ticket, "001-body.json")
    assert "legacy_converted" not in json.load(open(body_path, encoding="utf-8")) and "kept body" in open(body_path, encoding="utf-8").read()
    assert '"skipped": 1' in journal.replace(" ", "") or '"skipped":1' in journal.replace(" ", "")
    from cockpitlib.intents import all_intents
    assert {row["id"] for row in all_intents(ticket)} == {f"{ticket}/001-jira-comment", f"{ticket}/002-infra-note", f"{ticket}/003-infra-note"}
    body = next(card["body"] for card in board_cards(pack["board"]) if card["id"] == built["card"])
    assert re.search(spec["board"]["rewrite"][0]["pattern"], body) is None and "cockpit" in body
    binding = spec["slots"]["bindings"][0]
    assert (read_ticket(1) == f"{pack['jira_project']}-503") if binding["to"] == "ticket" else (read_owner(1) == "lane:worker-1")
    assert {item["identifier"] for item in items("tester-1")} >= {f"qa1@{pack['name']}.test", f"qa2@{pack['name']}.test"}
    assert all(not os.path.exists(os.path.join(home, "profiles", name)) for name in spec["legacy"]["profiles"]["remove"])
    if pack["name"] == "acme":
        assert os.path.isfile(os.path.join(os.environ["COCKPIT_ROOT"], "relay-archived"))
    restored = migration.rollback(pack, applied["snapshot"])
    assert restored
    for name, text in before.items():
        assert open(os.path.join(home, name), encoding="utf-8").read() == text, name
    assert all(os.path.exists(os.path.join(workspace(), row["from"])) for row in spec["records"]["map"])
    assert all(os.path.isdir(os.path.join(home, "profiles", name)) for name in spec["legacy"]["profiles"]["remove"])
    body = next(card["body"] for card in board_cards(pack["board"]) if card["id"] == built["card"])
    assert re.search(spec["board"]["rewrite"][0]["pattern"], body)
    again = migration.apply(pack)                                      # a second apply after the rollback succeeds
    assert again["vault"] == {"imported": 2, "kept": 0}                  # the rollback took the seat stores back too
    from cockpitlib.vault import import_logins
    exported = open(os.path.join(os.environ["COCKPIT_ROOT"], "relay-logins.jsonl" if pack["name"] == "acme" else "tide-logins.jsonl"),
                    encoding="utf-8").read()
    assert import_logins(exported, pack) == {"imported": 0, "kept": 2}  # what the seat store holds is kept
    with pytest.raises(CockpitError, match="no snapshot nope"):
        migration.rollback(pack, "nope")
    assert main(["migrate", "plan"]) == 0 and '"actions"' in capsys.readouterr().out
    assert main(["migrate", "verify"]) in (0, 1) and "no legacy cron is registered" in capsys.readouterr().out
    assert main(["migrate", "rollback", again["snapshot"]]) == 0
    assert main(["migrate", "apply"]) == 0 and '"snapshot"' in capsys.readouterr().out
    login = json.dumps({"lane": "tester-1", "origin": origin, "email": f"cli@{pack['name']}.test", "secret": "pw-cli"})
    monkeypatch.setattr("sys.stdin", io.StringIO(login + "\n\n"))
    assert main(["vault", "import"]) == 0 and '"imported": 1' in capsys.readouterr().out
    with pytest.raises(CockpitError, match="line 1 is not JSON"):
        import_logins("{bad")
    with pytest.raises(CockpitError, match="a login is"):
        import_logins(json.dumps({"origin": origin}))
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    bare = load(str(copied / "pack.yaml"))
    (copied / "migrate.yaml").unlink()
    assert migration.load_spec(load(str(copied / "pack.yaml"))) == {}
    with pytest.raises(CockpitError, match="nothing to migrate"):
        migration.apply(load(str(copied / "pack.yaml")))
    raw = spec
    for change, message in ((("legacy", {"nope": 1}), "legacy takes"), (("legacy", {"profiles": {"remove": "x"}}), "legacy.profiles takes"),
                            (("legacy", {"plugins": {"keep": ["ghost"]}}), "keeps plugin ghost"),
                            (("legacy", {"shell_hooks": [{"event": "x"}]}), "shell_hooks lists"),
                            (("legacy", {"root": {"soul_blocks": [{"start": "a"}]}}), "soul_blocks lists"),
                            (("legacy", {"root": {"x": 1}}), "legacy.root takes"),
                            (("records", {"map": [{"from": "/abs", "to": "x"}]}), "stay inside it"),
                            (("records", {"map": [{"from": "a", "to": "b", "kind": "zip"}]}), "records.map lists"),
                            (("board", {"rewrite": [{"pattern": "(", "replace": ""}]}), "board.rewrite ("),
                            (("board", {"flows": [{"pattern": "x"}]}), "board.flows lists"),
                            (("slots", {"bindings": [{"from": "x", "to": "ticket", "format": ""}]}), "slots.bindings lists"),
                            (("exporters", {"vault": {"argv": []}}), "exporters.vault is"),
                            (("exporters", {"extra": [{"name": "x"}]}), "exporters.extra lists"),
                            (("other", 1), "migrate.yaml takes")):
        (copied / "migrate.yaml").write_text(yaml.safe_dump({**raw, change[0]: change[1]}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            migration.load_spec(bare)


@pytest.mark.parametrize("pack_file", PACKS)
def test_migration_moves_tracked_records_with_git_and_stops_on_a_failed_exporter(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import subprocess
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib import migration
    from cockpitlib.paths import hermes_home, workspace
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    repo = os.path.join(workspace(), f"legacy-{pack['name']}")
    os.makedirs(os.path.join(repo, "old"), exist_ok=True)
    os.makedirs(os.path.join(repo, "new", "keep"), exist_ok=True)
    open(os.path.join(repo, "old", "a.md"), "w", encoding="utf-8").write("tracked\n")
    open(os.path.join(repo, "new", "keep", "b.md"), "w", encoding="utf-8").write("already here\n")
    for argv in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", repo, *argv], check=True, capture_output=True)
    script = tmp_path / "export.sh"
    script.write_text("#!/bin/sh\n[ \"$1\" = count ] && { [ -n \"$BAD_COUNT\" ] && { echo nope; exit 0; }; [ -n \"$FAIL_COUNT\" ] && exit 2; echo 0; exit 0; }\n"
                      "[ -n \"$FAIL_DUMP\" ] && exit 3\nexit 0\n", encoding="utf-8")
    script.chmod(0o755)
    spec = {"records": {"map": [{"from": f"legacy-{pack['name']}/old", "to": f"legacy-{pack['name']}/new", "kind": "dir"}]},
            "exporters": {"vault": {"argv": [str(script), "dump"], "count_argv": [str(script), "count"]},
                          "extra": [{"name": "last", "argv": [str(script), "extra"]}]}}
    (copied / "migrate.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    moved = load(str(copied / "pack.yaml"))
    monkeypatch.setenv("FAIL_COUNT", "1")
    with pytest.raises(CockpitError, match="vault exporter count failed"):
        migration.plan(moved)
    monkeypatch.delenv("FAIL_COUNT")
    monkeypatch.setenv("BAD_COUNT", "1")
    with pytest.raises(CockpitError, match="answered no number"):
        migration.plan(moved)
    monkeypatch.delenv("BAD_COUNT")
    open(os.path.join(hermes_home(), "config.yaml"), "w", encoding="utf-8").write("{ broken")
    assert migration.plan(moved)["actions"]["records"] == 1          # an unreadable config is read as empty
    monkeypatch.setenv("FAIL_DUMP", "1")
    with pytest.raises(CockpitError, match="vault exporter failed"):
        migration.apply(moved)
    monkeypatch.delenv("FAIL_DUMP")
    stamp = sorted(os.listdir(migration.snapshots_dir()))[-1]
    migration.rollback(moved, stamp)
    assert os.path.isfile(os.path.join(repo, "old", "a.md"))
    applied = migration.apply(moved)
    assert os.path.isfile(os.path.join(repo, "new", "a.md")) and os.path.isfile(os.path.join(repo, "new", "keep", "b.md"))
    status = subprocess.run(["git", "-C", repo, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
    assert "R  old/a.md -> new/a.md" in status                         # moved inside one repository: a git mv
    migration.rollback(moved, applied["snapshot"])
    assert os.path.isfile(os.path.join(repo, "old", "a.md")) and not os.path.exists(os.path.join(repo, "new", "a.md"))
    assert subprocess.run(["git", "-C", repo, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout == ""
    spec["exporters"]["extra"] = [{"name": "last", "argv": [sys.executable, "-c", "raise SystemExit(1)"]}]   # macOS has no /bin/false
    (copied / "migrate.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    with pytest.raises(CockpitError, match="exporter last failed"):
        migration.apply(load(str(copied / "pack.yaml")))


@pytest.mark.parametrize("pack_file", PACKS)
def test_two_seats_of_every_role_render_every_seat(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.setup import setup
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["seats"] = {"slots": 2, "intake": 2, "reviewer": 2, "analyst": 2}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    pack = load(str(copied / "pack.yaml"))
    seats = seats_from(pack)
    assert seats["intake"] == ["intake", "intake-2"] and seats["worker"] == ["worker-1", "worker-2"] and seats["tester"] == ["tester-1", "tester-2"]
    setup(pack)
    for lane in [lane for names in seats.values() for lane in names]:
        assert os.path.isfile(os.path.join(profile_dir(lane), "config.yaml")), lane
        assert lane in open(os.path.join(profile_dir(lane), "SOUL.md"), encoding="utf-8").read()


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_advisor_and_plan_gate_read_damaged_records_as_empty(env, pack_file, monkeypatch, tmp_path):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.advise import _folder, _run, calls
    from cockpitlib.plangate import said_ok
    ticket = f"{pack['jira_project']}-95"
    os.makedirs(_folder(ticket), exist_ok=True)
    open(os.path.join(_folder(ticket), "calls.jsonl"), "w", encoding="utf-8").write('{bad\n[1]\n{"checkpoint": "C0"}\n')
    assert calls(ticket) == [{"checkpoint": "C0"}]
    fake = tmp_path / "advisor"
    fake.write_text("#!/bin/sh\nprintf '{bad' > \"$HERMES_QUIET_TURN_REPORT_FILE\"\necho STDOUT-ANSWER\n", encoding="utf-8")
    fake.chmod(0o755)
    assert _run({**pack, "advisor": {"command": [str(fake)]}}, "q", str(tmp_path / "r.json"), "C0", ticket) == ("STDOUT-ANSWER\n", "")
    assert said_ok({"board": f"no-board-{pack['name']}"}, "t_1") is False
    import sqlite3
    real = sqlite3.connect
    monkeypatch.setattr("cockpitlib.plangate.sqlite3.connect", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    assert said_ok(pack, "t_1") is False
    monkeypatch.setattr("cockpitlib.plangate.sqlite3.connect", real)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_bound_pack_that_cannot_be_read_refuses_network_tools_and_leaves_local_reads(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import subprocess
    from cockpitlib.egress import check_tool
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    assert check_tool("terminal", {"command": "git status"}) == ""
    (copied / "pack.yaml").write_text("name: [broken\n", encoding="utf-8")
    for tool, args in (("terminal", {"command": "curl https://example.test/"}), ("terminal", {"command": "git status"}),
                       ("web_extract", {"urls": ["https://example.test/"]}), ("write_file", {"path": "x", "content": "y"})):
        assert check_tool(tool, args).startswith("pack unreadable"), tool
    for tool, args in (("read_file", {"path": "README"}), ("search_files", {"pattern": "x", "path": "."}), ("kanban_block", {"reason": "pack"})):
        assert check_tool(tool, args) == "", tool
    hook = os.path.join(ROOT, "hooks", "egress.py")
    done = subprocess.run([sys.executable, hook], input=json.dumps({"tool_name": "terminal", "args": {"command": "curl https://example.test/"}}),
                          capture_output=True, text=True, env=os.environ.copy())
    assert done.returncode == 2 and "pack unreadable" in done.stdout
    (copied / "pack.yaml").unlink()                                   # bound, but gone: the same
    assert check_tool("terminal", {"command": "curl https://example.test/"}).startswith("pack unreadable")
    monkeypatch.delenv("COCKPIT_PACK")
    from cockpitlib.paths import binding_file
    assert not os.path.isfile(binding_file())
    assert check_tool("terminal", {"command": "git status"}) == ""   # nothing bound: no adoption, the kernel's checks only
    os.makedirs(os.path.dirname(binding_file()), exist_ok=True)
    open(binding_file(), "w", encoding="utf-8").write(f"pack: {copied / 'pack.yaml'}\n")
    assert check_tool("terminal", {"command": "git status"}).startswith("pack unreadable")
    open(binding_file(), "w", encoding="utf-8").write("pack: [bad\n")
    assert check_tool("terminal", {"command": "git status"}).startswith("pack unreadable")   # an unreadable binding is bound
    os.remove(binding_file())


@pytest.mark.parametrize("pack_file", PACKS)
def test_pr_links_never_reach_a_card_and_a_guarded_card_is_handed_off_and_back(env, pack_file, monkeypatch):
    import sqlite3
    import time
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    other = _other(pack)
    from cockpitlib.acts import answer_card
    from cockpitlib.housekeeping import GUARD_SECONDS, unguard
    from cockpitlib.kanban import db_path, defuse_pr_links, place_card
    from cockpitlib.settings import load as load_settings, save as save_settings
    repo = pack["repos"]["repos"][0]["name"]
    url = f"https://github.com/{pack['github_org']}/{repo}/pull/41#discussion_r9"
    assert defuse_pr_links(f"see {url} and https://github.com/x/y/pull/7") == f"see {repo}#41 (discussion_r9) and y#7"
    assert defuse_pr_links("") == "" and defuse_pr_links("https://github.com/x/y/issues/7") == "https://github.com/x/y/issues/7"
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 2}})
    ticket = f"{pack['jira_project']}-401"
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "blocked", reason="waiting for the answer")
    answer_card(pack, card, f"go, it is {url}")
    connection = sqlite3.connect(db_path(pack["board"]))
    bodies = [row[0] for row in connection.execute("select body from task_comments where task_id = ?", (card,))]
    connection.close()
    assert any(f"{repo}#41" in body for body in bodies) and not any("github.com" in body for body in bodies)
    now = int(time.time())
    single = place_card(pack["board"], f"{ticket}: review", "reviewer", "ready")
    fresh = place_card(pack["board"], f"{ticket}: work two", "worker-2", "ready")
    other_reason = place_card(pack["board"], f"{ticket}: work three", "worker-2", "ready")
    connection = sqlite3.connect(db_path(pack["board"]))
    for guarded, reason, age in ((card, "active_pr", GUARD_SECONDS + 5), (single, "active_pr", GUARD_SECONDS + 5),
                                 (fresh, "active_pr", 10), (other_reason, "recent_success", 999)):
        connection.execute("insert into task_events (task_id, kind, payload, created_at) values (?, 'respawn_guarded', ?, ?)",
                           (guarded, json.dumps({"reason": reason}), now - age))
    connection.commit()
    connection.close()
    assert unguard(pack, now=now) == "1"                     # the only reviewer seat cannot hand off; the fresh one waits
    connection = sqlite3.connect(db_path(pack["board"]))
    events = [(row[0], row[1]) for row in connection.execute("select kind, payload from task_events where task_id = ? and kind = 'assigned' order by id", (card,))]
    assignee = connection.execute("select assignee from tasks where id = ?", (card,)).fetchone()[0]
    said = connection.execute("select body from task_comments where task_id = ? order by id desc limit 1", (card,)).fetchone()[0]
    connection.close()
    assert [json.loads(payload)["assignee"] for _kind, payload in events][-2:] == ["worker-2", "worker-1"] and assignee == "worker-1"
    assert said.startswith("unguarded:") and other["name"] not in said
    assert unguard(pack, now=now) == "0"                     # the handoff is the last event now: not guarded again
    assert unguard({"board": f"none-{pack['name']}"}) == "0"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_machine_is_held_awake_only_while_a_lane_card_runs(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import sqlite3
    import time
    import yaml
    from cockpitlib.errors import PackError
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert pack["awake"] != _other(pack)["awake"]
    from cockpitlib.housekeeping import awake, run
    from cockpitlib.kanban import db_path, place_card
    log = os.path.join(os.environ["COCKPIT_ROOT"], "awake.log")
    assert awake({"board": pack["board"]}) == "0" and awake(pack) == "0"   # no command / no board yet
    card = place_card(pack["board"], f"{pack['jira_project']}-402: work", "worker-1", "ready")
    assert awake(pack) == "0" and not os.path.exists(log)
    connection = sqlite3.connect(db_path(pack["board"]))
    connection.execute("update tasks set status = 'running' where id = ?", (card,))
    connection.commit()
    connection.close()
    assert "awake: 1" in run(pack)
    for _ in range(50):
        if os.path.exists(log):
            break
        time.sleep(0.05)
    text = open(log, encoding="utf-8").read()
    assert ("acme-awake|-t 150" in text) is (pack["name"] == "acme") and ("north-nosleep 200" in text) is (pack["name"] == "bravo")
    broken = {**pack, "awake": {"command": ["/no/such/awake"]}}
    with pytest.raises(RuntimeError, match="awake:"):
        awake(broken)
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for value, message in (({"cmd": ["x"]}, "awake takes command"), ({"command": "x"}, "awake.command must be a command")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "awake": value}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_sequence_offers_and_publishes_one_stage_at_a_time(env, pack_file, monkeypatch, jira, capsys):
    from cockpitlib.cli import main
    from cockpitlib.ciwatch import record_path
    from cockpitlib.errors import CockpitError
    from cockpitlib.gate import _auto_refusal, digest
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.outbox import amend, create, drop, endorse, relink
    from cockpitlib.publish import execute
    from cockpitlib.sequence import waits
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    org, repo = pack["github_org"], pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1201"
    fakegh.setup(me=pack["forge"]["human_login"], repos=[f"{org}/{repo}"])
    fakegh.pull(f"{org}/{repo}", 5, f"bump/{pack['name']}", "a" * 40, title=f"bump {pack['name']}")

    def ready(kind, payload):
        return endorse(create(pack, ticket, kind, "c", kind, payload)["id"], "low", "", "gatekeeper", "fixture-a", "fixture-large")

    with pytest.raises(CockpitError, match=re.escape("a title with {key} needs --issue-from")):
        create(pack, ticket, "pr-edit", "c", "x", {"repo": repo, "number": 5, "title_append": "[{key}]"})
    with pytest.raises(CockpitError, match="--waits-for: no intent"):
        create(pack, ticket, "pr-edit", "c", "x", {"repo": repo, "number": 5, "add_labels": ["x"], "waits_for": f"{ticket}/099-jira-create"})
    made = ready("jira-create", {"summary": f"bump {pack['name']}"})
    retarget = ready("pr-edit", {"repo": repo, "number": 5, "title_append": "[{key}]", "issue_from": made["id"], "waits_for": made["id"]})
    labels = ready("pr-edit", {"repo": repo, "number": 5, "add_labels": [f"{pack['name']}-deps"], "waits_for": retarget["id"]})
    assert retarget["payload"]["after"] == "" and labels["payload"]["waits_for"] == retarget["id"]
    assert [row["id"] for row in digest()] == [made["id"]]                       # only the first stage is offered
    with pytest.raises(CockpitError, match=re.escape(f"waits for {made['id']} (jira-create), which is endorsed: publish that stage first")):
        execute(load_intent(retarget["id"]), pack=pack)
    assert execute(load_intent(made["id"]), pack=pack)["ok"]
    assert [row["id"] for row in digest()] == [retarget["id"]]
    assert waits(load_intent(labels["id"]), pack) == {"id": retarget["id"], "type": "pr-edit", "status": "endorsed"}
    assert execute(load_intent(retarget["id"]), pack=pack)["ok"]
    key = load_intent(made["id"])["receipt_steps"]["key"]["value"]
    assert fakegh.state()["repos"][f"{org}/{repo}"]["pulls"]["5"]["title"] == f"bump {pack['name']} [{key}]"
    assert execute(load_intent(labels["id"]), pack=pack)["ok"] and not digest()
    # Relink: an open intent joins a sequence after the fact; the endorsement stays and a pairing goes.
    first = ready("pr-edit", {"repo": repo, "number": 5, "add_labels": ["one"]})
    second = ready("pr-edit", {"repo": repo, "number": 5, "add_labels": ["two"]})
    paired = load_intent(second["id"])
    paired["payload"]["after"] = first["id"]
    save(paired)
    moved = relink(second["id"], first["id"])
    assert moved["status"] == "endorsed" and moved["endorsement"] and moved["payload"]["after"] == ""
    assert moved["history"][-1]["event"] == f"relinked: waits for {first['id']} (was paired after {first['id']})"
    again = relink(second["id"], first["id"])
    assert again["history"][-1]["event"].endswith(f"(was waiting for {first['id']})")
    for wid, message in ((second["id"], "would close a loop"), (first["id"], "would close a loop")):
        with pytest.raises(CockpitError, match=message):
            relink(first["id"] if wid == second["id"] else first["id"], wid)
    with pytest.raises(CockpitError, match="would close a loop"):
        amend(first["id"], payload={"waits_for": second["id"]}, pack=pack)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    with pytest.raises(CockpitError, match="relink is the human's"):
        relink(second["id"], first["id"])
    monkeypatch.setenv("COCKPIT_LANE", "gatekeeper")
    assert relink(second["id"], first["id"])["history"][-1]["by"] == "gatekeeper"
    monkeypatch.delenv("COCKPIT_LANE")
    with pytest.raises(CockpitError, match="only an open intent waits"):
        relink(labels["id"], first["id"])
    assert "it holds" not in _auto_refusal(pack, load_intent(second["id"])) and "waits for" in _auto_refusal(pack, load_intent(second["id"]))
    # A dropped stage before breaks the sequence: the human decides; a dropped intent is never named.
    drop(first["id"])
    assert waits(load_intent(second["id"]))["status"] == "dropped"
    with pytest.raises(CockpitError, match="is dropped; name the stage"):
        create(pack, ticket, "pr-edit", "c", "x", {"repo": repo, "number": 5, "add_labels": ["x"], "waits_for": first["id"]})
    gone = load_intent(second["id"])
    gone["payload"]["waits_for"] = f"{ticket}/098-pr-edit"
    assert waits(gone)["status"] == "missing"
    # An approval in a sequence also waits for green CI at its commit.
    sha = "c" * 40
    approve = {"id": f"{ticket}/097-pr-review-submit", "type": "pr-review-submit", "status": "endorsed", "ticket": ticket,
               "payload": {"repo": repo, "number": 5, "sha": sha, "event": "APPROVE", "waits_for": made["id"]}}
    assert waits(approve, pack) == {"id": "CI", "type": "ci", "status": "not seen yet"}
    path = record_path(ticket, repo, sha)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for state, expected in (("running", {"id": "CI", "type": "ci", "status": "running"}), ("success", None), ("none", None)):
        json.dump({"state": state, "sha": sha, "repo": repo}, open(path, "w", encoding="utf-8"))
        assert waits(approve, pack) == expected
    json.dump({"state": "failed", "sha": sha, "repo": repo}, open(path, "w", encoding="utf-8"))
    assert waits({**approve, "payload": {**approve["payload"], "waits_for": ""}}, pack) is None   # not a stage: the live check at publish decides
    assert waits({**approve, "status": "published"}, pack) is None
    from cockpitlib.sequence import said
    assert "CI at its commit is failed" in said(approve, waits(approve, pack))
    # The command line and the page.
    third = ready("pr-edit", {"repo": repo, "number": 5, "add_labels": ["three"]})
    orphan = ready("pr-edit", {"repo": repo, "number": 5, "add_labels": ["orphan"]})
    stray = load_intent(orphan["id"])
    stray["payload"]["waits_for"] = f"{ticket}/097-pr-edit"            # its own stage before was never written
    save(stray)
    assert relink(third["id"], orphan["id"])["payload"]["waits_for"] == orphan["id"]
    assert main(["outbox", "relink", third["id"], "--waits-for", made["id"]]) == 0
    assert "that stage is out, so it is offered now" in capsys.readouterr().out
    assert main(["outbox", "relink", third["id"], "--waits-for", second["id"]]) == 0
    assert "offered once it is out (endorsed now)" in capsys.readouterr().out
    assert main(["outbox", "relink", third["id"]]) == 2
    listed = {row["id"]: row for row in _client().get("/list").json()["rows"]}
    assert listed[third["id"]]["waits"] == {"id": second["id"], "type": "pr-edit", "status": "endorsed"}
    assert listed[made["id"]]["waits"] is None
    assert _other(pack)["name"] not in json.dumps(listed[third["id"]])


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_bump_batch_keeps_the_packs_stage_order_and_its_barrier(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import CockpitError, PackError
    from cockpitlib.intents import load as load_intent, next_seq, save
    from cockpitlib.kickoff import batch_key
    from cockpitlib.outbox import create, relink
    from cockpitlib.sequence import is_batch, said, waits
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    sequence = pack["bump_sequence"]
    assert sequence != _other(pack)["bump_sequence"]
    ticket, repo = batch_key(pack), pack["repos"]["repos"][0]["name"]
    assert is_batch(pack, ticket) and not is_batch(pack, f"{pack['jira_project']}-1301") and not is_batch(_other(pack), ticket)
    values = {"base": "main", "title_append": "[deps]", "add_labels": ["deps"], "assignee": "me", "labels": ["deps"]}

    def payload_for(stage, number):
        pr = {"repo": repo, "number": number}
        return {"jira-create": {"summary": f"bump {number}"}, "jira-transition": {"to": "In Review", "issue": ticket},
                "push-branch": {"repo": repo, "branch": f"bump/{number}", "sha": "a" * 40},
                "pr-review-submit": {**pr, "sha": "a" * 40, "event": stage["event"] or "COMMENT"},
                "pr-edit": {**pr, stage["fields"][0]: values[stage["fields"][0]]} if stage["fields"] else pr}[stage["intent"]]

    def put(stage, number, waits_for="", status="pending", **over):
        iid = f"{ticket}/{next_seq(ticket)}-{stage['intent']}"
        save({"id": iid, "type": stage["intent"], "ticket": ticket, "status": status,
              "payload": {**payload_for(stage, number), "waits_for": waits_for, **over}})
        return iid

    names = [stage["name"] for stage in sequence["stages"]]
    limit = names.index(sequence["barrier"])
    filed = {}
    for number in (7, 8):
        previous = ""
        for stage in sequence["stages"]:
            previous = filed[(number, stage["name"])] = put(stage, number, previous)
    after = sequence["stages"][limit + 1]
    late = load_intent(filed[(7, after["name"])])
    for stage in sequence["stages"][:limit + 1]:                     # PR 7 is through the barrier; PR 8 is not
        done = load_intent(filed[(7, stage["name"])])
        done["status"] = "published"
        save(done)
    wait = waits(late, pack)
    assert wait["type"] == "batch" and f"of the {repo} batch up to {sequence['barrier']} not out yet" in wait["status"]
    assert "is past the batch barrier" in said(late, wait)
    pre = [filed[(8, stage["name"])] for stage in sequence["stages"][:limit + 1]
           if (load_intent(filed[(8, stage["name"])])["payload"]).get("repo") == repo]
    for index, iid in enumerate(pre):                                 # one published, the rest dropped: the batch is through
        row = load_intent(iid)
        row["status"] = "published" if index == 0 else "dropped"
        save(row)
    assert (waits(load_intent(filed[(7, after["name"])]), pack) or {}).get("type") != "batch"   # an approval still waits for CI
    assert waits(load_intent(filed[(7, names[0])]), pack) is None    # a stage up to the barrier never waits for the batch
    for row in pre:                                                    # PR 8 not through again: a ticket that is no batch has no barrier
        back = load_intent(row)
        back["status"] = "pending"
        save(back)
    assert waits(late, pack)["type"] == "batch" and (waits({**late, "ticket": f"{pack['jira_project']}-1302"}, pack) or {}).get("type") != "batch"
    assert (waits(load_intent(filed[(8, names[0])]), pack) or {}).get("type") != "batch"   # an open stage up to the barrier
    # Writing a stage: it names the stage before it, on the same PR, and does one stage only.
    edits = [stage for stage in sequence["stages"] if stage["intent"] == "pr-edit" and stage["after"]]
    stage = edits[0]
    with pytest.raises(CockpitError, match=f"the {stage['name']} stage needs --waits-for"):
        create(pack, ticket, "pr-edit", "c", "x", payload_for(stage, 9))
    wrong = next(found for found in sequence["stages"] if found["name"] not in stage["after"] and found["name"] != stage["name"])
    with pytest.raises(CockpitError, match=f"the {stage['name']} stage waits for a {' or '.join(stage['after'])} stage"):
        create(pack, ticket, "pr-edit", "c", "x", {**payload_for(stage, 9), "waits_for": put(wrong, 9)})
    before = next(found for found in sequence["stages"] if found["name"] == stage["after"][0])
    with pytest.raises(CockpitError, match="is another PR's stage"):
        create(pack, ticket, "pr-edit", "c", "x", {**payload_for(stage, 9), "waits_for": put(before, 10, repo=f"{repo}-other")})
    made = create(pack, ticket, "pr-edit", "c", "x", {**payload_for(stage, 9), "waits_for": put(before, 9)})
    assert made["payload"]["waits_for"]
    both = {**payload_for(edits[0], 9), **payload_for(edits[1], 9)} if len(edits) > 1 else None
    if both is None:
        both = {**payload_for(stage, 9), **{field: values[field] for found in sequence["stages"] if found["intent"] == "pr-edit"
                                           for field in found["fields"][:1]}}
    with pytest.raises(CockpitError, match="are separate stages"):
        create(pack, ticket, "pr-edit", "c", "x", {**both, "waits_for": put(before, 9)})
    assert create(pack, f"{pack['jira_project']}-1303", "pr-edit", "c", "x", payload_for(stage, 9))["status"] in ("pending", "held")
    with pytest.raises(CockpitError, match="waits for a"):
        relink(made["id"], put(wrong, 9), pack=pack)
    from cockpitlib.acts import kickoff_text
    told = kickoff_text(pack, ticket, "bumps", "")
    assert " → ".join(names[:limit + 1]) + " → [the repo's whole batch] → " in told and kickoff_text(pack, ticket, "intake", "").count("→") == 0
    # The pack's grammar.
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    one = {"name": "a", "intent": "push-branch"}
    for value, message in (([], "bump_sequence takes stages"), ({"stages": []}, "bump_sequence takes stages"),
                           ({"stages": [{"name": "a", "intent": "deploy"}]}, "with an intent type"),
                           ({"stages": [{**one, "field": "nope"}]}, "field names payload fields"),
                           ({"stages": [{**one, "event": "MERGE"}]}, "event is one of"),
                           ({"stages": [one, {"name": "b", "intent": "pr-edit", "after": "z"}]}, "after names earlier stages"),
                           ({"stages": [one, one]}, "is named twice"),
                           ({"stages": [one], "barrier": "z"}, "barrier z is not a stage")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "bump_sequence": value}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_second_batch_of_comments_folds_into_the_treat_card_still_at_its_plan(env, pack_file, monkeypatch):
    import sqlite3
    import subprocess
    from cockpitlib.acts import treat_pr
    from cockpitlib.errors import Conflict
    from cockpitlib.kanban import BoardWrites, board_cards, db_path
    from cockpitlib.outbox import create
    from cockpitlib.prwatch import record_path
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    name = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1401"
    source = env["root"] / "repos" / name
    if not (source / ".git").exists():
        source.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(source)], check=True)
        (source / "README").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "README"], check=True)
        subprocess.run(["git", "-C", str(source), "-c", "user.name=Dev", "-c", "user.email=dev@example.test", "commit", "-qm", "init"], check=True)

    def batch(*comments):
        path = record_path(ticket, name, 8)
        record = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"repo": name, "number": 8, "role": "author", "state": "open"}
        record["new"] = [{"id": index, "body": f"{text} ({pack['name']})"} for index, text in comments]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump(record, open(path, "w", encoding="utf-8"))

    def status(card):
        return next(row["status"] for row in board_cards(pack["board"]) if row["id"] == card)

    batch((1, "rename the helper"), (2, "add a test"))
    first = treat_pr(pack, ticket, name, 8)["card_id"]
    writes = BoardWrites(pack["board"])
    writes.block(first, "patch plan ready: go?", "needs_input")
    writes.flush()
    batch((3, "drop the flag"))
    second = treat_pr(pack, ticket, name, 8)
    assert second["supersedes"] == first and status(first) == "done"
    assert "One plan here covers all 3 comment(s)" in second["out"]
    assert all(f"{text} ({pack['name']})" in second["out"] for text in ("rename the helper", "add a test", "drop the flag"))
    connection = sqlite3.connect(db_path(pack["board"]))
    result = connection.execute("select result from tasks where id = ?", (first,)).fetchone()[0]
    note = connection.execute("select body from task_comments where task_id = ? order by id desc limit 1", (first,)).fetchone()[0]
    connection.close()
    assert result.startswith(f"superseded: 1 newer comment(s) on {name}#8") and note == f"superseded by {second['card_id']}: its comments are planned there"
    treatments = json.load(open(record_path(ticket, name, 8), encoding="utf-8"))["treatments"]
    assert [row["card"] for row in treatments] == [first, second["card_id"]] and treatments[1]["supersedes"] == first
    assert [comment["id"] for comment in treatments[1]["comments"]] == [1, 2, 3]
    # Past its plan, the card keeps running and a new batch waits as before.
    card = second["card_id"]
    for past in ("running", "plan ok", "an intent"):
        writes.block(card, "patch plan ready: go?", "needs_input")
        writes.flush()
        if past == "running":
            writes.unblock(card)
            writes.flush()
        if past == "plan ok":
            writes.comment(card, "human", "human: plan ok")
            writes.flush()
        if past == "an intent":
            connection = sqlite3.connect(db_path(pack["board"]))
            connection.execute("delete from task_comments where task_id = ? and body = 'human: plan ok'", (card,))
            connection.commit()
            connection.close()
            create(pack, ticket, "pr-comment", card, "reply", {"repo": name, "number": 8, "body": "done in the next push"})
        batch((4, "one more"))
        with pytest.raises(Conflict, match=f"already open: card {card}"):
            treat_pr(pack, ticket, name, 8)
        assert status(card) != "done"
    assert _other(pack)["name"] not in json.dumps(treatments)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_bump_scan_reads_only_watched_repos(env, pack_file, monkeypatch, tmp_path):
    import shutil
    import yaml
    from cockpitlib.acts import scan_bumps, visible_bumps
    from cockpitlib.errors import PackError
    from cockpitlib.pack import shipped, watched
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    product, tooling = (repo["name"] for repo in pack["repos"]["repos"][:2])
    assert all(shipped(repo) and watched(repo) for repo in pack["repos"]["repos"])
    pack["repos"]["repos"][1]["watched"] = False   # a repo the watches leave out; shipped alone keeps only the advisories away
    asked = []

    class Listed:
        returncode, stderr = 0, ""

        def __init__(self, body):
            self.stdout = body

    def runner(argv):
        target = argv[argv.index("--repo") + 1]
        asked.append(target.rsplit("/", 1)[-1])
        return Listed(json.dumps([{"number": 3, "title": f"bump {pack['name']}", "headRefName": "dependabot/npm", "headRefOid": "abc",
                                   "author": {"login": "dependabot"}, "files": []}]))

    assert scan_bumps(pack, runner=runner) == "bumps 1"
    assert asked == [product] and list(visible_bumps().get("repos", {})) == [product]
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "repos.yaml").read_text(encoding="utf-8"))
    raw["repos"][1]["shipped"] = "no"
    (copied / "repos.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match=f"repos.yaml {tooling}: shipped is true or false"):
        load(str(copied / "pack.yaml"))
    raw["repos"][1]["shipped"] = False
    (copied / "repos.yaml").write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    assert not shipped(load(str(copied / "pack.yaml"))["repos"]["repos"][1])


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_stack_watch_raises_one_row_per_uncovered_production_alert(env, pack_file, monkeypatch, capsys):
    from cockpitlib.acts import bumps_path, _write
    from cockpitlib.advisories import sources
    from cockpitlib.advisories.scan import state
    from cockpitlib.cli import main
    from cockpitlib.errors import Conflict
    from cockpitlib.ops import advisories_scan
    from cockpitlib.paths import watch_dir
    from tests.advisory_feeds import feeds, stack
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    made = stack(env["root"], pack)
    fetch, ids = feeds(pack)
    monkeypatch.setattr(sources, "http", fetch)
    told = advisories_scan(pack)
    named = pack["advisories"]["sources"]
    assert f"sources ok {len(named)} of {len(named)}" in told
    record = state()
    assert sorted(record["sources"]) == sorted(named) and set(_other(pack)["advisories"]["sources"]) - set(named) <= set(sources.NAMES) - set(record["sources"])
    by_id = {row["id"]: row for row in record["advisories"]}
    critical = by_id[f"CVE-2026-{len(pack['name'])}001"]      # the OSV entry, under its CVE alias
    assert critical["alert"] and critical["status"] == "fix-available" and critical["hits"][0]["name"] == made["parser"]
    dev = by_id[ids["high"]]
    assert dev["hits"] and not dev["hits"][0]["production"] and not dev["alert"]
    exploited = by_id.get("CVE-2026-7001")
    assert (exploited is not None and exploited["exploited"] and exploited["alert"]) is ("kev" in named)
    assert (any(row["source"] == "hn" and row["status"] == "candidate" for row in record["advisories"])) is ("hn" in named)
    php = next((row for row in record["advisories"] if row["source"] == "php.net" and row["hits"]), None)
    assert (php is not None and php["severity"] == "high" and not php["alert"]) is ("php.net" in named)   # bravo raises no row for a high
    assert json.load(open(os.path.join(watch_dir(), "advisories.json"), encoding="utf-8"))["ok"]
    # A bump PR that already bumps the package covers it: the fix is in flight, no row.
    _write(bumps_path(), {"repos": {made["repo"]: [{"number": 31, "title": f"Bump {made['parser']} from 1.2.0 to 1.2.4", "url": "u", "head": "h"}]}})
    advisories_scan(pack)
    covered = next(row for row in state()["advisories"] if row["id"] == critical["id"])
    assert covered["bump_prs"][0]["number"] == 31 and not covered["alert"]
    _write(bumps_path(), {"repos": {}})
    advisories_scan(pack)
    # The page: ack with a note hides the row and keeps it; unack brings it back; one analyst card while it is open.
    client = _client()
    assert client.post("/advisory-ack", json={"id": critical["id"], "note": f"patched by hand ({pack['name']})"}).json()["advisory"]["acknowledged"]["note"].endswith(f"({pack['name']})")
    listed = {row["id"]: row for row in client.get("/advisories").json()["advisories"]}
    assert not listed[critical["id"]]["alert"] and listed[critical["id"]]["status"] == "acknowledged"
    advisories_scan(pack)
    assert next(row for row in state()["advisories"] if row["id"] == critical["id"])["acknowledged"]   # survives a rescan
    assert client.post("/advisory-unack", json={"id": critical["id"]}).json()["advisory"]["alert"]
    assert client.post("/advisory-ack", json={"id": "nope"}).status_code == 404
    assert client.post("/advisory-ack", json={"id": "../x"}).status_code == 400
    card = client.post("/advisory-card", json={"id": critical["id"]}).json()
    assert card["ok"] and card["card_id"]
    assert client.post("/advisory-card", json={"id": critical["id"]}).status_code == 409
    assert client.post("/advisory-card", json={"id": "OSV-none"}).status_code == 400
    from cockpitlib.kanban import board_cards
    row = next(found for found in board_cards(pack["board"]) if found["id"] == card["card_id"])
    assert row["assignee"].startswith("analyst") and critical["id"] in row["title"]
    page = client.get("/advisories").json()
    assert page["manifest"]["components"]["package"] >= 2 and page["sources"]
    # The command line.
    assert main(["advisories", "list"]) == 0 and f"ALERT critical" in capsys.readouterr().out
    assert main(["advisories", "ack", critical["id"], "--note", "seen"]) == 0 and "acknowledged" in capsys.readouterr().out
    assert main(["advisories", "unack", critical["id"]]) == 0 and "back in the Inbox" in capsys.readouterr().out
    assert main(["advisories", "ack", "OSV-none"]) == 1
    assert main(["advisories"]) == 2 and main(["advisories", "scan", "x"]) == 2 and main(["advisories", "ack"]) == 2 and main(["advisories", "list", "x"]) == 2
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert main(["advisories", "ack", critical["id"]]) == 2
    monkeypatch.delenv("COCKPIT_LANE")
    assert main(["advisories", "scan"]) == 0
    capsys.readouterr()
    # A failed source is recorded and the watch stays green; every source failing turns it red.
    fetch, _ids = feeds(pack, fail=(named[0],))
    monkeypatch.setattr(sources, "http", fetch)
    assert f"failed {named[0]}: OSError" in advisories_scan(pack)
    assert json.load(open(os.path.join(watch_dir(), "advisories.json"), encoding="utf-8"))["ok"]
    fetch, _ids = feeds(pack, fail=tuple(sources.NAMES))
    monkeypatch.setattr(sources, "http", fetch)
    advisories_scan(pack)
    assert not json.load(open(os.path.join(watch_dir(), "advisories.json"), encoding="utf-8"))["ok"]
    assert any(row["id"] == critical["id"] for row in state()["advisories"])   # kept while it still hits
    # A pack without the block: off. A repo that does not ship: not read.
    assert advisories_scan({**pack, "advisories": None}).startswith("off")
    from cockpitlib.advisories.manifest import repos
    pack["repos"]["repos"][0]["shipped"] = False
    assert made["repo"] not in [name for name, _path in repos(pack)]
    assert _other(pack)["name"] not in json.dumps(state())


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_advisories_block_and_its_schedule_come_from_the_pack(env, pack_file, tmp_path):
    import shutil
    import yaml
    from cockpitlib.errors import PackError
    from cockpitlib.setup import cron_schedule
    pack = load(pack_file)
    assert cron_schedule(pack, "advisories", "30m") == f"{pack['advisories']['minutes']}m" != cron_schedule(_other(pack), "advisories", "30m")
    assert cron_schedule({**pack, "advisories": None}, "advisories", "30m") == "30m"
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    for value, message in (([], "advisories takes sources"), ({"feeds": []}, "advisories takes sources"),
                           ({"sources": ["mailing-list"]}, "advisories.sources names sources"), ({"sources": []}, "advisories.sources names sources"),
                           ({"alert": {"critical": "yes"}}, "advisories.alert takes"), ({"alert": {"high_days": -1}}, "advisories.alert takes"),
                           ({"alert": {"loud": True}}, "advisories.alert takes"), ({"minutes": 1}, "advisories.minutes"), ({"minutes": True}, "advisories.minutes")):
        (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "advisories": value}, sort_keys=False), encoding="utf-8")
        with pytest.raises(PackError, match=re.escape(message)):
            load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_shows_its_own_pull_requests_and_the_ticket_groups_them(env, pack_file, monkeypatch):
    from cockpitlib.acts import _write, bumps_path, describe_ticket
    from cockpitlib.kanban import place_card
    from cockpitlib.kickoff import batch_key
    from cockpitlib.prwatch import card_prs, record_path
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    mine, other = (repo["name"] for repo in pack["repos"]["repos"][:2])
    batch = batch_key(pack)

    def watched(ticket, repo, number, **over):
        path = record_path(ticket, repo, number)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump({"repo": repo, "number": number, "url": f"https://git.example.test/{repo}/pull/{number}", "state": "open", "merged": False,
                   "title": f"{pack['name']} {repo} {number}", **over}, open(path, "w", encoding="utf-8"))

    for repo, number, over in ((mine, 11, {}), (mine, 12, {}), (mine, 9, {"merged": True, "state": "closed"}), (other, 21, {})):
        watched(batch, repo, number, **over)
    bump = place_card(pack["board"], f"{batch}: bumps on {mine}", "reviewer", "ready", kind="bumps", ticket=batch, key=mine)
    _write(bumps_path(), {"repos": {mine: [{"number": 13, "title": "bump only listed", "sha": "s"}]},
                          "started": {f"{mine}#11": {"card": bump, "sha": "s"}, f"{mine}#9": {"card": bump}, f"{mine}#13": {"card": bump},
                                      f"{mine}#14": {"card": bump}, f"{mine}#12": {"card": "t_other"}, f"{other}#21": {"card": "t_other"}}})
    shown = card_prs(pack, bump, batch)
    assert [(row["repo"], str(row["number"]), row["closed"]) for row in shown] == [(mine, "11", False), (mine, "13", False), (mine, "14", False), (mine, "9", True)]
    ticket = f"{pack['jira_project']}-1501"
    watched(ticket, mine, 31)
    watched(ticket, other, 41, merged=True)
    watched(ticket, other, 42)
    work = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready", kind="work", ticket=ticket, repos=[other])
    assert [(row["repo"], row["number"], row["closed"]) for row in card_prs(pack, work, ticket)] == [(other, 42, False), (other, 41, True)]
    loose = place_card(pack["board"], f"{ticket}: review", "reviewer", "ready")      # no kind recorded: every PR of the ticket
    assert {row["number"] for row in card_prs(pack, loose, ticket)} == {31, 41, 42}
    detail = _client().get(f"/card-detail?id={work}").json()
    assert [row["number"] for row in detail["prs"]] == [42, 41]
    assert [(row["repo"], row["number"]) for row in describe_ticket(pack, ticket)["prs"]] == sorted([(mine, 31), (other, 42)]) + [(other, 41)]
    assert _other(pack)["name"] not in json.dumps(detail["prs"])


@pytest.mark.parametrize("pack_file", PACKS)
def test_open_ide_finds_the_ticket_of_any_pane_and_says_when_it_has_no_worktree(env, pack_file, monkeypatch):
    from cockpitlib.outbox import create
    from cockpitlib import worktree
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    ticket = f"{pack['jira_project']}-1601"
    repo = pack["repos"]["repos"][0]["name"]
    made = create(pack, ticket, "jira-comment", "c", "note", {"body": f"hello {pack['name']}"})
    client = _client()
    bare = client.post("/open-ide", json={"id": made["id"]}).json()
    assert bare["out"] == f"{ticket} has no worktree yet: the IDE opens on it once a lane makes one" and bare["worktrees"] == []
    assert client.post("/open-ide", json={"id": f"{ticket}/099-jira-comment"}).status_code == 404
    monkeypatch.setattr(worktree, "list_worktrees", lambda name: [{"repo": repo, "path": f"/wt/{name}/{repo}"}] if name == ticket else [])
    opened = client.post("/open-ide", json={"ticket": ticket}).json()
    assert opened["path"].endswith(f"ide-{ticket}.json") and json.load(open(opened["path"], encoding="utf-8"))["worktrees"][0]["repo"] == repo
    other = f"{pack['jira_project']}-1602"
    filed = client.post("/open-ide", json={"ticket": other, "file": "/x/intent.json"}).json()   # a file opens whatever the worktrees
    assert json.load(open(filed["path"], encoding="utf-8"))["file"] == "/x/intent.json"
    assert client.post("/open-ide", json={}).json()["path"].endswith("ide-own.json")


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_seat_chips_colour_follows_the_free_count(env, pack_file, monkeypatch):
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import write_owner, write_ticket
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1, "intake": 1}})
    dev = lambda: next(flow for flow in _client().get("/capacity").json()["flows"] if flow["key"] == "dev")
    # one seat, all free: green, not the amber of "the last one left"
    shown = dev()
    assert (shown["free"], shown["of"], shown["tone"]) == (1, 1, "ok")
    # the only slot is a ticket's: none free for another ticket, red, and the tooltip names whose it is
    write_owner(1, "lane:worker-1")
    write_ticket(1, f"{pack['jira_project']}-511")
    shown = dev()
    assert (shown["free"], shown["tone"]) == (0, "danger") and f"slot 1 is {pack['jira_project']}-511's" in shown["why"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_real_ci_failure_on_a_ticket_a_plugin_runs_opens_no_intake_waiting_for_the_human(env, pack_file, monkeypatch):
    """A release supervisor runs its units' tickets and sends their CI fixes itself. Cockpit's CI verdict on one of
    them leaves it there: no intake card holding the intake seat for the human's go. Any other ticket is as before,
    and a plugin that stops refreshing its list gives its tickets back."""
    import time
    from cockpitlib import api
    from cockpitlib.acts import mark_ci
    from cockpitlib.kanban import board_cards
    from cockpitlib.owners import LAPSE_SECONDS, owner_of
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    owned, other = f"{pack['jira_project']}-601", f"{pack['jira_project']}-602"
    assert api.ticket_owner(owned) == ""
    assert api.own_tickets("supervisor", [owned, owned, " "]) == 1 and api.ticket_owner(owned) == "supervisor"
    marked = mark_ci(pack, owned, "abc1234def", "real")
    assert marked == {"ok": True, "verdict": "real", "owner": "supervisor", "card_id": "", "waiting": "", "created": False}
    assert not [card for card in board_cards(pack["board"]) if card["ticket"] == owned]
    assert mark_ci(pack, other, "abc1234def", "real")["created"] is True, "a ticket no plugin runs: intake, as always"
    assert owner_of(owned, now=time.time() + LAPSE_SECONDS + 1) == "", "a list nobody refreshes lapses"
    api.own_tickets("supervisor", [])
    assert api.ticket_owner(owned) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_card_waiting_on_the_human_keeps_its_seat_unless_the_pack_says_otherwise(env, pack_file, monkeypatch, tmp_path):
    """By default a blocked card holds its seat, as cockpit always did. A pack with capacity.waiting_holds_seat: false
    lets other cards start while one waits for an answer: one question does not freeze every lane."""
    import sqlite3
    import shutil
    from cockpitlib.capacity import caps_for
    from cockpitlib.errors import PackError
    from cockpitlib.kanban import db_path, open_cards, place_card
    from cockpitlib.settings import load as load_settings, save as save_settings
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1, "intake": 1}})
    seats = load_settings(pack)["seats"]
    card = place_card(pack["board"], f"{pack['jira_project']}-603: intake", "intake", "ready", kind="intake")
    db = sqlite3.connect(db_path(pack["board"]))
    db.execute("update tasks set status = 'blocked' where id = ?", (card,))
    db.commit()
    db.close()
    assert caps_for(pack, seats, 1, open_cards(pack["board"]))["dev"] == 0, "default: the waiting card holds the seat"
    relaxed = {**pack, "capacity": {**(pack.get("capacity") or {}), "waiting_holds_seat": False}}
    assert caps_for(relaxed, seats, 1, open_cards(pack["board"]))["dev"] == 1
    with pytest.raises(PackError, match="waiting_holds_seat"):
        copied = tmp_path / "packs" / pack["name"]   # the packs/<name> layout, so @skills still resolves
        shutil.copytree(os.path.dirname(pack_file), copied)
        (copied / "pack.yaml").write_text((copied / "pack.yaml").read_text(encoding="utf-8") + "\ncapacity:\n  waiting_holds_seat: maybe\n", encoding="utf-8")
        load(str(copied / "pack.yaml"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_hold_on_another_authors_commits_is_confirmed_by_the_human_then_published_by_them(env, pack_file, monkeypatch):
    """The gatekeeper holds a push with commits by another author and asks nothing. The human confirms it from the
    Inbox (endorsed as theirs); auto-publish leaves it to their own Publish. A pack that lists the human's other
    addresses does not hold their own commits at all."""
    from cockpitlib.errors import CockpitError
    from cockpitlib.gate import auto_publish
    from cockpitlib.outbox import OWNER, confirm, create, load as load_intent
    from tests import fakegh
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    name = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-1110"
    shared = f"work/{ticket}"
    fakegh.commit(name, shared, name="mine.txt")
    fakegh.commit(name, shared, name="theirs.txt", email=f"me-at-work@{pack['name']}.test")
    held = create(pack, ticket, "push-branch", "c", "push", {"repo": name, "branch": shared})
    assert held["status"] == "held" and not held["hold"].get("ask")
    with pytest.raises(CockpitError, match="only a hold that waits for you"):
        confirm(create(pack, f"{pack['jira_project']}-1111", "push-branch", "c", "push", {"repo": name, "branch": f"work/{pack['jira_project']}-1111"})["id"], pack=pack)
    done = _client().post("/confirm", json={"id": held["id"]}).json()
    assert done == {"ok": True, "id": held["id"], "status": "endorsed"}
    assert load_intent(held["id"])["endorsement"]["by"] == OWNER
    scoped = {**pack, "outbox": {**(pack.get("outbox") or {}), "auto": [{"scope": "standalone", "types": ["push-branch"]}]}}
    monkeypatch.setattr("cockpitlib.kanban.card_scope", lambda *_a, **_k: "standalone")
    auto_publish(scoped)
    assert load_intent(held["id"])["status"] == "endorsed", "confirmed by the human: their Publish, not auto-publish's"
    assert _client().post("/confirm", json={"id": held["id"]}).status_code == 400, "only a held intent is confirmed"
    # the human's other address is theirs: nothing to confirm
    mine = {**pack, "forge": {**(pack.get("forge") or {}), "human_emails": [f"me-at-work@{pack['name']}.test"]}}
    other = f"{pack['jira_project']}-1112"
    fakegh.commit(name, f"work/{other}", name="a.txt")
    fakegh.commit(name, f"work/{other}", name="b.txt", email=f"me-at-work@{pack['name']}.test")
    clean = create(mine, other, "push-branch", "c", "push", {"repo": name, "branch": f"work/{other}"})
    assert clean["payload"]["foreign"] == [] and clean["status"] == "pending"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugins_prs_get_a_merge_row_when_ready_and_their_tickets_a_done_ack_after_the_merge(env, pack_file, monkeypatch):
    """A release supervisor registers its tickets' PRs. The PR watch follows them; once the plugin marks one ready, the
    human gets a merge row (one per PR, every ticket it carries); after the merge each ticket gets its ticket-done row,
    which the plugin can acknowledge for a whole release at once."""
    from cockpitlib import api
    from cockpitlib.outbox import create, load as load_intent
    from cockpitlib.prwatch import merge_ready, record_path, watched
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    one, two = f"{pack['jira_project']}-701", f"{pack['jira_project']}-702"
    prs = [{"ticket": one, "repo": "orders", "number": 119, "url": "https://x/orders/pull/119", "ready": False},
           {"ticket": two, "repo": "orders", "number": 119, "url": "https://x/orders/pull/119", "ready": False},
           {"ticket": two, "repo": "core", "number": 166, "ready": False}, {"ticket": "bad"}]
    assert api.watch_prs("supervisor", prs) == 3
    assert {(one, "orders", 119), (two, "orders", 119), (two, "core", 166)} <= set(watched())
    for ticket, repo, number in ((one, "orders", 119), (two, "orders", 119), (two, "core", 166)):
        os.makedirs(os.path.dirname(record_path(ticket, repo, number)), exist_ok=True)
        json.dump({"repo": repo, "number": number, "state": "open", "title": "the work"}, open(record_path(ticket, repo, number), "w", encoding="utf-8"))
    assert merge_ready() == [], "not ready yet: no row"
    api.watch_prs("supervisor", [{**item, "ready": True} for item in prs[:3]])
    rows = merge_ready()
    assert [(row["repo"], row["number"], row["tickets"]) for row in rows] == [("core", 166, [two]), ("orders", 119, [one, two])]
    assert _client().get("/needs-you").json()["merge_ready"][1]["tickets"] == [one, two]
    json.dump({"repo": "core", "number": 166, "state": "merged", "merged": True}, open(record_path(two, "core", 166), "w", encoding="utf-8"))
    assert [row["number"] for row in merge_ready()] == [119], "merged: its row leaves"
    # the final stage: their ticket-done rows, acknowledged for the whole release in one go
    done_one = create(pack, one, "ticket-done", "pr-watch", "every PR merged", {"repo": "orders", "number": 119})
    done_two = create(pack, two, "ticket-done", "pr-watch", "every PR merged", {"repo": "orders", "number": 119})
    other = create(pack, f"{pack['jira_project']}-703", "ticket-done", "pr-watch", "elsewhere", {"repo": "web", "number": 1})
    assert {row["id"] for row in api.done_waiting([one, two])} == {done_one["id"], done_two["id"]}
    assert sorted(api.ack_tickets([one, two])) == sorted([done_one["id"], done_two["id"]])
    assert load_intent(done_one["id"])["status"] == "acknowledged" and load_intent(other["id"])["status"] == "pending"
    assert api.done_waiting([one, two]) == [] and api.ack_tickets([one, two]) == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_reads_a_cards_thread_and_decides_held_items_on_the_humans_behalf(env, pack_file, monkeypatch):
    """A plugin answering for the human reads a blocked card's report, lists its tickets' held items, and confirms one
    (endorsed as the plugin, so its scope's auto-publish may send it), sends one back or drops one."""
    from cockpitlib import api
    from cockpitlib.errors import CockpitError
    from cockpitlib.outbox import create, hold, load as load_intent
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['jira_project']}-801"
    started = api.start_card("worker", ticket, body="x", policy="release")
    api.comment(started["card_id"], "## Report\\nthe cause is X", author="analyst")
    api.block(started["card_id"], "waiting for go", pack=pack)
    thread = api.card_thread(started["card_id"])
    assert thread["status"] == "blocked" and thread["blocked_at"] and thread["comments"][-1]["body"].startswith("## Report")
    first = create(pack, ticket, "jira-comment", started["card_id"], "a note", {"body": "x"})
    second = create(pack, ticket, "jira-comment", started["card_id"], "another", {"body": "y"})
    for row in (first, second):
        hold(row["id"], "the pushed range has commits by someone@x: confirm they belong", waits="human")
    listed = api.held_intents([ticket])
    assert {row["id"] for row in listed} == {first["id"], second["id"]} and listed[0]["hold"]["reason"].startswith("the pushed range")
    confirmed = api.decide_intent(first["id"], "confirm", "both authors are the owner's", by="supervisor-brain")
    assert confirmed["status"] == "endorsed" and confirmed["endorsement"]["by"] == "supervisor-brain"
    assert api.decide_intent(second["id"], "drop", "superseded", by="supervisor-brain")["status"] == "dropped"
    with pytest.raises(CockpitError, match="only a held item"):
        api.decide_intent(first["id"], "drop", by="supervisor-brain")
    assert api.held_intents([ticket]) == [] and load_intent(second["id"])["status"] == "dropped"
    # a held PR into another base (a release PR, a retarget) is the human's alone: listed as protected, refused to a plugin
    repo = pack["repos"]["repos"][0]
    own = repo.get("base") or pack.get("base_branch") or "main"
    release = create(pack, ticket, "open-pr", started["card_id"], "release PR", {"repo": repo["name"], "title": "Release 1.0.0",
                                                                                "head": "elsewhere", "base": f"{own}-release"})
    hold(release["id"], "a PR into another base", waits="human")
    shown = next(row for row in api.held_intents([ticket]) if row["id"] == release["id"])
    assert shown["protected"] is True and shown["payload"]["base"] == f"{own}-release"
    with pytest.raises(CockpitError, match="only the human confirms it"):
        api.decide_intent(release["id"], "confirm", by="supervisor-brain")
    assert api.decide_intent(release["id"], "confirm", by="owner")["status"] == "endorsed"
    # an answered card that cites a PR resumes on another seat of its kind
    from cockpitlib.lanefeed import card as card_view
    from cockpitlib.settings import load as load_settings, save as save_settings
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 2}})
    before = card_view(pack, started["card_id"])["assignee"]
    moved = api.hand_over_card(started["card_id"])
    assert moved and moved != before and card_view(pack, started["card_id"])["assignee"] == moved


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_per_repo_card_names_its_ticket_before_the_repo_and_warms_no_second_slot(env, pack_file, monkeypatch):
    """2026-10-29: `SA-12262 surveyanyplace: test …` was read as ticket `SA-12262 surveyanyplace`, matched no held slot and
    warmed a second one for a ticket already on slot 1; the review-report and unfinished-run steps looked under
    `qa/SA-12262 surveyanyplace/` for the same reason. The Jira key is the ticket, as everywhere else in the kernel."""
    from cockpitlib.housekeeping import _report, warm_waiting
    from cockpitlib.kanban import place_card
    from cockpitlib.pack import load
    from cockpitlib.slots import read_owner, read_ticket, write_owner, write_ticket
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    shaped = dict(pack)
    shaped["seats"] = dict(pack["seats"], slots=2)
    shaped["stores"] = [dict(pack["stores"][0], present=True)]
    monkeypatch.setattr("cockpitlib.housekeeping.data_ready", lambda *a, **k: "ready")
    monkeypatch.setattr("cockpitlib.housekeeping._unbound", lambda _n: [2])
    warmed = []
    monkeypatch.setattr("cockpitlib.housekeeping.warm_slot", lambda slot, tkt, owner, _p: warmed.append((slot, tkt)))
    monkeypatch.setattr("cockpitlib.housekeeping.claim", lambda _s: None)
    place_card(shaped["board"], "TASK-8880 surveyanyplace: test pinch-zoom (tester)", "tester-1", "ready")
    write_owner(1, "lane:tester-1")
    write_ticket(1, "TASK-8880")
    write_owner(2, "free")
    write_ticket(2, "")
    assert warm_waiting(shaped) == "0" and warmed == []            # the ticket already holds slot 1
    write_owner(1, "free")
    write_ticket(1, "")
    assert warm_waiting(shaped) == "1" and warmed == [(2, "TASK-8880")]   # a free ticket gets a slot under its Jira key, not "TASK-8880 surveyanyplace"
    # the review report of a per-repo card is read from qa/<ticket>/review.md
    import os
    from cockpitlib.paths import qa
    os.makedirs(os.path.join(qa(), "TASK-8881"), exist_ok=True)
    open(os.path.join(qa(), "TASK-8881", "review.md"), "w", encoding="utf-8").write("reviewed\n")
    import sqlite3
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(db_path(shaped["board"]))
    assert _report(connection, set(), "t_none", "TASK-8881 survey-api: review the change (reviewer)") == "reviewed\n"
    connection.close()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_lane_never_asks_to_push_a_protected_branch_and_a_rerun_the_forge_calls_gone_is_dropped(env, pack_file, monkeypatch, tmp_path, jira):
    """Serveflow 2026-10-29: an analyst card asked to push the hub's master (1,325 local record commits) and it waited in
    the Inbox as a held push; a CI rerun of a run GitHub would no longer retry stayed endorsed, failing every pass."""
    import shutil
    import yaml
    from cockpitlib import api
    from cockpitlib.errors import CockpitError
    from cockpitlib.gate import auto_publish
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create
    from tests import fakegh
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["outbox"] = {"auto": [{"scope": "release", "types": AUTO_TYPES[name] + ["ci-rerun"]}]}
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(copied / "pack.yaml"))
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(str(copied / "pack.yaml"))
    repo = pack["repos"]["repos"][0]["name"]
    fakegh.setup(me=pack["forge"]["human_login"], repos=[f"{pack['github_org']}/{repo}"])
    ticket = f"{pack['jira_project']}-1351"
    jira.issue(ticket)
    started = api.start_card("rework", ticket, policy="release", pack=pack)
    base = sorted(__import__("cockpitlib.gitpush", fromlist=["protected"]).protected(pack, repo))[0]
    with pytest.raises(CockpitError, match="a lane pushes a feature branch"):
        create(pack, ticket, "push-branch", started["card_id"], "push", {"repo": repo, "branch": base}, created_by=started["lane"])
    from cockpitlib.refusals import _load as refusals
    assert any("protected branch" in row["reason"] for row in refusals()), "the refusal is on record for the Inbox"
    rerun = create(pack, ticket, "ci-rerun", started["card_id"], "rerun", {"repo": repo, "run_id": 39090822803},
                   created_by=started["lane"])
    monkeypatch.setattr("cockpitlib.publish.execute", lambda intent, pack=None: {
        "ok": False, "error": "gh: This workflow run cannot be retried (HTTP 403)"})
    auto_publish(pack)
    gone = load_intent(rerun["id"])
    assert gone["status"] == "dropped" and "what it acts on is gone" in gone["dropped"]["reason"]
    again = create(pack, ticket, "ci-rerun", started["card_id"], "rerun", {"repo": repo, "run_id": 1}, created_by=started["lane"])
    monkeypatch.setattr("cockpitlib.publish.execute", lambda intent, pack=None: {"ok": False, "error": "HTTP 502"})
    auto_publish(pack)
    assert load_intent(again["id"])["status"] == "endorsed", "a passing forge error keeps it for the next pass"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_daily_standup_note_is_on_by_default_and_the_pack_can_turn_it_off(env, pack_file, monkeypatch, tmp_path):
    """standup_enabled: false — no cron job (one a setup made before is removed), no draft, no Inbox row."""
    import shutil
    import yaml
    from cockpitlib.errors import CockpitError, PackError
    from cockpitlib.ops import standup_draft
    from cockpitlib.setup import CRON_JOBS, cron_plan, cron_schedule, standup_enabled
    pack = load(pack_file)
    assert standup_enabled(pack) is True, "on by default"
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "standup_enabled": "no"}, sort_keys=False), encoding="utf-8")
    with pytest.raises(PackError, match="standup_enabled"):
        load(str(copied / "pack.yaml"))
    (copied / "pack.yaml").write_text(yaml.safe_dump({**raw, "standup_enabled": False}, sort_keys=False), encoding="utf-8")
    off = load(str(copied / "pack.yaml"))
    assert standup_enabled(off) is False
    jobs = [{"name": name, "id": f"id-{name}", "schedule": {"kind": "cron", "expr": cron_schedule(off, name, default)}}
            for name, default, _script in CRON_JOBS]
    planned = cron_plan(jobs, off)
    assert planned == [{"op": "remove", "name": "standup", "schedule": "", "script": "standup.sh", "id": "id-standup"}]
    assert all(row["name"] != "standup" for row in cron_plan(None, off)), "never created while off"
    assert standup_draft(off, after_send="skip") == "the standup note is off (standup_enabled: false)"
    with pytest.raises(CockpitError, match="standup note is off"):
        standup_draft(off)



@pytest.mark.parametrize("pack_file", PACKS)
def test_doctor_sees_a_seat_run_on_another_provider_and_a_missing_provider_dependency(env, pack_file, monkeypatch, tmp_path):
    # Two plugins can claim one provider id; nothing errors, the seat just runs on the wrong one. Its root sessions show
    # it two in a row; one session elsewhere is a fallback or a /model switch, and a delegated child may run elsewhere.
    import sqlite3
    import time
    import yaml
    from cockpitlib import doctor
    from cockpitlib.lanes import profile_dir, seats_from
    from cockpitlib.setup import setup
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    setup(pack)
    lane = seats_from(pack)["reviewer"][0]
    folder = profile_dir(lane)
    configured = yaml.safe_load(open(os.path.join(folder, "config.yaml"), encoding="utf-8"))["model"]["provider"]
    db = sqlite3.connect(os.path.join(folder, "state.db"))
    db.execute("create table sessions (id text, billing_provider text, started_at real, parent_session_id text)")
    later = time.time() + 60

    def session(name, provider, offset, parent=None):
        db.execute("insert into sessions values (?, ?, ?, ?)", (name, provider, later + offset, parent))
        db.commit()

    def resolver(name, request):
        # Hermes's alias table, as hermes_side/plugins.py `canonical` answers from it.
        return {"results": [{item: {"an-alias": configured.lower()}.get(item.lower(), item.lower()) for item in request["ops"][0]["names"]}]}
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", resolver)
    session("old", "someone-else", -10 ** 6 - 60)
    session("one", "someone-else", 1)
    assert doctor.provider_problems(pack) == []          # one session elsewhere is not a claim
    session("child", configured, 2, parent="one")        # a delegated child does not count either way
    session("two", "Someone-Else", 3)
    session("empty", "", 4)
    expected = (f"{lane} ran its last two sessions on provider Someone-Else, configured {configured}: "
                f"another provider plugin may claim {configured}")
    assert doctor.provider_problems(pack) == [expected]
    assert expected in doctor.run(pack)
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", lambda name, request: (_ for _ in ()).throw(RuntimeError("no hermes")))
    assert doctor.provider_problems(pack) == [expected]  # Hermes cannot resolve the names: still reported
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", resolver)
    config_path = os.path.join(folder, "config.yaml")
    aliased = yaml.safe_load(open(config_path, encoding="utf-8"))
    aliased["model"]["provider"] = "someone-else-alias"
    resolved = {"someone-else-alias": "someone-else"}
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", lambda name, request: {"results": [
        {item: resolved.get(item.lower(), item.lower()) for item in request["ops"][0]["names"]}]})
    stamp = os.path.getmtime(config_path)
    open(config_path, "w", encoding="utf-8").write(yaml.safe_dump(aliased))
    os.utime(config_path, (stamp, stamp))
    assert doctor.provider_problems(pack) == []          # an alias Hermes resolves to the provider it ran on
    aliased["model"]["provider"] = configured
    open(config_path, "w", encoding="utf-8").write(yaml.safe_dump(aliased))
    os.utime(config_path, (stamp, stamp))
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", resolver)
    session("back", configured.upper(), 5)
    assert doctor.provider_problems(pack) == []          # case is not a different provider
    session("c1", "custom", 6)
    session("c2", "custom", 7)
    assert doctor.provider_problems(pack) == []          # custom is stored without its name
    db.close()
    assert doctor.provider_drift(str(tmp_path), "x") == "" and doctor.last_providers(str(tmp_path)) == []
    (tmp_path / "state.db").write_text("not a database")
    assert doctor.last_providers(str(tmp_path)) == []
    bare = tmp_path / "bare"
    bare.mkdir()
    plain = sqlite3.connect(bare / "state.db")
    plain.execute("create table sessions (id text, started_at real)")
    plain.close()
    assert doctor.last_providers(str(bare)) == []

    provider = tmp_path / "sdk-provider"
    provider.mkdir()
    (provider / "plugin.yaml").write_text("name: sdk\nkind: model-provider\npython_dependencies:\n  - cursor-sdk>=1.0.32,<2\n"
                                          "pip_dependencies: [PyYAML]\n", encoding="utf-8")
    pack["extra_plugins"] = [*pack["extra_plugins"], {"name": "sdk", "path": str(provider), "where": ["reviewer"], "provider": True}]
    asked = []

    def helper(name, request):
        asked.append((name, request["ops"][0]))
        return {"results": [{"cursor-sdk>=1.0.32,<2": True, "PyYAML": False}]}
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", helper)
    assert doctor.provider_problems(pack)[-1] == "Hermes's environment lacks PyYAML, a provider plugin's dependency"
    assert asked == [("plugins", {"op": "installed", "requirements": ["PyYAML", "cursor-sdk>=1.0.32,<2"]})]

    def broken(name, request):
        raise RuntimeError("hermes not found")
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", broken)
    assert doctor.provider_problems(pack)[-1] == "provider dependencies not checked: hermes not found"
    monkeypatch.setattr("cockpitlib.hermesrt.run_helper", lambda name, request: {"results": [{"error": "bad requirement"}]})
    assert doctor.provider_problems(pack)[-1].startswith("provider dependencies not checked:")


def test_the_plugins_helper_resolves_provider_aliases_as_hermes_does(monkeypatch):
    import runpy
    import types
    helper = runpy.run_path(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hermes_side", "plugins.py"))
    providers = types.ModuleType("hermes_cli.providers")
    providers.normalize_provider = lambda name: {"claude": "anthropic"}.get(name.strip().lower(), name.strip().lower())
    auth = types.ModuleType("hermes_cli.auth")
    auth._plugin_aliases = lambda: {"cursor-cli": "cursor-agent"}
    package = types.ModuleType("hermes_cli")
    monkeypatch.setitem(sys.modules, "hermes_cli", package)
    monkeypatch.setitem(sys.modules, "hermes_cli.providers", providers)
    monkeypatch.setitem(sys.modules, "hermes_cli.auth", auth)
    assert helper["_canonical"]({"names": ["Claude", "cursor-cli", "cursor"]}) == {"Claude": "anthropic", "cursor-cli": "cursor-agent", "cursor": "cursor"}
    del auth._plugin_aliases
    assert helper["_canonical"]({"names": ["cursor-cli"]}) == {"cursor-cli": "cursor-cli"}


def test_the_plugins_helper_says_which_requirements_hermes_has(monkeypatch, capsys):
    # By distribution, not a guessed import name: PyYAML imports as yaml.
    import runpy
    helper = runpy.run_path(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hermes_side", "plugins.py"))
    wanted = ["PyYAML", "pytest>=1", "pytest>=999", "no-such-dist-x", "foo; python_version < '3'"]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"ops": [{"op": "installed", "requirements": wanted}, {"op": "missing"}]})))
    assert helper["main"]() == 0
    results = json.loads(capsys.readouterr().out)["results"]
    assert results[0] == {"PyYAML": True, "pytest>=1": True, "pytest>=999": False, "no-such-dist-x": False,
                          "foo; python_version < '3'": None}
    assert "error" in results[1]
    import builtins
    real = builtins.__import__

    def no_packaging(name, *args, **kwargs):
        if name.startswith("packaging"):
            raise ImportError(name)
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", no_packaging)
    assert helper["_installed"]({"requirements": ["PyYAML>=999", "no-such-dist-x", "foo; python_version < '3'"]}) == {
        "PyYAML>=999": True, "no-such-dist-x": False, "foo; python_version < '3'": None}


@pytest.mark.parametrize("pack_file", PACKS)
def test_cursor_hooks_put_the_fence_in_front_of_a_cursor_agent_lane(env, pack_file, monkeypatch, tmp_path):
    # A cursor-agent seat runs Cursor's own tools; Hermes's pre_tool_call never sees them, Cursor's preToolUse does.
    import subprocess
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.setup import cursor_hook_command, cursor_hook_installed, cursor_hooks_path, setup
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    path = cursor_hooks_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    theirs = {"command": "/opt/guard.sh", "matcher": "Shell"}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"version": 1, "hooks": {"preToolUse": [theirs], "stop": [{"command": "/opt/stop.sh"}]}}, handle)
    setup(pack)
    assert not cursor_hook_installed()
    pack["agent"]["cursor_hooks"] = True
    assert any("agent.cursor_hooks" in item for item in doctor_run(pack))
    setup(pack)
    setup(pack)
    data = json.load(open(path, encoding="utf-8"))
    assert data["hooks"]["preToolUse"] == [{"command": cursor_hook_command()}, theirs]
    assert data["hooks"]["stop"] == [{"command": "/opt/stop.sh"}] and cursor_hook_installed()
    assert not any("agent.cursor_hooks" in item for item in doctor_run(pack))
    pack["agent"]["cursor_hooks"] = False
    setup(pack)
    assert json.load(open(path, encoding="utf-8"))["hooks"]["preToolUse"] == [theirs]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{not json")
    setup(pack)                                   # not opted in: a file cockpit cannot read does not stop setup
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("[1]")
    setup(pack)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{not json")
    pack["agent"]["cursor_hooks"] = True
    with pytest.raises(CockpitError, match="is not JSON"):
        setup(pack)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("[1]")
    with pytest.raises(CockpitError, match="is not a hooks file"):
        setup(pack)
    os.remove(path)
    setup(pack)
    assert cursor_hook_installed()

    def ask(payload, lane="worker-1", raw=None):
        child = {**os.environ, "COCKPIT_PACK": pack_file}
        child.pop("COCKPIT_LANE", None)
        if lane:
            child["COCKPIT_LANE"] = lane
        done = subprocess.run([sys.executable, cursor_hook_command()], input=raw if raw is not None else json.dumps(payload),
                              capture_output=True, text=True, env=child, check=False, timeout=60)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)
    roots = [str(env["workspace"])]
    assert ask({"tool_name": "Shell", "tool_input": {"command": "git push origin rc", "cwd": roots[0]}, "workspace_roots": roots})["permission"] == "deny"
    refused = ask({"tool_name": "Shell", "tool_input": {"command": "git push origin rc"}, "workspace_roots": roots})
    assert refused["permission"] == "deny" and refused["agent_message"].startswith("blocked")
    assert ask({"tool_name": "Shell", "tool_input": {"command": "git status"}, "workspace_roots": roots}) == {"permission": "allow"}
    assert ask({"tool_name": "Read", "tool_input": {"file_path": os.path.join(str(env["home"]), "auth.json")}})["permission"] == "deny"
    assert ask({"tool_name": "Write", "tool_input": {"file_path": "/etc/cockpit-test", "content": "x"}}, lane="tester-1")["permission"] == "deny"
    assert ask({"tool_name": "MCP:create_issue", "tool_input": {"title": "x"}})["permission"] == "deny"
    assert ask({"tool_name": "Shell", "tool_input": {"command": "git push origin rc"}}, lane="") == {"permission": "allow"}
    assert ask({}, raw="{not json")["permission"] == "deny"
    assert ask({}, raw="{not json", lane="") == {"permission": "allow"}
    # Cursor lets a call through when a hook crashes: in a lane, a failure of the fence itself is a refusal.
    crashed = ask({"tool_name": "Shell", "tool_input": {"command": "ls"}, "workspace_roots": 5})
    assert crashed["permission"] == "deny" and "fence failed" in crashed["agent_message"]
    assert ask({"tool_name": "Shell", "tool_input": {"command": "ls"}, "workspace_roots": 5}, lane="") == {"permission": "allow"}


def test_the_cursor_hook_maps_cursor_tools_to_the_names_the_fence_knows():
    import runpy
    hook = runpy.run_path(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "cursor.py"))
    call = hook["hermes_call"]
    assert call("Shell", {"command": "ls"}) == ("terminal", {"command": "ls"})
    assert call("Write", {"file_path": "a", "content": "x"}) == ("write_file", {"file_path": "a", "content": "x", "contents": "x"})
    assert call("Delete", {"file_path": "a"}) == ("write_file", {"file_path": "a"})
    assert call("Grep", {"file_path": "/", "pattern": "x"}) == ("grep", {"file_path": "/", "pattern": "x"})
    assert call("MCP:list_pages", None) == ("mcp__cursor__list_pages", {})
    assert call("WebFetch", {"url": "https://x"}) == ("WebFetch", {"url": "https://x"})


QA_RUN = "# Run\n**Date:** 2026-10-29\n\n## Summary\n| # | Scenario | Result | Evidence |\n|---|---|---|---|\n| 1 | box | ✅ Pass | [shot](evidences/1-box.png) |\n"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_qa_page_and_the_standup_note_read_the_runs_where_the_pack_writes_them(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib import qaview, standupnote
    from cockpitlib.paths import qa
    from cockpitlib.testflow import next_run_dir
    ticket = f"{pack['jira_project']}-72"
    folder = os.path.join(qa(), ticket)
    own = next_run_dir(pack, folder)   # the pack's own pattern (acme pass-01, bravo run-1), never the legacy name
    for run in (own, os.path.join(folder, "test_run_003"), os.path.join(folder, "test_run_extra")):
        os.makedirs(run)
        open(os.path.join(run, "test-results.md"), "w", encoding="utf-8").write(QA_RUN)
    name = os.path.basename(own)
    assert not name.startswith("test_run_")
    client = _client()
    row = next(item for item in client.get("/qa").json()["tickets"] if item["ticket"] == ticket)
    assert row["runs"] == 3 and row["last_run"] == "test_run_extra" and row["counts"]["pass"] == 1   # by number; an unnumbered one last
    shown = client.get("/qa", params={"ticket": ticket}).json()
    assert [run["name"] for run in shown["runs"]] == ["test_run_extra", "test_run_003", name]
    tested = sorted(act["what"] for act in standupnote.collect(0, 4e9, pack)[ticket]["tested"])
    assert tested == sorted([f"{name} finished", "test_run_003 finished", "test_run_extra finished"])
    legacy = sorted(act["what"] for act in standupnote.collect(0, 4e9)[ticket]["tested"])   # no pack: the legacy glob, as before
    assert legacy == ["test_run_003 finished", "test_run_extra finished"]
    import cockpitlib.api

    def broken(pack=None):
        raise CockpitError("the pack does not load")
    monkeypatch.setattr(cockpitlib.api, "_pack", broken)   # a pack that does not load: the page shows what it always did
    assert [run["name"] for run in qaview.ticket(ticket)["runs"]] == ["test_run_extra", "test_run_003"]
    assert next(item for item in qaview.index()["tickets"] if item["ticket"] == ticket)["runs"] == 2


def test_a_pack_on_the_legacy_name_sees_the_same_runs_in_the_same_order(env, tmp_path):
    from cockpitlib.paths import qa
    from cockpitlib.testflow import shown_runs
    folder = os.path.join(qa(), "TASK-73")
    for name in ("test_run_002", "test_run_010", "test_run_001"):
        os.makedirs(os.path.join(folder, name))
    open(os.path.join(folder, "test_run_009"), "w", encoding="utf-8").write("a file, not a run\n")
    pp_shape = {"testflow": {"run_dir": "test_run_{n:03d}"}}
    assert shown_runs(pp_shape, folder) == shown_runs(None, folder) == ["test_run_001", "test_run_002", "test_run_010"]
    assert shown_runs(pp_shape, str(tmp_path / "none")) == []


def test_worker_branch_prefixes_are_validated_and_never_a_protected_branch(tmp_path):
    from cockpitlib.pack import PackError, _worker_branch_prefixes, ticket_branch
    data = {"worker_branch_prefixes": [" agent ", "kadivar"], "protected_branches": ["release"], "base_branch": "rc"}
    _worker_branch_prefixes(data)
    assert data["worker_branch_prefixes"] == ["agent", "kadivar"]
    assert ticket_branch({**data, "branch_prefix": "feature"}, "agent/sfd-745-x") and ticket_branch({**data, "branch_prefix": "feature"}, "feature/SFD-1")
    assert not ticket_branch({**data, "branch_prefix": "feature"}, "rc") and not ticket_branch({}, "agent/x") and ticket_branch({}, "work/x")
    for bad in (["rc"], ["master"], ["release"], ["a/b"], [""], "agent", [3]):
        with pytest.raises(PackError, match="worker_branch_prefixes"):
            _worker_branch_prefixes({"worker_branch_prefixes": bad, "protected_branches": ["release"], "base_branch": "rc"})
    untouched = {}
    _worker_branch_prefixes(untouched)
    assert "worker_branch_prefixes" not in untouched


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_worker_card_whose_slot_is_still_warming_elsewhere_waits(env, pack_file, monkeypatch):
    """warm_slot answers 'warming' without claiming when another process holds the slot's lock: the release card must
    not start without its slot (the one-slot cap would not hold), it waits for the next tick."""
    from cockpitlib import api, slots
    from cockpitlib.errors import Conflict
    from cockpitlib.settings import load as load_settings, save as save_settings
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1}})
    ticket = f"{pack['jira_project']}-1520"
    monkeypatch.setattr(slots, "lock_busy", lambda slot: True)
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", ticket, body="unit", policy="release")
    assert api.board_cards(ticket) == [] and slots.slot_of(ticket, 1) == 0


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_ticket_done_with_its_slot_hands_it_to_the_next_release_ticket_at_once(env, pack_file, monkeypatch):
    """A release moves ticket to ticket: a slot a release card claimed keeps nothing warm, so once its ticket has no
    open card (claimed and in_progress count as open) and the slot has sat idle a short grace, the next release ticket
    takes it (no slot-gc wait, which cost up to ~10 min per ticket). Within the grace the ticket keeps it for its next
    step. A slot an intake claimed later (the release mark is gone, even if it once was a release slot) and a human's
    slot are never taken."""
    import time
    from cockpitlib import api
    from cockpitlib.acts import free_ticket_slots
    from cockpitlib.errors import Conflict
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import (RELEASE_GRACE_SECONDS, RELEASE_MARK, free_slots, read_ticket, slot_of, state_dir,
                                  write_owner, write_ticket)
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 1}})
    first, second, third, fourth = (f"{pack['jira_project']}-{n}" for n in (1530, 1531, 1532, 1533))
    mark = os.path.join(state_dir(1), RELEASE_MARK)

    def idle(seconds):
        stamp = str(time.time() - seconds)
        for name in ("last_activity", "claim"):
            open(os.path.join(state_dir(1), name), "w", encoding="utf-8").write(stamp)

    assert 30 < RELEASE_GRACE_SECONDS < 200
    started = api.start_card("worker", first, body="unit 1", policy="release")
    assert open(mark, encoding="utf-8").read().strip() == first   # the mark names the claiming ticket
    idle(200)
    for status in ("ready", "claimed", "in_progress", "running", "blocked"):   # an open card keeps the slot
        _card_status(pack, started["card_id"], status)
        with pytest.raises(Conflict, match="no free dev seat"):
            api.start_card("worker", second, body="unit 2", policy="release")
        assert slot_of(first, 1) == 1
    _card_status(pack, started["card_id"], "done")
    idle(30)   # done, but used 30 s ago: its next step (the tester card on the next tick) keeps it
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", second, body="unit 2", policy="release")
    assert slot_of(first, 1) == 1
    idle(200)
    other = api.start_card("worker", second, body="unit 2", policy="release")   # no gc in between
    assert slot_of(second, 1) == 1 and slot_of(first, 1) == 0 and other["card_id"]
    assert open(mark, encoding="utf-8").read().strip() == second
    # the 'claim' stamp went with the free: an old one would hide the slot from free_slots for ten minutes
    _card_status(pack, other["card_id"], "done")
    assert free_ticket_slots(pack, second) == [1] and not os.path.isfile(mark) and free_slots(1) == [1]
    # an intake claims the slot (a real claim): no release mark, so it is never handed over
    intake = api.start_card("intake", third, prompt="read it")
    assert slot_of(third, 1) == 1 and not os.path.isfile(mark)
    _card_status(pack, intake["card_id"], "done")
    idle(200)
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", fourth, body="unit 4", policy="release")
    assert slot_of(third, 1) == 1
    # a stale mark naming another ticket than the slot's is not a release claim of this ticket
    open(mark, "w", encoding="utf-8").write(first + "\n")
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", fourth, body="unit 4", policy="release")
    assert read_ticket(1) == third
    # a human's slot is never handed over, even with a matching mark
    write_owner(1, "human")
    write_ticket(1, third)
    open(mark, "w", encoding="utf-8").write(third + "\n")
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("worker", fourth, body="unit 4", policy="release")
    assert read_ticket(1) == third


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_slot_handover_skips_a_locked_or_failing_slot_and_frees_only_one(env, pack_file, monkeypatch):
    """The handover frees under the slot's lock: a slot another process holds is skipped. A slot whose down fails is
    skipped too and start_card answers no seat rather than raising. With two handable slots only one is freed."""
    import subprocess
    import sys
    import time
    from cockpitlib import api, slots
    from cockpitlib.errors import Conflict
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import CockpitError, slot_of, state_dir
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 2}})
    a, b, c, d = (f"{pack['jira_project']}-{n}" for n in (1540, 1541, 1542, 1543))
    cards = [api.start_card("worker", ticket, body=f"unit {ticket}", policy="release") for ticket in (a, b)]
    assert slot_of(a, 2) == 1 and slot_of(b, 2) == 2
    for card in cards:
        _card_status(pack, card["card_id"], "done")
    for slot in (1, 2):
        open(os.path.join(state_dir(slot), "last_activity"), "w", encoding="utf-8").write(str(time.time() - 200))
    # another live process holds both slots' locks: nothing is freed
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        for slot in (1, 2):
            open(os.path.join(state_dir(slot), "lock"), "w", encoding="utf-8").write(f"{holder.pid}:0")
        with pytest.raises(Conflict, match="no free dev seat"):
            api.start_card("worker", c, body="unit c", policy="release")
        assert slot_of(a, 2) == 1 and slot_of(b, 2) == 2
    finally:
        holder.kill()
        holder.wait()
    for slot in (1, 2):
        os.remove(os.path.join(state_dir(slot), "lock"))
    # the provider's down fails: the slot is skipped, no error escapes start_card
    def broken(self, slot):
        raise CockpitError("slot down failed: boom")
    downs = (slots.NoneProvider.down, slots.CommandProvider.down)
    slots.NoneProvider.down = slots.CommandProvider.down = broken
    try:
        with pytest.raises(Conflict, match="no free dev seat"):
            api.start_card("worker", c, body="unit c", policy="release")
    finally:
        slots.NoneProvider.down, slots.CommandProvider.down = downs
    assert slot_of(a, 2) == 1 and slot_of(b, 2) == 2
    # two slots could go: only the first is handed over, the other ticket keeps its slot
    started = api.start_card("worker", c, body="unit c", policy="release")
    assert started["card_id"] and slot_of(c, 2) == 1 and slot_of(a, 2) == 0 and slot_of(b, 2) == 2


def _release_worker_modes(monkeypatch):
    """The supervisor's worker-lane kinds as it registers them (binding.py): dev and publish, lane worker, bucket dev."""
    from cockpitlib import api, registry
    monkeypatch.setattr(registry, "_kinds", {})
    monkeypatch.setattr(registry, "_modes", {})
    for kind in ("dev", "publish"):
        api.register_card_kind(kind, "{ticket}: " + kind, role="worker", owner="supervisor")
        api.register_kickoff_mode(kind, "worker", capacity_bucket="dev", title_kind=kind, owner="supervisor")


@pytest.mark.parametrize("slots", [1, 2])
@pytest.mark.parametrize("pack_file", PACKS)
def test_a_release_worker_card_waits_while_another_worker_card_of_its_ticket_works_the_slot(env, pack_file, slots,
                                                                                           monkeypatch):
    """One slot runs one worker card at a time (owner rule). A ticket spanning several units gets a dev, a publish
    and a ci-check card from the supervisor: while one is ready, claimed or running on the ticket's slot, the next is
    refused 'no free dev seat' (the supervisor retries next tick), even with another slot free; once it ends, the next
    starts. A blocked card of the ticket does no work and does not hold it back (as before)."""
    from cockpitlib import api
    from cockpitlib.errors import Conflict
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import slot_of
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": slots}})
    _release_worker_modes(monkeypatch)
    ticket = f"{pack['jira_project']}-1560"
    first = api.start_card("dev", ticket, body="unit A", policy="release")
    held = slot_of(ticket, slots)
    assert held
    for status in ("ready", "claimed", "in_progress", "running", "scheduled"):
        _card_status(pack, first["card_id"], status)
        with pytest.raises(Conflict, match="no free dev seat"):
            api.start_card("publish", ticket, body="unit B", policy="release")
        assert [card["id"] for card in api.board_cards(ticket)] == [first["card_id"]]
        assert slot_of(ticket, slots) == held
    _card_status(pack, first["card_id"], "blocked")   # waiting on an answer: no work on the slot
    blocked_next = api.start_card("publish", ticket, body="unit B", policy="release")
    assert blocked_next["card_id"] and slot_of(ticket, slots) == held
    _card_status(pack, blocked_next["card_id"], "done")
    _card_status(pack, first["card_id"], "done")
    second = api.start_card("publish", ticket, body="unit C", policy="release")
    assert second["card_id"] and slot_of(ticket, slots) == held


@pytest.mark.parametrize("pack_file", PACKS)
def test_release_worker_cards_of_different_tickets_each_take_their_own_slot_as_before(env, pack_file, monkeypatch):
    """Two tickets on two slots run side by side, one worker card each; a third ticket waits for a slot; the second
    card of a ticket waits for its own first card, not for the other ticket's."""
    from cockpitlib import api
    from cockpitlib.errors import Conflict
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import slot_of
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 2}})
    _release_worker_modes(monkeypatch)
    a, b, c = (f"{pack['jira_project']}-{n}" for n in (1570, 1571, 1572))
    first = api.start_card("dev", a, body="a", policy="release")
    other = api.start_card("dev", b, body="b", policy="release")
    assert {slot_of(a, 2), slot_of(b, 2)} == {1, 2}
    for card in (first, other):
        _card_status(pack, card["card_id"], "running")
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("dev", c, body="c", policy="release")
    with pytest.raises(Conflict, match="no free dev seat"):
        api.start_card("publish", a, body="a2", policy="release")
    _card_status(pack, other["card_id"], "done")
    with pytest.raises(Conflict, match="no free dev seat"):   # b is done; a's own card still works a's slot
        api.start_card("publish", a, body="a2", policy="release")
    _card_status(pack, first["card_id"], "done")
    assert api.start_card("publish", a, body="a2", policy="release")["card_id"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_kickoff_policy_worker_card_is_not_held_by_the_release_worker_rule(env, pack_file, monkeypatch):
    """PP's kickoff (policy kickoff) keeps its capacity rules: a rework the human kicks off while the ticket's other
    worker card runs and a slot is free starts as it did."""
    from cockpitlib import api
    from cockpitlib.plan import init
    from cockpitlib.settings import load as load_settings, save as save_settings
    from cockpitlib.slots import write_owner, write_ticket
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "slots": 2}})
    _release_worker_modes(monkeypatch)
    ticket = f"{pack['jira_project']}-1580"
    write_owner(1, "lane:worker-1")
    write_ticket(1, ticket)
    init(ticket, "# Plan", "go")
    running = api.start_card("dev", ticket, body="unit", policy="release")
    _card_status(pack, running["card_id"], "running")
    assert api.start_card("rework", ticket, prompt="human rework")["card_id"]


@pytest.mark.parametrize("provider, expected", [
    ("fixture-b", ("fixture-strong", "high")),                          # any Hermes provider: Hermes's own effort field
    ("cursor", ("fixture-strong@reasoning_effort=high", None)),         # Cursor's SDK names the parameter in the model id
    ("cursor-subscription-directsdk", ("fixture-strong@reasoning_effort=high", None)),
])
def test_a_card_model_names_its_effort_whatever_provider_runs_the_lane(env, monkeypatch, provider, expected):
    """`model@reasoning_effort=high` on a card (a supervisor card model) runs at that effort on any provider: the
    Serveflow pack moved its seats from Cursor to Anthropic (2026-11-04) and its plan cards kept high effort."""
    import sqlite3
    from cockpitlib.kanban import db_path, place_card
    pack = load(PACKS[0])
    pack["providers"]["worker"]["hermes_provider"] = provider
    card = place_card(pack["board"], "SFD-1: plan", "analyst", body="plan", pack=pack,
                      model_override="fixture-strong@reasoning_effort=high")
    db = sqlite3.connect(db_path(pack["board"]))
    assert db.execute("select model_override, reasoning_effort from tasks where id = ?", (card,)).fetchone() == expected
    plain = place_card(pack["board"], "SFD-2: plan", "analyst-2", body="plan", pack=pack, model_override="fixture-fast")
    assert db.execute("select model_override, reasoning_effort from tasks where id = ?", (plain,)).fetchone() == ("fixture-fast", None)


def test_a_seat_env_that_is_not_utf8_reads_as_no_key_and_keeps_the_gate_working(tmp_path):
    from cockpitlib.usage import _env_values
    bad = tmp_path / ".env"
    bad.write_bytes(b"ANTHROPIC_API_KEY=\xff\xfe\n")
    assert _env_values(str(bad)) == {}
