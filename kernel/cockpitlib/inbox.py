"""Rows other plugins put on the human's Inbox, and the wake markers housekeeping leaves for them.

A file contract, so no code is imported across plugins: a plugin writes <records>/inbox/<plugin>/<id>.json as
{id, icon, what, action_label, href, tone}, and the Inbox lists it with a link to that plugin's page.

A row may also carry `detail`, and then the Inbox opens a pane for it rather than only navigating. It is
optional in every direction: a row without it reads and behaves exactly as before, a plugin that never
sets it is unchanged, and an install without that plugin has no rows at all.
"""
import json
import os
import re
import time

TONES = ("info", "warn", "danger", "ok")
# `detail`, when a row carries one: {title, status: {text, color}, fields: [{label, text, items}],
# actions: [{label, href, hint}]}. `fields` renders as a Brief; an action is a link the human follows.
FIELDS = ("id", "icon", "what", "action_label", "href", "tone", "detail")
ROW_ID = re.compile(r"[^A-Za-z0-9._-]+")


def _root() -> str:
    from .paths import records
    return records()


def _folder(plugin: str) -> str:
    return os.path.join(_root(), "inbox", plugin)


def row_id(text: str) -> str:
    return ROW_ID.sub("_", str(text or "")).strip("_")


def put_row(plugin: str, row: dict) -> str:
    from .errors import CockpitError
    if not isinstance(row, dict) or not row_id(row.get("id")) or not str(row.get("what") or "").strip():
        raise CockpitError("an Inbox row has an id and says what it is")
    if row.get("tone", "info") not in TONES:
        raise CockpitError(f"an Inbox row's tone is one of {', '.join(TONES)}")
    ident = row_id(row["id"])
    folder = _folder(row_id(plugin))
    os.makedirs(folder, exist_ok=True)
    kept = {field: row.get(field) for field in FIELDS if row.get(field) is not None}
    with open(os.path.join(folder, f"{ident}.json"), "w", encoding="utf-8") as handle:
        json.dump({**kept, "id": ident, "at": int(time.time())}, handle)
    return ident


def drop_row(plugin: str, ident: str) -> bool:
    path = os.path.join(_folder(row_id(plugin)), f"{row_id(ident)}.json")
    if not os.path.isfile(path):
        return False
    os.remove(path)
    return True


def rows() -> list:
    """Every plugin's rows, as the Inbox shows them. A file that is not a row is skipped."""
    base = os.path.join(_root(), "inbox")
    found = []
    if not os.path.isdir(base):
        return found
    for plugin in sorted(os.listdir(base)):
        folder = os.path.join(base, plugin)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            try:
                row = json.load(open(os.path.join(folder, name), encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(row, dict) and row.get("id") and row.get("what"):
                found.append({**{field: row.get(field) for field in FIELDS}, "plugin": plugin, "tone": row.get("tone") or "info",
                              "at": row.get("at")})
    return found


def wake_path(plugin: str) -> str:
    return os.path.join(_root(), "wake", row_id(plugin))


def wake(plugin: str, card: str = "") -> str:
    """Touch the plugin's wake marker, naming the card that needs it."""
    path = wake_path(plugin)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"{int(time.time())} {card}\n")
    return path
