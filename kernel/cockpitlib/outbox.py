"""Create and move intents. Lanes write. The gatekeeper endorses. The human publishes."""
import os

from .errors import CockpitError
from .intents import TYPES, advance, all_intents, check_ticket, load, next_seq, save
from .localrefs import find_local_refs
from .refusals import record
from .store import log
from .timeutil import iso


def _payload_text(payload) -> str:
    parts = []
    for value in (payload or {}).values():
        if isinstance(value, str):
            parts.append(value)
    return "\n".join(parts)


def implied_after(ticket: str, kind: str, payload) -> str:
    if payload.get("after"):
        return payload["after"]
    if kind not in ("open-pr", "pr-comment", "pr-edit"):
        return ""
    repo = payload.get("repo")
    for intent in all_intents(ticket):
        body = intent.get("payload") or {}
        if intent["type"] == "push-branch" and body.get("repo") == repo and intent["status"] in ("pending", "endorsed"):
            return intent["id"]
    return ""


def create(pack, ticket, kind, card, summary, payload, created_by="human", risk="low") -> dict:
    check_ticket(ticket, pack.get("ticket_pattern"))
    from .halt import refuse
    refuse(ticket)
    if kind not in TYPES:
        raise CockpitError(f"unknown type {kind}")
    hits = find_local_refs(_payload_text(payload))
    if hits:
        record(ticket, kind, card, created_by, hits[0])
        raise CockpitError(f"local reference: {hits[0]}")
    if kind == "pr-review-submit":
        refuse_unread({"type": kind, "ticket": ticket, "payload": payload})
    payload = dict(payload or {})
    payload["after"] = implied_after(ticket, kind, payload) or payload.get("after") or ""
    seq = next_seq(ticket)
    intent = {
        "id": f"{ticket}/{seq}-{kind}",
        "type": kind,
        "card_id": card,
        "ticket": ticket,
        "created_at": iso(),
        "created_by": created_by,
        "status": "pending",
        "risk_hint": risk,
        "agent_summary": summary[:300],
        "payload": payload,
    }
    save(intent)
    _request_sweep(ticket)
    return _maybe_hold_skills(pack, intent)


def _request_sweep(ticket: str) -> None:
    from .paths import watch_dir
    folder = watch_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "sweep.request")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(ticket + "\n")


def endorse(iid, risk, notes, lane, provider, model) -> dict:
    intent = load(iid)
    advance(intent, "endorsed", lane or "gatekeeper")
    intent["endorsement"] = {
        "sha": (intent.get("payload") or {}).get("sha") or "",
        "time": iso(),
        "risk": risk,
        "notes": notes,
        "by": lane or "gatekeeper",
        "provider": provider,
        "model": model,
    }
    save(intent)
    return intent


def human_gate() -> None:
    """Hold and drop are human acts. A lane does not take them."""
    if os.environ.get("COCKPIT_LANE"):
        from .errors import CockpitError
        raise CockpitError("hold and drop stay with the human")


def hold(iid, reason, waits="human", rework="", ask="", options=None) -> dict:
    intent = load(iid)
    advance(intent, "held", "gatekeeper")
    intent["hold"] = {
        "time": iso(),
        "reason": reason,
        "waits": waits,
        "rework": rework,
        "ask": ask,
        "options": options or [],
    }
    save(intent)
    if rework and not ask:
        return amend(iid, summary=rework, created_by=intent.get("created_by") or "lane")
    return intent


def amend(iid, summary="", payload=None, created_by="lane") -> dict:
    intent = load(iid)
    if payload:
        intent["payload"] = {**(intent.get("payload") or {}), **payload}
    if summary:
        intent["agent_summary"] = summary[:300]
    intent.pop("endorsement", None)
    advance(intent, "pending", created_by)
    save(intent)
    _request_sweep(intent["ticket"])
    return intent


def drop(iid, note="") -> dict:
    intent = load(iid)
    advance(intent, "dropped", "human")
    intent["human"] = {"decision": "drop", "note": note, "time": iso()}
    save(intent)
    return intent


def _reads_path(ticket: str) -> str:
    from .paths import qa
    return os.path.join(qa(), ticket, "reads.log")


def lines_read(ticket: str) -> set:
    """Lines a reviewer tool actually read for this ticket."""
    path = _reads_path(ticket)
    if not ticket or not os.path.isfile(path):
        return set()
    return {line.strip() for line in open(path, encoding="utf-8") if line.strip()}


def note_read(ticket: str, line: str) -> str:
    """Record one line the reviewer read. A repeated read stays a single line."""
    text = str(line or "").strip()
    if not ticket or not text:
        return ""
    if text in lines_read(ticket):
        return text
    path = _reads_path(ticket)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text + "\n")
    return text


def refuse_unread(intent) -> None:
    """A finding that cites a line the reviewer did not read is refused."""
    if (intent or {}).get("type") != "pr-review-submit":
        return
    from .testflow import keep_finding
    payload = (intent or {}).get("payload") or {}
    read = lines_read((intent or {}).get("ticket") or "")
    for line in payload.get("cites") or []:
        keep_finding(str(line), read)


def verify(iid=None, head_sha=None, remote_tip=None, intent=None) -> list:
    """Return a list of problems. Empty means the intent may be endorsed."""
    if intent is None:
        intent = load(iid)
    problems = []
    payload = intent.get("payload") or {}
    if head_sha is None and payload.get("sha") and payload.get("repo"):
        from .worktree import head_of
        head_sha = head_of(intent.get("ticket") or "", payload.get("repo") or "")
    if head_sha and payload.get("sha") and payload["sha"] != head_sha:
        problems.append("sha does not match worktree HEAD")
    if remote_tip is not None and payload.get("remote_sha") and payload["remote_sha"] != remote_tip:
        problems.append("lease moved")
    problems.extend(f"local reference: {hit}" for hit in find_local_refs(_payload_text(payload)))
    if payload.get("rebase_only") and payload.get("content_changed"):
        problems.append("rebase mixed with content")
    return problems


def _maybe_hold_skills(pack, intent) -> dict:
    from .paths import qa
    required = ((pack.get("skills") or {}).get("intent") or {}).get(intent["type"]) or []
    if not required:
        return intent
    path = os.path.join(qa(), intent["ticket"], "skills.log")
    text = None
    if os.path.isfile(path):
        text = open(path, encoding="utf-8").read()
    if skills_exit(text, required) == 0:
        return intent
    return hold(intent["id"], "missing skill", waits="lane")


def skills_exit(log_text, required) -> int:
    """0 ok, 1 missing skill, 2 log not written yet."""
    if log_text is None:
        return 2
    loaded = skills_named(log_text)
    if any(name not in loaded for name in required):
        return 1
    return 0


def skills_named(log_text) -> list:
    names = []
    for line in (log_text or "").splitlines():
        text = line.strip()
        if not text.startswith("skill:"):
            continue
        name = text.split(":", 1)[1].strip()
        if name and name not in names:
            names.append(name)
    return names


def extra_skills(pack, mode: str, names) -> list:
    """Skills beyond the mode's kickoff list. The router may add one of these."""
    kickoff = ((pack.get("skills") or {}).get("kickoff") or {}).get(mode) or []
    base = {str(item) for item in kickoff}
    extras = []
    for name in names or []:
        label = str(name or "").strip()
        if not label or label in base or label in extras:
            continue
        extras.append(label)
    return extras


def record_skill(pack, ticket: str, mode: str, name: str) -> str:
    """Record a skill the lane loaded. A second skill outside the kickoff list is refused."""
    from .paths import qa
    label = (name or "").strip()
    if not ticket or not label:
        raise CockpitError("skill")
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "skills.log")
    current = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
    loaded = skills_named(current)
    if label not in loaded:
        loaded.append(label)
    if len(extra_skills(pack, mode, loaded)) > 1:
        raise CockpitError("the router chooses one skill")
    if label not in skills_named(current):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"skill:{label}\n")
    return label


def ack(iid) -> dict:
    intent = load(iid)
    if intent["type"] != "ticket-done":
        raise CockpitError("ack is for ticket-done")
    advance(intent, "acknowledged", "human")
    save(intent)
    log(f"ACK {iid}")
    return intent
