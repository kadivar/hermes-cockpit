"""Board states a card reaches only by running (running, review, done, todo, triage). Test setup only."""
import sqlite3

from cockpitlib.kanban import db_path, place_card


def put_card(slug: str, title: str, lane: str, status: str) -> str:
    """Create the card the way cockpit does, then move it to a state only a run would give it."""
    card = place_card(slug, title, lane, "blocked" if status == "blocked" else "ready")
    if status in ("ready", "blocked"):
        return card
    connection = sqlite3.connect(db_path(slug))
    connection.execute("update tasks set status = ? where id = ?", (status, card))
    connection.commit()
    connection.close()
    return card
