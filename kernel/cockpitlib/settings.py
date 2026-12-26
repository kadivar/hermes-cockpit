# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Seats and budget live in the pack. A page save overlays them under hermes/watch/."""

import json
import os

from .errors import CockpitError
from .paths import installation, machine_places, several, watch_dir
from .store import dump_json, locked_file


def _base(pack) -> dict:
    budget = pack.get("budget") or {}
    return {
        "seats": {key: value for key, value in pack["seats"].items() if key != "max"},
        "budget": {
            "monthly_usd": float(budget.get("monthly_usd") or 0),
            "plan_window_max_pct": int(budget.get("plan_window_max_pct") or 90),
        },
        "shared_chrome_hours": int(pack["shared_chrome_hours"])
        if pack.get("shared_chrome_hours") not in (None, "")
        else 0,
        "worktree_gc": _worktree_gc_base(pack),
    }


def _worktree_gc_base(pack) -> dict:
    """The daily pass over stale worktrees (cockpitlib.cleanup): off unless the pack or a save turns it on."""
    from .cleanup import DEFAULT_DAYS

    given = pack.get("worktree_gc") or {}
    return {"enabled": bool(given.get("enabled", False)), "days": int(given.get("days") or DEFAULT_DAYS)}


def _flag(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0", "on", "off", "yes", "no"):
        return value.strip().lower() in ("true", "1", "on", "yes")
    raise ValueError("not a flag")


# What the machine has once, whatever the number of packs: these come from the installation's record, the rest of a
# Settings save from the pack's own.
SHARED = ("seats", "budget", "shared_chrome_hours")
KINDS = ("slots", "intake", "reviewer", "analyst")


def seat_caps(pack) -> dict:
    """What this pack may take of the machine's seats, {kind: most}: its seats.max, a Settings save over it (where a
    kind saved as null has no cap)."""
    given = ((pack or {}).get("seats") or {}).get("max") or {}
    saved = _record(_overlay_path()).get("seats_max") or {}
    return {kind: int(most) for kind, most in {**given, **saved}.items() if kind in KINDS and most is not None}


def without_slots(pack, seats: dict) -> dict:
    """`seats` as they are for this pack: a pack whose file has no slots has none beside a pack that has some."""
    declared = (pack or {}).get("seats") or {}
    if not several() or "slots" not in declared or int(declared["slots"]):
        return seats
    return {**seats, "slots": 0}


def seats_in_force(pack, given: dict | None = None) -> dict:
    """The totals a start is counted against, `given` or the saved ones, without slots for a pack that has none."""
    return without_slots(pack, given or load(pack)["seats"])


def pack_seats(pack) -> dict:
    """The seats that are this pack's own, {kind: count}: which lanes and slot numbers it has. One pack has all of the
    machine's. Beside others it has no more of a kind than its cap (seat_caps), and shares the total with them. A kind
    capped at 0 keeps its first seat: nothing starts on it (capacity), but a card handed on still finds a lane."""
    totals = load(pack)["seats"]
    if not several():
        return totals
    most = seat_caps(pack)
    own = {kind: min(int(total), max(1, most.get(kind, int(total)))) for kind, total in totals.items()}
    return without_slots(pack, own)


def desktop_overrides(pack) -> list:
    """The Desktop fixes in force. They are the installation's: with several packs no pack file says them, and while one
    pack is bound its file is the installation's."""
    if not several():
        return (pack.get("desktop") or {}).get("overrides") or []
    return _record(installation("settings.json")).get("desktop_overrides") or []


def _overlay_path() -> str:
    """The pack's own Settings record."""
    return os.path.join(watch_dir(), "settings.json")


def _record(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            found = json.load(handle)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def overlay() -> dict:
    """What Settings saves put over the pack: the installation's totals and budget, and this pack's own settings."""
    own = _record(_overlay_path())
    shared = _record(installation("settings.json"))
    return {**own, **{key: shared[key] for key in SHARED if key in shared}}


def seed_installation(pack) -> None:
    """Write the totals and the budget in force into the installation's record, so that a second pack shares them."""
    path = installation("settings.json")
    with locked_file(path):
        record = {key: load(pack)[key] for key in SHARED}
        record["desktop_overrides"] = (pack.get("desktop") or {}).get("overrides") or []
        os.makedirs(os.path.dirname(path), exist_ok=True)
        dump_json(path, {**_record(path), **record})


def load(pack) -> dict:
    data = _base(pack)
    saved = overlay()
    return _over(data, saved) if saved else data


def _over(data: dict, overlay: dict) -> dict:
    if isinstance(overlay.get("seats"), dict):
        data["seats"] = {**data["seats"], **overlay["seats"]}
    if isinstance(overlay.get("budget"), dict):
        data["budget"] = {**data["budget"], **overlay["budget"]}
    if "shared_chrome_hours" in overlay:
        data["shared_chrome_hours"] = int(overlay["shared_chrome_hours"])
    if isinstance(overlay.get("worktree_gc"), dict):
        data["worktree_gc"] = {**data["worktree_gc"], **overlay["worktree_gc"]}
    return data


def save(pack, body) -> dict:
    """Persist seats, budget, and the browser-loan duration. The pack file stays the source a migrate wrote. With several
    packs the page says which part it saves: `scope` installation (the machine's totals, the budget, the default pack,
    the Desktop fixes) or pack (what is this pack's own)."""
    body = body if isinstance(body, dict) else {}
    nested = body.get("settings")
    if isinstance(nested, dict):
        body = {**body, **nested}
    scope = str(body.get("scope") or "")
    if scope not in ("", "installation", "pack"):
        raise CockpitError("scope installation|pack")
    with locked_file(installation("settings.json")):
        if scope == "pack":
            return _save_pack(pack, body)
        return _save(pack, body, scope)


def _given(body, key: str, current: dict) -> dict:
    value = body.get(key)
    return value if isinstance(value, dict) else current[key]


def _record_of(current: dict, body: dict) -> dict:
    """The values a save writes: what the body names over what is in force, each checked."""
    seats = _given(body, "seats", current)
    budget = _given(body, "budget", current)
    try:
        record = {
            "seats": {kind: int(seats.get(kind, current["seats"][kind])) for kind in KINDS},
            "budget": {
                "monthly_usd": float(budget.get("monthly_usd", current["budget"]["monthly_usd"])),
                "plan_window_max_pct": int(budget.get("plan_window_max_pct", current["budget"]["plan_window_max_pct"])),
            },
            "shared_chrome_hours": int(body.get("shared_chrome_hours", current["shared_chrome_hours"])),
            "worktree_gc": _worktree_gc_of(current, body),
        }
    except (TypeError, ValueError) as exc:
        raise CockpitError("settings must be numbers") from exc
    return record


def _worktree_gc_of(current: dict, body: dict) -> dict:
    from .cleanup import DAYS_RANGE

    gc = _given(body, "worktree_gc", current)
    try:
        found = {
            "enabled": _flag(gc.get("enabled", current["worktree_gc"]["enabled"])),
            "days": int(gc.get("days", current["worktree_gc"]["days"])),
        }
    except (TypeError, ValueError) as exc:
        raise CockpitError("settings must be numbers") from exc
    if not DAYS_RANGE[0] <= found["days"] <= DAYS_RANGE[1]:
        raise CockpitError(f"worktree_gc.days is a whole number of days from {DAYS_RANGE[0]} to {DAYS_RANGE[1]}")
    return found


def _save(pack, body, scope: str) -> dict:
    current = load(pack)
    record = _record_of(current, body)
    path = installation("settings.json")
    shared = {key: record[key] for key in SHARED}
    if scope == "installation":
        shared.update(_installation_extras(body))
    else:
        os.makedirs(os.path.dirname(_overlay_path()), exist_ok=True)
        dump_json(_overlay_path(), {**_record(_overlay_path()), **record})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # read after the pack's own write: in a process pointed elsewhere both are one file
    dump_json(path, {**_record(path), **shared})
    _freeze(current, record)
    return record


def _installation_extras(body: dict) -> dict:
    """The parts of an installation save beside the shared numbers: the default pack, changed where the command changes
    it, and the Desktop fixes. Both are checked before anything is written."""
    from .pack import DESKTOP_OVERRIDES
    from .pack_cli import set_default

    extras = {}
    if "desktop_overrides" in body:
        wanted = body["desktop_overrides"]
        if not isinstance(wanted, list) or any(name not in DESKTOP_OVERRIDES for name in wanted):
            raise CockpitError(f"desktop overrides are {', '.join(sorted(DESKTOP_OVERRIDES))}")
        extras["desktop_overrides"] = wanted
    if body.get("default_pack"):
        set_default(str(body["default_pack"]))
    return extras


def _save_pack(pack, body: dict) -> dict:
    """One pack's own settings: the daily worktree pass and its cap on the machine's seats."""
    most = body.get("seats_max", {})
    fine = isinstance(most, dict) and not set(most) - set(KINDS)
    if not fine or not all(value is None or (type(value) is int and 0 <= value <= 8) for value in most.values()):
        raise CockpitError("a pack's cap is per kind a whole number from 0 to 8, or null for none")
    kept = _record(_overlay_path())
    kept["worktree_gc"] = _worktree_gc_of(load(pack), body)
    if most:
        kept["seats_max"] = {**(kept.get("seats_max") or {}), **most}
    os.makedirs(os.path.dirname(_overlay_path()), exist_ok=True)
    dump_json(_overlay_path(), kept)
    return {"worktree_gc": kept["worktree_gc"], "seats_max": seat_caps(pack)}


def frozen_path() -> str:
    return installation("frozen-seats.json")


def frozen() -> set:
    path = frozen_path()
    if not os.path.isfile(path):
        return set()
    try:
        data = json.load(open(path, encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    if not isinstance(data, list):
        return set()
    return {str(item) for item in data}


def _named(kind: str, count: int, per_slot: bool) -> list:
    from .lanes import lanes_of

    if count <= 0:
        return []
    return lanes_of(kind, count, per_slot)


def _mark(names: set, kind: str, per_slot: bool, old: int, new: int) -> None:
    if new < old:
        names.update(_named(kind, old, per_slot)[new:])
    names.difference_update(_named(kind, new, per_slot))


def _freeze(previous, record) -> None:
    """A seat removed from the overlay keeps its profile and receives no new cards."""
    with locked_file(installation("frozen-seats.json")):
        _refreeze(previous, record)


def _refreeze(previous, record) -> None:
    names = set(frozen())
    for key in ("intake", "reviewer", "analyst"):
        _mark(names, key, False, int(previous["seats"].get(key) or 0), int(record["seats"][key]))
    old_slots = int(previous["seats"].get("slots") or 0)
    new_slots = int(record["seats"]["slots"])
    _mark(names, "worker", True, old_slots, new_slots)
    _mark(names, "tester", True, old_slots, new_slots)
    for path in machine_places("frozen-seats.json"):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        dump_json(path, sorted(names))


def missing_lanes(pack) -> list:
    """Overlay seats that do not have a profile yet. Apply creates those and leaves the rest."""
    from .lanes import profile_dir, seats_from

    shaped = dict(pack)
    shaped["seats"] = pack_seats(pack)
    missing = []
    for names in seats_from(shaped).values():
        for lane in names:
            if os.path.isfile(os.path.join(profile_dir(lane), "config.yaml")):
                continue
            missing.append(lane)
    return missing


def lend_chrome(pack, ticket: str) -> dict:
    """The saved loan duration is the timer. The card is lent until that many hours pass."""
    import time

    from .paths import watch_dir

    hours = float(load(pack)["shared_chrome_hours"])
    started = int(time.time())
    record = {
        "ticket": ticket,
        "at": started,
        "until": started + int(hours * 3600),
        "hours": hours,
        "tabs": [],
    }
    path = os.path.join(watch_dir(pack), "shared-chrome.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dump_json(path, record)
    return record


def ensure_seat_profiles(pack) -> list:
    """Create a profile for each overlay seat that does not have one. A removed seat keeps its profile.

    A seat is its config *and* its plugins. `_profile` writes the config, which names the provider the
    pack gives that kind — and the provider is a plugin, reached only through the seat's own plugins/.
    Creating one without the other made a lane that dispatch would hand cards to and whose every card
    then died in `_construct_agent` with `Unknown provider`, before the agent existed to say so.
    """
    from .lanes import profile_dir, seats_from
    from .setup import _profile, _seat_plugin

    shaped = dict(pack)
    shaped["seats"] = pack_seats(pack)
    created = []
    for kind, lanes in seats_from(shaped).items():
        for lane in lanes:
            if os.path.isfile(os.path.join(profile_dir(lane), "config.yaml")):
                continue
            _profile(shaped, lane, kind)
            _seat_plugin(lane, shaped, kind)
            created.append(lane)
    return created


def apply_seats(pack, scope: str = "") -> list:
    """Create the seat profiles the saved counts add: this pack's, or every pack's after an installation save."""
    if scope != "installation" or not several():
        return ensure_seat_profiles(pack)
    from . import paths
    from .pack import load as load_pack

    created: list = []
    for name in paths.packs():
        with paths.use_pack(name):
            created += [lane for lane in ensure_seat_profiles(load_pack(paths.pack_path())) if lane not in created]
    return created


def save_page(pack, body: dict) -> dict:
    """What the Settings page is told after its save. With several packs the seats a raised number adds are made at
    once, since the next card may go to one; with one pack the page offers it (Apply profiles)."""
    record = save(pack, body)
    scope = str(body.get("scope") or "")
    created = apply_seats(pack, scope) if scope else []
    said = f"saved; new seats: {', '.join(created)}" if created else "saved"
    return {"ok": True, "seats": record.get("seats"), "saved": True, "out": said, "created": created}


def pages_view(pack) -> dict:
    """With several packs, what Settings shows beside the values: the installation's part and this pack's own."""
    from . import paths
    from .pack import DESKTOP_OVERRIDES
    from .pack_binding import unusable_default

    egress = pack.get("egress") or {}
    shown = ("production_hosts", "local_domains", "mcp_allow", "deny_tools")
    return {
        "installation": {
            "default_pack": paths.default_pack(),
            "packs": paths.packs(),
            "warning": unusable_default(),
            "desktop_overrides": desktop_overrides(pack),
            "desktop_choices": list(DESKTOP_OVERRIDES),
        },
        "pack_settings": {
            "name": paths.current_pack(),
            "seats_max": seat_caps(pack),
            "seats": pack_seats(pack),
            "notify": sorted(pack.get("notify") or {}),
            "egress": {key: egress[key] for key in shown if egress.get(key)},
        },
    }


def over_budget(spent: float, cap: float, windows: list, max_pct: int, providers_in_use: set) -> str:
    reasons = []
    if cap and spent >= cap:
        reasons.append(f"spent {spent:.2f} of {cap:.2f}")
    for window in windows:
        provider = window.get("provider") or ""
        if provider not in providers_in_use:
            continue
        if window.get("used", 0) >= max_pct:
            reasons.append(f"window {window.get('name')} is {window.get('used')}%")
    return "; ".join(reasons)


def budget_state(pack, now=None) -> dict:
    """What stops new kickoffs: this month's spend against the cap, and the fullest account plan window against the
    ceiling. A model-scoped window caps one model family, not the lanes, so it is shown and not counted. Nor is the
    window of a provider whose every seat bills an API key of its own: it measures a subscription those seats do not
    use (`metered_by_key`), and the dollar cap is their budget. A window the reader could not read this time counts with
    its last good reading (`stale`), so an unreadable reader never opens the gate."""
    from .usage import plan_windows, providers_in_use, providers_on_key, spent_this_month

    budget = load(pack)["budget"]
    used = providers_in_use(pack)
    keyed = providers_on_key(pack) & used
    read = plan_windows(pack, now)
    counted = [
        window
        for window in read["windows"]
        if window.get("scope") == "account" and window.get("provider") in used - keyed
    ]
    spent = spent_this_month(now)
    why = over_budget(spent, budget["monthly_usd"], counted, budget["plan_window_max_pct"], used - keyed)
    fullest = max(counted, key=lambda window: window.get("used") or 0, default=None)
    # Which providers are at their ceiling: one over its own window, every one over the spend cap (cockpitlib.quota makes
    # their seats' ready cards wait; a running card finishes its turn).
    over_providers = {}
    for provider in sorted(used):
        reasons = []
        if budget["monthly_usd"] and spent >= budget["monthly_usd"]:
            reasons.append(f"spent {spent:.2f} of {budget['monthly_usd']:.2f}")
        mine = over_budget(
            0,
            0,
            [window for window in counted if window.get("provider") == provider],
            budget["plan_window_max_pct"],
            used - keyed,
        )
        if mine:
            reasons.append(mine)
        if reasons:
            over_providers[provider] = "; ".join(reasons)
    from .quota import holds

    return {
        "month_usd": round(spent, 2),
        "cap_usd": budget["monthly_usd"],
        "max_pct": budget["plan_window_max_pct"],
        "window": fullest,
        "windows": read["windows"],
        "error": read["error"],
        "unmetered": read.get("unmetered") or [],
        "over": bool(why),
        "why": why,
        "over_providers": over_providers,
        "holds": [
            {"provider": provider, "until": hold.get("until"), "said": hold.get("said") or ""}
            for provider, hold in sorted(holds(now).items())
        ],
        "families": sorted(used),
        "metered_by_key": sorted(keyed),
        "ignored": sorted({str(window.get("provider")) for window in read["windows"] if window not in counted}),
    }
