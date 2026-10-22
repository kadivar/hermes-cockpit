"""Token totals from each seat's state.db. An empty database is a zero, not an error."""
import os
import sqlite3
import time

from .paths import hermes_home


def _databases() -> list:
    home = hermes_home()
    found = []
    direct = os.path.join(home, "state.db")
    if os.path.isfile(direct):
        found.append(direct)
    profiles = os.path.join(home, "profiles")
    if not os.path.isdir(profiles):
        return found
    for name in sorted(os.listdir(profiles)):
        path = os.path.join(profiles, name, "state.db")
        if os.path.isfile(path):
            found.append(path)
    return found


def _rows(path: str) -> list:
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        columns = {row[1] for row in connection.execute("pragma table_info(sessions)")}
        if "started_at" not in columns:
            connection.close()
            return []
        picked = [name for name in (
            "title", "model", "started_at", "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_write_tokens", "estimated_cost_usd", "actual_cost_usd",
            "duration_seconds",
        ) if name in columns]
        query = "select " + ", ".join(picked) + " from sessions where started_at is not null"
        rows = [dict(row) for row in connection.execute(query)]
        connection.close()
        return rows
    except sqlite3.Error:
        return []


def _blank():
    return {"total": 0, "sessions": 0, "cost": 0, "output": 0, "cache_read": 0, "input": 0, "cache_write": 0}


def _add(bucket, row) -> None:
    entered = int(row.get("input_tokens") or 0)
    output = int(row.get("output_tokens") or 0)
    cache = int(row.get("cache_read_tokens") or 0)
    bucket["sessions"] += 1
    bucket["input"] += entered
    bucket["output"] += output
    bucket["cache_read"] += cache
    bucket["cache_write"] += int(row.get("cache_write_tokens") or 0)
    bucket["total"] += entered + output + cache
    bucket["cost"] += float(row.get("actual_cost_usd") or row.get("estimated_cost_usd") or 0)


def collect(pack=None) -> dict:
    now = time.time()
    midnight = now - (now % 86400)
    windows = {"today": midnight, "week": now - 7 * 86400, "month": now - 30 * 86400, "all": 0}
    totals = {name: _blank() for name in windows}
    recent = []
    for path in _databases():
        for row in _rows(path):
            started = float(row.get("started_at") or 0)
            for name, start in windows.items():
                if started >= start:
                    _add(totals[name], row)
            recent.append({
                "title": row.get("title") or "",
                "model": row.get("model") or "",
                "started_at": started,
                "output": int(row.get("output_tokens") or 0),
                "cost": float(row.get("actual_cost_usd") or row.get("estimated_cost_usd") or 0),
            })
    recent.sort(key=lambda item: item["started_at"], reverse=True)
    providers = _provider_rows(pack, _databases())
    return {"totals": totals, "recent": recent[:12], "providers": providers}


def _configured(pack) -> dict:
    """One entry per Hermes provider named by the pack. Coding is not a usage row."""
    providers = (pack or {}).get("providers") or {}
    roles = (pack or {}).get("roles") or {}
    used = set()
    for key in roles.values():
        entry = providers.get(key)
        if isinstance(entry, dict):
            used.add(str(entry.get("hermes_provider") or key))
    found = {}
    for name, entry in providers.items():
        if name == "coding" or not isinstance(entry, dict):
            continue
        label = str(entry.get("hermes_provider") or name)
        slot = found.setdefault(label, {"entries": [], "used": False})
        slot["entries"].append(entry)
        if label in used:
            slot["used"] = True
    return found


def _provider_rows(pack, databases) -> list:
    """Turns and time for every configured provider. Cost and a plan window only when they apply."""
    sessions = []
    for path in databases:
        for row in _rows(path):
            sessions.append(row)
    rows = []
    for label, info in sorted(_configured(pack).items()):
        models = {label}
        window = None
        for entry in info["entries"]:
            if entry.get("model"):
                models.add(str(entry["model"]))
            if info["used"] and entry.get("plan_window") and window is None:
                window = entry.get("plan_window")
        turns = 0
        seconds = 0
        reported = None
        estimated = None
        for row in sessions:
            if str(row.get("model") or "") not in models:
                continue
            turns += 1
            seconds += int(row.get("duration_seconds") or 0)
            if row.get("actual_cost_usd") is not None:
                reported = float(reported or 0) + float(row["actual_cost_usd"])
                continue
            if row.get("estimated_cost_usd") is not None:
                estimated = float(estimated or 0) + float(row["estimated_cost_usd"])
        item = {"provider": label, "turns": turns, "time": seconds}
        if reported is not None:
            item["cost"] = reported
            item["approximate"] = False
        elif estimated is not None:
            item["cost"] = estimated
            item["approximate"] = True
        if window is not None:
            item["plan_window"] = window
        rows.append(item)
    return rows


WINDOWS_FRESH = 300


def providers_in_use(pack) -> set:
    """The Hermes providers the lanes run on."""
    return {label for label, info in _configured(pack).items() if info["used"]}


def spent_this_month(now=None) -> float:
    """Cost of every seat session since the first of this calendar month (local time)."""
    import datetime
    moment = datetime.datetime.fromtimestamp(time.time() if now is None else now)
    start = moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    return sum(float(row.get("actual_cost_usd") or row.get("estimated_cost_usd") or 0)
               for path in _databases() for row in _rows(path) if float(row.get("started_at") or 0) >= start)


def _resets_in(stamp, moment: float) -> str:
    import datetime
    try:
        left = datetime.datetime.fromisoformat(str(stamp)).timestamp() - moment
    except (TypeError, ValueError):
        return ""
    if left <= 0:
        return "now"
    if left < 3600:
        return f"{int(left // 60)}m"
    if left < 2 * 86400:
        return f"{int(left // 3600)}h"
    return f"{int(left // 86400)}d"


def plan_windows(pack, now=None) -> dict:
    """{windows: [{provider, name, used, resets_at, resets_in, scope}], error}: each provider's plan windows from
    Hermes's read-only usage readers, kept for five minutes. A reader that cannot answer is an error, not a zero."""
    import json
    from .errors import CockpitError
    from .paths import watch_dir
    moment = time.time() if now is None else now
    wanted = sorted(providers_in_use(pack))
    path = os.path.join(watch_dir(), "plan-windows.json")
    try:
        kept = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    if isinstance(kept, dict) and kept.get("providers") == wanted and 0 <= moment - float(kept.get("at") or 0) < WINDOWS_FRESH:
        return {"windows": kept.get("windows") or [], "error": kept.get("error") or ""}
    windows, errors = [], []
    if wanted:
        from .hermesrt import run_helper
        try:
            results = run_helper("usage", {"providers": wanted}).get("results") or []
        except CockpitError as exc:
            results, errors = [], [str(exc)]
        for result in results:
            if result.get("unavailable") and not result.get("windows"):
                errors.append(f"{result.get('provider')}: {result['unavailable']}")
            for window in result.get("windows") or []:
                windows.append({"provider": result.get("provider"), "name": window.get("label"), "used": round(float(window["used_percent"])),
                                "resets_at": window.get("resets_at"), "resets_in": _resets_in(window.get("resets_at"), moment),
                                "scope": window.get("scope") or "account"})
    record = {"at": moment, "providers": wanted, "windows": windows, "error": "; ".join(errors)}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(record, open(path, "w", encoding="utf-8"))
    return {"windows": windows, "error": record["error"]}
