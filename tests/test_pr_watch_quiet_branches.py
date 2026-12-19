# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pull-request watch keeps following a PR until it has really left: a registered PR whose ticket is acknowledged
but not merged stays, one that is merged goes, an entry that names no PR is skipped, and a PR already asked for a
re-review does not get a second card."""

import json
import os
import time

import pytest

from cockpitlib import plugin_api, pr_watch
from cockpitlib.outbox import create
from cockpitlib.pack import load
from cockpitlib.paths import qa, watch_dir
from tests.support.both_packs import PACKS


def _record(ticket, repo, number, **fields):
    path = pr_watch.record_path(ticket, repo, number)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump({"repo": repo, "number": number, **fields}, open(path, "w", encoding="utf-8"))
    return path


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_registered_pr_leaves_the_watch_only_when_its_ticket_is_acknowledged_and_the_pr_is_merged(
    env, pack_file, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    project = pack["tracker"]["project"]
    one, two = f"{project}-2201", f"{project}-2202"
    assert (
        plugin_api.watch_prs(
            "supervisor",
            [{"ticket": one, "repo": "orders", "number": 7}, {"ticket": two, "repo": "orders", "number": 8}],
        )
        == 2
    )
    for ticket, number in ((one, 7), (two, 8)):
        create(pack, ticket, "ticket-done", "pr-watch", "every PR merged", {"repo": "orders", "number": number})
    _record(one, "orders", 7, state="open")
    _record(two, "orders", 8, state="merged", merged=True)
    assert pr_watch._settled(one, "orders", 7) is False and pr_watch._settled(two, "orders", 8) is True
    assert pr_watch._settled(one, "orders", 99) is False
    shown = [key for key in pr_watch.watched() if key[1] == "orders"]
    assert (one, "orders", 7) in shown and (two, "orders", 8) not in shown


def test_a_registered_entry_that_names_no_ticket_repo_or_number_is_not_watched(bare):
    folder = os.path.join(watch_dir(), "owners", "prs")
    os.makedirs(folder)
    entries = [
        {"repo": "orders", "number": 3},
        {"ticket": "TASK-2203", "number": 3},
        {"ticket": "TASK-2203", "repo": "orders"},
        {"ticket": "TASK-2203", "repo": "orders", "number": 4},
    ]
    json.dump({"at": time.time(), "prs": entries}, open(os.path.join(folder, "supervisor.json"), "w", encoding="utf-8"))
    assert [key for key in pr_watch.watched() if key[1] == "orders"] == [("TASK-2203", "orders", 4)]


def test_two_plugins_that_carry_the_same_ticket_on_one_pr_make_one_merge_row_naming_it_once(bare):
    ready = {"ticket": "TASK-2204", "repo": "orders", "number": 5, "ready": True}
    assert plugin_api.watch_prs("supervisor", [ready]) == 1
    assert plugin_api.watch_prs("second", [ready, {**ready, "ticket": "TASK-2205"}]) == 2
    for ticket in ("TASK-2204", "TASK-2205"):
        _record(ticket, "orders", 5, state="open", title="the work")
    rows = pr_watch.merge_ready()
    assert [(row["repo"], row["number"], row["tickets"]) for row in rows] == [("orders", 5, ["TASK-2204", "TASK-2205"])]


def test_a_ticket_waits_for_a_merge_only_while_one_of_its_pr_records_is_open_json(bare):
    folder = os.path.join(qa(), "TASK-2206", "pr")
    os.makedirs(folder)
    _record("TASK-2206", "orders", 1, state="merged", merged=True)
    open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8").write(json.dumps({"repo": "x", "number": 2}))
    _record("TASK-2207", "orders", 2, state="open")
    _record("TASK-2208", "orders", 3, state="closed")
    assert pr_watch.open_pr_tickets() == {"TASK-2207"}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pr_asked_for_a_rereview_twice_keeps_its_one_open_card(env, pack_file, monkeypatch):
    from cockpitlib.kanban import board_cards

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-2209"
    record = pr_watch.normal(
        {
            "ticket": ticket,
            "repo": "api",
            "number": 9,
            "role": "reviewer",
            "state": "open",
            "head_sha": "c" * 40,
            "reviewed_sha": "d" * 40,
            "url": "https://example.test/api/pull/9",
            "head": "work/x",
        }
    )
    first = pr_watch._rereview(pack, record, time.time(), force=True)
    again = pr_watch.normal(dict(record, rereview={}))
    second = pr_watch._rereview(pack, again, time.time(), force=True)
    assert first and second == first
    assert again["rereview"]["card"] == first and again["rereview"]["head"] == "c" * 40
    cards = [card for card in board_cards(pack["board"]) if ticket in card["title"]]
    assert [card["id"] for card in cards] == [first]
