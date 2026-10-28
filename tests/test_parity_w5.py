"""The aggregate fix set of 2026-10-28, item by item. Both fixture packs; every new behaviour sits under a setting or fires only
where the kernel contradicted its own documented intent."""
import json
import os
import pathlib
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


# 6. one browser per lane card

@pytest.mark.parametrize("pack_file", PACKS)
def test_under_browser_session_a_lanes_browser_exec_names_its_session_and_each_seat_has_its_own_harness(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.doctor import _harness_problems
    from cockpitlib.egress import check_tool
    from cockpitlib.setup import _write_seat_env, seat_harness_home
    plain = _copy_pack(pack_file, tmp_path / "plain", lambda data, _dir: None)
    pack_path = _copy_pack(pack_file, tmp_path, lambda data, _dir: data.update(lanes={"browser_session": True}))
    for wrong in ({"browser_session": "yes"}, {"browser_session": True, "other": 1}):
        with pytest.raises(CockpitError, match="lanes takes"):
            load(_copy_pack(pack_file, tmp_path / str(abs(hash(str(wrong)))), lambda data, _dir: data.update(lanes=wrong)))
    pack = load(pack_path)
    assert pack["lanes"] == {"browser_session": True}
    # the egress check: a lane without a session is refused with the session to pass; a session, the human, or a pack
    # without the setting are untouched
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    monkeypatch.delenv("COCKPIT_TICKET", raising=False)
    assert check_tool("browser_exec", {"code": "print(page_info())"}) == ""
    monkeypatch.setenv("COCKPIT_LANE", "tester-2")
    monkeypatch.setenv("COCKPIT_TICKET", "TASK-85")
    refused = check_tool("browser_exec", {"code": "print(page_info())"})
    assert refused.startswith("browser_exec needs a session") and 'session "tester-2-TASK-85"' in refused
    assert check_tool("browser_exec", {"code": "print(page_info())", "session": "tester-2-TASK-85"}) == ""
    assert check_tool("terminal", {"command": "ls"}) == ""
    monkeypatch.setenv("COCKPIT_PACK", plain)
    assert check_tool("browser_exec", {"code": "print(page_info())"}) == ""
    # the seat's .env: one BH_HOME line under the seat, written once, never over a person's or the pack's own
    folder = tmp_path / "profiles" / "tester-2"
    folder.mkdir(parents=True)
    env_path = str(folder / ".env")
    assert seat_harness_home(load(plain), env_path) == ""
    line = seat_harness_home(pack, env_path)
    assert line == f"BH_HOME={folder / 'browser-harness'}"
    _write_seat_env(pack, "tester-2", env_path, "tester")
    _write_seat_env(pack, "tester-2", env_path, "tester")
    written = open(env_path, encoding="utf-8").read().splitlines()
    assert written.count(line) == 1 and "COCKPIT_LANE=tester-2" in written
    assert _harness_problems(pack, "tester-2", str(folder), "\n".join(written)) == []
    assert _harness_problems(pack, "tester-2", str(folder), "COCKPIT_LANE=tester-2\n") == ["tester-2 env lacks BH_HOME (lanes.browser_session): cockpit setup --rerender --seat tester-2"]
    assert _harness_problems(load(plain), "tester-2", str(folder), "COCKPIT_LANE=tester-2\n") == []
    open(env_path, "w", encoding="utf-8").write("BH_HOME=/somewhere/mine\n")
    _write_seat_env(pack, "tester-2", env_path, "tester")
    mine = open(env_path, encoding="utf-8").read().splitlines()
    assert "BH_HOME=/somewhere/mine" in mine and line not in mine
    _write_seat_env(load(plain), "tester-2", env_path, "tester")
    assert "BH_HOME=/somewhere/mine" in open(env_path, encoding="utf-8").read()   # a pack without the setting leaves it be


# 7. a Test Run results post attaches the failed rows' screenshots and videos, those only

def _results(folder, rows):
    table = ["## Summary", "", "| # | Scenario | Result | Evidence |", "|---|---|---|---|", *rows]
    os.makedirs(folder, exist_ok=True)
    (folder / "test-results.md").write_text("# Results\n\n" + "\n".join(table) + "\n", encoding="utf-8")


def _media(folder, *names):
    (folder / "evidences").mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / "evidences" / name).write_bytes(b"x")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_results_post_attaches_the_failed_rows_media_and_only_that(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.outbox import amend, create
    from cockpitlib.paths import qa, workspace
    from cockpitlib.testflow import failed_media, run_pattern
    plain = load(pack_file)
    pack_path = _copy_pack(pack_file, tmp_path, lambda data, _dir: data.update(testflow={**(data.get("testflow") or {}), "attach": "failed"}))
    with pytest.raises(CockpitError, match="testflow.attach is failed"):
        load(_copy_pack(pack_file, tmp_path / "wrong", lambda data, _dir: data.update(testflow={**(data.get("testflow") or {}), "attach": "all"})))
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_path)
    ticket = f"{pack['jira_project']}-86"
    folder = pathlib.Path(qa()) / ticket
    first = folder / run_pattern(pack).format(n=1)
    _results(first, ["| 1 | login | ✅ Pass | [shot](evidences/1-login.png) |",
                     "| 2 | export | ❌ **Fail** | [shot](evidences/2-export.png) [clip](evidences/2-export.mp4) [call](evidences/2.mcp.json) |",
                     "| 3 | print | ❌ Fail | [clip](evidences/3-print.mov) |"])
    _media(first, "1-login.png", "2-export.png", "2-export.mp4", "2.mcp.json", "3-print.mov")
    rel = lambda name: os.path.relpath(str(first / "evidences" / name), workspace())
    assert failed_media(pack, ticket) == [rel("2-export.png"), rel("2-export.mp4"), rel("3-print.mov")]   # row order, no .mcp.json
    body = folder / "post.md"
    body.write_text("# Test Run\n\nTested and Not Ok: rows 2 and 3 failed.\n", encoding="utf-8")
    init = folder / "init.md"
    init.write_text("# Test Run\n\nIn progress.\n", encoding="utf-8")
    # a lane's results post gets the failed rows' media; its own --attach of a passed row is refused
    with pytest.raises(CockpitError, match="attaches only the failed rows"):
        create(pack, ticket, "jira-comment", "t_1", "results", {"body_file": str(body), "probe_title": "Test Run", "attach": [rel("1-login.png")]},
               created_by="tester-1")
    made = create(pack, ticket, "jira-comment", "t_1", "results", {"body_file": str(body), "probe_title": "Test Run"}, created_by="tester-1")
    assert made["payload"]["attach"] == [rel("2-export.png"), rel("2-export.mp4"), rel("3-print.mov")]
    # an init is not a results post: what the lane passed stands (sorted, as before)
    kept = create(pack, ticket, "jira-comment", "t_1", "init", {"body_file": str(init), "probe_title": "Test Run", "attach": [rel("1-login.png")]},
                  created_by="tester-1")
    assert kept["payload"]["attach"] == [rel("1-login.png")]
    # the human's extra file rides along after the failures
    human = create(pack, ticket, "jira-comment", "", "results", {"body_file": str(body), "probe_title": "Test Run", "attach": [rel("1-login.png")]})
    assert human["payload"]["attach"] == [rel("2-export.png"), rel("2-export.mp4"), rel("3-print.mov"), rel("1-login.png")]
    # a newer run with a failed row that has no screenshot or video is refused; --run picks the older run; an unknown run is refused
    second = folder / run_pattern(pack).format(n=2)
    _results(second, ["| 1 | login | ❌ Fail | [note](evidences/1.txt) |"])
    _media(second, "1.txt")
    with pytest.raises(CockpitError, match="row 1 failed without a screenshot or video"):
        amend(made["id"], payload={}, created_by="tester-1", pack=pack)
    older = amend(made["id"], payload={"run": first.name}, created_by="tester-1", pack=pack)
    assert older["payload"]["attach"] == [rel("2-export.png"), rel("2-export.mp4"), rel("3-print.mov")] and older["payload"]["run"] == first.name
    with pytest.raises(CockpitError, match="no test run nowhere"):
        amend(made["id"], payload={"run": "nowhere"}, created_by="tester-1", pack=pack)
    # without the setting: today's behaviour, the lane's own sorted list
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    before = create(plain, ticket, "jira-comment", "t_1", "results", {"body_file": str(body), "probe_title": "Test Run",
                                                                      "attach": [rel("3-print.mov"), rel("1-login.png")]}, created_by="tester-1")
    assert before["payload"]["attach"] == sorted([rel("3-print.mov"), rel("1-login.png")])


# 8. a pack without stores never gets an "empty copy" slot

@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_without_stores_leaves_no_empty_copy_and_tolerates_one_left_behind(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.acts import begin_change
    from cockpitlib.kanban import place_card
    from cockpitlib.slots import (_stores_path, apply_capacity, capture_baseline, data_ready, read_ticket, ready_answer, restore_baseline,
                                  state_dir, tester_slot, write_owner, write_ticket)
    with_stores = load(pack_file)
    assert with_stores["stores"]
    pack_path = _copy_pack(pack_file, tmp_path, lambda data, _dir: data.pop("stores", None))
    monkeypatch.setenv("COCKPIT_PACK", pack_path)
    pack = load(pack_path)
    assert not pack.get("stores")
    capture_baseline(pack, 1)
    apply_capacity(pack, 1)
    assert not os.path.isfile(_stores_path(1))                                # nothing to copy, no copy
    assert data_ready(pack, 1) == "ready" and ready_answer(1, pack) == "ready"
    os.makedirs(state_dir(1), exist_ok=True)
    json.dump([], open(_stores_path(1), "w", encoding="utf-8"))               # left behind by an older kernel
    assert data_ready(pack, 1) == "ready" and ready_answer(1, pack) == "ready"
    assert ready_answer(1) == "not ready empty copy"                           # no pack to ask: the answer of before
    assert data_ready(with_stores, 1) == "not ready empty copy"                # a pack that declares stores still refuses it
    restore_baseline(1)
    assert not os.path.isfile(_stores_path(1))                                # a reset clears it
    write_owner(1, "free")
    write_ticket(1, "")
    place_card(pack["board"], "TASK-87: intake", "intake", "ready")
    assert begin_change(pack, "TASK-87", "read the ticket", "lane:intake")["slot"] == 1 and read_ticket(1) == "TASK-87"
    write_owner(1, "lane:worker-1")
    open(os.path.join(state_dir(1), "state"), "w", encoding="utf-8").write("ready\n")   # the bring-up finished
    tester_slot(pack, "TASK-87", 1)                                                        # no refusal: both checks pass
    # a pack with stores keeps its copy on a baseline and a reset
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    capture_baseline(with_stores, 2)
    assert json.load(open(_stores_path(2), encoding="utf-8"))[0]["name"] == with_stores["stores"][0]["name"]
    restore_baseline(2)
    assert os.path.isfile(_stores_path(2))
