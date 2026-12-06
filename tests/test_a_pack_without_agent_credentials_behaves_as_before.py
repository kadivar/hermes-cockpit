# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pack without `agent_credentials`: no command is wrapped, no environment is set, nothing new runs and nothing new
is refused. Over both fixture packs."""

import pytest

from cockpitlib import agent_credentials, egress, gate, health, own_rows
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load, seat_env
from tests.support.both_packs import PACKS


@pytest.fixture(params=PACKS)
def plain(env, request, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", request.param)
    return load(request.param)


def test_a_forge_command_and_a_git_command_are_left_as_they_are(plain):
    assert agent_credentials.forge_argv(["gh", "api", "user"], plain) == ["gh", "api", "user"]
    assert agent_credentials.forge_argv(["gh", "api", "user"]) == ["gh", "api", "user"]
    assert agent_credentials.git_env(plain) is None and agent_credentials.git_env() is None
    assert not any(name.startswith("GIT_CONFIG") for kind in ("worker", "tester") for name in seat_env(plain, kind))


def test_nothing_new_is_asked_nothing_is_locked_and_no_step_is_added(plain, monkeypatch):
    monkeypatch.setattr(agent_credentials, "_command", lambda *a, **k: pytest.fail("a command ran"))
    assert not agent_credentials.locked(plain)
    assert agent_credentials.status_code(plain) is None
    assert agent_credentials.steps(plain) == ()
    agent_credentials.settle(plain)
    assert own_rows.ids("") == []
    rules = ((plain.get("outbox") or {}).get("auto")) or []
    assert agent_credentials.auto_rules(plain) == rules
    gate.auto_publish(plain)


def test_a_watcher_that_names_the_marker_keeps_its_own_row(plain, tmp_path):
    health.save(str(tmp_path), "pr-watch", {"ok": False, "output": "secrets_locked: run something"})
    assert [row["name"] for row in health.watcher_rows(plain, str(tmp_path))] == ["pr-watch"]


def test_the_lanes_are_refused_what_the_pack_lists_and_no_more(plain):
    assert egress.pack_rules()[0] == list((plain.get("egress") or {}).get("terminal_deny") or [])
    assert agent_credentials.denies(plain) == [] and agent_credentials.denies(None) == []


def test_there_is_no_unlock_and_no_vault_key_to_ask_for(plain):
    with pytest.raises(CockpitError, match="names no unlock command"):
        agent_credentials.unlock(plain)
    with pytest.raises(CockpitError, match="names no agent_credentials.vault_key"):
        agent_credentials.vault_key(plain)
