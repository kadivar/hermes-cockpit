# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tester's unattended run may use the browser; what else Hermes's approve would let through is refused by cockpit."""

import importlib.util
import json
import os
import subprocess
import sys
import types

import pytest

from cockpitlib import approval_gate
from cockpitlib.pack import load
from tests.support.both_packs import PACKS, ROOT
from tests.support.hermes_contract import block_message, call

DANGEROUS = "rm -rf build"


@pytest.fixture
def hermes(monkeypatch):
    """Hermes's approval modules as the gate reads them; a test changes one answer."""
    gate, context = types.ModuleType("approval.gate"), types.ModuleType("approval.context")
    gate.detect_dangerous_command = lambda text: (
        (True, "delete", "recursive delete") if "rm -rf" in text else (False, None, None)
    )
    gate.detect_remote_writes = lambda text: ["merge a pull request"] if "forge merge" in text else []
    gate._is_permanently_approved = lambda key: False
    gate._command_matches_permanent_allowlist = lambda text: False
    gate._should_skip_container_guards = lambda env_type, has_host_access=False: env_type == "docker"
    context._is_single_query_approval_context = lambda: True
    terminal = types.ModuleType("tools.terminal_tool")
    terminal._get_env_config = lambda: {"env_type": "local"}
    terminal._docker_has_host_access = lambda config: False
    monkeypatch.setitem(sys.modules, "approval", types.ModuleType("approval"))
    monkeypatch.setitem(sys.modules, "tools", types.ModuleType("tools"))
    monkeypatch.setitem(sys.modules, "approval.gate", gate)
    monkeypatch.setitem(sys.modules, "approval.context", context)
    monkeypatch.setitem(sys.modules, "tools.terminal_tool", terminal)
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    return types.SimpleNamespace(gate=gate, context=context, terminal=terminal)


def _plugin(monkeypatch):
    monkeypatch.setenv(approval_gate.MARK, "")
    spec = importlib.util.spec_from_file_location("cockpit_plugin_gate", os.path.join(ROOT, "__init__.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    hooks = {}
    module.register(
        types.SimpleNamespace(register_skill=lambda *_: None, register_hook=lambda event, fn: hooks.update({event: fn}))
    )
    return lambda name, args: block_message(call(hooks["pre_tool_call"], "pre_tool_call", tool_name=name, args=args))


@pytest.mark.parametrize("pack_file", PACKS)
def test_only_a_tester_seat_is_approved_and_every_other_seat_stays_on_deny(env, pack_file, monkeypatch):
    from cockpitlib.lanes import seats_from
    from cockpitlib.setup import _seat_settings

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    seen = set()
    for kind, lanes in seats_from(pack).items():
        for lane in lanes:
            approvals = _seat_settings(pack, lane, kind)["approvals"]
            assert approvals["single_query_mode"] == ("approve" if kind == "tester" else "deny"), lane
            assert approvals["unattended_mode"] == approvals["cron_mode"] == "deny", lane
            seen.add(kind)
    assert {"tester", "worker", "reviewer"} <= seen


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_plugin_lets_the_browser_through_and_refuses_a_flagged_command(env, pack_file, monkeypatch, hermes):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    hook = _plugin(monkeypatch)
    assert hook("browser_exec", {"code": "print(page_info())", "session": "tester-1-X"}) is None
    assert hook("terminal", {"command": "git status"}) is None
    assert "recursive delete" in hook("terminal", {"command": DANGEROUS})
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    assert hook("terminal", {"command": DANGEROUS}) is None, "Hermes itself refuses it to a seat on deny"


def test_a_remote_write_a_script_and_a_desktop_action_are_refused(hermes):
    assert "merge a pull request" in approval_gate.refusal("terminal", {"command": "forge merge 1"})
    assert "code script" in approval_gate.refusal("execute_code", {"code": "print(1)"})
    assert "desktop action (click)" in approval_gate.refusal("computer_use", {"action": "click"})
    assert approval_gate.refusal("computer_use", {"action": "capture"}) == ""
    assert approval_gate.refusal("computer_use", {"action": "capture", "bring_to_front": True})


def test_what_hermes_would_have_allowed_is_still_allowed(hermes, monkeypatch):
    run = {"command": DANGEROUS}
    assert approval_gate.refusal("terminal", run)
    with monkeypatch.context() as patch:
        patch.setattr(hermes.gate, "_command_matches_permanent_allowlist", lambda text: True)
        assert approval_gate.refusal("terminal", run) == "", "the person allowed the command for good"
    with monkeypatch.context() as patch:
        patch.setattr(hermes.gate, "_is_permanently_approved", lambda key: key == "delete")
        assert approval_gate.refusal("terminal", run) == "", "the person allowed the rule for good"
    with monkeypatch.context() as patch:
        patch.setattr(hermes.context, "_is_single_query_approval_context", lambda: False)
        assert approval_gate.refusal("terminal", run) == "", "a person is there: Hermes asks"
    with monkeypatch.context() as patch:
        patch.setattr(hermes.terminal, "_get_env_config", lambda: {"env_type": "docker"})
        assert approval_gate.refusal("terminal", run) == "", "the terminal is an isolated container"


def test_every_finding_of_a_newer_hermes_needs_its_own_yes(hermes, monkeypatch):
    findings = lambda text, allowed: (["upload"], "credential upload")  # noqa: E731
    monkeypatch.setattr(hermes.gate, "_unapproved_findings", findings, raising=False)
    assert "credential upload" in approval_gate.refusal("terminal", {"command": "x"})


def test_a_detector_that_cannot_be_asked_refuses(hermes, monkeypatch):
    def broken(_text):
        raise RuntimeError("renamed")

    with monkeypatch.context() as patch:
        patch.setattr(hermes.gate, "detect_dangerous_command", broken)
        assert "could not be read" in approval_gate.refusal("terminal", {"command": "ls"})
    monkeypatch.setattr(approval_gate, "GATES", ("no_such_hermes_module",))
    assert "were not found" in approval_gate.refusal("terminal", {"command": "ls"})


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_patch_names_its_files_inside_and_each_is_held_to_the_seats_roots(env, pack_file, monkeypatch, hermes):
    from cockpitlib.paths import qa

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    note = os.path.join(qa(), "X-1", "note.md")
    text = "*** Begin Patch\n*** {} File: {}\n+x\n*** End Patch"
    assert approval_gate.refusal("patch", {"patch": text.format("Add", note)}) == ""
    assert "outside your roots" in approval_gate.refusal("patch", {"patch": text.format("Update", "~/.ssh/config")})
    moved = f"*** Begin Patch\n*** Move File: {note} -> /etc/x\n*** End Patch"
    assert "outside your roots" in approval_gate.refusal("patch", {"patch": moved})
    assert approval_gate.refusal("patch", {"path": note, "old_string": "a", "new_string": "b"}) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_command_hook_refuses_a_tester_whose_hermes_did_not_load_the_plugin(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)

    def hook(lane, tool, args, loaded):
        mark = str(os.getpid()) if loaded else ""
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "hooks", "egress.py")],
            input=json.dumps({"tool_name": tool, "tool_input": args}),
            env={**os.environ, "COCKPIT_LANE": lane, approval_gate.MARK: mark},
            capture_output=True,
            text=True,
            check=False,
        )

    run = {"command": "git status"}
    refused = hook("tester-1", "terminal", run, loaded=False)
    assert refused.returncode == 2 and "not loaded" in json.loads(refused.stdout)["message"]
    assert hook("tester-1", "terminal", run, loaded=True).returncode == 0
    assert hook("worker-1", "terminal", run, loaded=False).returncode == 0
    assert hook("tester-1", "browser_exec", {"code": "1", "session": "tester-1-X"}, loaded=False).returncode == 0


def test_loading_the_plugin_marks_the_process(env, monkeypatch):
    _plugin(monkeypatch)
    assert os.environ[approval_gate.MARK] == str(os.getpid())
