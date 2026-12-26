# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Three packs in one installation and no barrier, the default: a lane works its own pack's files, histories, cards
and board, and nothing of the barrier runs."""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest
import yaml

from cockpitlib import (
    barrier,
    barrier_pins,
    board_gate,
    cleanup,
    docker_gate,
    host_git,
    links,
    paths,
    record,
    sandbox,
    seat_names,
    slots,
)
from cockpitlib.cli import main
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load
from tests.support.two_packs import bar, bind

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ("acme", "bravo", "cargo")
PAIRS = [(own, other) for own in NAMES for other in NAMES if own != other]


def _third(entries: dict, template: str, tmp_path) -> dict:
    """A third pack beside the two: bravo's, under its own name, board, ports, workspace and repos."""
    side = tmp_path / "third"
    (side / "ws" / "homes" / "bravo").mkdir(parents=True)
    sandbox.copy_repos(template, str(side / "root"), ("ledger", "site"))
    folder = side / "ws" / "packs" / "cargo"
    shutil.copytree(os.path.dirname(entries["bravo"]["pack"]), folder)
    data = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    data["name"] = data["board"] = "cargo"
    data["slots"]["ports"] = {key: int(port) + 1000 for key, port in data["slots"]["ports"].items()}
    (folder / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return {"workspace": str(side / "ws"), "root": str(side / "root"), "pack": str(folder / "pack.yaml")}


def _say(folder: str, name: str, text: str) -> None:
    with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
        handle.write(text)


@pytest.fixture
def three(two_packs, repos_template, tmp_path):
    """{name: {workspace, home, board}} of three bound packs, each with a worker and a reviewer seat."""
    entries = {**two_packs, "cargo": _third(two_packs, str(repos_template), tmp_path)}
    bind(entries)
    seat_names.set_form(True)
    found = {}
    for name in NAMES:
        with paths.use_pack(name):
            board = load(paths.pack_path())["board"]
            homes = {lane: profile_dir(lane) for lane in ("worker-1", "reviewer")}
        for lane, home in homes.items():
            os.makedirs(home, exist_ok=True)
            _say(home, ".env", f"COCKPIT_LANE={lane}\nCOCKPIT_PACK_NAME={name}\n")
            _say(home, "config.yaml", "terminal:\n  backend: local\n")
        found[name] = {"workspace": entries[name]["workspace"], "home": homes["worker-1"], "board": board}
    return found


def _hook(seat: dict, tool: str, tool_input: dict) -> tuple:
    child = {key: value for key, value in os.environ.items() if not key.startswith(("COCKPIT_LANE", "COCKPIT_PACK"))}
    done = subprocess.run(
        [sys.executable, os.path.join(ROOT, "hooks", "egress.py")],
        input=json.dumps({"tool_name": tool, "tool_input": tool_input}), capture_output=True, text=True,
        timeout=60, check=False,
        env={**child, "HERMES_HOME": seat["home"], "COCKPIT_APPROVAL_GATE": str(os.getpid())},
    )  # fmt: skip
    return done.returncode, done.stdout + done.stderr


def test_no_pack_has_a_barrier_until_it_is_asked_for(three):
    assert paths.packs() == list(NAMES)
    assert not paths.any_barred() and not any(paths.barred(name) for name in NAMES)
    assert host_git.writes() == {} and links.territory() == {}
    assert host_git.argv(three["bravo"]["workspace"], "status")[0] == "git"


@pytest.mark.parametrize("own, other", PAIRS)
def test_a_lane_is_refused_the_files_of_another_pack(three, own, other):
    theirs = three[other]["workspace"]
    ways = [
        ("read_file", {"path": f"{theirs}/notes.md"}),
        ("write_file", {"path": f"{theirs}/notes.md", "content": "x"}),
        ("patch", {"path": f"{theirs}/notes.md", "old_string": "a", "new_string": "b"}),
        ("search_files", {"pattern": "secret", "path": theirs}),
        ("terminal", {"command": f"cat {theirs}/notes.md"}),
        ("terminal", {"command": "ls", "workdir": theirs}),
        ("read_file", {"path": f"{three[other]['home']}/memories/MEMORY.md"}),
    ]
    for tool, asked in ways:
        code, said = _hook(three[own], tool, asked)
        assert code == 2 and f"pack {other}" in said, (tool, asked, said)


@pytest.mark.parametrize("own, other", PAIRS)
def test_a_lane_is_refused_the_clones_worktrees_and_volumes_of_another_pack(three, own, other):
    with paths.use_pack(other):
        repos = load(paths.pack_path())["repos"]["repos"]
        theirs = [os.path.join(paths.root(), repos[0]["path"]), paths.wt(), paths.volumes()]
    for folder in theirs:
        for tool, asked in (
            ("read_file", {"path": f"{folder}/notes.md"}),
            ("search_files", {"pattern": "secret", "path": folder}),
            ("terminal", {"command": f"cd {folder} && git log -1"}),
            ("terminal", {"command": "ls", "workdir": folder}),
        ):
            code, said = _hook(three[own], tool, asked)
            assert code == 2 and f"pack {other}" in said, (tool, asked, said)


@pytest.mark.parametrize("own", NAMES)
def test_a_lane_keeps_every_tool_on_its_own_files(three, own):
    mine = three[own]["workspace"]
    ways = [
        ("read_file", {"path": f"{mine}/notes.md"}),
        ("search_files", {"pattern": "x", "path": mine}),
        ("terminal", {"command": f"cat {mine}/notes.md /etc/hostname https://example.test/a/b"}),
        ("terminal", {"command": "sleep 1", "background": True, "workdir": mine}),
        ("execute_code", {"code": "print(1)"}),
        ("image_generate", {"prompt": "a boat"}),
    ]
    for tool, asked in ways:
        code, said = _hook(three[own], tool, asked)
        assert code == 0, (tool, asked, said)


def test_a_search_from_a_folder_that_holds_another_pack_is_refused(three, tmp_path):
    code, said = _hook(three["acme"], "search_files", {"pattern": "secret", "path": str(tmp_path)})
    assert code == 2 and "search a folder of your own pack" in said


@pytest.mark.parametrize("own, other", PAIRS)
def test_a_lane_searches_no_history_and_gives_no_card_to_a_seat_of_another_pack(three, own, other):
    for tool, asked in (
        ("session_search", {"profile": f"reviewer_{other}"}),
        ("session_search", {"session_id": f"reviewer_{other}/x"}),
        ("kanban_create", {"title": "t", "assignee": f"reviewer_{other}"}),
        ("kanban_show", {"task_id": "t_1", "board": three[other]["board"]}),
    ):
        code, said = _hook(three[own], tool, asked)
        assert code == 2, (tool, asked, said)
    assert _hook(three[own], "session_search", {"profile": f"reviewer_{own}"})[0] == 0


def test_a_lane_starts_no_hermes_as_a_seat_of_another_pack(three):
    ways = (
        ("terminal", "command", "hermes -p {seat} chat -q hi"),
        ("terminal", "command", "cd /tmp && hermes chat --profile {seat} -q hi"),
        ("terminal", "command", "hermes --profile={seat} chat"),
        ("terminal", "command", 'hermes -p "{seat}" cron list'),
        ("terminal", "command", "echo hi | {seat} chat -Q"),
        ("terminal", "command", "X=1 ~/.local/bin/{seat} chat"),
        ("execute_code", "code", 'import subprocess\nsubprocess.run(["hermes", "-p", "{seat}", "chat"])'),
    )
    for tool, key, text in ways:
        code, said = _hook(three["acme"], tool, {key: text.format(seat="reviewer_bravo")})
        assert code == 2 and "seat of the pack bravo" in said, (text, said)
        code, said = _hook(three["acme"], tool, {key: text.format(seat="reviewer_acme")})
        assert "seat of the pack" not in said, (text, said)


@pytest.mark.parametrize(
    "command",
    ["grep -rn worker-1_bravo notes.md", "mkdir -p reviewer_bravo", "hermes -p someone_bravo --version", "echo a_b"],
)
def test_a_command_that_only_mentions_such_a_name_runs(three, command):
    assert _hook(three["acme"], "terminal", {"command": command})[0] == 0


def test_a_lane_that_names_no_pack_is_refused(three):
    _say(three["acme"]["home"], ".env", "COCKPIT_LANE=worker-1\n")
    assert _hook(three["acme"], "terminal", {"command": "ls"})[0] == 2


def test_setting_up_and_judging_calls_starts_nothing_of_the_barrier(three, monkeypatch):
    def never(*_args, **_kwargs):
        raise AssertionError("the barrier is off")

    for where, name in ((barrier, "command"), (barrier_pins, "pin"), (docker_gate, "ensure"), (board_gate, "ensure")):
        monkeypatch.setattr(where, name, never)
    from cockpitlib import setup

    for name in NAMES:
        with paths.use_pack(name):
            pack = load(paths.pack_path())
            config = yaml.safe_load(setup._config_text(pack, "worker-1", "worker"))
        assert (config.get("terminal") or {}).get("backend") != "cockpit_barrier"


def test_the_housekeeping_of_a_pack_without_a_barrier_starts_no_gate(three, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *_args, **_kwargs: pytest.fail("a gate was started"))
    for name in NAMES:
        assert docker_gate.ensure(name) == board_gate.ensure(name) == "none needed"


def test_one_pack_with_a_barrier_leaves_the_others_without(three):
    bar("bravo")
    assert [paths.barred(name) for name in NAMES] == [False, True, False]
    assert list(host_git.writes()) == ["bravo"]
    assert _hook(three["acme"], "execute_code", {"code": "print(1)"})[0] == 0
    code, said = _hook(three["bravo"], "execute_code", {"code": "print(1)"})
    assert code == 2 and "not set up to run beside another pack" in said


def test_a_seat_file_written_anew_does_not_take_the_barrier_off(three):
    bar("bravo")
    seat = three["bravo"]
    assert os.path.basename(seat["home"]) == "worker-1_bravo"
    _say(seat["home"], ".env", "COCKPIT_LANE=worker-1\nCOCKPIT_PACK_NAME=acme\n")
    assert _hook(seat, "execute_code", {"code": "print(1)"})[0] == 2


def test_the_person_turns_a_barrier_on_and_off(three, monkeypatch, capsys):
    monkeypatch.setattr(barrier, "unavailable", lambda: "")
    monkeypatch.setattr(barrier_pins, "pin", lambda *_args: [])
    assert main(["pack", "barrier", "cargo", "on"]) == 0
    assert "nothing written" in capsys.readouterr().out and not paths.any_barred()
    assert main(["pack", "barrier", "cargo", "on", "--write"]) == 0
    assert paths.barred("cargo") and not paths.barred("acme")
    assert main(["pack", "list"]) == 0
    assert "cargo (barrier on)" in capsys.readouterr().out
    assert main(["pack", "barrier", "cargo", "off", "--write"]) == 0
    assert not paths.any_barred() and paths.packs() == list(NAMES)


def test_a_barrier_is_not_turned_on_where_it_cannot_hold_or_by_a_lane(three, monkeypatch, capsys):
    monkeypatch.setattr(barrier, "unavailable", lambda: "bubblewrap is not installed (bwrap)")
    assert main(["pack", "barrier", "cargo", "on", "--write"]) != 0
    assert "bubblewrap" in capsys.readouterr().err
    monkeypatch.setattr(barrier, "unavailable", lambda: "")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "cargo")
    assert main(["pack", "barrier", "cargo", "on", "--write"]) != 0
    assert not paths.any_barred()


def _leftovers(name: str, sleepers: list) -> dict:
    """What a finished ticket leaves in one pack, with the same ticket key and slot number as in every other: a checkout,
    an idle slot with its browser, a recording whose card is gone. Returns the files and processes to watch."""
    with paths.use_pack(name):
        pack = load(paths.pack_path())
        source = os.path.join(paths.root(), pack["repos"]["repos"][0]["path"])
        checkout = os.path.join(paths.wt(), "TASK-101", pack["repos"]["repos"][0]["name"])
        subprocess.run(["git", "-C", source, "worktree", "add", "-q", "--detach", checkout], check=True)
        browser, recorder = (subprocess.Popen(["sleep", "60"], start_new_session=True) for _ in range(2))
        sleepers.extend([browser, recorder])
        slots.write_owner(1, "worker-1")
        slots.write_ticket(1, "TASK-101")
        _say(slots.state_dir(1), "runtime.json", json.dumps({"browser": browser.pid, "servers": []}))
        folder = os.path.join(paths.watch_dir(), "record")
        frames = os.path.join(folder, "TASK-101.frames")
        os.makedirs(frames)
        state = {"session": "TASK-101", "pid": recorder.pid, "frames": frames, "card": "t_gone", "board": pack["board"]}
        _say(folder, "TASK-101.json", json.dumps(state))
        files = [os.path.join(checkout, ".git"), os.path.join(slots.state_dir(1), "ticket"),
                 os.path.join(folder, "TASK-101.json"), frames]  # fmt: skip
    return {"pack": pack, "files": files, "browser": browser, "recorder": recorder}


def _gone(process) -> bool:
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        return False
    return True


def _untouched(left: dict) -> bool:
    running = left["browser"].poll() is None and left["recorder"].poll() is None
    return running and all(os.path.exists(path) for path in left["files"])


def test_cleaning_up_one_pack_leaves_the_same_ticket_and_slot_of_the_others(three):
    sleepers = []
    try:
        left = {name: _leftovers(name, sleepers) for name in NAMES}
        with paths.use_pack("bravo"):
            pack = left["bravo"]["pack"]
            assert slots.provider_for(pack.get("slot_provider"), pack).gc(0, 1) == [
                1
            ]  # the slot first: it holds the checkout
            assert slots.read_owner(1) == "free"
            assert record.sweep(pack)["stopped"] == ["TASK-101"]
            passed = cleanup.gc(pack, now=time.time() + 30 * 86400)
            assert [row["ticket"] for row in passed["removed"]] == ["TASK-101"], passed["lines"]
        assert _gone(left["bravo"]["browser"]) and _gone(left["bravo"]["recorder"])
        assert _untouched(left["acme"]) and _untouched(left["cargo"])
        assert main(["pack", "remove", "cargo", "--write"]) == 0
        assert _untouched(left["acme"]) and _untouched(left["cargo"])
    finally:
        for process in sleepers:
            process.kill()
            process.wait()
