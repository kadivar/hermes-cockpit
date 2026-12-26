# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The terminal backend a seat runs in, with Hermes's two base classes stood in: which pack a seat is of, where a session
starts, and the command put in front of everything it runs."""

import importlib
import os
import sys
import types

import pytest

from cockpitlib import barrier, paths
from cockpitlib.errors import CockpitError


@pytest.fixture
def backend(env, monkeypatch):
    class Sandbox:
        def open(self, **kwargs):
            return (self, kwargs)

    provider = types.SimpleNamespace(HostSandbox=Sandbox, TerminalEnvironmentProvider=object)
    config = types.SimpleNamespace(get_hermes_home=lambda: env["home"] / "profiles" / "worker-1_acme")
    for name, module in (("agent", types.ModuleType("agent")), ("agent.terminal_env_provider", provider)):
        monkeypatch.setitem(sys.modules, name, module)
    for name, module in (("hermes_cli", types.ModuleType("hermes_cli")), ("hermes_cli.config", config)):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delitem(sys.modules, "cockpitlib.barrier_backend", raising=False)
    made = importlib.import_module("cockpitlib.barrier_backend")
    yield made
    sys.modules.pop("cockpitlib.barrier_backend", None)


def _named(env, pack: str) -> str:
    seat = env["home"] / "profiles" / "worker-1_acme"
    seat.mkdir(parents=True, exist_ok=True)
    (seat / ".env").write_text(f"COCKPIT_PACK_NAME={pack}\n", encoding="utf-8")
    return str(seat)


def test_a_session_runs_inside_the_barrier_of_the_seats_pack(backend, two_packs, env, monkeypatch):
    seat = _named(env, "bravo")
    asked = []
    monkeypatch.setattr(barrier, "command", lambda *args, **kwargs: asked.append((args, kwargs)) or ["bwrap", "--"])
    provider = backend.Barrier()
    assert provider.name == "cockpit_barrier" and not provider.is_remote and not provider.is_container
    sandbox, opened = provider.create_environment(cwd="/root/nowhere", timeout=30)
    assert sandbox.pack == "bravo" and opened["scratch"] == sandbox.scratch and os.path.isdir(sandbox.scratch)
    assert opened["cwd"] != "/root/nowhere" and sandbox.accept_cwd(opened["cwd"])
    assert sandbox.prefix(types.SimpleNamespace(cwd=opened["cwd"])) == ("bwrap", "--")
    assert asked == [(("bravo", seat), {"keep": [sandbox.scratch], "cwd": opened["cwd"]})]


def test_a_session_starts_where_it_was_asked_when_the_lane_can_enter_it(backend, two_packs, env, monkeypatch):
    _named(env, "acme")
    monkeypatch.setattr(barrier, "visible", lambda pack, folder, keep=(): "hidden" not in folder)
    sandbox = backend.Sandbox("acme", str(env["home"]))
    assert backend.start_folder(sandbox, paths.workspace("acme")) == paths.workspace("acme")
    monkeypatch.chdir(env["workspace"])
    assert backend.start_folder(sandbox, "/no/such/folder") == os.getcwd()
    monkeypatch.setattr(barrier, "visible", lambda pack, folder, keep=(): False)
    assert backend.start_folder(sandbox, "") == sandbox.scratch


def test_commands_start_in_the_workers_own_folder_unless_told_otherwise(backend, env, monkeypatch):
    monkeypatch.chdir(env["workspace"])
    assert backend.Barrier().default_cwd == os.getcwd()


def test_the_seats_own_file_says_its_pack_and_a_seat_naming_none_runs_nothing(backend, env, monkeypatch):
    monkeypatch.delenv(paths.PACK_ENV, raising=False)
    with pytest.raises(CockpitError, match="names no pack"):
        backend.seat_pack(str(env["home"]))
    seat = _named(env, "acme")
    monkeypatch.setenv(paths.PACK_ENV, "bravo")  # as another seat's process may have left it
    assert backend.seat_pack(seat) == "acme"


def test_availability_is_the_barriers(backend, monkeypatch):
    monkeypatch.setattr(barrier, "unavailable", lambda: "no bubblewrap")
    assert not backend.Barrier().is_available()
    monkeypatch.setattr(barrier, "unavailable", lambda: "")
    assert backend.Barrier().is_available()


def test_a_background_command_is_refused_because_it_would_end_with_the_call(backend, two_packs, env):
    sandbox, _opened = backend.Barrier().create_environment(cwd=_named(env, "acme"), timeout=30)
    assert sandbox.supports_background is False and "no background command" in sandbox.background_refusal
