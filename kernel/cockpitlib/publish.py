"""One publisher per intent type. A mismatch leaves the intent unpublished."""
import os

from .errors import CockpitError
from .intents import MANUAL_TYPES, advance
from .patchapply import actions, leave_open
from .store import log
from .timeutil import iso


class MemoryForge:
    """In-memory forge for tests and dry planning. No network."""

    def __init__(self):
        self.tips = {}
        self.pushes = []
        self.prs = []
        self.comments = []
        self.reviews = []
        self.discards = []
        self.jira = []
        self.reruns = []
        self.readback_sha = None

    def tip(self, repo, branch):
        return self.tips.get((repo, branch))

    def push(self, repo, branch, sha, lease):
        current = self.tip(repo, branch)
        if lease and current and current != lease:
            raise CockpitError("lease moved")
        self.tips[(repo, branch)] = sha
        self.pushes.append({"repo": repo, "branch": branch, "sha": sha, "lease": lease})
        return self.readback_sha or sha

    def open_pr(self, repo, base, head, title):
        for pr in self.prs:
            if pr["repo"] == repo and pr["head"] == head and pr["base"] == base:
                pr["title"] = title
                return pr
        pr = {"repo": repo, "base": base, "head": head, "title": title, "number": len(self.prs) + 1}
        self.prs.append(pr)
        return pr

    def edit_pr(self, repo, number, fields):
        self.comments.append({"kind": "edit", "repo": repo, "number": number, "fields": fields})
        return fields

    def comment(self, repo, number, body):
        self.comments.append({"repo": repo, "number": number, "body": body})
        return {"body": body}

    def review(self, repo, number, event, body, pending=False):
        row = {"repo": repo, "number": number, "event": event, "body": body, "state": "pending" if pending else "submitted"}
        self.reviews.append(row)
        return row

    def discard_review(self, repo, number):
        row = {"repo": repo, "number": number}
        self.discards.append(row)
        return row

    def jira_write(self, kind, payload):
        self.jira.append({"kind": kind, "payload": payload})
        return payload

    def rerun(self, repo, run_id):
        self.reruns.append({"repo": repo, "run_id": run_id})
        return {"repo": repo, "run_id": run_id}


def _refuse_lane() -> None:
    if os.environ.get("COCKPIT_LANE"):
        raise CockpitError("a lane cannot publish")


def _chain_first(intent, by_id):
    after = (intent.get("payload") or {}).get("after")
    if not after:
        return None
    return by_id.get(after)


def publish_all(rows, forge, confirms=None) -> list:
    """Send ready intents in order. Stop at the first refusal. Confirm must echo each id."""
    done = []
    echoed = confirms or {}
    for intent in rows:
        if echoed.get(intent["id"]) != intent["id"]:
            raise CockpitError("confirm must echo the id")
        receipt = execute(intent, forge, by_id={row["id"]: row for row in rows})
        done.append(receipt)
        if not receipt.get("ok"):
            return done
    return done


def execute(intent, forge, dry_run=False, by_id=None, explicit_approve=False, pack=None):
    _refuse_lane()
    from .localrefs import find_local_refs
    hits = find_local_refs("\n".join(str(value) for value in (intent.get("payload") or {}).values() if isinstance(value, str)))
    if hits:
        raise CockpitError(f"local reference: {hits[0]}")
    if intent["type"] in MANUAL_TYPES:
        raise CockpitError(f"{intent['type']} is not executed")
    if intent.get("status") not in ("endorsed", "posted"):
        raise CockpitError("not endorsed")
    if pack:
        from .outbox import _maybe_hold_skills
        checked = _maybe_hold_skills(pack, intent)
        if checked.get("status") == "held":
            raise CockpitError("missing skill")
    from .outbox import verify
    mismatch = [item for item in verify(intent=intent) if item.startswith("sha does not match")]
    if mismatch:
        raise CockpitError(mismatch[0])
    if intent["type"] == "pr-review-submit" and intent.get("status") == "posted" and not explicit_approve and (intent.get("payload") or {}).get("event") == "APPROVE":
        raise CockpitError("APPROVE must be named by the human")
    parent = _chain_first(intent, by_id or {})
    if parent and parent.get("status") != "published":
        execute(parent, forge, dry_run=dry_run, by_id=by_id, explicit_approve=explicit_approve, pack=pack)
    planned = plan_actions(intent)
    if dry_run:
        return {"dry_run": True, "actions": planned, "id": intent["id"]}
    if intent["type"] == "pr-review-submit" and (intent.get("payload") or {}).get("event") == "APPROVE" and not explicit_approve:
        raise CockpitError("APPROVE must be named by the human")
    if not (intent.get("payload") or {}).get("ci_green", True) and (intent.get("payload") or {}).get("event") == "APPROVE":
        raise CockpitError("APPROVE waits for green checks")
    receipt = _act(intent, forge)
    if not receipt.get("ok"):
        intent["receipt"] = receipt
        log(f"PUBLISH FAIL {intent['id']} :: {receipt.get('error')}")
        return receipt
    landed = "published"
    if intent["type"] == "pr-review-submit" and intent.get("status") == "endorsed":
        landed = "posted"
    advance(intent, landed, "human")
    intent["receipt"] = receipt
    log(f"PUBLISH {intent['id']} {receipt.get('sha') or receipt.get('url') or 'ok'}")
    return receipt


def discard_pending(intent, forge) -> dict:
    """Delete the pending review on the forge. The intent goes back to endorsed and is not sent again."""
    _refuse_lane()
    if intent.get("type") != "pr-review-submit":
        raise CockpitError("not a review")
    if intent.get("status") != "posted":
        raise CockpitError("not a pending review")
    payload = intent.get("payload") or {}
    try:
        forge.discard_review(payload.get("repo"), payload.get("number"))
    except CockpitError as exc:
        log(f"DISCARD FAIL {intent.get('id')} :: {exc}")
        raise
    advance(intent, "endorsed", "human")
    intent["receipt"] = {
        "ok": True,
        "discarded": True,
        "repo": payload.get("repo"),
        "number": payload.get("number"),
        "time": iso(),
    }
    log(f"DISCARD {intent.get('id')} {payload.get('repo')}")
    return intent


def plan_actions(intent) -> list:
    """The full write a dry-run prints. The forge is not called."""
    payload = intent.get("payload") or {}
    write = {"type": intent.get("type"), "repo": payload.get("repo"), "sha": payload.get("sha")}
    for key in ("body", "title", "base", "head", "number", "event", "branch", "publish_as", "run_id"):
        if payload.get(key) not in (None, ""):
            write[key] = payload.get(key)
    return [write]


def _act(intent, forge) -> dict:
    kind = intent["type"]
    payload = intent.get("payload") or {}
    try:
        if kind in ("push-branch", "pr-patch-apply"):
            readback = forge.push(payload.get("repo"), payload.get("publish_as") or payload.get("branch"), payload.get("sha"), payload.get("remote_sha"))
            if readback != payload.get("sha"):
                return {"ok": False, "error": f"read-back {readback} != {payload.get('sha')}"}
            extra = {}
            if kind == "pr-patch-apply":
                extra["threads"] = [
                    {"id": row["id"], "leave_open": leave_open({"type": "Deferred" if row.get("reply") else "Code"}, False)}
                    for row in actions(payload.get("threads") or [])
                ]
            return {"ok": True, "sha": readback, "time": iso(), **extra}
        if kind == "open-pr":
            pr = forge.open_pr(payload.get("repo"), payload.get("base"), payload.get("head"), payload.get("title"))
            return {"ok": True, "url": f"{payload.get('repo')}#{pr['number']}", "time": iso()}
        if kind == "pr-edit":
            forge.edit_pr(payload.get("repo"), payload.get("number"), payload)
            return {"ok": True, "time": iso()}
        if kind == "pr-comment":
            forge.comment(payload.get("repo"), payload.get("number"), payload.get("body") or "")
            return {"ok": True, "time": iso()}
        if kind == "pr-review-submit":
            pending = intent.get("status") != "posted"
            forge.review(payload.get("repo"), payload.get("number"), payload.get("event"), payload.get("body") or "", pending=pending)
            return {"ok": True, "time": iso(), "stage": "pending" if pending else "submit"}
        if kind in ("jira-comment", "jira-create", "jira-transition"):
            forge.jira_write(kind, payload)
            return {"ok": True, "time": iso()}
        if kind == "ci-rerun":
            forge.rerun(payload.get("repo"), payload.get("run_id"))
            return {"ok": True, "time": iso()}
    except CockpitError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": f"no publisher for {kind}"}
