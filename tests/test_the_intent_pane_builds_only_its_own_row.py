# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An open intent pane asks for its one row every few seconds: it reads the PRs and CI of that intent's ticket alone,
and shows the row exactly as the list shows it, the chain with the intents around it included."""

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS, _client


def _outbox_of_two_tickets(pack) -> dict:
    """{ticket: ids}: on each, a push and the PR that is chained after it."""
    from cockpitlib.outbox import create

    repo = pack["repos"]["repos"][0]["name"]
    made = {}
    for number in (1801, 1802):
        ticket = f"{pack['tracker']['project']}-{number}"
        branch = f"work/{number}"
        push = create(pack, ticket, "push-branch", "c", "ship", {"repo": repo, "branch": branch, "sha": "a" * 40})
        opened = create(
            pack, ticket, "open-pr", "c", "open", {"repo": repo, "branch": branch, "title": "t", "body": "b"}
        )
        assert opened["payload"]["after"] == push["id"]
        made[ticket] = [push["id"], opened["id"]]
    return made


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_intent_pane_shows_the_row_the_list_shows(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    made = _outbox_of_two_tickets(load(pack_file))
    client = _client()

    listed = {row["id"]: row for row in client.get("/list").json()["rows"]}

    assert set(listed) == {iid for ids in made.values() for iid in ids}
    for iid, row in listed.items():
        shown = client.get("/intent", params={"id": iid}).json()
        assert {key: shown.get(key) for key in row} == row
    assert client.get("/intent", params={"id": "no-such-intent"}).status_code == 404


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_intent_pane_reads_the_prs_and_ci_of_its_ticket_alone(env, pack_file, monkeypatch):
    from cockpitlib import ci_watch, pr_watch

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    made = _outbox_of_two_tickets(load(pack_file))
    ticket, ids = next(iter(made.items()))
    prs, checks = [], []
    real_prs, real_state = pr_watch.prs_of, ci_watch.state_for
    monkeypatch.setattr(pr_watch, "prs_of", lambda name, *rest: prs.append(name) or real_prs(name, *rest))
    monkeypatch.setattr(ci_watch, "state_for", lambda name, *rest: checks.append(name) or real_state(name, *rest))

    assert _client().get("/intent", params={"id": ids[1]}).status_code == 200

    assert prs == [ticket]
    assert checks == [ticket]
