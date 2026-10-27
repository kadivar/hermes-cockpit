"""What the Live page streams: a card's details and conversation on the board, a ticket's job stream, and the tail of a
lane's run log. Read-only; a log outside the board's log folder is not read."""
import json
import os
import re
import sqlite3
import time

TAIL_BYTES = 64 * 1024
LIVE_SECONDS = 30


def _connect(pack):
    from .kanban import db_path
    path = db_path((pack or {}).get("board") or "")
    if not os.path.isfile(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def logs_dir(pack) -> str:
    from .kanban import db_path
    return os.path.join(os.path.dirname(db_path((pack or {}).get("board") or "")), "logs")


def card(pack, card_id: str) -> dict:
    """One card: its fields, comments, events and runs."""
    from .activity import _stamp
    from .render import markdown
    connection = _connect(pack)
    found = {"id": card_id, "comments": [], "events": [], "runs": []}
    if connection is None or not card_id:
        return found
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute("select * from tasks where id = ?", (card_id,)).fetchone()
        if row is None:
            return found
        task = dict(row)
        found.update({key: task.get(key) for key in ("title", "status", "assignee", "body", "result", "block_kind")})
        found["body_html"] = markdown(task.get("body") or "")
        found["result_html"] = markdown(task.get("result") or "")
        tables = {item[0] for item in connection.execute("select name from sqlite_master where type = 'table'")}
        if "task_comments" in tables:
            found["comments"] = [{"author": item["author"], "body": item["body"], "html": markdown(item["body"]), "ts": _stamp(item["created_at"])}
                                 for item in connection.execute("select * from task_comments where task_id = ? order by id", (card_id,))]
        if "task_events" in tables:
            found["events"] = [{"kind": item["kind"], "payload": item["payload"], "ts": _stamp(item["created_at"])}
                               for item in connection.execute("select * from task_events where task_id = ? order by id", (card_id,))]
        if "task_runs" in tables:
            found["runs"] = [{key: item[key] for key in item.keys() if key in ("id", "profile", "status", "outcome", "summary", "error",
                                                                              "started_at", "ended_at")}
                             for item in connection.execute("select * from task_runs where task_id = ? order by id", (card_id,))]
    finally:
        connection.close()
    return found


def _epoch(text: str) -> float:
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp() if text else 0.0
    except ValueError:
        return 0.0


def jobs(pack) -> list:
    """Every ticket with cards or outbox items, the newest activity first: [{ticket, last}]."""
    from .activity import _stamp
    from .intents import all_intents
    from .kanban import ticket_of
    newest = {}
    connection = _connect(pack)
    if connection is not None:
        try:
            for title, last in connection.execute("select t.title, max(e.created_at) from tasks t join task_events e on e.task_id = t.id group by t.id"):
                ticket = ticket_of(title or "")
                if ticket:
                    newest[ticket] = max(newest.get(ticket, 0.0), float(last or 0))
        except sqlite3.Error:
            pass
        finally:
            connection.close()
    for row in all_intents():
        ticket = row.get("ticket") or ""
        if ticket:
            newest[ticket] = max(newest.get(ticket, 0.0), _epoch(row.get("created_at") or ""))
    ordered = sorted(newest.items(), key=lambda item: item[1], reverse=True)
    return [{"ticket": ticket, "last": _stamp(last) if last else ""} for ticket, last in ordered]


LANE_MESSAGES = 400


def lane_messages(card: dict, since: str = "") -> list:
    """The lane's own conversation on this card, from the lane profile's state.db (Hermes writes it whatever coding tool the lane
    drives): the messages of the lane's sessions whose prompt names the card. Read-only; no database, no table: none."""
    from .activity import _stamp
    from .paths import hermes_home
    from .render import markdown
    lane = str(card.get("assignee") or "")
    card_id = str(card.get("id") or "")
    path = os.path.join(hermes_home(), "profiles", lane, "state.db")
    if not card_id or not re.fullmatch(r"[A-Za-z0-9_.-]+", lane) or not os.path.isfile(path):
        return []
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            sessions = [row[0] for row in connection.execute(
                "select distinct session_id from messages where role = 'user' and content like ?", (f"%{card_id}%",))]
            marks = ",".join("?" * len(sessions))
            rows = connection.execute(f"select role, content, tool_calls, tool_name, timestamp from messages where session_id in ({marks}) "
                                      f"and timestamp > ? order by timestamp desc, id desc limit ?", (*sessions, _epoch(since), LANE_MESSAGES)).fetchall() if sessions else []
        finally:
            connection.close()
    except sqlite3.Error:
        return []
    found = []
    base = {"src": "lane", "who": lane, "card": card_id, "ticket": card.get("ticket") or ""}
    for role, content, calls, tool, stamp in reversed(rows):
        when = _stamp(stamp)
        text = str(content or "")
        if role == "tool":
            found.append({**base, "kind": "tool_result", "name": tool or "", "text": text[:3000], "ts": when})
            continue
        if text.strip():
            found.append({**base, "kind": "prompt" if role == "user" else "text", "text": text[:12000], "html": markdown(text[:12000]), "ts": when})
        try:
            listed = json.loads(calls) if calls else []
        except ValueError:
            listed = []
        for call in listed if isinstance(listed, list) else []:
            function = call.get("function") if isinstance(call, dict) and isinstance(call.get("function"), dict) else {}
            arguments = str(function.get("arguments") or "")
            found.append({**base, "kind": "tool_use", "name": str(function.get("name") or "tool"), "summary": arguments[:240],
                          "input": arguments[:8000], "text": "", "ts": when})
    return found


def lane_stream(pack, card_id: str, since: str = "") -> dict:
    """A card's conversation on the board (its comments and events) after `since`."""
    shown = card(pack, card_id)
    entries = [{"src": "hermes", "who": item["author"], "kind": "text", "text": item["body"], "html": item["html"], "ts": item["ts"]}
               for item in shown["comments"]]
    entries += [{"src": "hermes", "who": shown.get("assignee") or "", "kind": str(item["kind"]), "text": str(item["payload"] or ""),
                 "ts": item["ts"]} for item in shown["events"]]
    entries += lane_messages({"id": card_id, "assignee": shown.get("assignee") or ""}, since)
    entries = sorted((entry for entry in entries if entry["ts"] > (since or "")), key=lambda entry: entry["ts"])
    return {"card": card_id, "since": since, "entries": entries, "last": entries[-1]["ts"] if entries else since,
            "running": shown.get("status") == "running"}


def job_stream(pack, ticket: str = "", since: str = "") -> dict:
    """A ticket's steps (every ticket's when none is named), as board rows."""
    from .activity import ticket_activity
    from .kanban import board_cards
    from .render import markdown
    cards = board_cards((pack or {}).get("board") or "")
    tickets = [ticket] if ticket and ticket != "all" else sorted({item["ticket"] for item in cards if item.get("ticket")})
    limit = ((pack or {}).get("desktop") or {}).get("live_jobs")
    if ticket in ("", "all") and limit:   # the pack's newest jobs only
        tickets = [row["ticket"] for row in jobs(pack)][:int(limit)]
    entries = []
    for name in tickets:
        for row in ticket_activity(pack, name, since):
            entries.append({**row, "src": "board", "ticket": name, "title": row.get("title") or row.get("text") or "",
                            "html": markdown(row.get("text") or "") if row.get("kind") == "comment" else ""})
    from .lanetranscripts import job_rows
    entries += job_rows([item for item in cards if item.get("ticket") in tickets], since)
    for item in cards:
        if item.get("ticket") in tickets:
            entries += lane_messages(item, since)
    entries.sort(key=lambda entry: entry["ts"])
    running = any(item.get("status") == "running" and item.get("ticket") in tickets for item in cards)
    return {"ticket": ticket, "since": since, "entries": entries[-1500:], "last": entries[-1]["ts"] if entries else since,
            "running": running}


def lane_tail(pack, path: str, offset: int = -1) -> dict:
    """New text of a lane's run log from `offset` (-1: the last 64 KB). A path outside the board's logs is refused."""
    from .errors import CockpitError
    folder = os.path.realpath(logs_dir(pack))
    real = os.path.realpath(path or "")
    if not real.startswith(folder + os.sep) or not os.path.isfile(real):
        raise CockpitError("not a lane run log")
    size = os.path.getsize(real)
    start = max(0, size - TAIL_BYTES) if offset is None or offset < 0 or offset > size else offset
    with open(real, "rb") as handle:
        handle.seek(start)
        text = handle.read(size - start).decode("utf-8", "replace")
    running = time.time() - os.path.getmtime(real) < LIVE_SECONDS
    return {"path": path, "offset": size, "text": text, "running": running}
