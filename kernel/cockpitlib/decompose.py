"""After go, intake breaks the ticket into cards: per repo, the pack's chain of kinds (a worker, then a tester, then a
reviewer, say), each the child of the one before. Intake writes the breakdown; the kernel checks it against the pack
and the plan and makes the cards through the board."""
import json
import os

from .errors import CockpitError

DEFAULT_CHAIN = ("work", "tester", "review")   # the chain's tester runs the approved plan's rows; `test` is a Test kickoff
ROLE_OF = {"work": "worker", "rework": "worker", "test": "tester", "tester": "tester", "review": "reviewer"}
DEFAULT_BODY = """{ticket}: {role} on {repo}.

Plan: {plan}
Slot: {slot}
PRs: {prs}
Plan gate: {plan_gate}
"""
GATES = ("auto", "human")


def chain(pack) -> list:
    return list((((pack or {}).get("skills") or {}).get("cards") or {}).get("decompose") or DEFAULT_CHAIN)


def body_template(pack) -> str:
    path = (((pack or {}).get("skills") or {}).get("cards") or {}).get("body")
    if path:
        return open(path, encoding="utf-8").read()
    return DEFAULT_BODY


def check(pack, ticket: str, breakdown) -> list:
    """The breakdown's rows, normalised: [{repo, slot, prs, plan_gate, model}]. Anything the pack does not know is refused."""
    from .plan import decided
    if not decided(ticket):
        raise CockpitError(f"{ticket} has no go: the breakdown comes after it")
    rows = breakdown.get("repos") if isinstance(breakdown, dict) else None
    if not isinstance(rows, list) or not rows:
        raise CockpitError("the breakdown lists repos: [{repo, slot, prs, plan_gate}]")
    known = {repo["name"] for repo in pack["repos"]["repos"] if repo.get("name")}
    seen = set()
    found = []
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"repo", "slot", "prs", "plan_gate", "model", "note", "after"}:
            raise CockpitError("each breakdown row takes repo, slot, prs, plan_gate, model, note and after")
        repo = str(row.get("repo") or "")
        if repo not in known:
            raise CockpitError(f"{repo or 'a row'} is not a repo of this pack ({', '.join(sorted(known))})")
        if repo in seen:
            raise CockpitError(f"{repo} is listed twice")
        seen.add(repo)
        gate = str(row.get("plan_gate") or "auto")
        if gate not in GATES:
            raise CockpitError(f"plan_gate is auto or human, not {gate}")
        prs = row.get("prs") or []
        if not isinstance(prs, list):
            raise CockpitError("prs is a list")
        found.append({"repo": repo, "slot": str(row.get("slot") or "auto"), "prs": [str(item) for item in prs], "plan_gate": gate,
                      "model": str(row.get("model") or ""), "note": str(row.get("note") or ""),
                      **({"after": str(row["after"])} if row.get("after") else {})})
    return _in_order(found)


def _in_order(rows: list) -> list:
    """A row with `after: <repo>` is made once that repo's row is, and its first card waits for that repo's last card (the backend
    before the frontend). Rows without it keep their order."""
    repos = {row["repo"] for row in rows}
    for row in rows:
        if row.get("after") and (row["after"] not in repos or row["after"] == row["repo"]):
            raise CockpitError(f"{row['repo']} comes after {row['after']}, which is not another row of this breakdown")
    ordered = []
    pending = list(rows)
    while pending:
        ready = [row for row in pending if not row.get("after") or row["after"] in {done["repo"] for done in ordered}]
        if not ready:
            raise CockpitError("the rows come after each other in a loop")
        ordered.append(ready[0])
        pending.remove(ready[0])
    return ordered


def decompose(pack, ticket: str, breakdown) -> dict:
    """Make each repo's chain of cards. A card already made for the same ticket, repo and kind is kept, not doubled."""
    from .halt import refuse
    from .kanban import card_skills, card_title, open_cards, place_card
    from .lanes import free_lane
    from .plan import plan_path
    from .skilllog import current_card
    refuse(ticket)
    rows = check(pack, ticket, breakdown)
    _board, parent_card = current_card()
    template = body_template(pack)
    made = []
    last = {}
    for row in rows:
        parent = last.get(row.get("after")) or (parent_card if parent_card else "")
        for kind in chain(pack):
            role = ROLE_OF.get(kind, "worker")
            lane = free_lane(role, pack, open_cards(pack["board"]), ticket=ticket)
            title = card_title(kind, ticket, pack=pack, repo=row["repo"])
            if row["repo"] not in title:
                title = f"{title} ({row['repo']})"
            body = template.format(ticket=ticket, role=role, repo=row["repo"], plan=plan_path(ticket), slot=row["slot"],
                                   prs=", ".join(row["prs"]) or "none yet", plan_gate=row["plan_gate"], note=row["note"])
            card = place_card(pack["board"], title, lane, "ready", body=body, parents=[parent] if parent else (),
                              skills=card_skills(pack, kind, repos=[row["repo"]]), kind=kind, ticket=ticket, pack=pack,
                              repos=[row["repo"]], idempotency_key=f"decompose-{ticket}-{row['repo']}-{kind}",
                              model_override=row["model"] if role == "worker" else "")
            made.append({"repo": row["repo"], "kind": kind, "lane": lane, "card": card, "parent": parent})
            parent = card
        last[row["repo"]] = parent
    from .paths import qa
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    json.dump({"rows": rows, "cards": made}, open(os.path.join(folder, "breakdown.json"), "w", encoding="utf-8"), indent=1)
    return {"ok": True, "ticket": ticket, "cards": made}
