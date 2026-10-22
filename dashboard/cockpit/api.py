"""Routes the page calls. Without a pack, mutating routes say to migrate."""
import os

from fastapi import APIRouter, HTTPException

from cockpitlib.errors import NeedMigrate
from cockpitlib.paths import pack_path

router = APIRouter()


def _pack():
    path = pack_path()
    if not os.path.isfile(path):
        raise NeedMigrate()
    from cockpitlib.pack import load
    return load(path)


def _with_new_comments(item):
    """The list row carries the new comments so the inbox shows one row per pull request."""
    payload = item.get("payload") or {}
    pr = dict(item.get("pr") or {})
    repo = str(payload.get("repo") or pr.get("repo") or "")
    number = payload.get("number") or pr.get("number")
    if not repo or not number:
        return pr or None
    from cockpitlib.acts import new_comment_rows
    ticket = str(item.get("ticket") or "")
    for row in new_comment_rows():
        if str(row.get("repo") or "") != repo or str(row.get("number")) != str(number):
            continue
        if row.get("ticket") and row.get("ticket") != ticket:
            continue
        comments = row.get("new") or []
        pr["repo"] = repo
        pr["number"] = number
        pr["new_count"] = len(comments)
        pr["new"] = [comment for comment in comments if isinstance(comment, dict)]
        return pr
    return pr or None


def _guard():
    try:
        return _pack()
    except NeedMigrate as exc:
        raise HTTPException(409, str(exc)) from exc


_CHAIN_SHOWN = {"endorsed", "posted", "published", "published-manually"}


def _with_chain(rows) -> list:
    """Publish order, and a hidden first step until the following intent is endorsed."""
    from cockpitlib.intents import ORDER
    by_id = {row.get("id"): row for row in rows}
    follower = {}
    for row in rows:
        parent = (row.get("payload") or {}).get("after") or ""
        if parent and parent not in follower:
            follower[parent] = row
    for row in rows:
        row["order"] = ORDER.get(row.get("type"), 99)
        chain = {}
        child = follower.get(row.get("id"))
        if child and child.get("status") not in _CHAIN_SHOWN:
            chain["followed_by"] = child.get("id") or ""
        parent_id = (row.get("payload") or {}).get("after") or ""
        if parent_id:
            chain["role"] = "content"
            chain["step1_status"] = (by_id.get(parent_id) or {}).get("status") or ""
        if chain:
            row["chain"] = chain
    return rows


@router.get("/list")
def list_intents():
    pack = _guard()
    from cockpitlib.intents import all_intents
    rows = []
    counts = {}
    for item in all_intents():
        status = item.get("status") or "pending"
        counts[status] = counts.get(status, 0) + 1
        payload = item.get("payload") or {}
        rows.append({
            "id": item.get("id"),
            "ticket": item.get("ticket"),
            "type": item.get("type"),
            "status": status,
            "summary": item.get("agent_summary") or "",
            "risk": (item.get("endorsement") or {}).get("risk") or item.get("risk_hint") or "",
            "target": payload.get("repo") or payload.get("issue") or "",
            "payload": payload,
            "path": item.get("id"),
            "created_at": item.get("created_at"),
            "created_by": item.get("created_by"),
            "digest_no": item.get("digest_no") or 0,
            "endorsed": item.get("endorsement"),
            "ci": item.get("ci"),
            "pr": _with_new_comments(item),
            "prs": item.get("prs") or [],
        })
    return {"name": pack["name"], "intents": [row["id"] for row in rows], "counts": counts, "rows": _with_chain(rows)}


@router.get("/intent")
def intent(id: str):
    _guard()
    from cockpitlib.intents import load
    return load(id)


@router.post("/publish")
def publish(body: dict):
    pack = _guard()
    if body.get("confirm") != body.get("id"):
        raise HTTPException(400, "confirm must echo the id")
    from cockpitlib.intents import load, save
    from cockpitlib.publish import execute, forge_for
    row = load(body["id"])
    explicit = False
    if row.get("type") == "pr-review-submit" and row.get("status") == "posted":
        payload = dict(row.get("payload") or {})
        if body.get("event"):
            payload["event"] = body["event"]
            explicit = body["event"] == "APPROVE"
        if "summary" in body:
            payload["body"] = body.get("summary") or ""
        row["payload"] = payload
    from cockpitlib.errors import CockpitError
    try:
        receipt = execute(row, forge_for(pack), dry_run=bool(body.get("dry_run")), explicit_approve=explicit, pack=pack)
    except CockpitError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not body.get("dry_run"):
        save(row)
    if not receipt.get("ok") and not receipt.get("dry_run"):
        raise HTTPException(400, str(receipt.get("error") or "refused"))
    return {"pack": pack["name"], "receipt": receipt}


@router.get("/capacity")
def capacity():
    pack = _guard()
    from cockpitlib.capacity import compute
    from cockpitlib.kanban import open_cards
    from cockpitlib.slots import free_slots
    from cockpitlib.settings import load as load_settings
    seats = load_settings(pack)["seats"]
    caps = compute(len(free_slots(seats["slots"])), open_cards(pack["board"]), seats)
    spec = (
        ("dev", "Dev", caps["dev"], max(seats["intake"], 1)),
        ("test", "Test", caps["test"], max(seats["slots"], seats["intake"])),
        ("review", "Review", caps["review"], seats["reviewer"]),
        ("bump", "Bump", caps["review"], seats["reviewer"]),
        ("question", "Question", caps["question"], seats["analyst"]),
    )
    flows = []
    for key, label, free, total in spec:
        tone = "ok"
        if free <= 0:
            tone = "danger"
        if free == 1:
            tone = "warn"
        flows.append({"key": key, "label": label, "free": free, "of": total, "tone": tone, "why": f"{label} {free} of {total}"})
    caps["flows"] = flows
    caps["time"] = "now"
    return caps


@router.get("/settings")
def settings():
    pack = _guard()
    from cockpitlib.settings import load
    data = load(pack)
    from cockpitlib.paths import watch_dir, workspace
    data["path"] = os.path.relpath(os.path.join(watch_dir(), "settings.json"), workspace())
    data["display_name"] = pack["providers"]["coding"].get("display_name") or "Chat"
    data["settings"] = {
        "seats": data["seats"],
        "budget": data["budget"],
        "shared_chrome_hours": data["shared_chrome_hours"],
    }
    data["limits"] = {"slots": [0, 8], "intake": [1, 8], "reviewer": [1, 8], "analyst": [1, 8]}
    from cockpitlib.settings import missing_lanes
    data["missing_lanes"] = missing_lanes(pack)
    data["apply"] = {"running": False}
    return data


@router.post("/kickoff")
def kickoff(body: dict):
    pack = _guard()
    from cockpitlib.capacity import compute, refusal
    from cockpitlib.halt import describe, halted
    from cockpitlib.kanban import card_title, open_cards, open_twin
    from cockpitlib.slots import free_slots
    ticket = body.get("ticket") or ""
    mode = body.get("mode") or "intake"
    marker = halted(ticket) if ticket else None
    if marker:
        raise HTTPException(409, describe(ticket, marker))
    title = card_title(mode, ticket, pack=pack) if mode != "bumps" else f"{ticket}: {mode}"
    twin = open_twin(pack["board"], mode, ticket, title=title)
    if twin:
        raise HTTPException(409, f"already open: card {twin}")
    if mode == "bumps":
        from cockpitlib.acts import bump_card
        existing = bump_card(body.get("repo") or "", body.get("prs") or [])
        if existing:
            raise HTTPException(409, f"already started on {existing}")
    if mode in ("tester", "test"):
        from cockpitlib.errors import CockpitError
        from cockpitlib.slots import tester_slot
        try:
            tester_slot(pack, ticket)
        except CockpitError as exc:
            raise HTTPException(409, str(exc)) from exc
    if mode in ("worker", "tester", "reviewer", "test", "review", "rework") and ticket:
        from cockpitlib.acts import intake_waiting
        if intake_waiting(pack, ticket):
            raise HTTPException(409, "intake is waiting for go")
    from cockpitlib.settings import load as load_settings
    seats = load_settings(pack)["seats"]
    caps = compute(len(free_slots(seats["slots"])), open_cards(pack["board"]), seats)
    why = refusal(mode, caps)
    named_repos = [str(item).strip() for item in (body.get("repos") or []) if str(item).strip()]
    if why and not (mode == "bumps" and named_repos and not body.get("repo")):
        raise HTTPException(409, why)
    if why and mode == "bumps" and named_repos and not body.get("repo"):
        project = str(pack.get("jira_project") or "BATCH")
        batch = f"{project}-BUMPS"
        pending = [name for name in named_repos if not open_twin(pack["board"], "bumps", batch, name, card_title("bumps", batch, pack=pack, repo=name))]
        if pending:
            raise HTTPException(409, why)
    from cockpitlib.kanban import place_card
    from cockpitlib.lanes import free_lane
    waiting_for_tester = False
    if mode in ("worker", "tester", "reviewer", "test", "review", "rework"):
        from cockpitlib.errors import CockpitError
        from cockpitlib.plan import require_decision
        try:
            require_decision(ticket)
            if mode in ("reviewer", "review"):
                from cockpitlib.acts import open_test_rows, reviewer_ready
                try:
                    reviewer_ready(pack, ticket)
                except CockpitError:
                    waiting_for_tester = True
                open_test_rows(ticket)
            if mode in ("tester", "test"):
                from cockpitlib.acts import start_manual_plan
                start_manual_plan(pack, ticket)
        except Exception as exc:
            from cockpitlib.errors import CockpitError
            if isinstance(exc, CockpitError):
                raise HTTPException(409, str(exc)) from exc
            raise
    kind = {"intake": "intake", "rework": "worker", "test": "tester", "review": "reviewer", "bumps": "reviewer", "analyst": "analyst"}.get(mode, "intake")
    lane = free_lane(kind, pack, open_cards(pack["board"]))
    if mode == "intake" and seats["slots"]:
        from cockpitlib.acts import begin_change
        from cockpitlib.errors import CockpitError
        shaped = dict(pack)
        shaped["seats"] = seats
        try:
            begin_change(shaped, ticket, body.get("prompt") or "", lane)
        except CockpitError as exc:
            raise HTTPException(409, str(exc)) from exc
    named = [str(item).strip() for item in (body.get("repos") or []) if str(item).strip()]
    if mode == "bumps" and named and not body.get("repo"):
        import os
        from cockpitlib.acts import kickoff_text
        from cockpitlib.paths import qa
        project = str(pack.get("jira_project") or "BATCH")
        made = []
        for repo_name in named:
            batch = f"{project}-BUMPS"
            repo_title = card_title("bumps", batch, pack=pack, repo=repo_name)
            twin_card = open_twin(pack["board"], "bumps", batch, repo_name, repo_title)
            if twin_card:
                made.append({"repo": repo_name, "card_id": twin_card, "already": True})
                continue
            repo_lane = free_lane("reviewer", pack, open_cards(pack["board"]))
            text = kickoff_text(pack, f"{project}-BUMPS", "bumps", body.get("prompt") or "")
            folder = os.path.join(qa(), f"{project}-BUMPS", "human")
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, f"{repo_name}.md"), "w", encoding="utf-8") as handle:
                handle.write(text)
            skills = ((pack.get("skills") or {}).get("kickoff") or {}).get("bumps") or []
            repo_card = place_card(pack["board"], repo_title, repo_lane, "ready", body=text, skills=skills,
                                   kind="bumps", ticket=batch, key=repo_name, pack=pack, repos=[repo_name])
            made.append({"repo": repo_name, "card_id": repo_card, "lane": repo_lane, "already": False})
        return {"ok": True, "cards": made, "card_id": made[-1]["card_id"], "title": card_title("bumps", f"{project}-BUMPS", pack=pack, repo=named[-1]), "lane": made[-1].get("lane") or ""}
    from cockpitlib.acts import kickoff_text, take_bumps
    import os
    from cockpitlib.paths import platform_dir, qa
    body_text = kickoff_text(pack, ticket, mode, body.get("prompt") or "")
    if body.get("chrome"):
        from cockpitlib.settings import lend_chrome
        loan = lend_chrome(pack, ticket)
        body_text += f"browser lent for {loan['hours']}h\n"
    folder = os.path.join(qa(), ticket, "human") if ticket else os.path.join(platform_dir(), "human")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{mode}.md"), "w", encoding="utf-8") as handle:
        handle.write(body_text)
    skills = ((pack.get("skills") or {}).get("kickoff") or {}).get(mode) or []
    card_id = place_card(
        pack["board"], title, lane, "blocked" if waiting_for_tester else "ready", body=body_text, skills=skills,
        reason="waiting for the tester" if waiting_for_tester else "", kind=mode if mode != "bumps" else "", ticket=ticket,
        pack=pack, repos=named if mode != "bumps" else [body.get("repo") or ""],
    )
    if mode == "bumps":
        take_bumps(pack, body.get("repo") or "", card_id, body.get("prs") or [])
    return {"ok": True, "title": title, "card_id": card_id, "lane": lane, "display_name": pack["providers"]["coding"].get("display_name") or "Chat"}


@router.post("/intake-finish")
def intake_finish(body: dict):
    pack = _guard()
    from cockpitlib.acts import finish_intake
    from cockpitlib.errors import CockpitError
    try:
        return finish_intake(pack, body.get("id") or "", body.get("proposal") or "")
    except CockpitError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/screen")
def screen():
    pack = _guard()
    from dashboard.cockpit.screen import build
    return build(pack, capacity())


@router.post("/setup")
def run_setup():
    pack = _guard()
    from cockpitlib.setup import setup
    setup(pack)
    return {"ok": True, "name": pack["name"]}


@router.get("/needs-you")
def needs_you():
    _guard()
    from cockpitlib.health import failing_records
    from cockpitlib.paths import watch_dir
    rows = []
    for item in failing_records(watch_dir()):
        record = item["record"]
        text = item["reason"]
        rows.append({
            "name": item["name"],
            "ok": False,
            "reason": text,
            "summary": text,
            "fails": record.get("fails") or 0,
            "last_ok": record.get("last_ok"),
            "last_error": record.get("last_error"),
            "error": record.get("output") or "",
        })
    from cockpitlib.lend import inbox_rows
    return {"rows": rows, "cards": [], "watchers": rows, "privileged": inbox_rows()}


from dashboard.cockpit.routes import mount

mount(router)
