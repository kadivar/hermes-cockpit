# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With forge.find_ticket_prs a ticket's open PRs are found on the forge by its key, in a title or a head branch, PRs
someone else opened included, and the human picks which to watch. The find only reads; the add writes the smallest
record the watch follows, never over one that is there, and refuses a ticket or a repo that is a path."""

import json
import os
import shutil

import pytest
import yaml

from cockpitlib.errors import CockpitError
from cockpitlib.forges import base
from cockpitlib.forges.github import Wrapped
from cockpitlib.forges.local import LocalForge
from cockpitlib.pack import load
from tests.support.both_packs import PACKS, _client


def _on(pack_file, tmp_path) -> str:
    """A copy of the fixture with the key on and a forge kept in files, so the routes read it with no network."""
    folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), folder)
    raw = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    local = {"root": str(tmp_path / "forge")}
    raw["forge"] = {**(raw.get("forge") or {}), "kind": "local", "local": local, "find_ticket_prs": True}
    (folder / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(folder / "pack.yaml")


def _seeded(pack, ticket):
    """Open PRs of two repos, by someone else and by the human, naming the ticket or another one; and a closed one."""
    forge = LocalForge(pack)
    forge.create_pr("api", f"{ticket}: fix the reader", "", "work/one", "main", author="someone")
    forge.create_pr("api", "Unrelated title", "", f"feature/{ticket.lower()}-tidy", "main", author="other")
    forge.create_pr("api", f"{ticket}0: a longer key", "", "work/three", "main", author="someone")
    forge.create_pr("web", f"X{ticket} is not it", "", f"work/{ticket}2", "main")
    forge.create_pr("web", f"[{ticket}] the page", "", "work/five", "main", author="someone")
    closed = forge.create_pr("web", f"{ticket} closed", "", "work/six", "main", author="someone")
    with forge._change("web") as data:
        data["pulls"][str(closed["number"])]["state"] = "closed"
    return forge


def _numbers(rows):
    return [(row["repo"], row["number"]) for row in rows]


@pytest.mark.parametrize("pack_file", PACKS)
def test_candidates_name_the_ticket_in_a_title_or_a_branch_and_no_other_ticket(bare, pack_file, tmp_path, monkeypatch):
    from cockpitlib.ticket_prs import find_ticket_prs

    copy = _on(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", copy)
    pack = load(copy)
    ticket = f"{pack['tracker']['project']}-10"
    _seeded(pack, ticket)
    found = find_ticket_prs(pack, ticket)
    assert _numbers(found) == [("api", 1), ("api", 2), ("web", 2)], found
    first = found[0]
    assert first == {
        "repo": "api",
        "number": 1,
        "title": f"{ticket}: fix the reader",
        "url": f"local://{pack['forge']['org']}/api/pull/1",
        "author": "someone",
        "head_ref": "work/one",
        "watched": False,
    }
    assert found[1]["head_ref"] == f"feature/{ticket.lower()}-tidy", "a branch names it, in any case"


def test_a_closed_pr_is_no_candidate(bare, tmp_path):
    pack = {"forge": {"org": "example", "find_ticket_prs": True}}
    forge = LocalForge(pack, root=str(tmp_path / "forge"))
    made = forge.create_pr("api", "TASK-101 done", "", "work/a", "main")
    with forge._change("api") as data:
        data["pulls"][str(made["number"])]["state"] = "closed"
    from cockpitlib.ticket_prs import find_ticket_prs

    assert forge.search_prs("TASK-101") == [] and find_ticket_prs(pack, "TASK-101", forge) == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pr_with_a_record_is_shown_watched_and_is_not_written_again(bare, pack_file, tmp_path, monkeypatch):
    from cockpitlib.pr_watch import record_path
    from cockpitlib.ticket_prs import add_ticket_prs, find_ticket_prs

    copy = _on(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", copy)
    pack = load(copy)
    ticket = f"{pack['tracker']['project']}-10"
    _seeded(pack, ticket)
    path = record_path(ticket, "api", 1)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    kept = {"ticket": ticket, "repo": "api", "number": 1, "role": "reviewer", "state": "open", "title": "mine"}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(kept, handle)
    before = open(path, encoding="utf-8").read()
    assert [row["watched"] for row in find_ticket_prs(pack, ticket)] == [True, False, False]
    done = add_ticket_prs(
        pack, ticket, [{"repo": "api", "number": 1, "url": "elsewhere"}, {"repo": "web", "number": 2}]
    )
    assert done == {"ok": True, "ticket": ticket, "added": [["web", 2]], "kept": [["api", 1]]}
    assert open(path, encoding="utf-8").read() == before, "the record that was there is untouched"


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_added_pr_is_what_the_watch_then_follows(bare, pack_file, tmp_path, monkeypatch):
    from cockpitlib.pr_watch import record_path, watched
    from cockpitlib.ticket_prs import add_ticket_prs

    copy = _on(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", copy)
    pack = load(copy)
    ticket = f"{pack['tracker']['project']}-10"
    assert (ticket, "api", 7) not in watched()
    done = add_ticket_prs(pack, ticket, [{"repo": "api", "number": "7", "url": "local://x/api/pull/7"}])
    assert done["added"] == [["api", 7]] and (ticket, "api", 7) in watched()
    record = json.load(open(record_path(ticket, "api", 7), encoding="utf-8"))
    kept = {"ticket": ticket, "repo": "api", "number": 7, "url": "local://x/api/pull/7", "state": "open"}
    assert record == {**kept, "pack": pack["name"]}, "no role: the watch's next pass decides author or reviewer"
    again = add_ticket_prs(pack, ticket, [{"repo": "api", "number": 7}])
    assert again["added"] == [] and again["kept"] == [["api", 7]]
    assert json.load(open(record_path(ticket, "api", 7), encoding="utf-8")) == record


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_routes_find_and_add_with_the_key_on(bare, pack_file, tmp_path, monkeypatch):
    from cockpitlib.pr_watch import watched

    copy = _on(pack_file, tmp_path)
    monkeypatch.setenv("COCKPIT_PACK", copy)
    pack = load(copy)
    ticket = f"{pack['tracker']['project']}-10"
    _seeded(pack, ticket)
    client = _client()
    found = client.get("/ticket-prs", params={"ticket": ticket, "look": True}).json()
    assert found["enabled"] is True and _numbers(found["prs"]) == [("api", 1), ("api", 2), ("web", 2)]
    picked = [{"repo": row["repo"], "number": row["number"], "url": row["url"]} for row in found["prs"][:2]]
    added = client.post("/ticket-prs-add", json={"ticket": ticket, "prs": picked})
    assert added.status_code == 200 and added.json()["added"] == [["api", 1], ["api", 2]]
    assert {(ticket, "api", 1), (ticket, "api", 2)} <= set(watched())
    again = client.get("/ticket-prs", params={"ticket": ticket, "look": True}).json()["prs"]
    assert [row["watched"] for row in again] == [True, True, False]
    bad = client.post("/ticket-prs-add", json={"ticket": ticket, "prs": [{"repo": "../up", "number": 1}]})
    assert bad.status_code == 400 and "bad repo" in bad.json()["detail"]


@pytest.mark.parametrize(
    "ticket,prs",
    [
        ("../TASK-101", [{"repo": "api", "number": 1}]),
        ("TASK-101/x", [{"repo": "api", "number": 1}]),
        ("", [{"repo": "api", "number": 1}]),
        ("TASK-101", [{"repo": "../api", "number": 1}]),
        ("TASK-101", [{"repo": "group/api", "number": 1}]),
        ("TASK-101", [{"repo": "", "number": 1}]),
        ("TASK-101", [{"repo": 7, "number": 1}]),
        ("TASK-101", [{"repo": "api", "number": "1/../2"}]),
        ("TASK-101", [{"repo": "api", "number": 0}]),
        ("TASK-101", [{"repo": "api"}]),
        ("TASK-101", ["api-1"]),
        ("TASK-101", []),
        ("TASK-101", {"repo": "api", "number": 1}),
        ("TASK-101", [{"repo": "api", "number": 2}, {"repo": "..", "number": 1}]),
    ],
)
def test_a_path_like_ticket_or_repo_or_a_bad_pick_is_refused_and_nothing_is_written(bare, ticket, prs):
    from cockpitlib.paths import qa
    from cockpitlib.ticket_prs import add_ticket_prs

    with pytest.raises(CockpitError):
        add_ticket_prs({"forge": {"find_ticket_prs": True}}, ticket, prs)
    written = [os.path.join(top, name) for top, _dirs, files in os.walk(qa()) for name in files]
    assert written == [], "a refused pick writes nothing, not even its first good row"


@pytest.mark.parametrize("ticket", ["../TASK-101", "TASK-101/x", ""])
def test_a_path_like_ticket_is_refused_before_the_forge_is_asked(bare, ticket):
    from cockpitlib.ticket_prs import find_ticket_prs

    class Never:
        def search_prs(self, text):
            raise AssertionError("asked")

    with pytest.raises(CockpitError, match="bad ticket"):
        find_ticket_prs({"forge": {"find_ticket_prs": True}}, ticket, Never())


class _Answers(base.Forge):
    def __init__(self, rows):
        self.rows = rows

    def search_prs(self, text):
        return self.rows


def test_a_forge_row_with_a_path_for_a_repo_or_no_number_is_left_out(bare):
    from cockpitlib.ticket_prs import find_ticket_prs

    rows = [
        {"repo": "../api", "number": 1, "title": "TASK-101 a"},
        {"repo": "api", "number": None, "title": "TASK-101 b"},
        {"repo": "api", "number": "x", "title": "TASK-101 c"},
        "not a row",
        {"repo": "api", "number": 4, "title": "TASK-101 d", "head_ref": None},
        {"repo": "api", "number": 4, "title": "TASK-101 d again"},
    ]
    found = find_ticket_prs({"forge": {"find_ticket_prs": True}}, "TASK-101", _Answers(rows))
    assert [(row["repo"], row["number"], row["title"], row["head_ref"]) for row in found] == [
        ("api", 4, "TASK-101 d", "")
    ]


class _Down(base.Forge):
    def __init__(self, error):
        self.error = error

    def search_prs(self, text):
        raise self.error


@pytest.mark.parametrize("error", [CockpitError("gh api graphql: could not resolve host"), OSError("down"), ValueError])
def test_an_unreachable_forge_gives_an_empty_list(bare, error):
    from cockpitlib.ticket_prs import find_ticket_prs

    assert find_ticket_prs({"forge": {"find_ticket_prs": True}}, "TASK-101", _Down(error)) == []


def test_a_forge_without_search_gives_an_empty_list(bare):
    from cockpitlib.ticket_prs import find_ticket_prs

    class Bare(base.Forge):
        kind = "bare"

    with pytest.raises(base.Unsupported, match="the bare forge has no search"):
        Bare().search_prs("TASK-101")
    assert find_ticket_prs({"forge": {"find_ticket_prs": True}}, "TASK-101", Bare()) == []


def test_the_packs_own_forge_is_asked_when_none_is_handed(bare, tmp_path, monkeypatch):
    from cockpitlib import publish
    from cockpitlib.ticket_prs import find_ticket_prs

    pack = {"forge": {"org": "example", "find_ticket_prs": True}}
    forge = LocalForge(pack, root=str(tmp_path / "forge"))
    forge.create_pr("api", "TASK-101 x", "", "work/a", "main")
    monkeypatch.setattr(publish, "forge_for", lambda given: forge if given is pack else None)
    assert _numbers(find_ticket_prs(pack, "TASK-101")) == [("api", 1)]


def test_a_key_is_named_only_as_itself():
    from cockpitlib.ticket_prs import names

    assert names("TASK-10", "TASK-10: x") and names("TASK-10", "feature/task-10-tidy") and names("TASK-10", "[TASK-10]")
    assert not names("TASK-10", "TASK-101") and not names("TASK-10", "XTASK-10") and not names("TASK-10", "TASK-1")


def test_github_asks_one_search_for_titles_and_one_for_branches_and_merges_them():
    asked = []

    class Inner:
        org = "example"

        def get(self, path):
            return {}

        def graphql(self, query, variables):
            asked.append((query, variables))
            pull = {
                "number": 3,
                "title": "TASK-101 x",
                "url": "https://example.test/example/api/pull/3",
                "headRefName": "work/a",
                "author": {"login": "someone"},
                "repository": {"name": "api"},
            }
            return {"t": {"nodes": [pull, {}]}, "h": {"nodes": [pull, {**pull, "number": 4, "author": None}]}}

    forge = Wrapped(Inner())
    rows = forge.search_prs("TASK-101")
    assert [(row["repo"], row["number"], row["author"]) for row in rows] == [("api", 3, "someone"), ("api", 4, "")]
    assert rows[0] == {
        "repo": "api",
        "number": 3,
        "title": "TASK-101 x",
        "url": "https://example.test/example/api/pull/3",
        "author": "someone",
        "head_ref": "work/a",
    }
    ((query, variables),) = asked
    assert "search(query:$t" in query and "search(query:$h" in query and "mutation" not in query
    assert variables == {
        "t": 'is:pr is:open org:example "TASK-101" in:title',
        "h": "is:pr is:open org:example head:TASK-101",
    }


def test_github_with_an_empty_answer_finds_nothing():
    class Inner:
        org = "example"

        def graphql(self, query, variables):
            return {}

    assert Wrapped(Inner()).search_prs("TASK-101") == []
