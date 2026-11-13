"""A release unit on the worktree runtime may commit on a shared pre-release branch that is checked out in the repo's
primary checkout: the pack writes wt/<ticket>/<repo>.mounted for it and the slot keeps wt/<ticket>/<repo> as a detached
runtime copy. The worker's write fence refused file edits there (git commands passed). It now opens the primary for
the running card's own ticket, and only while its marker wins, names exactly the repo's source, and that checkout is on
a worker branch that is no base or protected branch. Without such a marker nothing changed."""
import os
import subprocess

import pytest

from cockpitlib import egress, worktree
from cockpitlib.kanban import place_card
from cockpitlib.pack import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINKED = os.path.join(ROOT, "packs", "bravo", "pack.yaml")
MOUNTED = os.path.join(ROOT, "packs", "acme", "pack.yaml")
REFERENCE = "/home/kadivar/Projects/hermes-wt/pp-ref/hermes/pack/pack.yaml"


def _git(folder, *args) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


def _unit(env, monkeypatch, number, branch="agent/v1-unit", repos=None, card_ticket=""):
    """A worker's running card of a ticket whose repo is on a shared branch in the primary checkout, marked mounted."""
    monkeypatch.setenv("COCKPIT_PACK", LINKED)
    pack = {**load(LINKED), "worker_branch_prefixes": ["agent"]}
    name = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-{number}"
    source = env["root"] / "repos" / name
    _git(source, "checkout", "-q", "-B", branch)
    _git(source, "worktree", "add", "-q", "--detach", str(env["root"] / "wt" / ticket / name), "HEAD")   # the slot's runtime copy
    worktree._remember(ticket, name, str(source))
    card = place_card(pack["board"], f"{card_ticket or ticket}: work", "worker-1", "ready", ticket=card_ticket or ticket, pack=pack,
                      repos=[name] if repos is None else repos, kind="worker")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    monkeypatch.setenv("HERMES_KANBAN_BOARD", pack["board"])
    return pack, name, ticket, source


def _edit(pack, path) -> str:
    return egress._worker_write("", pack, targets=[str(path)])


def test_the_units_worker_edits_the_primary_checkout_its_marker_names(env, monkeypatch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4101)
    assert pack["runtime"] == "worktree"
    assert _edit(pack, source / "app" / "x.php") == ""
    assert _edit(pack, env["root"] / "wt" / ticket / name / "app" / "x.php") == ""   # the runtime copy, as before
    assert egress._mounted_checkouts(pack) == [(name, os.path.realpath(source))]
    assert os.path.realpath(source) in egress._checkout_roots(pack)
    other = pack["repos"]["repos"][1]["name"]
    assert _edit(pack, env["root"] / "repos" / other / "x") == "blocked"   # a repo with no marker stays closed
    assert _edit(pack, env["workspace"] / "x") == "blocked"
    # the read side already follows markers: the same checkout is reachable there (testflow.lane_reaches)
    from cockpitlib.testflow import _mounted_checkouts as read_side
    assert str(source) in read_side()


def test_without_a_marker_or_a_card_the_primary_stays_closed(env, monkeypatch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4102)
    os.remove(str(env["root"] / "wt" / ticket / name) + ".mounted")
    assert egress._mounted_checkouts(pack) == [] and _edit(pack, source / "x") == "blocked"
    worktree._remember(ticket, name, str(source))
    assert _edit(pack, source / "x") == ""
    monkeypatch.delenv("HERMES_KANBAN_TASK")   # no running card: nobody's ticket
    assert egress._mounted_checkouts(pack) == [] and _edit(pack, source / "x") == "blocked"
    monkeypatch.setenv("HERMES_KANBAN_TASK", "t_unknown")   # a card cockpit did not make names no ticket
    assert egress._mounted_checkouts(pack) == []
    monkeypatch.setattr("cockpitlib.kanban.card_entry", lambda *_args: (_ for _ in ()).throw(OSError("board down")))
    assert egress._mounted_checkouts(pack) == []


def test_a_marker_to_another_path_opens_nothing(env, monkeypatch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4103)
    clone = env["root"] / "elsewhere"
    subprocess.run(["git", "clone", "-q", str(source), str(clone)], check=True, capture_output=True)
    _git(clone, "checkout", "-q", "-B", "agent/v1-unit")
    worktree._remember(ticket, name, str(clone))
    assert egress._mounted_checkouts(pack) == []
    assert _edit(pack, clone / "x") == "blocked" and _edit(pack, source / "x") == "blocked"


@pytest.mark.parametrize("branch", ("main", "rc", "master", "trunk", "release/1.0", "agentx/unit"))
def test_a_primary_on_a_base_or_foreign_branch_is_refused_whatever_the_marker_says(env, monkeypatch, branch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4104, branch=branch)
    assert egress._mounted_checkouts(pack) == [] and _edit(pack, source / "x") == "blocked"


def test_a_worker_prefix_does_not_open_a_protected_branch(env, monkeypatch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4105, branch="agent/v1-unit")
    assert _edit(pack, source / "x") == ""
    assert _edit({**pack, "protected_branches": ["agent/v1-unit"]}, source / "x") == "blocked"
    assert _edit({**pack, "base_branch": "agent/v1-unit"}, source / "x") == "blocked"
    _git(source, "checkout", "-q", "--detach")   # on no branch at all
    assert _edit(pack, source / "x") == "blocked"
    monkeypatch.setattr("cockpitlib.egress.subprocess.run", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("down")))
    assert egress._mounted_checkouts(pack) == []


def test_another_tickets_marker_does_not_open_the_primary_for_this_card(env, monkeypatch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4106, card_ticket="TASK-9999")
    assert os.path.isfile(str(env["root"] / "wt" / ticket / name) + ".mounted")
    assert egress._mounted_checkouts(pack) == [] and _edit(pack, source / "x") == "blocked"


def test_the_tickets_own_worktree_beside_a_stale_marker_keeps_the_primary_closed(env, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", LINKED)
    from cockpitlib.ops import worktree_add
    pack = {**load(LINKED), "worker_branch_prefixes": ["agent"]}
    name = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['jira_project']}-4107"
    source = env["root"] / "repos" / name
    worktree_add(pack, ticket, name)   # the ticket's own linked worktree on its branch
    _git(source, "checkout", "-q", "-B", "agent/v1-unit")
    worktree._remember(ticket, name, str(source))
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready", ticket=ticket, pack=pack, repos=[name], kind="worker")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    assert egress._mounted_checkouts(pack) == [] and _edit(pack, source / "x") == "blocked"
    assert _edit(pack, env["root"] / "wt" / ticket / name / "x") == ""


def test_card_repos_only_still_narrows_to_the_cards_repos(env, monkeypatch):
    pack, name, ticket, source = _unit(env, monkeypatch, 4108, repos=["some-other-repo"])
    assert _edit(pack, source / "x") == ""   # the pack did not opt in: as any mounted checkout
    narrowed = {**pack, "egress": {**(pack.get("egress") or {}), "card_repos_only": True}}
    assert egress._mounted_checkouts(narrowed) == [(name, os.path.realpath(source))]
    assert _edit(narrowed, source / "x") == "blocked"   # the card names another repo


def test_a_mounted_pack_and_a_pack_without_markers_are_as_before(env, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", MOUNTED)
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    mounted = load(MOUNTED)
    first = mounted["repos"]["repos"][0]["name"]
    source = env["root"] / "repos" / first
    assert egress._mounted_checkouts(mounted) == []   # on main
    _git(source, "checkout", "-q", "-B", f"{mounted['branch_prefix']}/TASK-1")
    assert egress._mounted_checkouts(mounted) == [(first, os.path.realpath(source))]
    # the worktree runtime with no marker anywhere (how a cockpit-only install runs): no primary is ever opened
    monkeypatch.setenv("COCKPIT_PACK", LINKED)
    linked = load(LINKED)
    from cockpitlib.ops import worktree_add
    name = linked["repos"]["repos"][0]["name"]
    made = worktree_add(linked, "TASK-4109", name)
    card = place_card(linked["board"], "TASK-4109: work", "worker-1", "ready", ticket="TASK-4109", pack=linked, repos=[name], kind="worker")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    assert egress._mounted_checkouts(linked) == []
    assert _edit(linked, os.path.join(made[0], "x")) == "" and _edit(linked, env["root"] / "repos" / name / "x") == "blocked"


@pytest.mark.skipif(not os.path.isfile(REFERENCE), reason="the reference pack is not on this machine")
def test_a_reference_shaped_pack_opens_no_primary(env, monkeypatch):
    """The shape of the cockpit-only adopter's pack: runtime worktree, a held-branch suffix, an own branch prefix, no
    markers. Read from its file without loading it (its paths are another machine's)."""
    import yaml
    raw = yaml.safe_load(open(REFERENCE, encoding="utf-8"))
    assert raw["runtime"] == "worktree"
    linked = load(LINKED)
    name = linked["repos"]["repos"][0]["name"]
    shaped = {**linked, "branch_prefix": raw["branch_prefix"], "worker_branch_prefixes": raw.get("worker_branch_prefixes") or [],
              "egress": {**(linked.get("egress") or {}), "card_repos_only": bool((raw.get("egress") or {}).get("card_repos_only"))}}
    from cockpitlib.ops import worktree_add
    monkeypatch.setenv("COCKPIT_PACK", LINKED)
    ticket = f"{linked['jira_project']}-4110"
    made = worktree_add(shaped, ticket, name)
    assert not [n for _d, _s, files in os.walk(env["root"] / "wt") for n in files if n.endswith(".mounted")]
    card = place_card(linked["board"], f"{ticket}: work", "worker-1", "ready", ticket=ticket, pack=linked, repos=[name], kind="worker")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("HERMES_KANBAN_TASK", card)
    source = env["root"] / "repos" / name
    _git(source, "checkout", "-q", "-B", f"{raw['branch_prefix']}/someone-elses")   # even on a worker-prefixed branch
    assert egress._mounted_checkouts(shaped) == []
    assert _edit(shaped, source / "x") == "blocked" and _edit(shaped, os.path.join(made[0], "x")) == ""
