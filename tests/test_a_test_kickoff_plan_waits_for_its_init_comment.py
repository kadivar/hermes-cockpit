# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A Test kickoff's plan is not offered for the human's go before its run's init comment was written: the go is
refused, the Inbox offers Send back, and the housekeeping sends the tester back. Only where the pack posts test reports
from a Test kickoff (testflow.test_run_posts: kickoff), only on the kickoff's own card: a tester phase inside a dev flow,
a supervisor card and a worker are never asked for an init. The run's review keeps its own gate. Both fixture packs."""

import json
import os

import pytest

from cockpitlib.errors import Conflict
from cockpitlib.pack import load
from tests.support import words
from tests.test_browser_standard import PACKS, _test_kickoff
from tests.test_slots_plan_gate_and_privileged_lend import _block, _comments, _copy_pack, _status

PLAN = "Test plan ready: 3 scenarios (2/1/0) on staging. go?"


def _posting(pack_file, tmp_path, monkeypatch, send_back=None):
    """The fixture pack with test_run_posts: kickoff (and send_back when given), bound as the pack in force."""

    def change(data, _dir):
        flow = data.setdefault("testflow", {})
        flow["test_run_posts"] = "kickoff"
        if send_back is not None:
            flow["send_back"] = send_back

    path = _copy_pack(pack_file, tmp_path, change)
    monkeypatch.setenv("COCKPIT_PACK", path)
    return load(path)


def _intent(ticket: str, seq: str, kind: str, card: str, status: str = "pending") -> None:
    from cockpitlib.intents import path_of

    path = path_of(f"{ticket}/{seq}-{kind}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    record = {"id": f"{ticket}/{seq}-{kind}", "type": kind, "card_id": card, "ticket": ticket, "status": status}
    open(path, "w", encoding="utf-8").write(json.dumps(record))


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_plan_waits_for_the_init_and_the_go_is_refused_until_it_is_written(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.acts import answer_card
    from cockpitlib.test_flow import NO_INIT, run_not_ready

    pack = _posting(pack_file, tmp_path, monkeypatch)
    ticket = f"{pack['tracker']['project']}-461"
    card = _test_kickoff(pack, ticket, chrome=False)
    assert run_not_ready(pack, ticket, PLAN, card=card) == [NO_INIT]
    _block(pack["board"], card, PLAN)
    with pytest.raises(Conflict, match="init comment is not written"):
        answer_card(pack, card, "go")
    # another kind of intent, or another card's comment, is no init of this run
    _intent(ticket, "001", "pr-review-submit", card)
    _intent(ticket, "002", "tracker-comment", "t_another_card")
    assert run_not_ready(pack, ticket, PLAN, card=card) == [NO_INIT]
    # the init written from this card, in any status (a dropped one was written too): the plan may have its go
    _intent(ticket, "003", "tracker-comment", card, status="dropped")
    assert run_not_ready(pack, ticket, PLAN, card=card) == []
    answer_card(pack, card, "go")
    assert _status(pack["board"], card) in ("ready", "todo")


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_housekeeping_sends_a_plan_without_its_init_back(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.housekeeping import _send_back_testers

    pack = _posting(pack_file, tmp_path, monkeypatch, send_back=0)
    ticket = f"{pack['tracker']['project']}-462"
    card = _test_kickoff(pack, ticket, chrome=False)
    _block(pack["board"], card, PLAN)
    assert _send_back_testers(pack) == 1
    said = [text for text in _comments(pack["board"], card) if "Not ready for the human's go" in text]
    assert said and "init comment is not written" in said[-1] and "tracker-comment" in said[-1]
    assert _status(pack["board"], card) in ("ready", "todo")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dev_tester_a_supervisor_card_and_a_worker_are_never_asked_for_an_init(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.kanban import place_card
    from cockpitlib.test_flow import run_not_ready

    pack = _posting(pack_file, tmp_path, monkeypatch)
    ticket = f"{pack['tracker']['project']}-463"
    chain = place_card(pack["board"], f"{ticket}: tester", "tester-1", "ready", kind="tester", ticket=ticket, pack=pack)
    release = place_card(
        pack["board"],
        f"{ticket}: chrome-qa",
        "tester-1",
        "ready",
        kind="test",
        ticket=ticket,
        pack=pack,
        scope="release",
        body="policy: release\n",
    )
    worker = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready", ticket=ticket, pack=pack)
    for card in (chain, release, worker):
        assert run_not_ready(pack, ticket, PLAN, card=card) == [], card


@pytest.mark.parametrize("pack_file", PACKS)
def test_without_test_run_posts_and_outside_the_plan_nothing_asks_for_an_init(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.test_flow import NO_INIT, run_not_ready

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    plain = load(pack_file)
    ticket = f"{plain['tracker']['project']}-464"
    card = _test_kickoff(plain, ticket, chrome=False)
    assert run_not_ready(plain, ticket, PLAN, card=card) == []  # the pack posts no test report: there is no init
    pack = _posting(pack_file, tmp_path, monkeypatch)
    assert run_not_ready(pack, ticket, PLAN) == []  # without the card: no kind to tell
    assert run_not_ready(pack, ticket, "Which account should row 3 use?", card=card) == []
    # the run's review keeps its own gate: the init is the plan's, never a review's reason
    review = words.worded(pack, "Run 001 ready for your review: 1 pass")
    assert NO_INIT not in run_not_ready(pack, ticket, review, card=card)


def test_the_inbox_names_the_missing_init():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    page = open(os.path.join(root, "desktop", "src", "views", "inbox.js"), encoding="utf-8").read()
    assert "'(no init comment)'" in page and "Send back: write the init first" in page
