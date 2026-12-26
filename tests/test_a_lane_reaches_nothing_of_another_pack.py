# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The command hook as Hermes runs it for a lane beside another pack, in a process of its own with nothing but the
seat's home to tell it who calls: every way out of the pack is refused, in both directions."""

import json
import os
import subprocess
import sys

import pytest

from cockpitlib import paths, seat_names
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load
from tests.support.two_packs import bar

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ("acme", "bravo")
BOTH = [NAMES, NAMES[::-1]]


@pytest.fixture
def two_packs(two_packs):
    """The two packs with their barriers on."""
    bar()
    return two_packs


@pytest.fixture
def seats(two_packs):
    """A worker seat of each pack, rendered for the barrier: {pack: {home, board, workspace}}."""
    seat_names.set_form(True)
    found = {}
    for name in NAMES:
        with paths.use_pack(name):
            board = load(paths.pack_path())["board"]
            home = profile_dir("worker-1")
        os.makedirs(home, exist_ok=True)
        _say(home, ".env", f"COCKPIT_LANE=worker-1\nCOCKPIT_PACK_NAME={name}\n")
        _say(home, "config.yaml", "terminal:\n  backend: cockpit_barrier\n")
        found[name] = {"home": home, "board": board, "workspace": two_packs[name]["workspace"]}
    return found


def _say(folder: str, name: str, text: str) -> None:
    with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
        handle.write(text)


def _hook(seat: dict, tool: str, tool_input: dict, loaded: bool = True) -> int:
    child = {key: value for key, value in os.environ.items() if not key.startswith(("COCKPIT_LANE", "COCKPIT_PACK"))}
    done = subprocess.run(
        [sys.executable, os.path.join(ROOT, "hooks", "egress.py")],
        input=json.dumps({"tool_name": tool, "tool_input": tool_input}), capture_output=True, text=True,
        timeout=60, check=False,
        # the hook's parent is the Hermes that loaded cockpit's plugin, which says so this way
        env={**child, "HERMES_HOME": seat["home"], "COCKPIT_APPROVAL_GATE": str(os.getpid()) if loaded else ""},
    )  # fmt: skip
    return done.returncode


@pytest.mark.parametrize("own, other", BOTH)
def test_the_ways_out_of_a_pack_are_shut(seats, own, other):
    theirs = seats[other]
    ways = {
        "code outside the barrier": ("execute_code", {"code": "print(1)"}),
        "a tool nobody listed": ("image_generate", {"prompt": "a boat"}),
        "a file address for a web tool": ("web_extract", {"urls": [f"file://{theirs['workspace']}/secret.txt"]}),
        "a write into the other pack": ("write_file", {"path": f"{theirs['workspace']}/x", "content": "x"}),
        "the other pack's board": ("kanban_show", {"task_id": "t_1", "board": theirs["board"]}),
    }
    for way, (tool, asked) in ways.items():
        assert _hook(seats[own], tool, asked) == 2, way


@pytest.mark.parametrize("own, other", BOTH)
def test_a_command_is_let_through_to_run_inside_the_barrier(seats, own, other):
    assert _hook(seats[own], "terminal", {"command": "ls"}) == 0
    _say(seats[own]["home"], "config.yaml", "terminal:\n  backend: local\n")  # a seat set up before the second pack
    assert _hook(seats[own], "terminal", {"command": "ls"}) == 2


def test_no_call_of_a_lane_is_let_through_where_the_plugin_is_not_loaded(seats):
    assert _hook(seats["acme"], "terminal", {"command": "ls"}, loaded=False) == 2
