"""Reference foundations: resume, lend, warm, gate, standup window, authenticator seed."""
import datetime
import json
import os
import time

import pytest

from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from cockpitlib.lend import approve, ask, deny, inbox_rows, note_block, take_back
from cockpitlib.resume import hook_installed, progress_note, unfinished
from cockpitlib.slots import data_ready, mark_ready, slot_ready, warm_slot
from cockpitlib.window import window_start


def test_resume_note_drops_tool_output_and_finished_runs(monkeypatch, env):
    assert unfinished([
        {"ended": True, "outcome": "crashed"},
        {"ended": True, "outcome": "done"},
        {"ended": False, "outcome": "crashed"},
    ]) == []
    assert unfinished([{"ended": True, "outcome": "crashed"}])
    note = progress_note([
        {"output": "secret page"},
        {"text": "read the plan"},
        {"command": "gate", "exit": 1},
        {"command": "status", "exit": 0},
        "nope",
    ])
    assert "secret" not in note
    assert "read the plan" in note
    assert "gate exit 1" in note
    assert "status exit" not in note
    assert progress_note([{"text": "hello world"}], max_chars=5).endswith("…")
    assert progress_note([{"text": "word " * 80}]).endswith("…")
    assert hook_installed()
    import io
    import sys
    monkeypatch.setattr(sys, "stdin", io.StringIO("{"))
    assert main(["resume-context"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"events":[{"text":"kept"}]}'))
    assert main(["resume-context"]) == 0
    from cockpitlib.doctor import run as doctor_run
    from cockpitlib.pack import load
    monkeypatch.setattr("cockpitlib.resume.hook_installed", lambda: False)
    assert "resume hook missing" in doctor_run(load(os.environ["COCKPIT_PACK"]))


def test_window_starts_on_the_last_working_day():
    zone = datetime.timezone(datetime.timedelta(hours=2))
    monday = datetime.datetime(2026, 10, 19, 9, 0, tzinfo=zone)
    start = window_start(monday, hour=11)
    assert start.weekday() == 4
    assert start.hour == 11
    friday = datetime.datetime(2026, 10, 16, 12, 0, tzinfo=zone)
    assert window_start(friday, hour=11).day == 16


def test_slot_warm_holds_the_lock_and_stores_must_be_present(env):
    assert warm_slot(1, "TASK-100", "lane:worker-1") == "warming"
    assert warm_slot(1, "TASK-100", "lane:worker-1") == "warming"
    assert slot_ready(1) == 2
    mark_ready(1, "ready")
    assert slot_ready(1) == 0
    mark_ready(1, "failed")
    assert slot_ready(1) == 1
    assert data_ready({}) == "ready"
    assert data_ready({"stores": [{"name": "db", "present": False}]}).startswith("not ready")
    assert data_ready({"stores": [{"name": "db", "present": True}]}) == "ready"
    assert slot_ready(9) == 0
    assert warm_slot(2, "TASK-200", "lane:worker-1") == "warming"
    lock = os.path.join(os.environ["COCKPIT_VOLUMES"], "slot-2", "lock")
    os.utime(lock, (time.time() - 4000, time.time() - 4000))
    assert warm_slot(2, "TASK-200", "lane:worker-1") == "warming"


def test_gate_refuses_a_second_run_and_hides_known_failures(env, monkeypatch):
    from cockpitlib.gates import run_gates
    from cockpitlib.paths import watch_dir
    pack = {"repos": {"repos": [{"name": "api", "gates": ["printf 'Tests.Unit.Known\\n'; exit 1"]}]}}
    os.makedirs(watch_dir(), exist_ok=True)
    open(os.path.join(watch_dir(), "gate-baseline.txt"), "w", encoding="utf-8").write("Tests.Unit.Known\n")
    code, lines = run_gates(pack, "api")
    assert code == 0
    assert "known" in lines[0]
    import subprocess
    holder = subprocess.Popen(["sleep", "30"])
    lock = os.path.join(watch_dir(), "gate.lock")
    open(lock, "w", encoding="utf-8").write(f"{holder.pid}\n")
    assert run_gates(pack, "api")[0] == 1
    holder.kill()
    holder.wait()
    open(lock, "w", encoding="utf-8").write("nope\n")
    assert run_gates(pack, "api")[0] == 0
    open(lock, "w", encoding="utf-8").write("0\n")
    assert run_gates(pack, "api")[0] == 0
    from cockpitlib import gates as gate_mod
    monkeypatch.setattr(gate_mod.os, "kill", lambda *_a, **_k: (_ for _ in ()).throw(OSError("gone")))
    assert gate_mod._alive(5) is False
    monkeypatch.setattr("cockpitlib.gates.os.kill", lambda *_a, **_k: (_ for _ in ()).throw(OSError("gone")))
    open(lock, "w", encoding="utf-8").write(f"{os.getpid()}\n")
    assert run_gates(pack, "missing")[0] == 2


def test_privileged_lend_and_authenticator_seed(env, monkeypatch):
    from tests.test_vault import seal_ephemeral
    from cockpitlib.ops import vault_put
    from cockpitlib.pack import load
    from cockpitlib.vault import _items, login_metadata
    with pytest.raises(CockpitError, match="not sealed"):
        approve("card-1", "tester-1")
    seal_ephemeral(monkeypatch, str(env["home"]))
    pack = load(os.environ["COCKPIT_PACK"])
    assert ask("nope") is None
    assert note_block("nope") == ""
    text = "PRIVILEGED LOGIN NEEDED · staging · open users, then undo · the row needs it"
    assert note_block(text, "card-1") == "asked"
    assert inbox_rows()[0]["options"] == ["Approve this step", "Deny"]
    with pytest.raises(CockpitError, match="no privileged"):
        approve("card-1", "tester-1")
    vault_put(pack, "https://app.acme.test", "admin@acme.test", "s3cret", otp="SEED")
    from cockpitlib.vault import store_login
    assert store_login("https://app.acme.test", "root@acme.test", "s3cret", privileged=True) == "vault stored"
    assert login_metadata()[-1]["two_factor"] is True
    assert "SEED" not in json.dumps(login_metadata())
    from cockpitlib import vault as vault_mod
    real_items = vault_mod._items
    monkeypatch.setattr(vault_mod, "_items", lambda: (_ for _ in ()).throw(CockpitError("unreadable")))
    assert vault_mod._previous("https://app.acme.test", "admin@acme.test") is None
    monkeypatch.setattr(vault_mod, "_items", real_items)
    assert store_login("https://app.acme.test", "admin@acme.test", "") == "vault stored"
    vault_put(pack, "https://app.acme.test", "admin@acme.test", "next")
    assert _items()[-1]["otp"] == "SEED" or any(item.get("otp") == "SEED" for item in _items())
    assert approve("card-1", "tester-1") == "lent"
    assert inbox_rows() == []
    assert any(item.get("lent") == "card-1" for item in _items())
    returned = take_back(status_of=lambda _card: ("ready", 0))
    assert returned == []
    assert take_back(now=10**12, status_of=lambda _card: ("ready", 0))
    assert approve("card-1", "tester-1") == "lent"
    assert take_back(status_of=lambda _card: ("blocked", 10**12))
    open(os.path.join(os.environ["COCKPIT_WORKSPACE"], "hermes", "watch", "blocks.json"), "w", encoding="utf-8").write("{")
    assert inbox_rows() == []
    open(os.path.join(os.environ["COCKPIT_WORKSPACE"], "hermes", "watch", "blocks.json"), "w", encoding="utf-8").write("{}")
    assert inbox_rows() == []
    assert deny("card-1") == "denied"
