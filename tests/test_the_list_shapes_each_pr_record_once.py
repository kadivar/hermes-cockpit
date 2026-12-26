# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A list row names its intent's PR and the ticket's PRs. Both come from one record, which is read into the pages' shape
once per list, and the Desktop asks for the list every few seconds: a long one stays well inside that."""

import json
import os

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS, _client


def _comments(count: int) -> list:
    return [{"id": f"inline:{n}", "author": "r", "body": f"**note {n}**<br>see `x`"} for n in range(count)]


def _outbox(pack, tickets: int, intents: int, comments: int) -> None:
    """On each ticket one PR with comments, and intents that all name it."""
    from cockpitlib.outbox import create
    from cockpitlib.paths import outbox_of
    from cockpitlib.pr_watch import record_path

    repo = pack["repos"]["repos"][0]["name"]
    for number in range(1, tickets + 1):
        ticket = f"{pack['tracker']['project']}-{2000 + number}"
        path = record_path(ticket, repo, number)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        record = {
            "repo": repo,
            "number": number,
            "state": "open",
            "head_sha": "a" * 40,
            "author": "someone",
            "title": "t",
            "new": _comments(comments),
            "replies": _comments(2),
            "last_check": "2026-01-01T00:00:00Z",
        }
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        first = create(pack, ticket, "pr-comment", "c", "s", {"repo": repo, "number": number, "body": "b"})
        with open(outbox_of(*f"{first['id']}.json".split("/")), encoding="utf-8") as handle:
            written = json.load(handle)
        for copy in range(1, intents):
            iid = first["id"].replace("001-", f"{copy + 1:03d}-")
            with open(outbox_of(*f"{iid}.json".split("/")), "w", encoding="utf-8") as handle:
                json.dump({**written, "id": iid}, handle)


@pytest.mark.parametrize("pack_file", PACKS)
def test_one_list_shapes_each_pr_record_once(env, pack_file, monkeypatch):
    from cockpitlib import pr_watch

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    _outbox(load(pack_file), tickets=3, intents=4, comments=2)
    shaped = []
    real = pr_watch.normal
    monkeypatch.setattr(pr_watch, "normal", lambda record: shaped.append(record["number"]) or real(record))

    rows = _client().get("/list").json()["rows"]

    assert sorted(shaped) == [1, 2, 3]
    assert len(rows) == 12
    for row in rows:
        [ticket_pr] = row["prs"]
        assert row["pr"]["head_sha"] == "a" * 40 and row["pr"]["author"] == "someone"
        assert row["pr"]["number"] == ticket_pr["number"]
        assert len(row["pr"]["new"]) == 2
        assert "<strong>" in ticket_pr["replies"][0]["html"]
        assert "new" not in ticket_pr and "head_sha" not in ticket_pr


def test_a_long_list_shapes_each_record_once_on_every_poll(env, monkeypatch):
    from cockpitlib import pr_watch

    monkeypatch.setenv("COCKPIT_PACK", PACKS[0])
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    _outbox(load(PACKS[0]), tickets=20, intents=21, comments=50)
    client = _client()
    assert len(client.get("/list").json()["rows"]) == 420
    shaped = []
    real = pr_watch.normal
    monkeypatch.setattr(pr_watch, "normal", lambda record: shaped.append(record["number"]) or real(record))

    client.get("/list")

    assert len(shaped) <= 20
