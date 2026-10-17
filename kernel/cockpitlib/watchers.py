"""Pure watcher decisions. Crons call these. They do not publish."""
import os

from .health import save
from .intents import OPEN_STATUSES, all_intents
from .paths import watch_dir
from .timeutil import quiet


def state_commit_eligible(running: bool, mtime: float, now: float) -> bool:
    if running:
        return False
    return quiet(mtime, now, 300)


def ticket_done_due(merged: bool, open_cards: int, open_intents: int) -> bool:
    return bool(merged) and open_cards == 0 and open_intents == 0


def skip_reason(body: str, resolved: bool, changes_requested: bool) -> str:
    text = (body or "").strip()
    if resolved:
        return "resolved"
    if not text and not changes_requested:
        return "empty"
    if text.lower().startswith("lgtm") or text.lower() in ("looks good", "nice"):
        return "praise"
    return ""


def record_health(name: str, ok: bool, output: str, attempt: int = 0) -> dict:
    record = {"ok": ok, "output": output, "attempt": attempt, "summary": "ok" if ok else "failed"}
    save(os.path.join(watch_dir()), name, record)
    return record


def open_intent_count(ticket: str) -> int:
    return sum(1 for intent in all_intents(ticket) if intent.get("status") in OPEN_STATUSES)
