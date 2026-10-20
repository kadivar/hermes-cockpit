"""Read-only view of the board database. A ticket token does not match a longer key."""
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


def place_card(slug: str, title: str, lane: str, status: str = "ready") -> str:
    """Insert one card into whatever tasks table is already there."""
    import time
    path = db_path(slug)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        columns = {row[1] for row in connection.execute("pragma table_info(tasks)")}
        if "id" not in columns:
            connection.execute(
                "create table tasks (id text primary key, title text, assignee text, status text, created_at text)"
            )
            columns = {row[1] for row in connection.execute("pragma table_info(tasks)")}
        card_id = f"c{int(time.time() * 1000)}"
        now = int(time.time())
        fields = ["id", "title", "status"]
        values = [card_id, title, status]
        if "assignee" in columns:
            fields.append("assignee")
            values.append(lane)
        if "created_at" in columns:
            fields.append("created_at")
            values.append(now if "workspace_kind" in columns else str(now))
        if "created_by" in columns:
            fields.append("created_by")
            values.append("cockpit")
        marks = ", ".join("?" for _ in fields)
        connection.execute(
            f"insert into tasks ({', '.join(fields)}) values ({marks})",
            values,
        )
        connection.commit()
    finally:
        connection.close()
    return card_id


def insert_card(slug: str, card_id: str, title: str, assignee: str, status: str = "triage") -> None:
    init_db(slug)
    connection = sqlite3.connect(db_path(slug))
    connection.execute(
        "insert or replace into tasks (id, title, assignee, status, created_at) values (?, ?, ?, ?, ?)",
        (card_id, title, assignee, status, ""),
    )
    connection.commit()
    connection.close()
