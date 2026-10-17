"""A refused outbox write is logged. It becomes an Inbox row only after the card has ended."""
from .store import log


def record(ticket: str, kind: str, card: str, lane: str, reason: str, intent: str = "") -> None:
    extra = f" intent={intent}" if intent else ""
    log(f"REFUSE {ticket} {kind} card={card} lane={lane}{extra} :: {reason}")


def needs_human(card_status: str, later_fixed: bool) -> bool:
    if card_status in ("running", "blocked", "ready", "triage", "in_progress", "todo", "review"):
        return False
    if later_fixed:
        return False
    return card_status in ("done", "archived", "cancelled", "")
