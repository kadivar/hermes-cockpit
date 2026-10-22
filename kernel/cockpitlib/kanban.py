"""The board. Reads are read-only SQL; writes go through Hermes's own kanban functions (cockpitlib.hermesrt).

A ticket token does not match a longer key.
"""
import json
import os
import re
import sqlite3

from .paths import hermes_home

OPEN = ("ready", "todo", "triage", "claimed", "in_progress", "running", "review", "blocked")
FLOWS = (
    (r":\s*(intake|reopened)\b", "intake"),
    (r":\s*test on (staging|local)\b", "test"),
    (r":\s*review the PR", "review"),
    (r":\s*bumps on", "bumps"),
    (r":\s*analysis\b", "analyst"),
    (r"rework", "rework"),
    (r":\s*diagnose CI", "ci-watch"),
)


def db_path(slug: str) -> str:
    return os.path.join(hermes_home(), "kanban", "boards", slug, "kanban.db")


def ticket_of(title: str) -> str:
    match = re.match(r"^\s*([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\b", title or "")
    if not match:
        return ""
    return match.group(1)


def mentions(title: str, ticket: str) -> bool:
    """TASK-1 does not match TASK-12 or XTASK-1."""
    return re.search(rf"(?<![A-Z0-9]){re.escape(ticket)}(?![A-Z0-9])", title or "") is not None


def card_flow(title: str) -> str:
    rest = re.sub(r"^\s*[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\s*", "", title or "")
    for pattern, name in FLOWS:
        if re.search(pattern, rest):
            return name
    return "card"


def board_cards(slug: str) -> list:
    """Every card on the board that names a ticket. A card with no ticket key is skipped."""
    path = db_path(slug)
    if not os.path.isfile(path):
        return []
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        columns = {row[1] for row in connection.execute("pragma table_info(tasks)")}
        if "title" not in columns or "id" not in columns:
            return []
        rows = connection.execute("select * from tasks").fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    found = []
    for row in rows:
        title = row["title"] or ""
        ticket = ticket_of(title)
        if not ticket:
            continue
        found.append({
            "id": row["id"],
            "title": title,
            "status": row["status"] if "status" in columns else "",
            "assignee": row["assignee"] if "assignee" in columns else "",
            "ticket": ticket,
            "flow": card_flow(title),
            "created_at": row["created_at"] if "created_at" in columns else "",
            "body": row["body"] if "body" in columns else "",
        })
    return found


def _ticket_ids(connection, ticket: str) -> list:
    columns = {row[1] for row in connection.execute("pragma table_info(tasks)")}
    if "id" not in columns or "title" not in columns:
        return []
    found = []
    for row in connection.execute("select id, title from tasks"):
        if ticket_of(row[1] or "") == ticket:
            found.append(row[0])
    return found


def _tables(connection) -> set:
    return {row[0] for row in connection.execute("select name from sqlite_master where type='table'")}


def _drop_rows(connection, table: str, column: str, ids: list) -> None:
    if table not in _tables(connection) or not ids:
        return
    columns = {row[1] for row in connection.execute(f"pragma table_info({table})")}
    if column not in columns:
        return
    marks = ", ".join("?" for _ in ids)
    connection.execute(f"delete from {table} where {column} in ({marks})", ids)


def delete_ticket_cards(slug: str, ticket: str) -> list:
    """Remove this ticket's cards from the board. Local database only."""
    path = db_path(slug)
    if not os.path.isfile(path):
        return []
    connection = sqlite3.connect(path)
    try:
        ids = _ticket_ids(connection, ticket)
        if not ids:
            return []
        for table, column in (
            ("task_comments", "task_id"),
            ("task_events", "task_id"),
            ("task_runs", "task_id"),
            ("task_attachments", "task_id"),
            ("kanban_notify_subs", "task_id"),
            ("task_links", "parent_id"),
            ("task_links", "child_id"),
        ):
            _drop_rows(connection, table, column, ids)
        marks = ", ".join("?" for _ in ids)
        connection.execute(f"delete from tasks where id in ({marks})", ids)
        connection.commit()
        return ids
    finally:
        connection.close()


def archive_ticket_cards(slug: str, ticket: str) -> list:
    path = db_path(slug)
    if not os.path.isfile(path):
        return []
    connection = sqlite3.connect(path)
    try:
        ids = _ticket_ids(connection, ticket)
        if not ids:
            return []
        marks = ", ".join("?" for _ in ids)
        connection.execute(f"update tasks set status = 'archived' where id in ({marks})", ids)
        connection.commit()
        return ids
    finally:
        connection.close()


def open_cards(slug: str) -> dict:
    path = db_path(slug)
    if not os.path.isfile(path):
        return {}
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            f"select assignee, title from tasks where status in ({','.join('?' * len(OPEN))})",
            OPEN,
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        connection.close()
    counts = {}
    for assignee, _title in rows:
        if assignee:
            counts[assignee] = counts.get(assignee, 0) + 1
    return counts


def open_same(slug: str, title: str) -> str:
    path = db_path(slug)
    if not os.path.isfile(path):
        return ""
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = connection.execute(
            f"select id from tasks where title = ? and status in ({','.join('?' * len(OPEN))}) limit 1",
            (title, *OPEN),
        ).fetchone()
    except sqlite3.Error:
        return ""
    finally:
        connection.close()
    return row[0] if row else ""


def init_db(slug: str) -> str:
    path = db_path(slug)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        "create table if not exists tasks (id text primary key, title text, assignee text, status text, created_at text)"
    )
    connection.commit()
    connection.close()
    return path


def block_reason(connection, card_id: str) -> str:
    """Why the card's latest block happened; ask it of a blocked card. Hermes keeps it on the latest blocked event,
    an older board kept it in result."""
    tables = {row[0] for row in connection.execute("select name from sqlite_master where type = 'table'")}
    if "task_events" in tables:
        row = connection.execute(
            "select payload from task_events where task_id = ? and kind = 'blocked' order by id desc limit 1", (card_id,)
        ).fetchone()
        try:
            payload = json.loads(row[0]) if row and row[0] else {}
        except json.JSONDecodeError:
            payload = {}
        reason = str(payload.get("reason") or "") if isinstance(payload, dict) else ""
        if reason and reason != "initial_status":
            return reason
    if "result" in {row[1] for row in connection.execute("pragma table_info(tasks)")}:
        row = connection.execute("select result from tasks where id = ?", (card_id,)).fetchone()
        if row and row[0]:
            return str(row[0])
    return ""


class BoardWrites:
    """Card writes queued while the board is read, then sent to Hermes in one helper call."""

    def __init__(self, slug: str):
        self.slug = slug
        self.ops = []

    def _add(self, op: str, **fields) -> None:
        self.ops.append({"op": op, **{key: value for key, value in fields.items() if value is not None}})

    def block(self, card: str, reason: str, kind=None) -> None:
        self._add("block", id=card, reason=reason, kind=kind)

    def unblock(self, card: str) -> None:
        self._add("unblock", id=card)

    def complete(self, card: str, result=None, summary=None) -> None:
        self._add("complete", id=card, result=result, summary=summary)

    def assign(self, card: str, lane: str) -> None:
        self._add("assign", id=card, profile=lane)

    def comment(self, card: str, author: str, body: str) -> None:
        self._add("comment", id=card, author=author, body=body)

    def edit(self, card: str, body=None) -> None:
        self._add("edit", id=card, body=body)

    def archive(self, card: str) -> None:
        self._add("archive", id=card)

    def reclaim(self, card: str, reason=None) -> None:
        self._add("reclaim", id=card, reason=reason)

    def specify(self, card: str) -> None:
        """triage -> todo (Hermes keeps parent gating); promote then makes it ready."""
        self._add("specify", id=card)

    def promote(self, card: str, reason=None) -> None:
        self._add("promote", id=card, actor="cockpit", reason=reason)

    def flush(self) -> list:
        """One answer per queued write, in order. Nothing queued sends nothing."""
        from .hermesrt import run_helper
        if not self.ops:
            return []
        ops, self.ops = self.ops, []
        return run_helper("board", {"board": self.slug, "ops": ops})["results"]


def place_card(slug: str, title: str, lane: str, status: str = "ready", body=None, skills=None, parents=()) -> str:
    """Create one card with Hermes's own create_task. A new card is ready (todo under an open parent) or blocked."""
    from .hermesrt import run_helper
    if status not in ("ready", "blocked"):
        raise ValueError(f"a new card is ready or blocked, not {status}")
    op = {"op": "create", "title": title, "assignee": lane, "created_by": "cockpit"}
    if status == "blocked":
        op["initial_status"] = "blocked"
    if body:
        op["body"] = body
    if skills:
        op["skills"] = list(skills)
    if parents:
        op["parents"] = list(parents)
    return run_helper("board", {"board": slug, "ops": [op]})["results"][0]


def insert_card(slug: str, card_id: str, title: str, assignee: str, status: str = "triage") -> None:
    init_db(slug)
    connection = sqlite3.connect(db_path(slug))
    connection.execute(
        "insert or replace into tasks (id, title, assignee, status, created_at) values (?, ?, ?, ?, ?)",
        (card_id, title, assignee, status, ""),
    )
    connection.commit()
    connection.close()
