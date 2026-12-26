# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hermes runs every profile in one process and gives neither it nor its command hook a seat's .env: a call is judged as
its seat's because the seat's own home says which seat it is."""

import json
import os
import subprocess
import sys

import pytest

from cockpitlib import caller, paths
from cockpitlib.egress import check_tool, explained
from cockpitlib.pack import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _seat(env, lane: str, pack: str = "") -> str:
    home = env["home"] / "profiles" / lane
    home.mkdir(parents=True, exist_ok=True)
    lines = [f"COCKPIT_LANE={lane}"] + ([f"COCKPIT_PACK_NAME={pack}"] if pack else [])
    (home / ".env").write_text("\n".join([*lines, "SECRET_KEY=not-read", ""]), encoding="utf-8")
    return str(home)


def test_the_home_of_the_call_says_the_seat_over_an_inherited_name(env, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", _seat(env, "worker-1", "acme"))
    monkeypatch.setenv("COCKPIT_LANE", "reviewer")  # as a process another seat started may carry it
    assert caller.seat() == {"COCKPIT_LANE": "worker-1", "COCKPIT_PACK_NAME": "acme"}
    assert (caller.lane(), caller.pack()) == ("worker-1", "acme")


def test_a_home_that_is_no_seats_says_nothing(env, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(env["home"]))
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    assert caller.seat() == {} and caller.lane() == ""
    monkeypatch.delenv("HERMES_HOME")
    assert caller.seat() == {}


def test_the_command_hook_judges_a_seats_call_with_no_lane_in_its_environment(env):
    child = {**os.environ, "HERMES_HOME": _seat(env, "worker-1")}
    child.pop("COCKPIT_LANE", None)

    def hook(home: str) -> tuple:
        payload = {"tool_name": "write_file", "tool_input": {"path": "/etc/hosts", "content": "x"}}
        done = subprocess.run(
            [sys.executable, os.path.join(ROOT, "hooks", "egress.py")],
            input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False,
            env={**child, "HERMES_HOME": home},
        )  # fmt: skip
        return done.returncode, done.stdout

    code, said = hook(child["HERMES_HOME"])
    assert code == 2 and "checkout" in said
    assert hook(str(env["home"]))[0] == 0  # the person's own session


@pytest.mark.parametrize("pack, other", [("acme", "bravo"), ("bravo", "acme")])
def test_inside_the_plugin_the_call_is_of_its_seats_pack(two_packs, env, monkeypatch, pack, other):
    monkeypatch.setenv("HERMES_HOME", _seat(env, "worker-1", pack))
    monkeypatch.delenv(paths.PACK_ENV, raising=False)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    with paths.use_pack(other):
        theirs = load(paths.pack_path())["board"]
    with caller.pack_context():
        assert paths.pack_path() == two_packs[pack]["pack"]
        said = explained(check_tool("kanban_show", {"board": theirs}))
    assert "another pack" in said
