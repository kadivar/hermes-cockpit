# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a seat is rendered with and may call once a second pack is bound, and the browser script and browser it starts,
run for real inside bubblewrap."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cockpitlib import barrier, barrier_seat, paths, setup
from cockpitlib.egress import check_tool
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load
from tests.support.two_packs import bar

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the barrier is Linux only")
if os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1":
    pytestmark = pytest.mark.skip(reason="NOT VERIFIED: this machine says it cannot run the barrier")


@pytest.fixture
def two_packs(two_packs):
    """The two packs with their barriers on."""
    bar()
    return two_packs


def _pack(name: str) -> dict:
    with paths.use_pack(name):
        return load(paths.pack_path())


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def seated(two_packs, env, monkeypatch):
    """A worker of acme, rendered beside bravo: its pack, its home, its config."""
    monkeypatch.setattr(barrier, "PRIVATE", ())  # the fixture packs live under /tmp
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    for name in ("acme", "bravo"):
        with open(os.path.join(paths.workspace(name), "secret.txt"), "w", encoding="utf-8") as handle:
            handle.write(f"{name}-only\n")
    with paths.use_pack("acme"):
        pack = _pack("acme")
        home = profile_dir("worker-1")
        os.makedirs(home, exist_ok=True)
        config = setup._seat_settings(pack, "worker-1", "worker")
        servers = {
            "code-index": {"command": "code-index", "args": ["serve"]},
            "site": {"url": "https://mcp.example.test"},
        }
        config["mcp_servers"] = {**config.get("mcp_servers", {}), **servers}
        rendered = barrier_seat.settings("acme", home, config)
        _write_config(home, rendered)
        setup._browser_in_barrier(pack, home, "worker")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    return {"home": home, "config": rendered}


def _write_config(home: str, config: dict) -> None:
    import yaml

    with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump(config, handle)


def test_its_terminal_browser_and_mcp_servers_start_inside_the_barrier(seated):
    config = seated["config"]
    assert config["terminal"]["backend"] == "cockpit_barrier"
    assert config["browser"]["executable_path"] == os.path.join(seated["home"], "cockpit-browser")
    assert os.access(config["browser"]["executable_path"], os.X_OK)
    assert config["bot_desktop"]["placement"] == "gateway"
    for name, server in config["mcp_servers"].items():
        if "url" not in server:
            assert server["command"] == barrier_seat.runner() and server["args"][:2] == ["acme", seated["home"]], name


def test_with_one_pack_a_seat_is_rendered_as_before(env, monkeypatch):
    pack = load(paths.pack_path())
    config = setup._seat_settings(pack, "worker-1", "worker")
    assert "terminal" not in config or config["terminal"].get("backend") != "cockpit_barrier"
    assert "bot_desktop" not in config
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert barrier_seat.refusal("execute_code", {}) == ""
    assert barrier_seat.moved("browser_exec", {"code": "print(1)"}) is None


@pytest.mark.parametrize(
    "tool", ["terminal", "read_file", "search_files", "vision_analyze", "browser_exec", "todo_list"]
)
def test_a_call_that_stays_in_the_pack_is_made(seated, tool):
    assert barrier_seat.refusal(tool, {}) == ""


@pytest.mark.parametrize(
    "tool", ["execute_code", "computer_use", "text_to_speech", "image_generate", "cronjob_manage", "a_new_tool"]
)
def test_a_tool_that_runs_outside_the_barrier_is_refused(seated, tool):
    assert "outside the barrier" in check_tool(tool, {})


def test_an_mcp_tool_is_called_only_of_a_server_the_seat_holds_inside(seated):
    servers = seated["config"]["mcp_servers"]
    held = "code-index"
    assert servers[held]["args"] == ["acme", seated["home"], "code-index", "serve"]
    assert barrier_seat.refusal("mcp__code_index__read", {}) == ""
    assert barrier_seat.refusal("mcp__site__read", {}) == ""
    assert barrier_seat.refusal("mcp__added_by_hand__read", {})
    seated["config"]["mcp_servers"][held]["command"] = "/usr/bin/env"
    _write_config(seated["home"], seated["config"])
    assert barrier_seat.refusal("mcp__code_index__read", {})


def test_no_file_address_reaches_a_web_tool(seated):
    assert barrier_seat.refusal("web_extract", {"urls": ["https://example.test/a"]}) == ""
    assert barrier_seat.refusal("web_extract", {"urls": ["FILE:///etc/hostname"]})


def test_a_seat_not_rendered_for_two_packs_calls_nothing(seated):
    os.remove(os.path.join(seated["home"], "config.yaml"))
    for tool in ("terminal", "read_file", "kanban_show"):
        assert "cockpit setup" in check_tool(tool, {})


def test_a_seat_whose_plugin_is_not_loaded_calls_nothing(seated, monkeypatch):
    from cockpitlib import approval_gate

    monkeypatch.delenv(approval_gate.MARK, raising=False)
    assert "not loaded" in approval_gate.unloaded("read_file")
    monkeypatch.setenv(approval_gate.MARK, str(os.getppid()))
    assert approval_gate.unloaded("read_file") == ""


def test_a_browser_script_runs_inside_the_barrier(seated):
    mine, theirs = (os.path.join(paths.workspace(name), "secret.txt") for name in ("acme", "bravo"))
    script = f"for path in ({mine!r}, {theirs!r}):\n    try:\n        print(open(path).read())\n" + (
        "    except OSError:\n        print('not there')\n"
    )
    moved = barrier_seat.moved("browser_exec", {"code": script, "session": "s"})
    assert moved["session"] == "s"
    # the outer harness is a Python that runs what it reads; the inner one is started the same way
    harness = [sys.executable, "-c", "import sys; exec(sys.stdin.read())"]
    done = subprocess.run(harness, input=moved["code"], capture_output=True, text=True, timeout=120, check=False)
    assert (done.returncode, done.stdout) == (0, "acme-only\n\nnot there\n"), done.stderr


def test_the_seats_browser_runs_inside_the_barrier(seated):
    wrapper = seated["config"]["browser"]["executable_path"]
    with open(wrapper, encoding="utf-8") as handle:
        text = handle.read()
    with open(wrapper, "w", encoding="utf-8") as handle:  # a browser that reads the files it is given
        handle.write(text.replace("--browser ''", "--browser /bin/cat"))
    mine, theirs = (os.path.join(paths.workspace(name), "secret.txt") for name in ("acme", "bravo"))
    done = subprocess.run([wrapper, mine, theirs], capture_output=True, text=True, timeout=120, check=False)
    assert done.stdout == "acme-only\n" and done.returncode != 0, done.stderr


def test_nothing_starts_when_the_barrier_cannot_be_made(seated):
    done = subprocess.run(
        [sys.executable, barrier_seat.runner(), "no-such-pack", seated["home"], "/bin/echo", "ran"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 1 and "ran" not in done.stdout and "no pack named" in done.stderr


def test_a_barrier_is_refused_where_a_seat_cannot_be_held_in(env, monkeypatch):
    from cockpitlib.doctor import _several_pack_problems
    from cockpitlib.pack_cli import _cannot_hold

    asked = {"acme": {}, "bravo": {"barrier": True}}
    monkeypatch.setattr(barrier_seat, "hermes_unable", lambda: "")
    assert _cannot_hold(asked) == ""
    monkeypatch.setattr(barrier, "unavailable", lambda: "bubblewrap is not installed (bwrap)")
    assert "bubblewrap" in _cannot_hold(asked)
    assert _cannot_hold({"acme": {}, "bravo": {}}) == ""
    monkeypatch.setattr(paths, "several", lambda: True)
    monkeypatch.setattr(paths, "any_barred", lambda: True)
    assert any(check == "packs.barrier" and "bubblewrap" in line for check, line, _ in _several_pack_problems())


@pytest.mark.parametrize("status, said", [(0, ""), (1, "no host sandbox")])
def test_hermes_is_asked_for_what_cockpit_builds_on(env, monkeypatch, status, said):
    from cockpitlib import connector

    asked = []

    def ran(argv, **_kwargs):
        asked.append(argv)
        return subprocess.CompletedProcess(argv, status, "", "")

    monkeypatch.setattr(connector, "runtime", lambda: ("python3", "/hermes"))
    monkeypatch.setattr(barrier_seat.subprocess, "run", ran)
    assert said in barrier_seat.hermes_unable() and bool(barrier_seat.hermes_unable()) == bool(said)
    assert "HostSandbox" in asked[0][3] and asked[0][4] == "/hermes"


def test_a_hermes_that_cannot_be_found_refuses_it(env, monkeypatch):
    from cockpitlib import connector
    from cockpitlib.errors import CockpitError

    def nowhere():
        raise CockpitError("cockpit cannot find Hermes")

    monkeypatch.setattr(connector, "runtime", nowhere)
    assert "could not be asked" in barrier_seat.hermes_unable()


def test_the_browser_writes_its_settings_in_its_packs_own_folders(seated):
    wrapper = seated["config"]["browser"]["executable_path"]
    with open(wrapper, encoding="utf-8") as handle:
        text = handle.read()
    with open(wrapper, "w", encoding="utf-8") as handle:  # a browser that keeps a file where it keeps its settings
        handle.write(text.replace("--browser ''", "--browser /bin/sh"))
    script = 'echo kept > "$XDG_CONFIG_HOME/note"; echo kept > "$XDG_DATA_HOME/note"; echo "$XDG_CONFIG_HOME"'
    done = subprocess.run([wrapper, "-c", script], capture_output=True, text=True, timeout=120, check=False)
    folder = done.stdout.strip()
    assert done.returncode == 0 and f"cockpit-barrier{os.sep}acme{os.sep}" in folder, done.stderr
    assert os.path.isfile(os.path.join(folder, "note"))


def test_the_browser_harness_scratch_is_the_packs_own(seated):
    place = os.path.join(os.path.expanduser("~"), ".config/browser-harness")
    mine = barrier.layout("acme", barrier.every_pack())["private"][place]
    theirs = barrier.layout("bravo", barrier.every_pack())["private"][place]
    assert mine != theirs and f"cockpit-barrier{os.sep}acme{os.sep}" in mine


@pytest.mark.parametrize(
    "tool, args",
    [
        ("kanban_create", {"title": "x"}),
        ("kanban_create", {"assignee": "default"}),
        ("kanban_create", {"assignee": "worker-1_bravo"}),
        ("kanban_create", {"assignee": "nobody_acme"}),
        ("kanban_create", {"assignee": "worker-1_acme", "workspace_path": "/etc"}),
        ("kanban_create", {"assignee": "worker-1_acme", "workspace_kind": "worktree"}),
        ("kanban_create", {"assignee": "worker-1_acme", "project": "p"}),
        ("kanban_request_review", {"reviewer": "default"}),
        ("kanban_something_new", {}),
    ],
)
def test_no_card_is_given_to_a_seat_that_is_not_the_packs(seated, env, tool, args):
    for seat in ("worker-1_acme", "worker-1_bravo"):
        (env["home"] / "profiles" / seat).mkdir(parents=True, exist_ok=True)
    assert barrier_seat.refusal(tool, args) and check_tool(tool, args)


@pytest.mark.parametrize(
    "tool, args",
    [
        ("kanban_create", {"assignee": "worker-1_acme"}),
        ("kanban_create", {"assignee": "worker-1_acme", "workspace_kind": "scratch"}),
        ("kanban_request_review", {"summary": "done"}),
        ("kanban_complete", {}),
    ],
)
def test_a_card_for_a_seat_of_the_pack_is_made(seated, env, tool, args):
    (env["home"] / "profiles" / "worker-1_acme").mkdir(parents=True, exist_ok=True)
    assert barrier_seat.refusal(tool, args) == ""


def test_another_profiles_sessions_are_not_searched(seated):
    assert barrier_seat.refusal("session_search", {"query": "x"}) == ""
    assert barrier_seat.refusal("session_search", {"query": "x", "profile": "worker-1_bravo"})


def test_a_card_sends_no_files_and_its_summary_names_none_to_upload(seated):
    for extra in (
        {"artifacts": ["/a/b.txt"]},
        {"metadata": {"artifacts": ["/a/b.txt"]}},
        {"metadata": '{"art\\u0069facts": ["/a/b.txt"]}'},
        {"summary": ["/a/b.txt"]},
    ):
        assert barrier_seat.refusal("kanban_complete", {"summary": "done", **extra})
    moved = barrier_seat.moved("kanban_complete", {"summary": "see /a/b/notes.md", "result": "~/x.csv"})
    assert "/a/b/" not in moved["summary"] and "~/x" not in moved["result"] and moved["board"]


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("session_search", {"session_id": "reviewer_bravo/ "}),
        ("delegate_task", {"tasks": [{"goal": "g", "images": ["/a.png"]}]}),
        ("delegate_task", {"images": ["/a.png"], "tasks": [{"goal": "g"}]}),
        ("read_file", {"path": "x", "line": "a\nb"}),
        ("terminal", {"command": "true", "host": "x"}),
    ],
)
def test_a_tool_is_asked_only_what_is_listed_for_it(seated, tool, args):
    assert barrier_seat.refusal(tool, args)


def test_what_is_listed_is_what_hermes_offers():
    contract = json.loads((ROOT / "tests" / "contract" / "hermes-tools.json").read_text(encoding="utf-8"))["tools"]
    listed = {**barrier_seat.ASKED, **{f"kanban_{verb}": keys for verb, keys in barrier_seat.CARD_ASKED.items()}}
    gone = {"artifacts", "profile"}  # what a lane beside another pack is never given
    short = {
        tool: sorted(set(keys) - set(listed[tool].split()) - gone)
        for tool, keys in contract.items()
        if listed.get(tool) is not None
    }
    assert {tool: keys for tool, keys in short.items() if keys} == {}
