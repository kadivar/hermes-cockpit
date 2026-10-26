"""The plan gate on a worker card. `Plan gate: human` in the card body (or an advisor verdict at C0 other than the
checkpoint's first answer) means the worker blocks for "plan ok" after C0, and its pushes wait until the human said it."""
import re
import sqlite3

GATE_LINE = re.compile(r"^\s*Plan gate:\s*(auto|human)\s*$", re.M | re.I)
PLAN_OK = re.compile(r"^human:\s*(?:plan ok|go)\b", re.I)   # the Inbox's answer to a blocked card is "go" (or "go with changes: ...")


def _card(pack, card: str) -> dict:
    from .skilllog import card_of
    return card_of((pack or {}).get("board") or "", card)


def declared(body: str) -> str:
    found = GATE_LINE.search(body or "")
    return found.group(1).lower() if found else "auto"


def _deviated(pack, ticket: str, card: str) -> bool:
    """An advisor answer at C0 that holds the worker: one the pack lists in C0's block_on, else any but the first."""
    from .advise import calls, config
    entry = ((config(pack).get("checkpoints") or {}).get("C0") or {})
    first = (entry.get("answers") or [""])[0]
    block_on = entry.get("block_on")

    def holds(verdict):
        return verdict in block_on if isinstance(block_on, list) else verdict != first
    return any(row.get("card") == card and row.get("checkpoint") == "C0" and row.get("verdict") and holds(row["verdict"])
               for row in calls(ticket))


def gate(pack, card: str) -> str:
    """human or auto, for this card."""
    found = _card(pack, card)
    if not found:
        return "auto"
    if declared(found.get("body") or "") == "human" or _deviated(pack, found.get("ticket") or "", card):
        return "human"
    return "auto"


def said_ok(pack, card: str) -> bool:
    from .kanban import db_path
    try:
        connection = sqlite3.connect(f"file:{db_path(pack['board'])}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        rows = connection.execute("select body from task_comments where task_id = ?", (card,)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        connection.close()
    return any(PLAN_OK.match(str(row[0] or "")) for row in rows)


def waits(pack, card: str) -> str:
    """Why a push from this card waits, or empty."""
    if not card or gate(pack, card) != "human" or said_ok(pack, card):
        return ""
    return f"plan gate: card {card} waits for the human's plan ok"
