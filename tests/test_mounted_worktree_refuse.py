"""Decision 15. A mounted checkout on agent/v* is not switched, and neither is the workspace repo.
Worktree runtime still adds wt/<ticket>/<repo>, including a held branch's suffix. Both fixture packs:
acme is mounted, bravo is the worktree pack."""
import os
import re
import subprocess

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (
    os.path.join(ROOT, "packs", "acme", "pack.yaml"),
    os.path.join(ROOT, "packs", "bravo", "pack.yaml"),
)
AGENT = "agent/v3110-staging-fixes"


def _head(folder) -> str:
    done = subprocess.run(["git", "-C", str(folder), "rev-parse", "--abbrev-ref", "HEAD"],
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _checkout(folder, branch) -> None:
    subprocess.run(["git", "-C", str(folder), "checkout", "-q", "-b", branch], check=True, capture_output=True)


def _side(ticket, name) -> str:
    return os.path.join(os.environ["COCKPIT_WT"], ticket, name)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_mounted_checkout_on_an_agent_branch_is_left_in_place(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.ops import worktree_add
    repo = pack["repos"]["repos"][0]
    name = repo["name"]
    source = env["root"] / "repos" / name
    assert os.path.realpath(source) != os.path.realpath(env["workspace"])
    _checkout(source, AGENT)
    ticket = f"{pack['jira_project']}-151"
    before = _head(source)
    assert before == AGENT
    if pack["runtime"] == "mounted":
        with pytest.raises(CockpitError, match=re.escape(AGENT)):
            worktree_add(pack, ticket, name)
        assert _head(source) == before
        assert not os.path.isdir(_side(ticket, name))
    if pack["runtime"] == "worktree":
        made = worktree_add(pack, ticket, name)
        side = _side(ticket, name)
        assert _head(source) == before
        assert os.path.realpath(made[0]) == os.path.realpath(side)
        assert os.path.realpath(side) != os.path.realpath(source)
        assert _head(side) == f"{pack['branch_prefix']}/{ticket}"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_mounted_checkout_on_rc_still_checks_the_ticket_branch_out_in_place(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.ops import worktree_add
    name = pack["repos"]["repos"][0]["name"]
    source = env["root"] / "repos" / name
    _checkout(source, "rc")
    ticket = f"{pack['jira_project']}-152"
    branch = f"{pack['branch_prefix']}/{ticket}"
    if pack["runtime"] == "mounted":
        made = worktree_add(pack, ticket, name)
        assert _head(source) == branch
        assert os.path.realpath(made[0]) == os.path.realpath(source)
        assert not os.path.isdir(_side(ticket, name))
    if pack["runtime"] == "worktree":
        made = worktree_add(pack, ticket, name)
        side = _side(ticket, name)
        assert _head(source) == "rc"
        assert os.path.realpath(made[0]) == os.path.realpath(side)
        assert _head(side) == branch


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_worktree_runtime_adds_three_tickets_and_does_not_move_the_human_checkout(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    if pack["runtime"] != "worktree":
        pytest.skip("mounted runtime checks out in place; the worktree fixture pack adds the side checkout")
    from cockpitlib.ops import worktree_add
    repo = pack["repos"]["repos"][0]
    name = repo["name"]
    suffix = repo["branch_suffix_when_held"]
    assert suffix
    source = env["root"] / "repos" / name
    tickets = [f"{pack['jira_project']}-{number}" for number in (301, 302, 303)]
    held = f"{pack['branch_prefix']}/{tickets[0]}"
    _checkout(source, held)
    assert _head(source) == held
    folders = []
    for ticket in tickets:
        made = worktree_add(pack, ticket, name)
        side = _side(ticket, name)
        # The source is the human checkout. worktree add must leave its branch where it was.
        assert _head(source) == held
        assert os.path.realpath(made[0]) == os.path.realpath(side)
        assert os.path.realpath(side) != os.path.realpath(source)
        folders.append(side)
    assert _head(folders[0]) == held + suffix
    assert _head(folders[1]) == f"{pack['branch_prefix']}/{tickets[1]}"
    assert _head(folders[2]) == f"{pack['branch_prefix']}/{tickets[2]}"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_mounted_workspace_checkout_is_not_switched(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    from cockpitlib.ops import worktree_add
    repo = pack["repos"]["repos"][0]
    name = repo["name"]
    folder = env["workspace"]
    base = repo.get("base") or pack.get("base_branch") or "main"
    subprocess.run(["git", "init", "-q", "-b", base, str(folder)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(folder), "config", "user.email", "dev@example.test"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(folder), "config", "user.name", "Dev"], check=True, capture_output=True)
    (folder / "README").write_text(pack["name"] + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(folder), "add", "README"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(folder), "commit", "-qm", "init"], check=True, capture_output=True)
    stay = pack["workspace_branch"]
    if stay != base:
        subprocess.run(["git", "-C", str(folder), "checkout", "-q", "-b", stay], check=True, capture_output=True)
    assert _head(folder) == stay
    repo["path"] = str(folder)
    ticket = f"{pack['jira_project']}-154"
    if pack["runtime"] == "mounted":
        with pytest.raises(CockpitError, match=re.escape(stay)):
            worktree_add(pack, ticket, name)
        assert _head(folder) == stay
        assert not os.path.isdir(_side(ticket, name))
    if pack["runtime"] == "worktree":
        made = worktree_add(pack, ticket, name)
        side = _side(ticket, name)
        assert _head(folder) == stay
        assert os.path.realpath(made[0]) == os.path.realpath(side)
        assert os.path.realpath(side) != os.path.realpath(folder)
        assert _head(side) == f"{pack['branch_prefix']}/{ticket}"


def test_an_unreadable_branch_and_an_unset_workspace_do_not_hold_the_checkout(tmp_path, monkeypatch):
    """No git HEAD, and the workspace path is not configured: the checkout may still move."""
    from cockpitlib.errors import NeedMigrate
    from cockpitlib import paths
    from cockpitlib.ops import _abbrev, _leave_in_place
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _abbrev(str(empty)) == ""

    def unset():
        raise NeedMigrate()

    monkeypatch.setattr(paths, "workspace", unset)
    assert _leave_in_place(str(empty)) == ""
