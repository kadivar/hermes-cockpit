"""The fence learns the running card from the hook's own input, not only from the environment.

Hermes removes HERMES_KANBAN_TASK from the environment of every process a worker starts, and the command hook
(hooks/egress.py) is such a process: it never saw the card, so the rules that depend on it (a unit mounted in the
primary checkout, card_repos_only, the advisor's report kinds) silently did not apply. Hermes names the card in the
hook's payload instead (`extra.kanban_task_id`); the in-process hook gets keyword arguments. `running_card` reads the
payload first, then Hermes's own answer when it runs inside Hermes, then the environment."""
import json
import os
import subprocess
import sys

import pytest

from cockpitlib import egress, worktree
from cockpitlib.kanban import place_card
from cockpitlib.pack import load
from tests.test_parity_w5 import _copy_pack

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINKED = os.path.join(ROOT, "packs", "bravo", "pack.yaml")


def _git(folder, *args) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


def _unit(env, monkeypatch, tmp_path, number, change=None, repos=None, kind="worker"):
    """A worker lane as a command hook sees it: the lane is named, the card is NOT in the environment."""
    def shaped(data, folder):
        data["worker_branch_prefixes"] = ["agent"]
        if change:
            change(data, folder)
    pack_file = _copy_pack(LINKED, tmp_path, shaped)
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    name = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-{number}"
    source = env["root"] / "repos" / name
    _git(source, "checkout", "-q", "-B", "agent/v1-unit")
    _git(source, "worktree", "add", "-q", "--detach", str(env["root"] / "wt" / ticket / name), "HEAD")
    worktree._remember(ticket, name, str(source))
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready", ticket=ticket, pack=pack,
                      repos=[name] if repos is None else repos, kind=kind)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.delenv("HERMES_KANBAN_TASK", raising=False)
    monkeypatch.setenv("HERMES_KANBAN_BOARD", pack["board"])
    egress._SEEN_SOURCES.clear()
    return pack, name, ticket, source, card


def _patch(path, payload=None) -> str:
    return egress.check_tool("patch", {"path": str(path), "old_string": "a", "new_string": "b"}, payload=payload)


def test_the_command_hooks_payload_names_the_card(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5101)
    target = source / "app" / "x.php"
    assert _patch(target) == "blocked"   # what the live lane got: no card in the environment, none looked for elsewhere
    assert "outside your ticket checkouts" in egress.explained("blocked")
    hermes = {"hook_event_name": "pre_tool_call", "tool_name": "patch", "tool_input": {"path": str(target)}, "session_id": "s1",
              "extra": {"task_id": "sess-task", "tool_call_id": "c1", "kanban_task_id": card}}
    assert _patch(target, hermes) == ""
    assert egress.check_tool("terminal", {"command": f"echo hi > {target}"}, payload=hermes) == ""   # a shell line too
    assert egress.check_tool("terminal", {"command": f"echo hi > {target}"}) == "blocked"
    assert _patch(env["root"] / "repos" / pack["repos"]["repos"][1]["name"] / "x", hermes) == "blocked"
    assert _patch(target) == "blocked"   # the payload of one call is not remembered for the next
    assert egress.running_card() == ("", "")


@pytest.mark.parametrize("shape", ("extra.kanban_task_id", "kanban_task_id", "kanban_task", "extra.kanban_task", "task_id", "extra.task_id"))
def test_every_place_a_hook_may_name_the_card(env, monkeypatch, tmp_path, shape):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5102)
    key = shape.split(".")[-1]
    payload = {"extra": {key: card}} if shape.startswith("extra.") else {key: card}
    assert _patch(source / "x", payload) == ""
    with egress.hook_input(payload):
        assert egress.running_card(pack) == (card, f"hook {shape}")


def test_a_task_id_that_is_no_card_of_the_board_names_no_card(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5103)
    # Hermes's own task_id is the session's, not the card's: only an id the board's index knows counts
    assert _patch(source / "x", {"task_id": "sess-task", "extra": {"task_id": "20261113_abc"}}) == "blocked"
    assert _patch(source / "x", {"extra": {"kanban_task_id": ""}, "task_id": card}) == ""
    assert _patch(source / "x", "not a mapping") == "blocked" and _patch(source / "x", {"extra": "odd"}) == "blocked"


def test_the_payload_wins_over_the_environment_and_the_environment_still_works(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5104)
    other = place_card(pack["board"], "TASK-9999: work", "worker-1", "ready", ticket="TASK-9999", pack=pack, repos=[name], kind="worker")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    assert _patch(source / "x") == ""   # as before this change: a process that has the card in its environment
    with egress.hook_input(None):
        assert egress.running_card(pack) == (card, "env HERMES_KANBAN_TASK")
    assert _patch(source / "x", {"extra": {"kanban_task_id": other}}) == "blocked"   # the hook says another ticket's card
    monkeypatch.setenv("HERMES_KANBAN_TASK", other)
    assert _patch(source / "x") == "blocked" and _patch(source / "x", {"extra": {"kanban_task_id": card}}) == ""
    monkeypatch.delenv("COCKPIT_LANE")   # the human's own shell is no lane: no card, whatever is around
    with egress.hook_input({"extra": {"kanban_task_id": card}}):
        assert egress.running_card(pack) == ("", "")


def test_inside_hermes_its_own_answer_is_used_before_the_environment(env, monkeypatch, tmp_path):
    import types
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5105)
    module = types.ModuleType("agent.delegation_context")
    module.owned_kanban_task = lambda: card
    package = types.ModuleType("agent")
    monkeypatch.setitem(sys.modules, "agent", package)
    monkeypatch.setitem(sys.modules, "agent.delegation_context", module)
    assert _patch(source / "x", {"tool_call_id": "c1"}) == ""
    with egress.hook_input({}):
        assert egress.running_card(pack) == (card, "hermes owned_kanban_task")
    module.owned_kanban_task = lambda: (_ for _ in ()).throw(RuntimeError("not a worker"))
    assert _patch(source / "x", {}) == "blocked"
    monkeypatch.delitem(sys.modules, "agent.delegation_context")   # a command hook: Hermes is not loaded, nothing is imported
    assert _patch(source / "x", {}) == "blocked" and "agent.delegation_context" not in sys.modules


def test_card_repos_only_now_narrows_and_a_card_that_names_no_repo_is_as_before(env, monkeypatch, tmp_path):
    def narrowed(data, folder):
        import yaml
        path = folder / "egress.yaml"
        rules = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        rules["card_repos_only"] = True
        path.write_text(yaml.safe_dump(rules, sort_keys=False), encoding="utf-8")
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5106, change=narrowed, repos=["some-other-repo"])
    assert pack["egress"]["card_repos_only"] is True
    hermes = {"extra": {"kanban_task_id": card}}
    assert _patch(source / "x", hermes) == "blocked"
    assert f"{name} is not this card's repo (some-other-repo)" in egress.explained("blocked")
    assert _patch(env["root"] / "wt" / ticket / name / "x", hermes) == ""   # a folder under wt/ is not narrowed, as before
    bare = place_card(pack["board"], f"{ticket}: more", "worker-1", "ready", ticket=ticket, pack=pack, repos=[], kind="worker")
    assert _patch(source / "x", {"extra": {"kanban_task_id": bare}}) == ""   # the card names no repo: nothing to narrow to
    named = place_card(pack["board"], f"{ticket}: named", "worker-1", "ready", ticket=ticket, pack=pack, repos=[name], kind="worker")
    assert _patch(source / "x", {"extra": {"kanban_task_id": named}}) == ""


def test_the_advisor_rule_reads_the_cards_kind_from_the_hook(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5107, kind="rework")
    advised = {**pack, "advisor": {"in_tool": True, "report_on": ["worker"]}}
    monkeypatch.setattr("cockpitlib.advise.report_refusal", lambda _pack, _text: "the advisor's line is missing")
    done = {"summary": "done"}
    with egress.hook_input(None):   # no card known: the kind cannot be read, so the report is asked for (as it was)
        assert egress._advisor_report("kanban_complete", done, advised) == "the advisor's line is missing"
    with egress.hook_input({"extra": {"kanban_task_id": card}}):   # a rework card is not among the kinds that report
        assert egress._advisor_report("kanban_complete", done, advised) == ""


def test_a_pack_with_no_marker_and_no_card_rule_decides_the_same_with_or_without_the_card(env, monkeypatch, tmp_path):
    """The cockpit-only adopter's shape: runtime worktree, no markers, no card_repos_only."""
    from cockpitlib.ops import worktree_add
    monkeypatch.setenv("COCKPIT_PACK", LINKED)
    pack = load(LINKED)
    assert pack["runtime"] == "worktree" and not (pack.get("egress") or {}).get("card_repos_only")
    name = pack["repos"]["repos"][0]["name"]
    made = worktree_add(pack, "TASK-5108", name)[0]
    card = place_card(pack["board"], "TASK-5108: work", "worker-1", "ready", ticket="TASK-5108", pack=pack, repos=[name], kind="worker")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.delenv("HERMES_KANBAN_TASK", raising=False)
    paths = [os.path.join(made, "x"), env["root"] / "repos" / name / "x", env["workspace"] / "x", "/tmp/cockpit-nowhere/x"]
    lines = [f"echo hi > {path}" for path in paths]
    without = [_patch(path) for path in paths] + [egress.check_tool("terminal", {"command": line}) for line in lines]
    hermes = {"extra": {"kanban_task_id": card}}
    with_card = [_patch(path, hermes) for path in paths] + [egress.check_tool("terminal", {"command": line}, payload=hermes) for line in lines]
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    in_env = [_patch(path) for path in paths] + [egress.check_tool("terminal", {"command": line}) for line in lines]
    assert without == with_card == in_env == ["", "blocked", "blocked", "blocked"] * 2


def test_the_source_of_the_card_is_logged_once_per_process(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5109)
    seen = []
    monkeypatch.setattr("cockpitlib.store.log", lambda line: seen.append(line))
    for _ in range(3):
        _patch(source / "x", {"extra": {"kanban_task_id": card}})
    assert seen == ["FENCE the running card comes from hook extra.kanban_task_id"]
    monkeypatch.setattr("cockpitlib.store.log", lambda line: (_ for _ in ()).throw(OSError("disk full")))
    egress._SEEN_SOURCES.clear()
    assert _patch(source / "x", {"extra": {"kanban_task_id": card}}) == ""   # a log that cannot be written never refuses a call


def test_the_command_hook_passes_its_payload_and_the_plugin_hook_its_keywords(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5110)
    target = str(source / "x")
    hook = os.path.join(ROOT, "hooks", "egress.py")
    text = open(hook, encoding="utf-8").read()
    assert "check_tool(name, tool_input, payload=payload)" in text
    plugin = open(os.path.join(ROOT, "__init__.py"), encoding="utf-8").read()
    assert "check_tool(tool_name or \"\", args, payload=_kwargs)" in plugin
    # the command hook as Hermes starts it: the card only in the payload
    child = {key: value for key, value in os.environ.items() if key != "HERMES_KANBAN_TASK"}
    child["PYTHONPATH"] = os.pathsep.join(sys.path)

    def run(extra):
        payload = {"hook_event_name": "pre_tool_call", "tool_name": "patch", "tool_input": {"path": target, "old_string": "a", "new_string": "b"},
                   "session_id": "s1", "extra": extra}
        return subprocess.run([sys.executable, hook], input=json.dumps(payload), capture_output=True, text=True, env=child, check=False)
    allowed = run({"kanban_task_id": card})
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr
    refused = run({"kanban_task_id": ""})
    assert refused.returncode == 2 and "outside your ticket checkouts" in refused.stdout


def test_fence_check_says_the_decision_and_why(env, monkeypatch, tmp_path, capsys):
    from cockpitlib.cli import main
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5111)
    monkeypatch.delenv("COCKPIT_LANE")   # run from the human's shell
    target = str(source / "app" / "x.php")
    assert main(["fence-check", "--card", card, "--path", target]) == 0
    out = capsys.readouterr().out
    assert f"ALLOWED  {target}" in out and f"card {card}: ticket {ticket}" in out and "lane worker-1" in out
    assert f"{name}: marker -> {source}" in out and "names the repo's source: yes" in out and "marker wins: yes" in out
    assert "branch agent/v1-unit: a worker branch, not protected" in out and "opened: yes" in out
    assert os.environ.get("COCKPIT_LANE") is None   # the check leaves the shell as it was
    _git(source, "checkout", "-q", "-B", "main")
    assert main(["fence-check", "--card", card, "--path", target, "--lane", "worker-2"]) == 1
    out = capsys.readouterr().out
    assert f"BLOCKED  {target}" in out and "outside your ticket checkouts" in out and "lane worker-2" in out
    assert "branch main: not a worker branch" in out and "opened: no" in out
    assert main(["fence-check", "--card", "t_unknown", "--path", target]) == 1
    assert "card t_unknown: not a card cockpit made on this board" in capsys.readouterr().out
    assert main(["fence-check", "--card", card, "--path", target, "--lane", "reviewer"]) == 0
    assert "the worker write fence applies to worker lanes only" in capsys.readouterr().out
    for bad in (["fence-check"], ["fence-check", "--card", card], ["fence-check", "--path", target], ["fence-check", "--card", card, "--path"]):
        assert main(bad) == 2
    capsys.readouterr()
    other = pack["repos"]["repos"][1]["name"]
    assert main(["fence-check", "--card", card, "--path", str(env["root"] / "repos" / other / "x")]) == 1
    out = capsys.readouterr().out
    assert f"{other}: no marker" in out
    worktree._remember(ticket, other, str(tmp_path))   # a marker that names something else
    assert main(["fence-check", "--card", card, "--path", str(env["root"] / "repos" / other / "x")]) == 1
    assert "names the repo's source: no" in capsys.readouterr().out


def test_fence_check_names_a_protected_branch_and_survives_git_and_the_index_failing(env, monkeypatch, tmp_path):
    pack, name, ticket, source, card = _unit(env, monkeypatch, tmp_path, 5112)
    guarded = {**pack, "protected_branches": ["agent/v1-unit"]}
    result = egress.fence_explain(guarded, card, str(source / "x"))
    assert result["allowed"] is False and any("branch agent/v1-unit: protected or a base branch" in line for line in result["lines"])
    with monkeypatch.context() as patched:
        patched.setattr("cockpitlib.kanban.card_entry", lambda *_args: (_ for _ in ()).throw(OSError("index unreadable")))
        assert egress._known_card(pack["board"], card) is False
        assert _patch(source / "x", {"task_id": card}) == "blocked"
    monkeypatch.setattr("cockpitlib.egress.subprocess.run", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("down")))
    assert egress._git_branch(str(source)) == ""
