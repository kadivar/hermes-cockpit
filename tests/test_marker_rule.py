"""Which checkout is a ticket's: the `.mounted` marker is honoured only where it still describes the ticket.

A pack that mounts its runtime checks the ticket branch out in the shared checkout and records it in the marker; a
pack's own tooling may keep a side folder of the same name beside it (a test slot's runtime copy), and the shared
checkout still wins. A pack on the worktree runtime gives each ticket its own linked worktree: a marker left beside
such a worktree is stale and is ignored, with or without the pack at hand.
"""
import os
import subprocess

import pytest

from cockpitlib import worktree
from cockpitlib.errors import CockpitError
from cockpitlib.ops import worktree_add
from cockpitlib.pack import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOUNTED = os.path.join(ROOT, "packs", "acme", "pack.yaml")
LINKED = os.path.join(ROOT, "packs", "bravo", "pack.yaml")


def _git(folder, *args) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


def _pack(monkeypatch, path):
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    name = pack["repos"]["repos"][0]["name"]
    return pack, name


def _copy(env, source, ticket, name):
    """A side folder of the ticket's name that is not its checkout: a detached runtime copy of the repo."""
    side = env["root"] / "wt" / ticket / name
    _git(source, "worktree", "add", "-q", "--detach", str(side), "HEAD")
    return side


def test_a_mounted_pack_uses_the_shared_checkout_beside_a_side_folder(env, monkeypatch):
    pack, name = _pack(monkeypatch, MOUNTED)
    assert pack["runtime"] == "mounted"
    source = env["root"] / "repos" / name
    worktree_add(pack, "TASK-1", name)
    side = _copy(env, source, "TASK-1", name)
    assert side.is_dir()
    assert worktree._checkout("TASK-1", name, pack) == str(source)
    assert worktree._checkout("TASK-1", name) == str(source)   # the same without the pack at hand
    assert worktree.head_of("TASK-1", name, pack) == _git(source, "rev-parse", "HEAD")
    # a marker that names another checkout of a mounted ticket (a clone of its own) is honoured too
    clone = env["root"] / "clone"
    subprocess.run(["git", "clone", "-q", str(source), str(clone)], check=True, capture_output=True)
    worktree._remember("TASK-1", name, str(clone))
    assert worktree._checkout("TASK-1", name, pack) == str(clone)


def test_a_worktree_pack_ignores_a_stale_marker_beside_the_tickets_own_worktree(env, monkeypatch):
    pack, name = _pack(monkeypatch, LINKED)
    assert pack["runtime"] == "worktree"
    source = env["root"] / "repos" / name
    made = worktree_add(pack, "TASK-2", name)
    side = str(env["root"] / "wt" / "TASK-2" / name)
    assert made == [side] and not os.path.exists(side + ".mounted")   # the worktree runtime writes no marker
    worktree._remember("TASK-2", name, str(source))   # left from a time the pack mounted its runtime
    assert worktree._checkout("TASK-2", name, pack) == side
    assert worktree._checkout("TASK-2", name) == side
    assert worktree.mode("TASK-2", name, False) == "DISABLED"
    unset = subprocess.run(["git", "-C", str(source), "config", "--get", "remote.origin.pushurl"], capture_output=True, text=True, check=False)
    assert unset.stdout.strip() == ""   # the human's checkout was not touched
    (env["root"] / "wt" / "TASK-2" / name / "new.txt").write_text("x\n", encoding="utf-8")
    assert [row["dir"] for row in worktree.worktree_status("TASK-2", pack)] == [side]
    assert worktree.ticket_checkouts("TASK-2", pack) == [side]


def test_a_worktree_on_the_held_branch_name_is_the_tickets_own_too(env, monkeypatch):
    pack, name = _pack(monkeypatch, LINKED)
    source = env["root"] / "repos" / name
    suffix = pack["repos"]["repos"][0]["branch_suffix_when_held"]
    _git(source, "checkout", "-q", "-b", f"{pack['branch_prefix']}/TASK-3")
    worktree_add(pack, "TASK-3", name)
    side = str(env["root"] / "wt" / "TASK-3" / name)
    assert _git(side, "branch", "--show-current") == f"{pack['branch_prefix']}/TASK-3{suffix}"
    worktree._remember("TASK-3", name, str(source))
    assert worktree._checkout("TASK-3", name, pack) == side
    assert worktree._checkout("TASK-3", name) == side


def test_a_ticket_mounted_before_the_pack_changed_runtime_keeps_its_shared_checkout(env, monkeypatch):
    """The pack now says worktree, the ticket was checked out in place before: its marker names the repo's source
    checkout and the side folder is a runtime copy on no branch of the ticket's. The shared checkout it is."""
    pack, name = _pack(monkeypatch, LINKED)
    source = env["root"] / "repos" / name
    worktree._remember("TASK-4", name, str(source))
    _copy(env, source, "TASK-4", name)
    assert worktree._checkout("TASK-4", name, pack) == str(source)
    assert worktree._checkout("TASK-4", name) == str(source)


def test_a_worktree_pack_ignores_a_marker_that_is_not_the_repos_source(env, monkeypatch):
    pack, name = _pack(monkeypatch, LINKED)
    source = env["root"] / "repos" / name
    other = env["root"] / "elsewhere"
    subprocess.run(["git", "clone", "-q", str(source), str(other)], check=True, capture_output=True)
    side = _copy(env, source, "TASK-5", name)
    worktree._remember("TASK-5", name, str(other))
    assert worktree._checkout("TASK-5", name, pack) == str(side)
    worktree._remember("TASK-6", name, str(other))   # and with no side folder there is no checkout at all
    with pytest.raises(CockpitError, match="no worktree"):
        worktree._checkout("TASK-6", name, pack)
    assert worktree.head_of("TASK-6", name, pack) == ""
    assert worktree.worktree_status("TASK-6", pack) == [] and worktree.ticket_checkouts("TASK-6", pack) == []
    unknown = {**pack, "repos": {"repos": []}}   # a repo the pack does not list has no source to compare with
    with pytest.raises(CockpitError, match="no worktree"):
        worktree._checkout("TASK-6", name, unknown)


@pytest.mark.parametrize("pack_file", (MOUNTED, LINKED, ""))
def test_a_marker_to_a_missing_folder_falls_back_to_the_side_folder(env, monkeypatch, pack_file):
    pack = _pack(monkeypatch, pack_file)[0] if pack_file else None
    side = env["root"] / "wt" / "TASK-7" / "repo"
    side.mkdir(parents=True)
    (env["root"] / "wt" / "TASK-7" / "repo.mounted").write_text("/no/such/checkout\n", encoding="utf-8")
    assert worktree._checkout("TASK-7", "repo", pack) == str(side)
    (env["root"] / "wt" / "TASK-7" / "repo.mounted").write_text("\n", encoding="utf-8")
    assert worktree._checkout("TASK-7", "repo", pack) == str(side)


@pytest.mark.parametrize("pack_file", (MOUNTED, LINKED, ""))
def test_no_checkout_at_all_is_an_error(env, monkeypatch, pack_file):
    pack = _pack(monkeypatch, pack_file)[0] if pack_file else None
    with pytest.raises(CockpitError, match="no worktree"):
        worktree._checkout("TASK-8", "repo", pack)


def test_without_a_pack_a_marker_to_a_folder_that_is_no_checkout_is_ignored(env):
    plain = env["root"] / "plain"
    plain.mkdir()
    side = env["root"] / "wt" / "TASK-9" / "repo"
    side.mkdir(parents=True)
    worktree._remember("TASK-9", "repo", str(plain))
    assert worktree._checkout("TASK-9", "repo") == str(side)


def test_a_mounted_ticket_shows_its_checkout_where_the_ticket_and_its_cards_look(env, monkeypatch):
    """A ticket checked out in place has no folder under wt/: its card, the Tickets page and the IDE door showed nothing."""
    pack, name = _pack(monkeypatch, MOUNTED)
    source = str(env["root"] / "repos" / name)
    worktree_add(pack, "TASK-10", name)
    assert worktree.list_worktrees("TASK-10") == []   # nothing of the ticket's is a folder of its own
    assert worktree.ticket_checkouts("TASK-10", pack) == [source]
    assert worktree.ticket_checkouts("TASK-10") == [source]
    assert worktree.ticket_checkouts("TASK-404", pack) == []
    rows = worktree.worktree_status("TASK-10", pack)
    assert [(row["repo"], row["dir"], row["branch"]) for row in rows] == [(name, source, f"{pack['branch_prefix']}/TASK-10")]
    assert worktree.card_checkout("TASK-10", "", [name]) == {"ticket": "TASK-10", "repo": name}
    assert worktree.card_checkout("TASK-10", source) == {"ticket": "TASK-10", "repo": name}   # the card works in it
    assert worktree.card_checkout("TASK-10", os.path.join(str(env["root"]), "wt", "TASK-10")) == {"ticket": "TASK-10", "repo": name}
    assert worktree.card_checkout("TASK-10", "", ["missing"], "Repo: missing\n") == {"ticket": "TASK-10", "repo": name}
    second = pack["repos"]["repos"][1]["name"]
    worktree_add(pack, "TASK-10", second)
    assert worktree.card_checkout("TASK-10", "", ["missing"]) == {}   # two checkouts and nothing names one
    assert worktree.card_checkout("TASK-10", "", [], f"Repo: {second}\n") == {"ticket": "TASK-10", "repo": second}


def test_the_routes_show_a_mounted_tickets_checkout(env, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from dashboard.cockpit.api import router
    pack, name = _pack(monkeypatch, MOUNTED)
    source = str(env["root"] / "repos" / name)
    worktree_add(pack, "TASK-11", name)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    assert client.get("/worktrees", params={"ticket": "TASK-11"}).json() == {"worktrees": [source]}
    opened = client.post("/open-ide", json={"ticket": "TASK-11"}).json()
    assert opened["worktrees"] == [source]
    shown = client.get("/ticket", params={"ticket": "TASK-11"}).json()
    assert [row["dir"] for row in shown["worktrees"]] == [source]


def test_folders_whose_name_starts_with_a_dot_are_no_tickets_and_no_checkouts(env):
    base = env["root"] / "wt"
    (base / ".trash" / "repo").mkdir(parents=True)
    (base / "TASK-12" / ".cache").mkdir(parents=True)
    (base / "TASK-12" / "repo").mkdir()
    assert worktree.list_worktrees() == [str(base / "TASK-12" / "repo")]
    assert worktree.list_worktrees("TASK-12") == [str(base / "TASK-12" / "repo")]
