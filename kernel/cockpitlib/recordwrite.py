"""Write a watcher's record only when it says something new.

The CI and PR watchers read the forge on a timer and used to rewrite every record each pass just to move `last_check`.
A record rewritten every minute is never quiet, so `workspace-watch` could not commit a ticket's records, and when it
did the commit was a timestamp. A pass that finds the same record leaves the file alone; `last_check` is refreshed at
most every REFRESH_MINUTES so the page's "checked N ago" stays honest.
"""
import json
import os
import time

from .timeutil import stamp

REFRESH_MINUTES = 30


def _plain(data) -> dict:
    return json.loads(json.dumps(data))


def unchanged(path: str, data: dict, now=None, refresh_minutes: float = REFRESH_MINUTES) -> bool:
    """True when the file already holds `data`, give or take a `last_check` younger than the refresh interval."""
    try:
        old = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(old, dict) or not isinstance(data, dict):
        return False
    new = _plain(data)
    if {k: v for k, v in old.items() if k != "last_check"} != {k: v for k, v in new.items() if k != "last_check"}:
        return False
    if old.get("last_check") == new.get("last_check"):
        return True
    moment = time.time() if now is None else now
    return "last_check" in old and moment - stamp(old.get("last_check")) < float(refresh_minutes) * 60


def write_record(path: str, data: dict, now=None, refresh_minutes: float = REFRESH_MINUTES) -> bool:
    """Write `data` as JSON unless the file already says the same. Returns whether it wrote."""
    if unchanged(path, data, now, refresh_minutes):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    os.replace(tmp, path)
    return True
