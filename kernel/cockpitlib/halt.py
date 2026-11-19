"""A halt marker stops every creator until the human resumes."""
import json
import os

from .paths import segment
from .paths import qa_of


def path(ticket: str) -> str:
    """The ticket's halt marker. No ticket is the records' own marker; a key that is a path is refused."""
    return qa_of(segment(ticket, "ticket") if ticket else "", "halt.json")


def halted(ticket: str):
    file = path(ticket)
    if not os.path.isfile(file):
        return None
    return json.load(open(file, encoding="utf-8"))


def write(ticket: str, note: str = "") -> None:
    os.makedirs(os.path.dirname(path(ticket)), exist_ok=True)
    json.dump({"note": note}, open(path(ticket), "w", encoding="utf-8"))


def clear(ticket: str) -> bool:
    file = path(ticket)
    if not os.path.isfile(file):
        return False
    os.remove(file)
    return True


def describe(ticket: str, record) -> str:
    note = (record or {}).get("note") or ""
    extra = f" ({note})" if note else ""
    return f"{ticket} is halted{extra}"


def refuse(ticket: str) -> None:
    """A halted ticket accepts no new creator. Resume lifts this."""
    record = halted(ticket or "")
    if not record:
        return
    from .errors import Conflict
    raise Conflict(describe(ticket, record))
