# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""While the pack's agent credentials are locked: one Inbox row with Unlock, no row for a watcher that failed for that,
no automatic publish, and doctor says so. The press runs the pack's unlock as the human. Over both fixture packs."""

import os

import pytest

from cockpitlib import agent_credentials, doctor, gate, health, housekeeping
from cockpitlib.errors import CockpitError
from cockpitlib.inbox import rows as plugin_rows
from cockpitlib.pack import load
from cockpitlib.paths import watch_dir
from tests.support.agent_credentials import Switch, copied, program
from tests.support.both_packs import PACKS, _client


@pytest.fixture(params=PACKS)
def machine(env, request, tmp_path, monkeypatch):
    switch = Switch(tmp_path / "machine")
    path = copied(request.param, tmp_path, switch.block())
    monkeypatch.setenv("COCKPIT_PACK", path)
    return switch, load(path)


def cockpit_rows(pack) -> list:
    return [row for row in plugin_rows(pack) if row["plugin"] == "cockpit"]


def locked_watcher(name: str) -> None:
    health.save(
        watch_dir(),
        name,
        {"ok": False, "output": "gh api user: secrets_locked: run the unlock", "summary": "forge", "fails": 3},
    )


def test_it_is_one_row_with_unlock_however_often_it_is_seen_and_whatever_watcher_failed(machine):
    switch, pack = machine
    for name in ("pr-watch", "ci-watch"):
        locked_watcher(name)
    health.save(watch_dir(), "export", {"ok": False, "output": "the disk is full", "summary": "disk"})
    assert [step[0] for step in agent_credentials.steps(pack)] == ["agent-credentials"]
    for _ in range(3):
        assert agent_credentials.step(pack) == "locked"
    row = cockpit_rows(pack)
    assert [item["id"] for item in row] == ["secrets_locked"]
    assert [action["label"] for action in row[0]["detail"]["actions"]] == ["Unlock"]
    assert [item["name"] for item in health.watcher_rows(pack, watch_dir())] == ["export"], "another failure stays"
    page = _client().get("/needs-you").json()
    assert [item["id"] for item in page["plugins"] if item["plugin"] == "cockpit"] == ["secrets_locked"]
    assert not {"pr-watch", "ci-watch"} & {item["name"] for item in page["rows"]}


def test_the_row_goes_by_housekeeping_or_by_reading_the_page_once_unlocked(machine):
    switch, pack = machine
    agent_credentials.step(pack)
    switch.unlock()
    assert agent_credentials.step(pack) == "unlocked" and cockpit_rows(pack) == []
    switch.lock()
    agent_credentials.step(pack)
    assert _client().get("/needs-you").status_code == 200 and len(cockpit_rows(pack)) == 1
    switch.unlock()
    page = _client().get("/needs-you").json()
    assert [item["id"] for item in page["plugins"] if item["plugin"] == "cockpit"] == []


def test_the_press_runs_the_unlock_outside_a_lane_and_the_row_stays_until_it_is_done(machine, monkeypatch):
    switch, pack = machine
    agent_credentials.step(pack)
    pressed = _client().post("/plugin-act", json={"plugin": "cockpit", "id": "secrets_locked", "index": 0}).json()
    assert pressed["ok"] and pressed["out"] == "unlock started: approve it"
    assert open(switch.log, encoding="utf-8").read() == "lane=none\n"
    assert cockpit_rows(pack)[0]["detail"]["said"] == "unlock started: approve it"
    agent_credentials.step(pack)
    assert cockpit_rows(pack)[0]["detail"]["said"] == "unlock started: approve it", "the step keeps what the press said"
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert agent_credentials.unlock(pack) == "unlock started: approve it"
    assert open(switch.log, encoding="utf-8").read().splitlines() == ["lane=none", "lane=none"]


def test_a_lane_cannot_press_it(machine, monkeypatch):
    switch, pack = machine
    agent_credentials.step(pack)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.delenv("COCKPIT_HUMAN", raising=False)
    assert (
        _client().post("/plugin-act", json={"plugin": "cockpit", "id": "secrets_locked", "index": 0}).status_code == 400
    )
    assert not os.path.exists(switch.log)


@pytest.mark.parametrize(
    "body, said",
    [
        ('echo "no prompt available" >&2; exit 1', "unlock: no prompt available"),
        ("exit 7", "unlock: exit 7"),
        ("sleep 5", "did not return"),
    ],
)
def test_an_unlock_that_fails_or_never_returns_is_refused_on_the_row(env, tmp_path, monkeypatch, body, said):
    monkeypatch.setattr(agent_credentials, "UNLOCK_SECONDS", 1)
    switch = Switch(tmp_path / "machine")
    block = switch.block(unlock=[program(tmp_path, "unlock-broken", body)])
    monkeypatch.setenv("COCKPIT_PACK", copied(PACKS[0], tmp_path, block))
    pack = load(os.environ["COCKPIT_PACK"])
    with pytest.raises(CockpitError, match=said):
        agent_credentials.unlock(pack)
    agent_credentials.step(pack)
    pressed = _client().post("/plugin-act", json={"plugin": "cockpit", "id": "secrets_locked", "index": 0}).json()
    assert not pressed["ok"] and said in pressed["out"]
    assert len(cockpit_rows(pack)) == 1


def test_an_unlock_that_says_nothing_still_answers_and_a_pack_without_one_has_no_button(env, tmp_path, monkeypatch):
    block = {"unlock": [program(tmp_path, "quiet", "exit 0")]}
    assert agent_credentials.unlock({"agent_credentials": block}) == "unlock started"
    assert agent_credentials.inbox_row({"agent_credentials": {"status": ["x"]}})["detail"]["actions"] == []


def test_nothing_publishes_by_itself_while_locked(machine, monkeypatch):
    switch, pack = machine
    pack["outbox"] = {"auto": [{"scope": "release", "types": ["push-branch"]}]}
    assert agent_credentials.auto_rules(pack) == []
    monkeypatch.setattr(gate, "all_intents", lambda: pytest.fail("the outbox was walked while locked"))
    assert gate.auto_publish(pack) == "0"
    switch.unlock()
    assert agent_credentials.auto_rules(pack) == pack["outbox"]["auto"]


def test_housekeeping_runs_the_step_first_and_its_report_does_not_read_as_a_locked_failure(machine, monkeypatch):
    switch, pack = machine
    monkeypatch.setattr(housekeeping, "STEPS", ())
    report = housekeeping.run(pack)
    assert report == "agent-credentials: locked" and agent_credentials.MARKER not in report
    assert len(cockpit_rows(pack)) == 1


def test_doctor_says_locked_and_says_when_the_status_cannot_be_read(machine, tmp_path):
    switch, pack = machine
    assert ("credentials.locked", "the agent credentials are locked (secrets_locked)") in doctor._forge_problems(
        False, pack
    )
    found = {item["id"]: item for item in doctor.findings(pack)}
    assert found["credentials.locked"]["severity"] == "warning"
    switch.unlock()
    assert doctor._forge_problems(False, pack) == []
    for broken in ([program(tmp_path, "odd", "exit 1")], [str(tmp_path / "absent")]):
        pack["agent_credentials"]["status"] = broken
        assert "neither 0 (usable) nor 3 (locked)" in doctor._forge_problems(False, pack)[0][1]
        assert not agent_credentials.locked(pack)


def test_without_the_forge_command_line_doctor_still_says_locked(machine, monkeypatch):
    switch, pack = machine
    monkeypatch.setenv("PATH", "")
    assert [check for check, _line in doctor._forge_problems(True, pack)] == ["credentials.locked", "forge.cli-missing"]
