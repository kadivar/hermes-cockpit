# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The update's pre-flight runs before a merge: scripts/preflight (and the `preflight` step of scripts/check) loads each
pack under this checkout and compares its effective values with a base commit's kernel through the functions
`cockpit update apply` refuses with, so a key added, a default changed or a key removed without a line in
UPDATE-CHANGES.json fails there, not on someone's machine. These tests run it in a copy of the kernel of its own."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from cockpitlib import self_update, update_dry_run
from cockpitlib.errors import CockpitError
from tests.test_one_command_runs_everything_ci_runs import _check, _tree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDED = '    _k("forge.example_switch", "bool", "An example switch no reader asks.", True),\n'
DISCOVER = '_k("forge.discover_prs", "bool", "The watch also finds the human\'s PRs it was never told about.", True)'


# the copies are not the code under test: a coverage run must not measure their files as a second, barely-run kernel
UNMEASURED = ("COVERAGE_", "COV_CORE_")


@pytest.fixture(autouse=True)
def _unmeasured(monkeypatch):
    for key in [key for key in os.environ if key.startswith(UNMEASURED)]:
        monkeypatch.delenv(key)


def _git(repo, *argv) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=Dev", "-c", "user.email=dev@example.test", "-C", str(repo), *argv],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _copy(tmp_path):
    """The kernel, its entry point, what lanes are told, the fixture packs, the helper and the declarations as this checkout has them, in a
    repository of their own whose first commit is the base."""
    repo = tmp_path / "repo"
    ignore = shutil.ignore_patterns("__pycache__")
    for folder in ("kernel", "bin", "packs", "skills", "souls", "prompts"):
        shutil.copytree(os.path.join(ROOT, folder), repo / folder, ignore=ignore)
    (repo / "scripts").mkdir()
    for name in ("scripts/preflight", self_update.CHANGES_FILE, "pyproject.toml"):
        shutil.copy2(os.path.join(ROOT, name), repo / name)
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "branch", "base")
    return repo


def _edit(path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _declare(repo, *keys) -> None:
    path = repo / self_update.CHANGES_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["effective_changes"] = sorted({*data["effective_changes"], *keys})
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


@pytest.fixture(scope="module")
def changed(tmp_path_factory):
    """A copy whose working tree adds a registry key and gives another key a default, and declares neither."""
    repo = _copy(tmp_path_factory.mktemp("dry-run"))
    keys = repo / "kernel" / "cockpitlib" / "pack_keys.py"
    _edit(keys, f"    {DISCOVER},\n", f"    {DISCOVER.replace('True)', 'True, default=False)')},\n{ADDED}")
    return repo


def _run(repo, *packs):
    return update_dry_run.run(str(repo), "base", list(packs) or None, python=sys.executable)


def test_a_key_added_and_a_default_moved_without_a_declaration_fail_for_every_fixture_pack(changed):
    result = _run(changed)
    assert result["base"] == _git(changed, "rev-parse", "base")
    names = [one["pack"] for one in result["packs"]]
    assert names == sorted(names) and len(names) == 2 and all(name.startswith("packs/") for name in names)
    for one in result["packs"]:
        assert one["error"] == "" and one["compared"] is True
        assert one["silent"] == ["forge.discover_prs", "forge.example_switch"]
        assert one["changes"] == {"forge.discover_prs": "changed", "forge.example_switch": "new"}
    code, lines = update_dry_run.report(result)
    assert code == 1 and lines[0] == f"compared with {result['base'][:7]}"
    assert f"UNDECLARED {names[0]} forge.example_switch (new)" in lines
    assert f"UNDECLARED {names[1]} forge.discover_prs (changed)" in lines
    assert lines[-1].startswith("a release lists every pack value it adds, changes or removes under effective_changes")


def test_the_same_change_passes_once_it_is_declared(changed):
    kept = (changed / self_update.CHANGES_FILE).read_text(encoding="utf-8")
    _declare(changed, "forge.discover_prs", "forge.example_switch")
    try:
        result = _run(changed)
    finally:
        (changed / self_update.CHANGES_FILE).write_text(kept, encoding="utf-8")
    assert [one["silent"] for one in result["packs"]] == [[], []]
    code, lines = update_dry_run.report(result)
    assert code == 0 and lines[1:] == [
        f"{one['pack']}: loads; 2 changed values, every one declared" for one in result["packs"]
    ]


def test_the_helper_says_the_same_and_reads_the_pack_it_is_given_without_writing_it(changed):
    pack = changed / "packs" / sorted(os.listdir(changed / "packs"))[0] / "pack.yaml"
    before = pack.read_bytes()
    done = subprocess.run(
        [sys.executable, str(changed / "scripts" / "preflight"), "--base", "base", "--pack", str(pack)],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert done.returncode == 1, done.stderr
    assert f"UNDECLARED {pack} forge.example_switch (new)" in done.stdout.splitlines()
    assert pack.read_bytes() == before and _git(changed, "status", "--porcelain", "--", "packs") == ""


def test_the_helper_refuses_a_ref_or_a_pack_that_is_not_there(changed, tmp_path):
    helper = str(changed / "scripts" / "preflight")
    run = [sys.executable, helper, "--base"]
    absent = subprocess.run([*run, "nothing-here"], capture_output=True, text=True, check=False, timeout=60)
    assert absent.returncode == 2 and "nothing-here is not a commit of this checkout" in absent.stderr
    missing = str(tmp_path / "pack.yaml")
    gone = subprocess.run([*run, "base", "--pack", missing], capture_output=True, text=True, check=False, timeout=60)
    assert gone.returncode == 2 and f"no such pack file: {missing}" in gone.stderr


def test_a_pack_this_checkout_does_not_load_is_refused(changed, tmp_path):
    folder = tmp_path / "pack"
    shutil.copytree(changed / "packs" / sorted(os.listdir(changed / "packs"))[0], folder)
    with open(folder / "pack.yaml", "a", encoding="utf-8") as out:
        out.write("\nno_such_key: 1\n")
    result = _run(changed, str(folder / "pack.yaml"))
    one = result["packs"][0]
    assert one["pack"] == str(folder / "pack.yaml") and one["error"].startswith("does not load under this checkout: ")
    code, lines = update_dry_run.report(result)
    assert code == 1 and lines[1].startswith(f"REFUSED {folder / 'pack.yaml'}: does not load under this checkout")


def test_a_base_kernel_without_the_dump_is_not_compared_and_a_failing_dump_is_refused(monkeypatch):
    loads = subprocess.CompletedProcess([], 0, "", "")
    monkeypatch.setattr(self_update, "_cockpit", lambda *args: loads)
    told = "pre-flight: this checkout prints the pack's effective values and abc1234 does not"
    monkeypatch.setattr(
        self_update,
        "_compare",
        lambda *args: {**dict.fromkeys(("changes", "silent"), []), "compared": False, "note": told},
    )
    one = update_dry_run._one("/root", "/tree", "abc1234ff", "/p.yaml", "py", "/home", "p.yaml")
    assert (one["compared"], one["note"], one["error"]) == (False, told, "")
    assert update_dry_run.report({"base": "abc1234ff", "packs": [one]}) == (
        0,
        ["compared with abc1234", f"p.yaml: not compared: {told}"],
    )
    quiet = {**one, "note": ""}
    assert (
        update_dry_run.report({"base": "abc1234ff", "packs": [quiet]})[1][1]
        == "p.yaml: not compared: the base prints no effective values"
    )

    def refuse(*args):
        raise CockpitError("update refused: `pack effective` failed on abc1234: boom")

    monkeypatch.setattr(self_update, "_compare", refuse)
    one = update_dry_run._one("/root", "/tree", "abc1234ff", "/p.yaml", "py", "/home", "p.yaml")
    assert one["error"] == "update refused: `pack effective` failed on abc1234: boom"


def test_no_pack_to_check_is_said_and_passes():
    assert update_dry_run.report({"base": "abc1234ff", "packs": []}) == (
        0,
        ["compared with abc1234", "no pack to check"],
    )


def test_the_base_is_the_merge_base_and_an_unrelated_ref_is_taken_as_it_is(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    first = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "on the side")
    _git(repo, "checkout", "-q", "main")
    assert update_dry_run.base_commit(str(repo), "side") == first  # what HEAD's branch shares with it
    _git(repo, "checkout", "-q", "--orphan", "alone")
    _git(repo, "commit", "-q", "-m", "no shared history")
    alone = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "main")
    assert update_dry_run.base_commit(str(repo), "alone") == alone
    with pytest.raises(CockpitError, match="is not a commit of this checkout"):
        update_dry_run.base_commit(str(repo), "--nothing")


def test_a_row_moves_as_new_gone_or_changed():
    before, after = {"a": 1, "b": 2}, {"b": 3, "c": 4}
    assert [self_update._kind(before, after, key) for key in ("a", "b", "c")] == ["gone", "changed", "new"]


def test_the_refusal_names_eight_keys_and_counts_the_rest():
    told = self_update.undeclared_message("abc1234", [f"k{n}" for n in range(10)])
    assert told.startswith(
        "abc1234 changes what the live pack means without declaring it (k0, k1, k2, k3, k4, k5, k6, k7"
    )
    assert " and 2 more): a release lists such keys under effective_changes in UPDATE-CHANGES.json" in told


# ---------- the step of scripts/check ----------

PREFLIGHT = """#!/usr/bin/env bash
# a stand-in for scripts/preflight: it says how it was called, then what output.txt holds, and exits with status.txt
echo "args=$*"
cat "$(dirname "$0")/../preflight-output.txt"
exit "$(cat "$(dirname "$0")/../preflight-status.txt")"
"""


def _stepped(tmp_path, output: str, status: int):
    tree = _tree(tmp_path)
    (tree / "scripts" / "preflight").write_text(PREFLIGHT, encoding="utf-8")
    (tree / "scripts" / "preflight").chmod(0o755)
    (tree / "preflight-output.txt").write_text(output, encoding="utf-8")
    (tree / "preflight-status.txt").write_text(str(status), encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main", str(tree))
    _git(tree, "add", "-A")
    _git(tree, "commit", "-q", "-m", "base")
    return tree


def test_the_step_fails_naming_every_undeclared_key_and_a_pack_that_does_not_load(tmp_path):
    said = (
        "compared with abc1234\n"
        "UNDECLARED packs/one/pack.yaml forge.example_switch (new)\n"
        "UNDECLARED packs/two/pack.yaml forge.example_switch (new)\n"
        "REFUSED packs/three/pack.yaml: does not load under this checkout: unknown key x\n"
        "a release lists every pack value ...\n"
    )
    tree = _stepped(tmp_path, said, 1)
    done = _check(tree, "--only", "preflight", "--json", CHECK_BASE="HEAD")
    assert done.returncode == 1 and done.stdout.strip().splitlines()[-1] == "CHECK fail · preflight"
    assert "args=--base HEAD" in done.stdout
    row = json.loads((tree / "check-result.json").read_text(encoding="utf-8"))["checks"][0]
    assert row["summary"] == "not declared: forge.example_switch"
    assert row["failures"] == [
        {
            "test": "forge.example_switch",
            "file": "UPDATE-CHANGES.json",
            "line": None,
            "message": "packs/one/pack.yaml: forge.example_switch is new and not declared under effective_changes",
        },
        {
            "test": "forge.example_switch",
            "file": "UPDATE-CHANGES.json",
            "line": None,
            "message": "packs/two/pack.yaml: forge.example_switch is new and not declared under effective_changes",
        },
        {
            "test": "pack check",
            "file": "packs/three/pack.yaml",
            "line": None,
            "message": "does not load under this checkout: unknown key x",
        },
    ]


def test_a_helper_that_stops_without_a_line_it_knows_still_fails_the_step(tmp_path):
    tree = _stepped(tmp_path, "Traceback: boom\n", 2)
    done = _check(tree, "--only", "preflight", "--json", CHECK_BASE="HEAD")
    row = json.loads((tree / "check-result.json").read_text(encoding="utf-8"))["checks"][0]
    assert done.returncode == 1 and row["summary"] == "Traceback: boom"
    assert row["failures"] == [
        {"test": "preflight", "file": "scripts/preflight", "line": None, "message": "Traceback: boom"}
    ]


def test_the_step_passes_when_the_helper_does_and_says_against_what(tmp_path):
    said = "compared with abc1234\npacks/one/pack.yaml: loads; 0 changed values, every one declared\n"
    done = _check(_stepped(tmp_path, said, 0), "--only", "preflight", CHECK_BASE="HEAD")
    passed = [line for line in done.stdout.splitlines() if line.startswith("-- preflight: pass · against HEAD: ")]
    assert done.returncode == 0 and len(passed) == 1
    assert passed[0].endswith("packs/one/pack.yaml: loads; 0 changed values, every one declared")


def test_without_a_base_the_step_is_a_skip_and_a_named_base_that_is_not_there_fails(tmp_path):
    tree = _tree(tmp_path)
    done = _check(tree, "--only", "preflight")
    assert done.returncode == 0 and "-- preflight: skip · no base ref" in done.stdout
    named = _check(tree, "--only", "preflight", CHECK_BASE="HEAD^1")
    assert (
        named.returncode == 1
        and "-- preflight: fail · the base HEAD^1 is not a commit of this checkout" in named.stdout
    )


def test_ci_runs_the_step_on_a_pull_request_against_its_base():
    ci = open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8").read()
    assert "CHECK_BASE: ${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}" in ci
    assert "fetch-depth: 2" in ci and "run: scripts/check --json" in ci
