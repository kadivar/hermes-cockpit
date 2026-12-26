# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`hooks/barred.py`, which a seat's browser, browser scripts and MCP servers are started through, and what Hermes is
asked before a second pack is bound."""

import os
import subprocess
import types

import pytest

from cockpitlib import barrier, barrier_seat, connector
from cockpitlib.errors import CockpitError


@pytest.fixture
def started(two_packs, monkeypatch):
    """What would replace this process."""
    seen = []
    monkeypatch.setattr(barrier, "command", lambda pack, seat_home="", keep=(): ["bwrap", pack, seat_home, "--"])
    monkeypatch.setattr(barrier_seat.os, "execv", lambda program, argv: seen.append(argv))
    return seen


def test_a_program_runs_behind_the_barrier_of_its_pack(started):
    barrier_seat.run(["acme", "/seat", "node", "server.js"])
    assert started == [["bwrap", "acme", "/seat", "--", "node", "server.js"]]


@pytest.mark.parametrize("configured, program", [("/opt/chrome", "/opt/chrome"), ("", "/hermes/chrome")])
def test_the_browser_is_the_configured_one_or_hermess_own(started, monkeypatch, configured, program):
    for name in ("DISPLAY", "XAUTHORITY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(barrier_seat, "chromium", lambda: "/hermes/chrome")
    barrier_seat.run(["acme", "/seat", "--browser", configured, "--headless"])
    argv = started[0]
    assert argv[argv.index("--") + 1 :] == [program, "--headless"]
    moved = {argv[i + 1]: argv[i + 2] for i, word in enumerate(argv) if word == "--setenv"}
    assert set(moved) == {"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"}
    assert all(os.path.isdir(folder) and "acme" in folder for folder in moved.values())


def test_a_browser_with_a_window_is_shown_and_nothing_else_is_given_the_screen(started, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":7")
    monkeypatch.delenv("XAUTHORITY", raising=False)
    barrier_seat.run(["acme", "/seat", "--browser", "/opt/chrome"])
    barrier_seat.run(["acme", "/seat", "node"])
    browser, program = started
    assert browser[browser.index("DISPLAY") - 1 : browser.index("DISPLAY") + 2] == ["--setenv", "DISPLAY", ":7"]
    assert "DISPLAY" not in program


def test_without_a_program_nothing_starts(started):
    with pytest.raises(CockpitError, match="usage"):
        barrier_seat.run(["acme", "/seat"])
    assert not started


def _answers(monkeypatch, code: int = 0, out: str = "", err: str = ""):
    asked = []
    monkeypatch.setattr(connector, "runtime", lambda: ("/python", "/hermes"))
    monkeypatch.setattr(
        barrier_seat.subprocess,
        "run",
        lambda argv, **kw: asked.append(argv) or types.SimpleNamespace(returncode=code, stdout=out, stderr=err),
    )
    return asked


def test_hermess_chromium_is_asked_of_the_hermes_that_loaded_cockpit(monkeypatch):
    asked = _answers(monkeypatch, out="note\n/hermes/chrome\n")
    assert barrier_seat.chromium() == "/hermes/chrome" and asked[0][0] == "/python" and asked[0][-1] == "/hermes"
    _answers(monkeypatch, err="no browser here")
    with pytest.raises(CockpitError, match="no browser here"):
        barrier_seat.chromium()


def test_a_hermes_without_the_host_sandbox_cannot_hold_a_second_pack(monkeypatch):
    _answers(monkeypatch)
    monkeypatch.setattr(barrier, "unavailable", lambda: "")
    assert barrier_seat.blockers() == []
    _answers(monkeypatch, code=1)
    assert "hermes update" in barrier_seat.hermes_unable()
    monkeypatch.setattr(
        barrier_seat.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1))
    )
    assert "could not be asked" in barrier_seat.hermes_unable()
