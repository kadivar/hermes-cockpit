"""A refused outbox write is logged. It becomes an Inbox row only after the card has ended."""
from .store import log


def record(ticket: str, kind: str, card: str, lane: str, reason: str, intent: str = "") -> None:
    extra = f" intent={intent}" if intent else ""
    log(f"REFUSE {ticket} {kind} card={card} lane={lane}{extra} :: {reason}")
