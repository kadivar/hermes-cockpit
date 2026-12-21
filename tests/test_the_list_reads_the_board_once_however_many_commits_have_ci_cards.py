# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Outbox and Inbox list reads the board once, however many of its intents name a commit whose CI has cards: read
per intent, a long list takes longer than the Desktop waits for an answer. Each row still shows its cards' status."""

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS, _client


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_list_reads_the_board_once_and_shows_each_commits_card_status(env, pack_file, monkeypatch):
    from cockpitlib import ci_watch, kanban
    from cockpitlib.outbox import create
    from tests.support.boards import put_card

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-1701"
    repo = pack["repos"]["repos"][0]["name"]
    statuses = ("running", "done", "blocked")
    for number, status in enumerate(statuses, start=1):
        sha = f"{number}" * 40
        create(
            pack, ticket, "push-branch", f"c{number}", "ship", {"repo": repo, "branch": f"work/{number}", "sha": sha}
        )
        card = put_card(pack["board"], f"{ticket}: ci {number}", "analyst-1", status)
        ci_watch._write(
            ci_watch.record_path(ticket, repo, sha), {"state": "failed", "cards": {f"{number}-1": card}, "sha": sha}
        )

    reads = []
    real = kanban.board_cards
    monkeypatch.setattr(kanban, "board_cards", lambda *a, **k: reads.append(1) or real(*a, **k))
    rows = _client().get("/list").json()["rows"]

    assert len(reads) == 1
    shown = sorted((list(row["ci"]["card_status"].values()), row["ci"]["handled"]) for row in rows)
    assert shown == [(["blocked"], False), (["done"], True), (["running"], False)]
