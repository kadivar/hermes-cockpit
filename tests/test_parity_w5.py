"""The aggregate fix set of 2026-10-28, item by item. Both fixture packs; every new behaviour sits under a setting or fires only
where the kernel contradicted its own documented intent."""
import json
import os
import shutil
import sqlite3

import pytest
import yaml

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.boards import put_card, raw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (os.path.join(ROOT, "packs", "acme", "pack.yaml"), os.path.join(ROOT, "packs", "bravo", "pack.yaml"))


def _copy_pack(pack_file, tmp_path, change) -> str:
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    data = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    change(data, copied)
    (copied / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return str(copied / "pack.yaml")


def _wide(data, _dir):
    data.update(seats={**data["seats"], "slots": 3})


def _by_slot(data, _dir):
    _wide(data, _dir)
    data.update(lanes={"by_slot": True})


def _age(slug, card, when):
    connection = raw(slug)
    connection.execute("update tasks set created_at = ? where id = ?", (when, card))
    connection.commit()
    connection.close()


# 1. one lane set per ticket

@pytest.mark.parametrize("pack_file", PACKS)
def test_a_ticket_whose_slot_was_released_goes_back_to_the_seat_that_last_worked_it(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.lanes import free_lane
    from cockpitlib.settings import frozen_path
    from cockpitlib.slots import write_owner, write_ticket
    base = load(_copy_pack(pack_file, tmp_path / "plain", _wide))
    pack_path = _copy_pack(pack_file, tmp_path, _by_slot)
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    ticket = "TASK-71"
    older = put_card(pack["board"], f"{ticket}: work", "worker-2", "done")
    newer = put_card(pack["board"], f"{ticket}: rework", "worker-3", "done")
    _age(pack["board"], older, 100)
    _age(pack["board"], newer, 200)
    put_card(pack["board"], f"{ticket}: tester", "tester-3", "done")
    write_owner(3, "free")                  # the slot is released: slot_of finds nothing
    write_ticket(3, ticket)
    busy = {"worker-1": 0, "worker-3": 4, "tester-1": 0, "tester-3": 4}
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-3"      # the newest card of the kind, not the least loaded
    assert free_lane("tester", pack, busy, ticket=ticket) == "tester-3"
    assert free_lane("reviewer", pack, {}, ticket=ticket) == "reviewer"      # pooled kinds are unchanged
    assert free_lane("worker", pack, busy, ticket="TASK-72") == "worker-1"   # a ticket without cards: the least loaded
    assert free_lane("worker", base, busy, ticket=ticket) == "worker-1"      # without the setting: the least loaded
    write_owner(1, "lane:worker-1")                                          # a live slot still wins over the history
    write_ticket(1, ticket)
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-1"
    write_owner(1, "free")
    os.makedirs(os.path.dirname(frozen_path()), exist_ok=True)
    json.dump(["worker-3"], open(frozen_path(), "w", encoding="utf-8"))
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-2"      # frozen: the next newest seat of the ticket
    json.dump(["worker-3", "worker-2"], open(frozen_path(), "w", encoding="utf-8"))
    assert free_lane("worker", pack, busy, ticket=ticket) == "worker-1"      # none left: the least loaded


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_tester_fallback_is_the_least_loaded_seat_not_the_first(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.housekeeping import _tester_lane
    from cockpitlib.kanban import db_path
    pack_path = _copy_pack(pack_file, tmp_path, _wide)
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    put_card(pack["board"], "TASK-73: test", "tester-1", "ready")
    put_card(pack["board"], "TASK-74: test", "tester-1", "running")
    connection = sqlite3.connect(f"file:{db_path(pack['board'])}?mode=ro", uri=True)
    try:
        assert _tester_lane(connection, "TASK-75", pack) == "tester-2"
        assert _tester_lane(connection, "TASK-73", pack) == "tester-1"   # the tester already on the ticket
    finally:
        connection.close()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_handoff_under_by_slot_keeps_the_chain_on_the_slots_seats(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.acts import session_handoff
    from cockpitlib.kanban import board_cards
    from cockpitlib.slots import write_owner, write_ticket
    pack_path = _copy_pack(pack_file, tmp_path, _by_slot)
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    write_owner(2, "human")
    write_ticket(2, "TASK-76")
    put_card(pack["board"], "TASK-77: work", "worker-1", "ready")   # worker-2 is not the least loaded by accident
    assert session_handoff(pack, 2, "").endswith("lane:worker-2")
    seats = {card["assignee"] for card in board_cards(pack["board"]) if card["ticket"] == "TASK-76"}
    assert {"worker-2", "tester-2"} <= seats


# 2. one open card per intent

def _client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from dashboard.cockpit.api import router
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _comments(board, card):
    from cockpitlib.kanban import db_path
    connection = sqlite3.connect(f"file:{db_path(board)}?mode=ro", uri=True)
    rows = [row[0] for row in connection.execute("select body from task_comments where task_id = ?", (card,))]
    connection.close()
    return rows


def _status(board, card):
    from cockpitlib.kanban import board_cards
    return next(item["status"] for item in board_cards(board) if item["id"] == card)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_second_instruction_for_an_intent_goes_onto_the_card_that_already_carries_it(env, pack_file, monkeypatch):
    from cockpitlib import refusals
    from cockpitlib.gate import recard, return_intent
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.kanban import BoardWrites, board_cards, open_holder, open_twin
    from cockpitlib.outbox import create
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    ticket = f"{pack['jira_project']}-81"
    intent = create(pack, ticket, "ticket-done", "worker-1", "done", {})
    iid = intent["id"]
    first = return_intent(pack, iid, "write more", assignee="worker-1")["returned"]["card"]
    assert first and open_holder(pack["board"], iid) == first
    assert open_twin(pack["board"], "rework", ticket) == first                      # the kickoff's twin check still finds it
    writes = BoardWrites(pack["board"])
    writes.block(first, "waiting for the human")
    writes.flush()
    again = return_intent(pack, iid, "and the table", assignee="worker-1")["returned"]
    assert again["card"] == first                                                     # no second owner
    assert any("and the table" in line for line in _comments(pack["board"], first))
    assert _status(pack["board"], first) == "ready"                                   # a waiting holder is woken
    rework = [card for card in board_cards(pack["board"]) if card["ticket"] == ticket and card["flow"] == "rework"]
    assert len(rework) == 1
    # recard: the housekeeping step sees the holder and makes nothing
    kept = load_intent(iid)
    kept["returned"]["card"] = ""
    save(kept)
    assert recard(pack) == "1" and load_intent(iid)["returned"]["card"] == first
    assert len([card for card in board_cards(pack["board"]) if card["ticket"] == ticket]) == 1
    # a refusal of an amend of the same intent: Send back lands on the holder too
    refusals.record(ticket, "ticket-done", "", "worker-1", "the summary is thin", intent=iid)
    key = refusals.unresolved(pack)[0]["key"]
    answer = _client().post("/refusal-send-back", json={"key": key, "note": "say what changed"}).json()
    assert answer["card_id"] == first and "already carries" in answer["out"]
    assert any("say what changed" in line for line in _comments(pack["board"], first))
    assert refusals.unresolved(pack) == []
    # a refusal at create has no intent: a card as before
    refusals.record(ticket, "jira-comment", "", "tester-2", "no table")
    key = refusals.unresolved(pack)[0]["key"]
    made = _client().post("/refusal-send-back", json={"key": key}).json()["card_id"]
    assert made != first and _status(pack["board"], made) in ("ready", "todo")
    # the holder done: the next return makes a new card
    writes.complete(first, result="done")
    writes.flush()
    assert open_holder(pack["board"], iid) == ""
    monkeypatch.setattr("cockpitlib.gate.iso", lambda: "2026-10-28T23:59:59Z")   # a return in a later second than the first
    assert return_intent(pack, iid, "once more", assignee="worker-1")["returned"]["card"] not in ("", first)


# 3. a returned intent keeps an owner until it is amended

@pytest.mark.parametrize("pack_file", PACKS)
def test_a_returned_intent_whose_cards_ended_without_an_amend_gets_one_close_out_card(env, pack_file, monkeypatch):
    from cockpitlib import housekeeping
    from cockpitlib.gate import closeout_returned, return_intent
    from cockpitlib.intents import load as load_intent, save
    from cockpitlib.kanban import BoardWrites, board_cards, open_holder
    from cockpitlib.outbox import create
    from cockpitlib.owners import own
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    board = pack["board"]
    ticket = f"{pack['jira_project']}-82"
    writes = BoardWrites(board)
    iid = create(pack, ticket, "ticket-done", "tester-1", "done", {})["id"]   # written by a tester: the close-out goes to a tester seat
    card = return_intent(pack, iid, "write more", assignee="tester-1")["returned"]["card"]
    behind = put_card(board, f"{ticket}: tester", "tester-1", "running")
    kept = load_intent(iid)
    kept["returned"]["chain"] = [["tester-1", behind]]
    save(kept)
    assert closeout_returned(pack) == "0"                                       # the rework card is still open
    writes.complete(card, result="done")
    writes.flush()
    assert closeout_returned(pack) == "0"                                       # a card behind it is still open
    writes.complete(behind, result="tested")
    writes.flush()
    assert closeout_returned(pack) == "1"
    made = load_intent(iid)["returned"]["closeout"]["card"]
    closeout = next(item for item in board_cards(board) if item["id"] == made)
    assert closeout["assignee"].startswith("tester") and closeout["status"] in ("ready", "todo")
    assert f"amend {iid}" in closeout["body"] and card in closeout["body"] and behind in closeout["body"] and "write more" in closeout["body"]
    assert open_holder(board, iid) == made                                      # it carries the intent: a send back lands on it
    assert closeout_returned(pack) == "0"                                       # one per return
    writes.complete(made, result="dropped")
    writes.flush()
    assert closeout_returned(pack) == "0"                                       # and none after it ended either
    # an amend resolved the return: nothing to close out
    other = create(pack, ticket, "ticket-done", "worker-1", "done", {})["id"]
    second = return_intent(pack, other, "more", assignee="worker-1")["returned"]["card"]
    writes.complete(second, result="done")
    writes.flush()
    kept = load_intent(other)
    kept["returned"]["resolved"] = "2026-10-28T12:00:00Z"
    save(kept)
    assert closeout_returned(pack) == "0"
    # a ticket a plugin runs is left to the plugin; a board that refuses the card keeps the reason and the step goes on
    third_ticket = f"{pack['jira_project']}-83"
    third = create(pack, third_ticket, "ticket-done", "worker-1", "done", {})["id"]
    writes.complete(return_intent(pack, third, "more", assignee="worker-1")["returned"]["card"], result="done")
    writes.flush()
    own("supervisor", [third_ticket])
    assert closeout_returned(pack) == "0"
    own("supervisor", [])
    with monkeypatch.context() as patched:
        def refused(*_args, **_kwargs):
            raise CockpitError("board down")
        patched.setattr("cockpitlib.kanban.place_card", refused)
        assert closeout_returned(pack) == "0" and load_intent(third)["returned"]["closeout_error"] == "board down"
    assert closeout_returned(pack) == "1" and "closeout_error" not in load_intent(third)["returned"]
    assert "closeout-returned" in dict(housekeeping.STEPS)


# 4. a thread row that says "changed differently, explained, the reviewer closes it"

@pytest.mark.parametrize("pack_file", PACKS)
def test_an_answered_row_replies_and_leaves_the_thread_open(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib import patchapply
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    manifest = tmp_path / "threads.json"
    manifest.write_text(json.dumps([
        {"n": 1, "comment_id": 4000, "thread": "PRRT_4000", "type": "Code"},
        {"n": 2, "comment_id": 4010, "thread": "PRRT_4010", "type": "Answered", "reply": f"done with a token instead, see {pack['name']}"},
        {"n": 3, "comment_id": 4020, "thread": "PRRT_4020", "type": "Deferred", "reply": "later"},
    ]), encoding="utf-8")
    found = patchapply.rows(str(manifest))
    answered = found[1]
    assert answered["react"] is False and answered["resolve"] is False and answered["reply"].startswith("done with a token")
    assert found[0]["react"] and found[0]["resolve"]
    planned = patchapply.actions(found)
    assert planned[1] == {"id": "PRRT_4010", "react": False, "resolve": False, "reply": True, "leave_open": True, "body": answered["reply"]}
    assert patchapply.leave_open(answered, False) and not patchapply.leave_open(found[0], False)
    assert patchapply.counts(found)["Answered"] == 1
    text = patchapply.body({"repo": "r", "number": 7, "sha": "abc1234567", "branch": "b"}, found)
    assert "1 code · 0 housekeeping · 1 deferred · 1 answered." in text and "| 2 | `4010` |  | Answered | reply, stays open |" in text
    # an Answered row needs its reply; a Code row with a reply is still refused, now with the remedy
    for rows, message in (([{"comment_id": 1, "type": "Answered"}], "an Answered row is answered with a reply"),
                          ([{"comment_id": 1, "type": "Code", "reply": "no"}], "no reply; type it Answered")):
        manifest.write_text(json.dumps(rows), encoding="utf-8")
        with pytest.raises(CockpitError, match=message):
            patchapply.rows(str(manifest))
    # the three older types read exactly as before
    manifest.write_text(json.dumps([{"n": 1, "comment_id": 1, "thread": "T1", "type": "Code"}, {"n": 2, "comment_id": 2, "thread": "T2", "type": "GitHub housekeeping"},
                                    {"n": 3, "comment_id": 3, "thread": "T3", "type": "Deferred", "reply": "later"}]), encoding="utf-8")
    old = patchapply.rows(str(manifest))
    assert [(row["react"], row["resolve"]) for row in old] == [(True, True), (True, True), (False, False)]
    assert "1 code · 1 housekeeping · 1 deferred." in patchapply.body({"repo": "r", "number": 7}, old)


# 5. an advisor line that cannot be read is recorded, refused clearly, and holds the plan gate

@pytest.mark.parametrize("pack_file", PACKS)
def test_an_unread_advisor_line_holds_the_plan_gate_even_when_the_board_refuses_the_write(env, pack_file, monkeypatch, capsys):
    from cockpitlib.advise import advise, calls
    from cockpitlib.cli import main
    from cockpitlib.kanban import BoardWrites, board_cards, place_card
    from cockpitlib.plan import init
    from cockpitlib.plangate import gate
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    entry = pack["advisor"]["checkpoints"]["C0"]
    answers = entry["answers"]
    ticket = f"{pack['jira_project']}-84"
    init(ticket, "plan", "go")
    card = place_card(pack["board"], f"{ticket}: work", "worker-1", "ready")
    assert gate(pack, card) == "auto"

    def refused(_self):
        raise CockpitError("hermes board helper failed: delegate_task child contexts cannot mutate Kanban tasks or boards")
    with monkeypatch.context() as patched:
        patched.setattr(BoardWrites, "flush", refused)
        result = advise(pack, "C0", ticket=ticket, card=card, said="ADVISOR: C0 = FINE")
    assert result["ok"] is False and result["board"].startswith("not written: hermes board helper failed")
    assert f"names none of {', '.join(answers)}" in result["reason"] and f"C0=<{'|'.join(answers)}>" in result["reason"]
    assert calls(ticket)[-1]["verdict"] == "" and calls(ticket)[-1]["card"] == card         # recorded all the same
    assert {item["id"]: item["status"] for item in board_cards(pack["board"])}[card] == "ready"   # the block never landed
    assert gate(pack, card) == "human"                                                          # the gate holds anyway
    with monkeypatch.context() as patched:                                                      # the CLI prints and exits 1
        patched.setattr(BoardWrites, "flush", refused)
        assert main(["advise", "C0", "--ticket", ticket, "--card", card, "--said", "C0 = FINE"]) == 1
        printed = capsys.readouterr().out
        assert '"board": "not written' in printed and '"ok": false' in printed
        assert main(["advise", "C0", "--ticket", ticket, "--card", card, "--said", f"ADVISOR: C0={answers[0]}"]) == 0   # read: exit 0
    assert gate(pack, card) == "auto"                                                           # a later line that reads releases it
    written = advise(pack, "C0", ticket=ticket, card=card, said=f"C0={answers[0]}")
    assert written["ok"] and written["board"] == "written"
    holding = (entry.get("block_on") or answers[1:])[0]
    advise(pack, "C0", ticket=ticket, card=card, said=f"C0={holding}")
    assert gate(pack, card) == "human"                                                          # a holding verdict holds
    advise(pack, "C0", ticket=ticket, card=card, said=f"C0={answers[0]}")
    assert gate(pack, card) == "human"                                                          # and stays held, as before
