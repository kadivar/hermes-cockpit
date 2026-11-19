# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pack `cockpit init` writes is one that works: over seven workspace layouts and both answers about production,
with nothing but the binding file to find it, the pack loads, its repos resolve, Hermes knows its provider, setup passes,
doctor has no error, every warning names its fix, and a second init changes no byte."""
import hashlib
import os
import subprocess

import pytest

from cockpitlib import cli, doctor, scaffold
from cockpitlib.pack import check_known_providers, check_repos, load
from cockpitlib.paths import binding_file, hermes_home, load_binding, pack_path, root, workspace
from cockpitlib.setup import setup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The warnings a fresh scaffold may carry: each is a thing only the adopter can supply (a staging URL, a test command)
# or a tool this machine may lack. Anything else is a scaffold that is not finished.
ALLOWED = {"staging.missing", "repos.no-gates", "tools.video", "python.yaml-missing"}
CONFIG = "model:\n  provider: alpha\n  default: big-1\n"


def _repo(folder, origin="", files=()) -> None:
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    if origin:
        subprocess.run(["git", "-C", str(folder), "remote", "add", "origin", origin], check=True)
    for name, text in files:
        (folder / name).write_text(text, encoding="utf-8")


def _single_repo_as_cwd(base):
    _repo(base / "app")
    return base / "app", "", ["app"]


def _child_repos(base):
    _repo(base / "ws" / "api", "https://github.com/example-org/api.git", [("package.json", '{"scripts": {"test": "node test.js"}}')])
    _repo(base / "ws" / "web", "git@github.com:example-org/web.git")
    return base, "ws", ["api", "web"]


def _sibling_repos(base):
    (base / "ws").mkdir(parents=True)
    _repo(base / "api", files=[("go.mod", "module example.test/api\n")])
    _repo(base / "web")
    return base, "ws", ["api", "web"]


def _a_repo_with_no_remote(base):
    _repo(base / "ws" / "tool")
    return base, "ws", ["tool"]


def _a_remote_on_another_forge(base):
    _repo(base / "ws" / "api", "git@git.example.test:team/api.git")
    return base, "ws", ["api"]


def _no_project_markers(base):
    _repo(base / "ws" / "notes", files=[("README", "notes\n")])
    return base, "ws", ["notes"]


def _a_hermes_home_with_only_known_providers(base):
    _repo(base / "ws" / "api")
    return base, "ws", ["api"]


LAYOUTS = (_single_repo_as_cwd, _child_repos, _sibling_repos, _a_repo_with_no_remote, _a_remote_on_another_forge, _no_project_markers,
           _a_hermes_home_with_only_known_providers)
PRODUCTION = (["--no-production"], ["--production-host", r"app\.example\.test", "--production-host", r"admin\.example\.test"])


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A machine with a Hermes and nothing bound: no workspace, pack or root is named in the environment."""
    home = tmp_path / "h"
    home.mkdir()
    monkeypatch.setenv("COCKPIT_HERMES_HOME", str(home))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    monkeypatch.setenv("COCKPIT_CURSOR_HOOKS", str(tmp_path / "editor" / "hooks.json"))
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    monkeypatch.setenv("GNUPGHOME", str(keys))
    monkeypatch.setenv("PATH", os.path.join(ROOT, "tests", "bin") + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setattr(scaffold, "CODING_TOOLS", ("no-such-coding-tool",))
    for name in ("COCKPIT_WORKSPACE", "COCKPIT_PACK", "COCKPIT_ROOT", "COCKPIT_WT", "COCKPIT_VOLUMES"):
        monkeypatch.delenv(name, raising=False)
    return home


def _bytes(*folders) -> dict:
    found = {}
    for folder in folders:
        for base, dirs, names in os.walk(folder):
            dirs[:] = [name for name in dirs if name != ".git"]
            for name in names:
                path = os.path.join(base, name)
                found[path] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    return found


def _tokens() -> list:
    """The words tests/grep_tokens.py refuses in the product tree: a written pack holds none of them either."""
    words = []
    for name in ("forbidden-tokens.txt", "ui-vendor-names.txt"):
        words += [line.strip() for line in open(os.path.join(ROOT, "tests", name), encoding="utf-8") if line.strip() and not line.startswith("#")]
    return words


@pytest.mark.parametrize("production", PRODUCTION, ids=("no-production", "production-hosts"))
@pytest.mark.parametrize("layout", LAYOUTS, ids=lambda layout: layout.__name__.strip("_"))
def test_the_pack_init_writes_loads_sets_up_and_leaves_doctor_without_an_error(machine, layout, production, tmp_path, monkeypatch, capsys):
    base = tmp_path / "w"
    start, directory, names = layout(base)
    if layout is _a_hermes_home_with_only_known_providers:
        (machine / "known-providers").write_text("alpha\nbeta\n", encoding="utf-8")
    else:
        (machine / "config.yaml").write_text(CONFIG, encoding="utf-8")
    monkeypatch.chdir(start)
    argv = ["init", *([directory] if directory else []), *production, "--yes"]

    before = _bytes(str(base), str(machine))
    assert cli.main(argv) == 0, capsys.readouterr().err
    assert _bytes(str(base), str(machine)) == before and "nothing was written" in capsys.readouterr().out, "a dry run writes nothing"

    assert cli.main([*argv, "--write"]) == 0, capsys.readouterr().err
    assert "next: cockpit setup, then cockpit doctor" in capsys.readouterr().out
    bound = load_binding()
    assert sorted(bound) == ["pack", "workspace"] and os.path.isfile(binding_file())
    assert workspace() == os.path.realpath(bound["workspace"]) and pack_path() == os.path.join(workspace(), "cockpit-pack", "pack.yaml")
    if layout is _single_repo_as_cwd:
        assert workspace() == os.path.realpath(str(base / "app")) + "-workspace"

    pack = load(pack_path())
    check_repos(pack, root())
    check_known_providers(pack, hermes_home())
    assert [repo["name"] for repo in pack["repos"]["repos"]] == names
    assert pack["seats"] == {"slots": 1, "intake": 1, "reviewer": 1, "analyst": 1}
    assert pack["providers"]["main"]["hermes_provider"] == "alpha" and set(pack["roles"].values()) == {"main"}
    assert pack["skills_dir"] == [os.path.join(os.path.dirname(pack_path()), "skills")]
    assert "skills_dir: ['{pack}/skills']" in open(pack_path(), encoding="utf-8").read(), "no path of this machine is written"
    assert str(tmp_path) not in "".join(open(os.path.join(pack["_dir"], name), encoding="utf-8").read()
                                         for name in ("pack.yaml", "repos.yaml", "skills.yaml", "egress.yaml"))

    setup(pack)
    found = doctor.findings(pack)
    assert [(item["id"], item["message"]) for item in found if item["severity"] == "error"] == []
    warnings = [item for item in found if item["severity"] == "warning"]
    assert [item["id"] for item in warnings if item["id"] not in ALLOWED] == []
    assert all(item["fix"] for item in warnings)
    assert cli.main(["doctor"]) == 0 and "doctor: OK" in capsys.readouterr().out

    written = _bytes(pack["_dir"])
    assert written and [word for word in _tokens() for path in written if word in open(path, encoding="utf-8", errors="replace").read()] == []
    kept = _bytes(str(base), os.path.dirname(binding_file()))
    assert cli.main([*argv, "--write"]) == 2
    assert "is there and not empty: init never replaces a file" in capsys.readouterr().err
    assert _bytes(str(base), os.path.dirname(binding_file())) == kept, "a second init changes no byte"


def test_the_layouts_differ_where_the_matrix_says_they_do(machine, tmp_path):
    (machine / "config.yaml").write_text(CONFIG, encoding="utf-8")
    start, directory, _names = _child_repos(tmp_path / "kids")
    kids = scaffold.detect(str(start / directory))
    assert [(repo["path"], repo["base"], repo["host"], repo["org"]) for repo in kids["repos"]] == [
        ("ws/api", "main", "github.com", "example-org"), ("ws/web", "main", "github.com", "example-org")]
    assert kids["org"] == "example-org" and kids["repos"][0]["suggested"] == ["npm test"] and kids["model"] == "big-1"
    start, directory, _names = _sibling_repos(tmp_path / "sibs")
    sibs = scaffold.detect(str(start / directory))
    assert [(repo["path"], repo["suggested"]) for repo in sibs["repos"]] == [("api", ["go test ./..."]), ("web", [])]
    start, directory, _names = _a_remote_on_another_forge(tmp_path / "forge")
    other = scaffold.detect(str(start / directory))
    assert (other["host"], other["org"]) == ("git.example.test", "team")
    assert any(note.startswith("the repos' origin is git.example.test, not github.com") for note in other["notes"])
    assert "# Detected on git.example.test" in scaffold.files_for({**other, "no_production": True})["pack.yaml"]
