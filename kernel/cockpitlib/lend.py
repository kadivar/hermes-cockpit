"""A privileged login lent to one card. The normal list never shows it."""
import json
import os
import time

from .errors import CockpitError, Conflict
from .paths import watch_dir

MARK = "PRIVILEGED LOGIN NEEDED"
LEND_MINUTES = 30


def _path(name: str) -> str:
    return os.path.join(watch_dir(), name)


def _read(name: str):
    path = _path(name)
    if not os.path.isfile(path):
        return []
    try:
        data = json.loads(open(path, encoding="utf-8").read() or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return data


def _write(name: str, rows) -> None:
    os.makedirs(watch_dir(), mode=0o700, exist_ok=True)
    path = _path(name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(rows).encode())
    finally:
        os.close(fd)


def _log(line: str) -> None:
    os.makedirs(watch_dir(), mode=0o700, exist_ok=True)
    with open(_path("admin-lends.log"), "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def request_line(pack, step: str, why: str) -> str:
    """The block line. The environment word comes from the pack."""
    environment = str(((pack or {}).get("privileged") or {}).get("environment") or "")
    return f"{MARK} · {environment} · {step} · {why}"


def ask(text: str):
    """(environment, step, why) when the block is a privileged-login request."""
    parts = [part.strip() for part in (text or "").split("·")]
    if len(parts) < 4 or parts[0] != MARK:
        return None
    return parts[1], parts[2], parts[3]


def note_block(text: str, card: str = "") -> str:
    parsed = ask(text)
    if not parsed:
        return ""
    environment, step, why = parsed
    rows = [row for row in _read("blocks.json") if row.get("card") != card]
    rows.append({"card": card, "text": text, "environment": environment, "step": step, "why": why})
    _write("blocks.json", rows)
    return "asked"


def inbox_rows() -> list:
    rows = []
    for row in _read("blocks.json"):
        rows.append({
            "name": "privileged",
            "ok": False,
            "reason": row.get("text") or "",
            "summary": row.get("step") or "",
            "card": row.get("card") or "",
            "options": ["Approve this step", "Deny"],
        })
    return rows


def _drop_previous_lend(card: str) -> None:
    """One lend per card. The previous vault copy is removed before the next approval."""
    from .vault import entry_records
    for item, path in entry_records():
        if item.get("lent") == card and os.path.isfile(path):
            os.remove(path)
            _log(f"RETURN {card} ← {item.get('lane') or ''}: replaced")


def _slot_login_path(slot: int) -> str:
    from .slots import state_dir
    return os.path.join(state_dir(int(slot or 1)), "login.json")


def _read_slot_login(slot: int) -> dict:
    path = _slot_login_path(slot)
    if not os.path.isfile(path):
        return {}
    try:
        loaded = json.loads(open(path, encoding="utf-8").read() or "{}")
    except json.JSONDecodeError:
        return {}
    if not isinstance(loaded, dict):
        return {}
    return loaded


def _write_slot_login(slot: int, record: dict) -> None:
    path = _slot_login_path(slot)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(record).encode())
    finally:
        os.close(fd)


def _restore_own_login(row) -> None:
    """The privileged step is over. The slot goes back to the lane's own login."""
    slot = int(row.get("slot") or 1)
    previous = row.get("previous") if isinstance(row.get("previous"), dict) else {}
    origin = previous.get("origin") or ""
    email = previous.get("email") or ""
    if origin and email:
        from .vault import fill_login
        try:
            fill_login(row.get("lane") or "", origin, email, slot)
            return
        except CockpitError:
            pass
    from .vault import logout
    logout(slot)


def _labelled_login(items) -> dict:
    """The pack's labelled privileged login. Another privileged login is not lent in its place."""
    from .pack import load
    from .paths import pack_path
    label = str((load(pack_path()).get("privileged") or {}).get("label") or "")
    privileged = [item for item in items or [] if isinstance(item, dict) and item.get("privileged") and not item.get("lent")]
    if label:
        for item in privileged:
            if str(item.get("email") or "") == label or str(item.get("label") or "") == label:
                return item
    if privileged:
        return privileged[0]
    return {}


def _card_lane(pack, card: str) -> str:
    """The seat on this card. An Inbox approval that omits the lane still lends to that seat."""
    found = ""
    if not pack or not card:
        return found
    from .kanban import board_cards
    for row in board_cards((pack or {}).get("board") or ""):
        if str(row.get("id") or "") != str(card):
            continue
        found = str(row.get("assignee") or "")
        break
    return found


def approve(card: str, lane: str, slot: int = 1, pack=None) -> str:
    """Copy the privileged login into the lane vault for this card. The slot uses it for this step only."""
    if not str(lane or "").strip():
        lane = _card_lane(pack, card)
    from .vault import _items, sealed_to, store_login
    if not sealed_to():
        raise CockpitError("vault is not sealed. cockpit vault init --key <fingerprint>")
    source = _labelled_login(_items())
    if not source:
        raise CockpitError("no privileged login stored")
    _drop_previous_lend(card)
    store_login(
        source.get("origin") or "",
        source.get("email") or "",
        source.get("secret") or "",
        source.get("org") or "",
        otp=source.get("otp") or "",
        lane=lane,
        lent=card,
    )
    number = int(slot or 1)
    current = _read_slot_login(number)
    previous = {"origin": current.get("origin") or "", "email": current.get("email") or ""}
    step = _step_for(card)
    _write_slot_login(number, {
        "origin": source.get("origin") or "",
        "email": source.get("email") or "",
        "secret": source.get("secret") or "",
        "privileged": True,
        "step": step,
        "card": card,
    })
    rows = [row for row in _read("admin-lends.json") if row.get("card") != card]
    rows.append({
        "card": card,
        "lane": lane,
        "email": source.get("email") or "",
        "at": int(time.time()),
        "slot": number,
        "previous": previous,
        "step": step,
    })
    _write("admin-lends.json", rows)
    _log(f"LEND {card} → {lane}")
    _write("blocks.json", [row for row in _read("blocks.json") if row.get("card") != card])
    return "lent"


def _step_for(card: str) -> str:
    """The step named on this card's privileged-login request. Empty when there is none."""
    for row in _read("blocks.json"):
        if row.get("card") == card:
            return str(row.get("step") or "")
    return ""


def use_step(card: str, step: str) -> str:
    """The lane may perform the approved step once. Any other step is refused, and the slot then returns to the lane's own login."""
    rows = _read("admin-lends.json")
    match = None
    for row in rows:
        if row.get("card") == card:
            match = row
    if not match:
        raise CockpitError("no privileged lend")
    if match.get("used"):
        raise CockpitError("that step is already done")
    allowed = str(match.get("step") or "")
    if not allowed:
        raise CockpitError("that step is not allowed")
    if str(step or "").strip() != allowed:
        raise CockpitError("that step is not allowed")
    match["used"] = True
    _write("admin-lends.json", rows)
    _restore_own_login(match)
    _log(f"STEP {card} {allowed}")
    return "done"


def deny(card: str, pack=None) -> str:
    """Deny leaves the row blocked. Undoing that denial is a new request."""
    from .testflow import accept_block
    _write("blocks.json", [row for row in _read("blocks.json") if row.get("card") != card])
    environment = ""
    if pack:
        environment = str((pack.get("privileged") or {}).get("environment") or "")
    text = f"missing the privileged step in {environment}. who: the human".strip()
    accept_block(text)
    if pack and card:
        from .acts import answer_card
        try:
            answer_card(pack, card, f"block {text}", unblock=False)
        except (CockpitError, Conflict):
            pass
    rows = _read("denies.json")
    rows.append({"card": card, "undo": "a new request", "environment": environment})
    _write("denies.json", rows)
    _log(f"DENY {card}")
    return "denied"


def take_back(now=None, status_of=None) -> list:
    """Return lends whose card ended, blocked again, or aged out. A lend with no record is dropped."""
    from .vault import entry_records
    moment = int(now or time.time())
    keep = []
    returned = []
    for row in _read("admin-lends.json"):
        reason = ""
        if status_of:
            status, blocked_at = status_of(row.get("card") or "")
            if moment - int(row.get("at") or 0) > LEND_MINUTES * 60:
                reason = f"{LEND_MINUTES} minutes passed"
            elif status in (None, "done", "archived"):
                reason = f"the card is {status or 'gone'}"
            elif status in ("blocked", "triage") and int(blocked_at or 0) > int(row.get("at") or 0):
                reason = "the card blocked again"
        if reason:
            returned.append((row.get("card"), row.get("lane"), reason))
            _restore_own_login(row)
            _log(f"RETURN {row.get('card')} ← {row.get('lane')}: {reason}")
            continue
        keep.append(row)
    if returned:
        _write("admin-lends.json", keep)
    held = {row.get("card") for row in keep}
    for item, path in entry_records():
        if item.get("lent") and item.get("lent") not in held and os.path.isfile(path):
            os.remove(path)
            returned.append((item.get("lent"), item.get("lane"), "no lend record"))
            _log(f"RETURN {item.get('lent')} ← {item.get('lane')}: no lend record")
    return returned
