# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a person meets on the first day: the program starts or says why not, init reads the project as it is, setup keeps
Hermes's config readable, and what is wrong with a pack is said before its first card."""

import os
import shutil
import subprocess
import sys

import pytest
import yaml

from cockpitlib import cli, git_push, repo_gates, scaffold, setup, worktree
from cockpitlib import pack as packs
from cockpitlib.errors import CockpitError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACME = os.path.join(ROOT, "packs", "acme", "pack.yaml")


def _git(folder, *argv):
    named = ["-c", "user.name=Dev", "-c", "user.email=dev@example.test", "-c", "commit.gpgsign=false"]
    return subprocess.run(
        ["git", "-C", str(folder), *named, *argv], check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(folder, origin="", branches=("main",)):
    """A repo with one commit; its origin, when it names one, is known to have the branches."""
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "work-of-the-day")
    _git(folder, "commit", "-q", "--allow-empty", "-m", "one")
    if origin:
        _git(folder, "remote", "add", "origin", origin)
        for branch in branches:
            _git(folder, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    return folder


@pytest.fixture
def machine(tmp_path, monkeypatch):
    home = tmp_path / "h"
    home.mkdir()
    (home / "config.yaml").write_text("model:\n  provider: alpha\n  default: big-1\n", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_HERMES_HOME", str(home))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    monkeypatch.setattr(scaffold, "CODING_TOOLS", ())
    for name in ("COCKPIT_WORKSPACE", "COCKPIT_PACK", "COCKPIT_ROOT", "COCKPIT_TICKET"):
        monkeypatch.delenv(name, raising=False)
    workspace = tmp_path / "w" / "ws"
    workspace.mkdir(parents=True)
    return workspace


# ---------- the program ----------


@pytest.fixture
def plugin(tmp_path):
    """A plugin folder with the program, and a python that has no PyYAML to start it with."""
    folder = tmp_path / "plugin"
    (folder / "bin").mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "bin", "cockpit"), folder / "bin" / "cockpit")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "bare")], check=True)
    return folder, str(tmp_path / "bare" / "bin" / "python")


def _start(plugin):
    folder, python = plugin
    env = {key: value for key, value in os.environ.items() if key not in ("PYTHONPATH", "COCKPIT_NO_VENV")}
    return subprocess.run(
        [python, str(folder / "bin" / "cockpit"), "help"], capture_output=True, text=True, env=env, check=False
    )


def test_a_python_without_pyyaml_hands_over_to_the_plugins_own_venv(plugin):
    folder, python = plugin
    subprocess.run([python, "-m", "venv", "--without-pip", str(folder / ".venv")], check=True)
    own = folder / ".venv" / "bin" / "python"
    assert os.path.realpath(own) == os.path.realpath(python), "both are links to one program"
    site = subprocess.run(
        [str(own), "-c", "import site; print(site.getsitepackages()[0])"], capture_output=True, text=True, check=True
    ).stdout.strip()
    with open(os.path.join(site, "yaml.py"), "w", encoding="utf-8") as handle:
        handle.write("import sys\nprint('on', sys.prefix)\nraise SystemExit(0)\n")
    done = _start(plugin)
    assert done.stdout.strip() == f"on {folder / '.venv'}" and done.returncode == 0


def test_a_python_without_pyyaml_and_no_venv_says_how_to_make_one(plugin):
    done = _start(plugin)
    assert done.returncode == 1 and "Traceback" not in done.stderr
    assert f"cd {plugin[0]} && python3 -m venv .venv && .venv/bin/pip install -e ." in done.stderr


@pytest.mark.parametrize("word", ("--help", "-h"))
def test_help_on_a_command_prints_what_it_does_and_runs_nothing(word, monkeypatch, capsys):
    def doctor(_argv):
        """Reads the installation."""
        raise AssertionError("it ran")

    monkeypatch.setitem(cli.COMMANDS, "doctor", doctor)
    assert cli.main(["doctor", word]) == 0
    said = capsys.readouterr().out
    assert "Reads the installation." in said and "Example: cockpit doctor" in said and "--online" in said


# ---------- init ----------


def test_init_takes_the_base_from_the_origin_and_not_from_the_branch_of_the_day(machine):
    api = _repo(machine / "api", "git@github.com:example-org/api.git", ("work-of-the-day", "master"))
    assert scaffold.repo_base(str(api)) == "master"
    assert scaffold.repo_base(str(_repo(machine / "local"))) == "work-of-the-day"


def test_init_names_a_repo_as_its_code_host_does_and_keeps_its_folder(machine):
    _repo(machine / "backend", "git@github.com:example-org/api.git")
    _repo(machine / "one", "git@github.com:example-org/twice.git")
    _repo(machine / "two", "git@github.com:example-org/twice.git")
    found = {repo["name"]: repo["path"] for repo in scaffold.find_repos(str(machine))}
    assert found == {"api": "ws/backend", "one": "ws/one", "two": "ws/two"}, "a name two repos have is not taken"


def test_init_offers_a_repos_own_check_before_what_its_files_hint_at(machine):
    api = _repo(machine / "api")
    (api / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    assert scaffold.suggested_gates(str(api)) == ["python -m pytest -q"]
    (api / "Makefile").write_text("check:\n\ttrue\n", encoding="utf-8")
    assert scaffold.suggested_gates(str(api)) == ["make check"]
    (api / "scripts").mkdir()
    (api / "scripts" / "check").write_text("#!/bin/sh\n", encoding="utf-8")
    assert scaffold.suggested_gates(str(api)) == ["make check"], "a file that cannot run is no command"
    (api / "scripts" / "check").chmod(0o755)
    assert scaffold.suggested_gates(str(api)) == ["scripts/check"]


def test_init_says_which_other_coding_tools_it_found(machine, tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("first-tool", "second-tool"):
        (tools / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (tools / name).chmod(0o755)
    monkeypatch.setenv("PATH", str(tools) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(scaffold, "CODING_TOOLS", ("first-tool", "second-tool"))
    found = scaffold.detect(str(machine), no_production=True)
    assert found["coding"] == ["first-tool"] and any("first-tool, second-tool" in note for note in found["notes"])
    assert "# Also on PATH: second-tool." in scaffold.files_for(found)["pack.yaml"]


def test_a_repository_becomes_the_workspace_when_asked_and_an_unbound_pack_says_how_to_bind_it(machine, capsys):
    _git(machine, "init", "-q")
    assert cli.main(["init", str(machine), "--no-production"]) == 0
    assert f"workspace   {machine}-workspace" in capsys.readouterr().out
    assert cli.main(["init", str(machine), "--here", "--no-production", "--no-bind", "--write"]) == 0
    said = capsys.readouterr().out
    assert f"workspace   {machine}\n" in said and not os.path.exists(f"{machine}-workspace")
    bind = said.splitlines()[-1].split("next: bind it with ")[1].split(", then ")[0].split()
    assert bind[:4] == ["cockpit", "pack", "add", "ws"] and bind[-1] == "--write"
    assert cli.main(bind[1:]) == 0 and cli.main(["pack", "check"]) == 0


def test_the_pack_init_writes_has_every_checkpoint_the_starter_skills_ask(machine):
    import re

    written = yaml.safe_load(scaffold.files_for(scaffold.detect(str(machine), no_production=True))["pack.yaml"])
    skill = open(os.path.join(ROOT, "starter", "skills", "implement", "SKILL.md"), encoding="utf-8").read()
    asked = set(re.findall(r"cockpit advise (\w+)", skill))
    assert asked and asked == set(written["advisor"]["checkpoints"])
    assert written["slots"] == {"provider": "none"} and "slot_provider" not in written


# ---------- the Hermes config ----------


@pytest.mark.parametrize(
    "block",
    (
        "  enabled: [other, 'a: b']\n",
        "  enabled: [other, 'a: b']  # mine\n",
        "  enabled: [\n    other,\n    'a: b',\n  ]\n",
        "  enabled:\n    - other\n    - 'a: b'\n",
    ),
)
def test_a_plugin_is_added_to_a_list_however_it_is_written(block):
    text = f"# mine\nplugins:\n{block}  disabled:\n    - noisy\nmodel: big\n"
    merged = setup._ensure_plugin(text)
    assert yaml.safe_load(merged) == {
        "plugins": {"enabled": ["other", "a: b", "cockpit"], "disabled": ["noisy"]},
        "model": "big",
    }
    assert merged.startswith("# mine\n") and setup._ensure_plugin(merged) == merged


@pytest.mark.parametrize("empty", ("[]", "null", "~"))
def test_a_plugin_is_added_to_an_empty_list(empty):
    merged = setup._ensure_plugin(f"plugins:\n  enabled: {empty}\nmodel: big\n")
    assert yaml.safe_load(merged) == {"plugins": {"enabled": ["cockpit"]}, "model": "big"}


def test_a_config_setup_cannot_edit_is_refused_and_not_broken():
    with pytest.raises(CockpitError, match="add cockpit to plugins.enabled"):
        setup._ensure_plugin("plugins: {enabled: [other]}\nmodel: big\n")


# ---------- a ticket's checkout ----------


def test_a_checkout_whose_setup_failed_is_set_up_again_before_it_is_given_out(tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_WT", str(tmp_path / "wt"))
    source = _repo(tmp_path / "api")
    ran, ready = tmp_path / "ran", tmp_path / "ready"
    step = {"after_add": [["sh", "-c", f"echo x >> {ran}; test -e {ready}"]]}
    for _again in range(2):
        with pytest.raises(CockpitError, match="after_add sh -c"):
            worktree.add("TASK-101", "api", "work", str(source), base="work-of-the-day", setup=step)
    ready.write_text("", encoding="utf-8")
    folder = worktree.add("TASK-101", "api", "work", str(source), base="work-of-the-day", setup=step)
    worktree.add("TASK-101", "api", "work", str(source), base="work-of-the-day", setup=step)
    assert ran.read_text(encoding="utf-8").count("x") == 3, "once it is prepared it is not prepared again"
    assert os.listdir(os.path.dirname(folder)) == ["api"]


def test_an_after_add_program_that_is_missing_is_one_line(tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_WT", str(tmp_path / "wt"))
    source = _repo(tmp_path / "api")
    with pytest.raises(CockpitError, match="after_add /no/such/program: No such file"):
        worktree.add(
            "TASK-101", "api", "work", str(source), base="work-of-the-day", setup={"after_add": [["/no/such/program"]]}
        )


def test_the_gate_takes_the_ticket_and_the_repo_from_the_checkout_it_is_run_in(tmp_path, monkeypatch):
    for name in ("COCKPIT_TICKET", "HERMES_KANBAN_TASK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COCKPIT_WT", str(tmp_path / "wt"))
    inside = tmp_path / "wt" / "TASK-101" / "api" / "src"
    inside.mkdir(parents=True)
    assert repo_gates.standing_in(str(inside)) == ("TASK-101", "api")
    assert repo_gates.standing_in(str(tmp_path)) == repo_gates.standing_in(str(tmp_path / "wt")) == ("", "")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-102")
    assert repo_gates.standing_in(str(inside)) == ("", ""), "a lane's own ticket stands"


# ---------- what is wrong is said early ----------


def test_pack_check_names_a_missing_script_and_a_base_the_clone_does_not_know(tmp_path):
    folder = tmp_path / "cockpit-pack"
    (folder / "bin").mkdir(parents=True)
    (folder / "bin" / "there").write_text("", encoding="utf-8")
    _repo(tmp_path / "api", "git@github.com:example-org/api.git")
    data = {
        "_dir": str(folder),
        "slots": {"commands": {"up": {"argv": [f"{folder}/bin/there"]}, "down": {"argv": ["{pack}/bin/gone"]}}},
        "repos": {"repos": [{"name": "api", "path": "api", "base": "trunk"}, {"name": "web", "path": "web"}]},
    }
    assert packs.loose_ends(data, str(tmp_path)) == [
        f"{folder}/bin/gone is named in the pack and is not there",
        "repo api: its clone has no branch trunk (repos.yaml base), here or on origin",
    ]
    data["repos"]["repos"][0]["base"] = "main"
    assert len(packs.loose_ends(data, str(tmp_path))) == 1 and len(packs.loose_ends(data, "")) == 1


@pytest.mark.parametrize("pattern, accepted", (("^SHOP-[0-9]+$", True), ("^OTHER-[0-9]+$", False)))
def test_a_ticket_pattern_has_to_take_the_projects_own_keys(pattern, accepted):
    data = {"ticket_pattern": pattern, "tracker": {"project": "SHOP"}}
    if accepted:
        packs._ticket_pattern(data)
        return
    with pytest.raises(packs.PackError, match="ticket_pattern rejects SHOP-100"):
        packs._ticket_pattern(data)


def test_a_push_a_hook_of_the_repo_refuses_says_what_the_hook_printed():
    printed = "To example.test:team/api.git\nrules: the title names a ticket\nerror: failed to push some refs\n"
    assert git_push.refusal(printed) == "rules: the title names a ticket · error: failed to push some refs"
    assert git_push.refusal("remote: protected branch\nerror: failed\n") == "protected branch"
    assert git_push.refusal("") == "the remote said no"
