# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Publish an endorsed intent as the human: one publisher per type, each one verify → act → read back.

Each step a publisher finishes is saved on the intent (receipt_steps), so a publish that fails half-way resumes at the
next step instead of posting twice. An intent that follows another (`after`) publishes it first, as one act.
"""

import os
import re

from . import links
from .errors import CockpitError
from .intents import MANUAL_TYPES, advance, claimed  # what left has left: its record is never refused
from .intents import settle as save
from .store import log
from .time_util import iso

PR_WORK = ("open-pr", "push-branch", "pr-edit", "pr-patch-apply")
REVIEW_STATES = {"REQUEST_CHANGES": "CHANGES_REQUESTED", "COMMENT": "COMMENTED", "APPROVE": "APPROVED"}


def _refuse_lane() -> None:
    if os.environ.get("COCKPIT_LANE"):
        raise CockpitError("a lane cannot publish")


def forge_for(pack, dry_run: bool = False):
    """The pack's forge (forge.kind), as the human: the one place a forge is made."""
    from .forges import make

    return make(pack, dry_run=dry_run)


def _seam(forge):
    from .forges import seam

    return seam(forge)


def _pack(pack):
    if pack is not None:
        return pack
    from .pack import load
    from .paths import pack_path

    return load(pack_path(pack))


def _text(payload) -> str:
    """The intent's body: its draft file, or inline text."""
    if payload.get("body_file"):
        return _draft(payload["body_file"])
    return str(payload.get("body") or "")


def _draft(name: str) -> str:
    """A draft's text. Beside another pack the file is a lane's to swap for a link at any moment, so what was opened is
    checked, not what was named: nothing from outside the workspace is sent."""
    from .paths import several, workspace

    path = os.path.join(workspace(), name)
    with open(path, encoding="utf-8") as handle:
        if several():
            opened = os.path.realpath(f"/proc/self/fd/{handle.fileno()}")
            if not opened.startswith(os.path.realpath(workspace()) + os.sep):
                raise CockpitError(f"the draft {name} leads outside the workspace: nothing was sent")
        return handle.read()


def _json_file(path):
    import json

    from .paths import workspace

    return json.loads(links.read_text(os.path.join(workspace(), path)))


def _steps(intent) -> dict:
    return intent.setdefault("receipt_steps", {})


def _keep(intent, name: str, value, dry_run: bool, body: str = "") -> None:
    if dry_run:
        return
    _steps(intent)[name] = {"time": iso(), "value": value, **({"body": _digest(body)} if body else {})}
    save(intent)


def _digest(text: str) -> str:
    import hashlib

    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def _done(intent, name: str) -> bool:
    return name in _steps(intent)


def _base(pack, repo: str) -> str:
    from .git_push import repo_entry

    return repo_entry(pack, repo).get("base") or pack.get("base_branch") or "main"


# ---- publishers ----


def _push_branch(pack, intent, forge, dry_run):
    from .git_push import push

    payload = intent["payload"]
    out = push(pack, intent, dry_run=dry_run)
    return _seam(forge).branch_url(payload["repo"], payload.get("publish_as") or payload["branch"]), out


def _verify_pr(forge, repo, number, want) -> None:
    """Never trust a write's own answer: read the PR again and compare each field asked for."""
    forge = _seam(forge)
    found = forge.pr(repo, number)
    labels = forge.labels(repo, number)
    norm = lambda text: str(text or "").replace("\r\n", "\n").strip()  # noqa: E731
    bad = []
    if "base" in want and (found.get("base") or {}).get("ref") != want["base"]:
        bad.append(f"base {(found.get('base') or {}).get('ref')} != {want['base']}")
    if "title" in want and found.get("title") != want["title"]:
        bad.append(f"title {found.get('title')!r}")
    if "body" in want and norm(found.get("body")) != norm(want["body"]):
        bad.append("body differs")
    if "labels" in want and labels != sorted(want["labels"]):
        bad.append(f"labels {labels} != {sorted(want['labels'])}")
    if any(label not in labels for label in want.get("add_labels") or []):
        bad.append(f"labels {labels} miss {want['add_labels']}")
    if any(label in labels for label in want.get("remove_labels") or []):
        bad.append(f"labels {labels} still carry one of {want['remove_labels']}")
    if "assignee" in want and want["assignee"] not in [row.get("login") for row in found.get("assignees") or []]:
        bad.append(f"not assigned to {want['assignee']}")
    if want.get("ready") and found.get("draft"):
        bad.append("still a draft")
    if bad:
        raise CockpitError("read-back after the edit: " + "; ".join(bad))


def _open_pr(pack, intent, forge, dry_run):
    forge = _seam(forge)
    payload = intent["payload"]
    repo, head = payload["repo"], payload["head"]
    base = payload.get("base") or _base(pack, repo)
    body = _text(payload)
    existing = forge.pr_for_head(repo, head, base)
    want = {"title": payload["title"], "body": body}
    if existing:
        number = existing["number"]
        forge.update_pr(repo, number, want)
        out = f"PR #{number} already open for {head} → {base}: title and body edited"
    else:
        made = forge.create_pr(repo, want["title"], want["body"], head, base)
        number = made.get("number")
        out = f"PR #{number} opened" if number else "would open the PR"
        want["base"] = base
    if payload.get("labels") and number:
        forge.add_labels(repo, number, payload["labels"])
        want["add_labels"] = payload["labels"]
    if payload.get("ready") and number:
        forge.mark_ready(repo, number)
        want["ready"] = True
    if dry_run:
        return forge.url(repo, number), out
    _verify_pr(forge, repo, number, want)
    payload["number"] = number
    payload["url"] = forge.url(repo, number)
    return payload["url"], out + " · read back"


def _pr_edit(pack, intent, forge, dry_run):
    forge = _seam(forge)
    payload = intent["payload"]
    repo, number = payload["repo"], payload["number"]
    current = forge.pr(repo, number)
    patch, want, out = {}, {}, []

    def keyed(text: str) -> str:  # {key}: the ticket the --issue-from create made, once it is out
        return text.replace("{key}", _issue_of(intent)) if "{key}" in text else text

    for field in ("base", "title"):
        if payload.get(field):
            patch[field] = keyed(payload[field])
    if payload.get("title_append"):
        title = current.get("title") or ""
        append = keyed(payload["title_append"])
        patch["title"] = title if append in title else f"{title} {append}".strip()
    if payload.get("body_file") or payload.get("body"):
        patch["body"] = _text(payload)
    if patch:
        forge.update_pr(repo, number, patch)
        want.update(patch)
        out.append(f"patched {', '.join(patch)}")
    if payload.get("labels"):
        forge.set_labels(repo, number, payload["labels"])
        want["labels"] = payload["labels"]
    if payload.get("add_labels"):
        forge.add_labels(repo, number, payload["add_labels"])
        want["add_labels"] = payload["add_labels"]
    for label in payload.get("remove_labels") or []:
        if label in forge.labels(repo, number):
            forge.remove_label(repo, number, label)
    if payload.get("remove_labels"):
        want["remove_labels"] = payload["remove_labels"]
    if payload.get("labels") and (payload.get("add_labels") or payload.get("remove_labels")):
        want["labels"] = sorted(
            (set(payload["labels"]) | set(payload.get("add_labels") or [])) - set(payload.get("remove_labels") or [])
        )
    if payload.get("assignee"):
        login = forge.me() if payload["assignee"] == "me" else payload["assignee"]
        forge.assign(repo, number, [login])
        want["assignee"] = login
    if payload.get("ready"):
        forge.mark_ready(repo, number)
        want["ready"] = True
    out += [
        name.replace("_", " ")
        for name in ("labels", "add_labels", "remove_labels", "assignee", "ready")
        if payload.get(name)
    ]
    if not dry_run:
        _verify_pr(forge, repo, number, want)
        out.append("read back")
    return forge.url(repo, number), "; ".join(out)


def _thread(forge, intent, repo, number, comment_id, thread_id, reply, react, resolve, key, dry_run):
    """One review thread: reply (when there is text), thumbs-up, resolve, then read the end state back. A newer comment by
    someone else since the plan leaves the thread open: the human has not seen it."""
    forge = _seam(forge)
    me = forge.me()

    def find(threads):
        return next(
            (row for row in threads if any(c["databaseId"] == comment_id for c in row["comments"]["nodes"])), None
        )

    found = find(forge.threads(repo, number))
    if found is None:
        raise CockpitError(f"review comment {comment_id} is in no thread of {repo}#{number}")
    if thread_id and thread_id != found["id"]:
        raise CockpitError(f"the intent says thread {thread_id}, but comment {comment_id} is in {found['id']}")
    comments = found["comments"]["nodes"]
    at = next(index for index, row in enumerate(comments) if row["databaseId"] == comment_id)
    others = [row for row in comments[at + 1 :] if row["author"]["login"] != me]
    last_other = max((index for index, row in enumerate(comments) if row["author"]["login"] != me), default=at)
    mine = [row for row in comments[last_other + 1 :] if row["author"]["login"] == me]
    out = []
    if reply:
        name = f"{key}reply"
        sent = _steps(intent).get(name) or {}
        revised = bool(sent.get("body")) and sent["body"] != _digest(
            reply
        )  # the draft changed after its reply went: the new text goes
        if _done(intent, name) and not revised:
            out.append("reply already sent")
        elif mine and not revised:
            out.append("reply skipped: you already replied")
        else:
            made = forge.reply(repo, number, comment_id, reply)
            _keep(intent, name, made.get("html_url") or "", dry_run, body=reply)
            out.append("replied again with the revised text" if revised else "replied")
    if others and (react or resolve):
        out.append(f"left open: {others[-1]['author']['login']} wrote after the plan")
        react = resolve = False
    if react and not _done(intent, f"{key}react"):
        reactions = forge.reactions(repo, comment_id)
        if not any(row.get("user", {}).get("login") == me and row.get("content") == "+1" for row in reactions):
            forge.react(repo, comment_id, "+1")
        _keep(intent, f"{key}react", "+1", dry_run)
        out.append("thumbs-up")
    if resolve and not _done(intent, f"{key}resolve"):
        if not found["isResolved"]:
            forge.resolve_thread(found["id"])
        _keep(intent, f"{key}resolve", found["id"], dry_run)
        out.append("resolved")
    if not dry_run:
        after = find(forge.threads(repo, number)) or {}
        nodes = (after.get("comments") or {}).get("nodes") or []
        since = max((index for index, row in enumerate(nodes) if row["author"]["login"] != me), default=-1)
        if reply and not any(row["author"]["login"] == me for row in nodes[since + 1 :]):
            raise CockpitError(f"read-back: no reply of yours in the thread of comment {comment_id}")
        if resolve and not after.get("isResolved"):
            raise CockpitError(f"read-back: the thread of comment {comment_id} is not resolved")
        if not resolve and after.get("isResolved") and not found["isResolved"]:
            raise CockpitError(
                f"read-back: the thread of comment {comment_id} was resolved although the row only replies"
            )
        out.append("read back")
    return comments[0].get("url") or forge.url(repo, number), "; ".join(out)


def _pr_comment(pack, intent, forge, dry_run):
    payload = intent["payload"]
    if payload.get("in_reply_to"):
        return _thread(
            forge,
            intent,
            payload["repo"],
            payload["number"],
            int(payload["in_reply_to"]),
            payload.get("thread"),
            _text(payload) if (payload.get("body_file") or payload.get("body")) else "",
            bool(payload.get("react")),
            bool(payload.get("resolve")),
            "",
            dry_run,
        )
    forge = _seam(forge)
    made = forge.add_comment(payload["repo"], payload["number"], _text(payload))
    return made.get("html_url") or forge.url(payload["repo"], payload["number"]), "commented"


def _pr_patch_apply(pack, intent, forge, dry_run):
    from .patch_apply import pushes, rows

    payload = intent["payload"]
    done = []
    if pushes(payload):
        name = f"push:{payload['sha'][:12]}"
        if _done(intent, name):
            done.append("push: already done")
        else:
            _url, out = _push_branch(pack, intent, forge, dry_run)
            _keep(intent, name, out, dry_run)
            done.append("push: " + out)
    else:
        done.append("push: nothing (the remote has the branch as it is)")
    for row in rows(payload["threads_file"]):
        _url, out = _thread(
            forge,
            intent,
            payload["repo"],
            payload["number"],
            row["comment_id"],
            row.get("thread"),
            row["reply"],
            row["react"],
            row["resolve"],
            f"{row['comment_id']}:",
            dry_run,
        )
        done.append(f"#{row['n']} {out}")
    return _seam(forge).url(payload["repo"], payload["number"]), " · ".join(done)


def review_rows(payload) -> list:
    """The findings of a review's threads file: a row opens a thread at `path` and `line`, or, with `in_reply_to` (a
    review comment's id), answers the thread that comment is in. A row that is neither, or both, is refused."""
    rows = _json_file(payload["threads_file"]) if payload.get("threads_file") else []
    if not isinstance(rows, list):
        raise CockpitError("the threads file is a list of rows, one per finding")
    found = [_review_row(number, row) for number, row in enumerate(rows, 1)]
    replies = [(row["in_reply_to"], row["body"].strip()) for row in found if "in_reply_to" in row]
    if len(set(replies)) != len(replies):
        raise CockpitError("the threads file holds the same reply to the same comment twice")
    return found


def _review_row(number: int, row) -> dict:
    if not isinstance(row, dict):
        raise CockpitError(f"thread row {number} is not an object")
    if not isinstance(row.get("body"), str) or not row["body"].strip():
        raise CockpitError(f"thread row {number} has no body")
    if row.get("in_reply_to") is not None:
        return _reply_row(number, row)
    if not row.get("path") or not row.get("line"):
        raise CockpitError(f"thread row {number} takes path and line, or in_reply_to")
    side = row.get("side", "RIGHT")
    item = {"path": row["path"], "line": _line(number, row["line"]), "side": side, "body": row["body"]}
    if row.get("start_line"):
        item.update(start_line=_line(number, row["start_line"]), start_side=row.get("start_side", side))
    return item


def _reply_row(number: int, row: dict) -> dict:
    if row.get("path") or row.get("line"):
        raise CockpitError(
            f"thread row {number}: in_reply_to answers a thread, path and line open one: give one or the other"
        )
    if not str(row["in_reply_to"]).isdigit():
        raise CockpitError(f"thread row {number}: in_reply_to is a review comment's id")
    return {"in_reply_to": int(row["in_reply_to"]), "body": row["body"]}


def _line(number: int, value) -> int:
    if not str(value).isdigit():
        raise CockpitError(f"thread row {number}: a line is a number, not {value!r}")
    return int(value)


def _answered(forge, repo: str, number, rows: list) -> dict:
    """{comment id a reply row answers: the ids of the comments in its thread}. A comment in no thread is refused, before
    anything is written."""
    wanted = [row["in_reply_to"] for row in rows if "in_reply_to" in row]
    threads = forge.threads(repo, number) if wanted else []
    found = {}
    for comment in wanted:
        ids = next(
            (ids for ids in ([c["databaseId"] for c in t["comments"]["nodes"]] for t in threads) if comment in ids),
            None,
        )
        if ids is None:
            raise CockpitError(f"review comment {comment} is in no thread of {repo}#{number}")
        found[comment] = ids
    return found


def _shows(comments: list, ids: list, body: str) -> bool:
    """Whether these review comments hold that reply in the thread made of the comments `ids`."""
    return any(c.get("in_reply_to_id") in ids and _same_text(c.get("body"), body) for c in comments)


def _send_rows(forge, intent, review: dict, rows: list, answered: dict, dry_run) -> int:
    """Add each row to the pending review as a thread or a reply, once. A thread is remembered in a receipt step; a reply
    is looked for on the review itself, so one whose answer got lost is not sent again. How many went."""
    repo, number = intent["payload"]["repo"], intent["payload"]["number"]
    there = forge.review_comments(repo, number, review["id"]) if answered else []
    added = 0
    for index, row in enumerate(rows):
        if "in_reply_to" in row:
            if _shows(there, answered[row["in_reply_to"]], row["body"]):
                continue
            forge.add_review_reply(repo, number, review, row["in_reply_to"], row["body"])
        elif _done(intent, f"append:{index}"):
            continue
        else:
            forge.add_review_thread(repo, number, review, row)
            _keep(intent, f"append:{index}", row["path"], dry_run)
        added += 1
    return added


def _read_back_replies(got: list, rows: list, answered: dict) -> None:
    for row in rows:
        ids = answered.get(row.get("in_reply_to"))
        if ids and not _shows(got, ids, row["body"]):
            raise CockpitError(f"read-back: the review holds no reply under comment {row['in_reply_to']}")


def _same_text(shown, sent) -> bool:
    """Whether the forge shows the text that was sent: line endings and outer space are its own business."""

    def plain(text) -> str:
        return str(text or "").replace("\r\n", "\n").strip()

    return plain(shown) == plain(sent)


def _pr_review_submit(pack, intent, forge, dry_run):
    """Stage 1: a pending review only the human sees, with the threads; or more threads on the human's pending review."""
    forge = _seam(forge)
    payload = intent["payload"]
    repo, number = payload["repo"], payload["number"]
    head = ((forge.pr(repo, number).get("head") or {}).get("sha")) or ""
    if not head.startswith(payload["sha"]) and not dry_run:
        raise CockpitError(
            f"the PR head moved: reviewed {payload['sha'][:10]}, now {head[:10]}; re-review at the new head"
        )
    me = forge.me()
    pending = [
        row
        for row in forge.reviews(repo, number)
        if row.get("state") == "PENDING" and (row.get("user") or {}).get("login") == me
    ]
    if payload.get("review_id"):
        return _add_to_review(intent, forge, pending, dry_run)
    return _new_review(intent, forge, pending, head or payload["sha"], dry_run)


def _add_to_review(intent, forge, pending: list, dry_run):
    """More threads, patched comments and a new summary on the pending review the intent names."""
    payload = intent["payload"]
    repo, number = payload["repo"], payload["number"]
    rows = review_rows(payload)
    review = int(payload["review_id"])
    if review not in [row["id"] for row in pending]:
        raise CockpitError(f"review {review} is not a pending review of yours on {repo}#{number}")
    mine = next(row for row in pending if row["id"] == review)
    summary = _text({"body_file": payload["review_body_update"]}) if payload.get("review_body_update") else None
    if summary is not None and not _done(intent, "summary") and not str(mine.get("body") or "").strip():
        # before anything is written: the code host answers 422 to a new summary on a pending review that has none
        raise CockpitError(
            f"pending review {review} has no summary and the forge adds none to it: amend the intent with "
            '--review-body-update "", and set the summary when you submit it'
        )
    answered = _answered(forge, repo, number, rows)
    before = len(forge.review_comments(repo, number, review))
    added = _send_rows(forge, intent, mine, rows, answered, dry_run)
    patches = _json_file(payload["patch_comments"]) if payload.get("patch_comments") else []
    for row in patches:
        if not _done(intent, f"patch:{row['id']}"):
            forge.edit_review_comment(repo, row["id"], row["body"])
            _keep(intent, f"patch:{row['id']}", "patched", dry_run)
    if summary is not None and not _done(intent, "summary"):
        forge.update_review(repo, number, review, summary)
        _keep(intent, "summary", "updated", dry_run)
    if dry_run:
        return forge.url(repo, number), f"would add {added} thread(s) to pending review {review}"
    _read_back_added(forge, payload, review, before + added, patches, summary)
    _read_back_replies(forge.review_comments(repo, number, review), rows, answered)
    return forge.review_url(
        repo, number, review
    ), f"pending review {review}: +{added} thread(s), {len(patches)} patched"


def _read_back_added(forge, payload: dict, review: int, count: int, patches: list, summary) -> None:
    repo, number = payload["repo"], payload["number"]
    got = forge.review_comments(repo, number, review)
    if len(got) < count:
        raise CockpitError(f"read-back: review {review} shows {len(got)} comments, not {count}")
    by_id = {row["id"]: row.get("body") for row in got}
    if [row["id"] for row in patches if str(by_id.get(int(row["id"])) or "").strip() != row["body"].strip()]:
        raise CockpitError("read-back: a patched comment does not show its new text")
    state = forge.review(repo, number, review)
    if state.get("state") != "PENDING":
        raise CockpitError(f"read-back: review {review} is {state.get('state')}; it stays pending")
    if summary is not None and not _same_text(state.get("body"), summary):
        raise CockpitError("read-back: the review summary did not change")


def _sent_as(payload: dict, threads: list, summary: str) -> str:
    """What a pending review is made of: the commit, the threads, the summary and the verdict proposed with it."""
    import json

    return _digest(json.dumps([payload["sha"], threads, summary, payload.get("event") or ""], sort_keys=True))


def _made_before(intent, forge, pending: list, sent: str):
    """The pending review an earlier try of this intent made and could not read back, or None. It goes on only while the
    intent still says what that try sent: an amended commit, finding, summary or verdict is never taken as sent."""
    payload = intent["payload"]
    repo, number = payload["repo"], payload["number"]
    saved = intent.get("review") or {}
    if saved.get("id") in [row["id"] for row in pending]:
        if saved.get("sent") == sent:
            return saved["id"]
        raise CockpitError(
            f"pending review {saved['id']} on {repo}#{number} was made before this intent changed: discard it on the "
            "forge and publish again"
        )
    if pending:
        raise CockpitError(
            f"you already have pending review {pending[0]['id']} on {repo}#{number}: amend the intent with "
            f"--review-id {pending[0]['id']} to add to it, or finish or discard it on the forge"
        )
    if any(row.get("id") == saved.get("id") and row.get("state") != "PENDING" for row in forge.reviews(repo, number)):
        raise CockpitError(
            f"review {saved['id']} of {intent['id']} was already submitted on the forge: drop the intent"
        )
    return None


def _new_review(intent, forge, pending: list, commit: str, dry_run):
    """The pending review with its summary, threads and replies; or, after a try that failed, the one it made then."""
    payload = intent["payload"]
    repo, number = payload["repo"], payload["number"]
    rows = review_rows(payload)
    threads = [row for row in rows if "in_reply_to" not in row]
    replies = len(rows) - len(threads)
    summary = _text(payload)
    sent = _sent_as(payload, rows, summary)
    answered = _answered(forge, repo, number, rows)  # before the review is made: no half a review for a lost thread
    review = _made_before(intent, forge, pending, sent)
    said = f"{len(threads)} thread(s)" + (f" and {replies} reply(ies)" if replies else "")
    if review is None:
        made = forge.create_review(repo, number, commit, threads, summary)
        if dry_run:
            return forge.url(repo, number), f"would post a pending review with {said}"
        review = made["id"]
        intent["review"] = {
            "id": review,
            "url": forge.review_url(repo, number, review),
            "posted_at": iso(),
            "proposed_event": payload.get("event") or "COMMENT",
            "sent": sent,
        }
        save(intent)  # before the read-back: a retry goes on with this review
    elif dry_run:
        return intent["review"]["url"], f"would check pending review {review}"
    if replies:
        only = [row for row in rows if "in_reply_to" in row]
        _send_rows(forge, intent, forge.review(repo, number, review), only, answered, dry_run)
    _read_back_new(forge, payload, review, rows, summary, answered)
    return intent["review"]["url"], f"pending review {review} with {said}: check it on the forge, then submit"


def _read_back_new(forge, payload: dict, review: int, rows: list, summary: str, answered: dict) -> None:
    repo, number = payload["repo"], payload["number"]
    got = forge.review_comments(repo, number, review)
    threads = [row for row in rows if "in_reply_to" not in row]
    opened = [row for row in got if not row.get("in_reply_to_id")]
    if len(opened) != len(threads) or sorted(row.get("path") for row in opened) != sorted(r["path"] for r in threads):
        raise CockpitError(
            f"read-back: sent {len(threads)} thread(s), the forge shows {len(opened)} on review {review}"
        )
    _read_back_replies(got, rows, answered)
    if answered and forge.review(repo, number, review).get("state") != "PENDING":
        raise CockpitError(f"read-back: review {review} is not pending; it stays pending until you submit it")
    if summary and not _same_text(forge.review(repo, number, review).get("body"), summary):
        raise CockpitError(f"read-back: the review summary does not show on review {review}")


def _comment_source(intent) -> str:
    """The comment an earlier tracker-comment intent made, which this one updates."""
    from .intents import load

    payload = intent["payload"]
    if not payload.get("comment_from") or payload.get("comment_id"):
        return ""
    source = load(payload["comment_from"])
    if source["status"] == "dropped":
        return ""
    if not str(source["status"]).startswith("published"):
        raise CockpitError(
            f"{source['id']} is {source['status']}: publish or drop it first (this comment updates the one it makes)"
        )
    made = ((source.get("receipt_steps") or {}).get("comment") or {}).get("value")
    if not made:
        raise CockpitError(f"{source['id']} recorded no comment id: amend this intent with --comment-id <id>")
    return str(made)


def _tracker_comment(pack, intent, forge, dry_run, tracker):
    from .test_flow import post_problems

    problems = post_problems(pack, intent)
    if problems:
        raise CockpitError("a test results post that is not ready: " + "; ".join(problems))
    steps = {key: value.get("value") if isinstance(value, dict) else value for key, value in _steps(intent).items()}
    source = _comment_source(intent)
    if source:
        steps["from_comment"] = source
    url, out, made = tracker.comment(intent, steps)
    for key, value in steps.items():
        if key.startswith("attach:"):
            _keep(intent, key, value, dry_run)
    for key, value in made.items():
        _keep(intent, key, value, dry_run)
    return url, out


def _tracker_create(pack, intent, forge, dry_run, tracker):
    steps = {}
    url, out, made = tracker.create(intent, steps)
    for key, value in made.items():
        _keep(intent, key, value, dry_run)
        intent["payload"][key] = value
    return url, out


def _issue_of(intent) -> str:
    from .intents import load

    payload = intent["payload"]
    if payload.get("issue"):
        return payload["issue"]
    source = load(payload["issue_from"])
    key = ((source.get("receipt_steps") or {}).get("key") or {}).get("value") or (source.get("payload") or {}).get(
        "key"
    )
    if not str(source["status"]).startswith("published") or not key:
        raise CockpitError(
            f"{payload['issue_from']} is {source['status']}: the ticket it makes has no key yet; publish it first"
        )
    return str(key)


def _routes(tracker) -> bool:
    """Whether the tracker says which moves a status has (an object from before the tracker protocol: whether it answers `reachable`)."""
    from .trackers import base, has

    return has(tracker, base.TRANSITION_THROUGH)


def _tracker_transition(pack, intent, forge, dry_run, tracker):
    issue = _issue_of(intent)
    out = ""
    if _routes(tracker) and not dry_run and tracker.reachable(issue, intent["payload"]["to"])[0] is None:
        from .intents import all_intents

        first = [
            row
            for row in all_intents(intent["ticket"])
            if row["type"] == "tracker-transition"
            and row["id"] != intent["id"]
            and row["status"] == "endorsed"
            and (row.get("payload") or {}).get("issue") == issue
            and tracker.reachable(issue, row["payload"]["to"])[0] is not None
        ]
        if first:
            earlier = execute(first[0], forge, pack=pack, tracker=tracker)
            save(first[0])
            if not earlier.get("ok"):
                raise CockpitError(f"{first[0]['id']} (the move before this one): {earlier.get('error')}")
            out = f"after {first[0]['id']}: "
    url, moved, _made = tracker.transition(intent, {}, issue)
    return url, out + moved


def _ci_rerun(pack, intent, forge, dry_run):
    forge = _seam(forge)
    payload = intent["payload"]
    forge.rerun_failed(payload["repo"], payload["run_id"])
    out = "failed jobs started again"
    if not dry_run:
        from .ci_watch import rearm

        if rearm(intent["ticket"], payload["repo"], payload["run_id"]):
            out += "; the CI watch reads the commit again"
    return forge.run_url(payload["repo"], payload["run_id"]), out


FORGE = {
    "push-branch": _push_branch,
    "open-pr": _open_pr,
    "pr-edit": _pr_edit,
    "pr-comment": _pr_comment,
    "pr-patch-apply": _pr_patch_apply,
    "pr-review-submit": _pr_review_submit,
    "ci-rerun": _ci_rerun,
}
TRACKER = {
    "tracker-comment": _tracker_comment,
    "tracker-create": _tracker_create,
    "tracker-transition": _tracker_transition,
}


def _first(intent, by_id) -> dict:
    """The intent this one follows. The batch wins; otherwise it is loaded."""
    after = (intent.get("payload") or {}).get("after")
    if not after:
        return {}
    found = (by_id or {}).get(after)
    if found:
        return found
    from .intents import load

    try:
        return load(str(after))
    except FileNotFoundError:
        return {}


def _refuse_what_leaves(intent, pack) -> None:
    """A file from outside the workspace, or a text naming what only this machine has."""
    from .local_refs import find_local_refs
    from .outbox import _body_text, _payload_text, strayed_files

    strayed = strayed_files(intent)
    if strayed:
        raise CockpitError(f"{intent['id']}: {strayed[0]} is not in the workspace: nothing outside it is published")
    payload = intent.get("payload") or {}
    hits = find_local_refs(_payload_text(payload) + "\n" + _body_text(payload), pack)
    if hits:
        raise CockpitError(f"local reference: {hits[0]}")


def _refuse(intent, pack, explicit_approve) -> None:
    from .outbox import refuse_unread, verify

    _refuse_what_leaves(intent, pack)
    payload = intent.get("payload") or {}
    if intent["type"] in MANUAL_TYPES:
        raise CockpitError(f"{intent['type']} is not executed")
    if intent.get("status") not in ("endorsed", "posted"):
        raise CockpitError(f"{intent['id']} is {intent.get('status')}, not endorsed")
    if not intent.get("endorsement") and intent.get("status") == "endorsed":
        raise CockpitError(f"{intent['id']} has no endorsement from the gatekeeper")
    if intent.get("status") == "endorsed":
        from .outbox import changed_drafts

        changed = changed_drafts(intent)
        if changed:
            raise CockpitError(
                f"{intent['id']}: the {' and the '.join(changed)} changed after it was endorsed: endorse it again"
            )
        from .outbox import changed_attachments

        moved = changed_attachments(intent)
        if moved:
            raise CockpitError(
                f"{intent['id']}: an attachment changed after it was endorsed: endorse it again ({', '.join(moved)})"
            )
    from .sequence import said, waits

    wait = waits(intent, pack)
    if wait:
        raise CockpitError(said(intent, wait))
    if pack:
        from .outbox import refuse_skill_gap

        refuse_skill_gap(pack, intent)
    refuse_unread(intent)
    mismatch = [item for item in verify(intent=intent) if item.startswith("sha does not match")]
    if mismatch:
        raise CockpitError(mismatch[0])
    if intent["type"] == "pr-review-submit" and payload.get("event") == "APPROVE" and not explicit_approve:
        raise CockpitError("APPROVE must be named by the human")
    if intent["type"] == "pr-patch-apply":
        from .outbox import new_comments

        waiting = new_comments(intent["ticket"], payload)
        if waiting:
            raise CockpitError(waiting)


@claimed
def execute(
    intent, forge=None, dry_run=False, by_id=None, explicit_approve=False, pack=None, tracker=None, confirm=None
):
    """Publish one intent (its first step too, when it follows another). The receipt; a refusal raises. A caller that
    asked the human passes what the human echoed back as confirm: it must be the intent's own id."""
    _refuse_lane()
    if confirm is not None and confirm != intent.get("id"):
        raise CockpitError("confirm must echo the id")
    pack = _pack(pack)
    forge = _seam(forge or forge_for(pack, dry_run))
    if tracker is None:
        from .tracker import tracker_for

        tracker = tracker_for(pack, dry_run)
    _refuse(intent, pack, explicit_approve)
    first = _first(intent, by_id)
    if first and first.get("id") != intent.get("id") and not str(first.get("status")).startswith("published"):
        if first.get("status") != "endorsed":
            raise CockpitError(
                f"{intent['id']} follows {first['id']}, which is {first.get('status')}: both steps must be endorsed"
            )
        earlier = execute(
            first, forge, dry_run=dry_run, by_id=by_id, explicit_approve=explicit_approve, pack=pack, tracker=tracker
        )
        if not dry_run:
            save(first)
        if not earlier.get("ok"):
            return earlier
    if intent["type"] == "tracker-comment" and intent["payload"].get("comment_from"):
        from .intents import load

        source = (by_id or {}).get(intent["payload"]["comment_from"]) or load(intent["payload"]["comment_from"])
        if source.get("status") == "endorsed":
            earlier = execute(source, forge, dry_run=dry_run, by_id=by_id, pack=pack, tracker=tracker)
            if not dry_run:
                save(source)
            if not earlier.get("ok"):
                return earlier
    if intent["type"] == "pr-review-submit" and intent["status"] == "posted":
        return submit_review(intent, forge, explicit=explicit_approve, pack=pack, dry_run=dry_run)
    try:
        if intent["type"] in TRACKER:
            url, out = TRACKER[intent["type"]](pack, intent, forge, dry_run, tracker)
        elif intent["type"] in FORGE:
            url, out = FORGE[intent["type"]](pack, intent, forge, dry_run)
        else:
            raise CockpitError(f"no publisher for {intent['type']}")
    except CockpitError as exc:
        receipt = {"ok": False, "error": str(exc), "time": iso()}
        if not dry_run:
            intent["receipt"] = receipt
            save(intent)
            log(f"PUBLISH FAIL {intent['id']} :: {exc}")
        return receipt
    if dry_run:
        writes = list(getattr(forge, "writes", [])) + list(getattr(tracker, "writes", []))
        return {"ok": True, "dry_run": True, "id": intent["id"], "url": url, "output": out, "actions": writes}
    if intent["type"] == "pr-review-submit" and intent.get("review") and not intent["payload"].get("review_id"):
        advance(intent, "posted", "human")
        summary = _summary_digest(intent["payload"])
        if summary:
            intent["review"]["files"] = summary  # the summary the human published stage one with: stage two compares
        intent["receipt"] = {"ok": True, "url": url, "output": out, "time": iso(), "stage": "pending"}
        save(intent)
        log(f"POST-PENDING {intent['id']} {url}")
        return intent["receipt"]
    advance(intent, "published", "human")
    intent["human"] = {"decision": "publish", "time": iso()}
    intent["receipt"] = {
        "ok": True,
        "url": url,
        "sha": intent["payload"].get("sha", ""),
        "output": out[-300:],
        "time": iso(),
    }
    save(intent)
    log(f"PUBLISH {intent['id']} {url} {intent['receipt']['time']}")
    _announce(pack, intent, url)
    return intent["receipt"]


def _announce(pack, intent, url: str) -> None:
    """The ticket's PRs all out, or a PR updated after review: told once. A failed message never fails the publish."""
    from .gate import PR_WORK, announce, updated
    from .patch_apply import pushes

    try:
        if intent["type"] == "pr-patch-apply" and pushes(intent["payload"]):
            intent["announced"] = updated(pack, intent["ticket"], url, intent["payload"]["sha"])
        if intent["type"] in PR_WORK:
            intent["ready"] = announce(pack, intent["ticket"])
    except CockpitError as exc:
        intent["announced"] = str(exc)
    save(intent)


def _reread(intent) -> bool:
    """The row says what its file says now. True when the file had changed since the row was read: only a row that was
    read from its file is compared (one built in memory has nothing to differ from)."""
    from .intents import load

    seen = getattr(intent, "seen", None)
    if seen is None:
        return False
    try:
        now = load(intent["id"])
    except FileNotFoundError:
        return False  # gone: the publisher refuses it in its own words
    if now.seen == seen:
        return False
    intent.clear()
    intent.update(now)
    intent.seen = now.seen
    return True


def publish_all(rows, forge, confirms=None, pack=None) -> list:
    """Send ready intents in order, each confirmed by its own id echoed back. Stop at the first refusal. Each row is
    read again just before its turn: publishing one row may publish another of the batch first (the move a later move
    needs), and that one is then not sent a second time; its receipt is the one it was published with."""
    done = []
    echoed = confirms or {}
    by_id = {row["id"]: row for row in rows}
    tickets = []
    for intent in rows:
        if echoed.get(intent["id"]) != intent["id"]:
            raise CockpitError("confirm must echo the id")
        left = (
            _reread(intent)
            and str(intent.get("status")).startswith("published")
            and (intent.get("receipt") or {}).get("ok")
        )
        try:
            receipt = intent["receipt"] if left else execute(intent, forge, by_id=by_id, pack=pack)
        except CockpitError as exc:
            receipt = {"ok": False, "error": str(exc), "id": intent["id"]}
        if receipt.get("ok") and not left:
            save(intent)
        done.append(receipt)
        if not receipt.get("ok"):
            break
        if intent["type"] == "open-pr" and intent["ticket"] not in tickets:
            tickets.append(intent["ticket"])
    for ticket in tickets:
        backfill_related(forge, ticket)
    return done


def _summary_digest(payload) -> dict:
    """The digest of a review's drafted summary ({} when the summary is inline or there is none)."""
    from .outbox import draft_digests

    return draft_digests({"body_file": (payload or {}).get("body_file")})


@claimed
def submit_review(intent, forge, event=None, body=None, explicit=True, pack=None, dry_run=False) -> dict:
    """Stage 2: submit the human's pending review with the verdict and summary the human confirmed. A summary the human
    gives now is theirs; the drafted one is sent only while it is still the file stage one was published with (a review
    posted before that digest was kept has none, and is submitted as it always was)."""
    _refuse_lane()
    pack = _pack(pack)
    forge = _seam(forge)
    review = (intent.get("review") or {}).get("id")
    if intent.get("status") != "posted" or not review:
        raise CockpitError(f"{intent['id']} is {intent.get('status')}; only a posted (pending) review is submitted")
    payload = intent["payload"]
    repo, number = payload["repo"], payload["number"]
    event = str(event or intent["review"].get("proposed_event") or payload.get("event") or "COMMENT").upper()
    if event not in REVIEW_STATES:
        raise CockpitError(f"the verdict is one of {', '.join(REVIEW_STATES)}")
    declared = _approve_checks(intent, forge, pack, event, explicit)
    posted_with = intent["review"].get("files")
    if body is None and isinstance(posted_with, dict) and _summary_digest(payload) != posted_with:
        raise CockpitError(
            f"{intent['id']}: the body changed after its pending review was posted: give the summary you mean when you "
            "submit it, or discard the pending review and endorse it again"
        )
    text = body if body is not None else _text(payload)
    want = REVIEW_STATES[event]
    state = forge.review(repo, number, review).get("state")
    if state not in ("PENDING", want):
        raise CockpitError(f"review {review} is {state}, not pending (submitted or discarded on the forge?)")
    if state == "PENDING":
        forge.submit_review(repo, number, review, event, text)
    if dry_run:
        return {"ok": True, "dry_run": True, "id": intent["id"], "output": f"would submit review {review} as {event}"}
    back = forge.review(repo, number, review).get("state")
    if back != want:
        raise CockpitError(f"read-back: review {review} is {back} after the submit")
    labels = _review_labels(pack, forge, repo, number, event)
    advance(intent, "published", "human")
    intent["review"].update(event=event, submitted_at=iso(), state=back)
    payload.update(event=event, body=text)
    url = intent["review"].get("url") or forge.url(repo, number)
    intent["receipt"] = {
        "ok": True,
        "url": url,
        "sha": payload.get("sha", ""),
        "time": iso(),
        "stage": "submit",
        "output": f"review {review} submitted as {event}" + (f" · labels {labels}" if labels else ""),
        **({"ci": declared} if declared else {}),
    }
    save(intent)
    log(f"PUBLISH {intent['id']} {url} ({event}) {intent['receipt']['time']}")
    return intent["receipt"]


# What a forge answers for a commit no check reported on (forges.github, forges.local).
NO_CHECKS = ("no checks reported", "none read for this commit")


def _approve_checks(intent, forge, pack, event: str, explicit: bool) -> str:
    """An APPROVE is named by the human and goes out on green checks at its commit. The human's CI override, or a repo
    the pack declares to run no PR checks (its line, which the receipt keeps, is returned), lets it go without them.
    Anything not green refuses, and a commit no check reported on says how a repo without CI on pull requests is
    declared. Any other verdict waits for no check: ''."""
    if event != "APPROVE":
        return ""
    if not explicit:
        raise CockpitError("APPROVE must be named by the human")
    from .outbox import ci_overridden
    from .repo_checks import how_to_declare, satisfied

    repo, number = intent["payload"]["repo"], intent["payload"]["number"]
    declared = satisfied(pack, repo)
    if declared or ci_overridden(intent, pack):
        return declared
    bad = forge.checks(repo, intent["payload"]["sha"])
    if not bad:
        return ""
    hint = f"; {how_to_declare(repo)}" if any(word in line for line in bad for word in NO_CHECKS) else ""
    raise CockpitError(f"APPROVE waits for green checks on {repo}#{number}: {', '.join(bad[:4])}{hint}")


def _review_labels(pack, forge, repo, number, event) -> str:
    """The pack's labels for this verdict (forge.review_labels: {event: {add, remove}}), matched by name in any case."""
    rule = ((((pack or {}).get("forge") or {}).get("review_labels") or {}).get(event)) or {}
    if not rule:
        return ""
    forge = _seam(forge)
    names = {name.lower(): name for name in forge.repo_labels(repo)}
    current = set(forge.labels(repo, number))
    changed = []
    for label in rule.get("add") or []:
        real = names.get(label.lower())
        if real and real not in current:
            forge.add_labels(repo, number, [real])
            changed.append("+" + real)
    for label in rule.get("remove") or []:
        real = names.get(label.lower())
        if real and real in current:
            forge.remove_label(repo, number, real)
            changed.append("-" + real)
    after = set(forge.labels(repo, number))
    missing = [
        names[label.lower()]
        for label in rule.get("add") or []
        if label.lower() in names and names[label.lower()] not in after
    ]
    stayed = [
        names[label.lower()]
        for label in rule.get("remove") or []
        if label.lower() in names and names[label.lower()] in after
    ]
    if missing or stayed:
        raise CockpitError(f"read-back: labels {sorted(after)}; missing {missing}, still there {stayed}")
    return ", ".join(changed) or "unchanged"


def discard_pending(intent, forge) -> dict:
    """Delete the pending review on the forge. The intent goes back to endorsed and is not sent again by itself."""
    _refuse_lane()
    if intent.get("type") != "pr-review-submit":
        raise CockpitError("not a review")
    review = (intent.get("review") or {}).get("id")
    if intent.get("status") != "posted" or not review:
        raise CockpitError("not a pending review")
    payload = intent.get("payload") or {}
    try:
        _seam(forge).discard_review(payload["repo"], payload["number"], review)
    except CockpitError as exc:
        log(f"DISCARD FAIL {intent.get('id')} :: {exc}")
        raise
    intent.setdefault("history", []).append(
        {"time": iso(), "event": "discarded pending review", "review": intent.pop("review")}
    )
    advance(intent, "endorsed", "human")
    intent["receipt"] = {
        "ok": True,
        "discarded": True,
        "repo": payload.get("repo"),
        "number": payload.get("number"),
        "time": iso(),
    }
    log(f"DISCARD {intent.get('id')} review {review}")
    return intent


def link_siblings(forge, intent, receipt) -> None:
    """After one intent went out by itself (the Desktop's Publish, the command line's --id): when it opened a PR, the
    ticket's PRs get each other's links, as a digest's reply does. The PRs of a ticket's repos go out one at a time,
    each when its own push is ready, so the first carries `- (<repo>) TBD` until the second exists. A digest fills
    it; the Desktop sends one row at a time, so a single send fills it here.
    A fill that fails never fails what went out: the receipt says so."""
    if intent.get("type") != "open-pr" or not receipt.get("ok") or receipt.get("dry_run"):
        return
    try:
        receipt["related"] = backfill_related(forge, intent["ticket"])
    except CockpitError as exc:
        receipt["related_error"] = str(exc)
        log(f"BACKFILL FAIL {intent['ticket']} :: {exc}")


def backfill_related(forge, ticket: str) -> list:
    """Once a ticket's PRs exist, each body's `- (<repo>) TBD` line gets the sibling PR's link. Read back."""
    from .intents import all_intents

    forge = _seam(forge)
    prs = {}
    for intent in all_intents(ticket):
        url = (intent.get("receipt") or {}).get("url") or ""
        found = re.search(r"/pull/(\d+)", url)
        if intent["type"] == "open-pr" and str(intent["status"]).startswith("published") and found:
            prs[intent["payload"]["repo"]] = (found.group(1), url)
    filled = []
    for repo, (number, _url) in prs.items():
        body = forge.pr(repo, number).get("body") or ""
        new = body
        for other, (_n, link) in prs.items():
            if other != repo:
                new = re.sub(
                    rf"^([ \t]*-[ \t]*\({re.escape(other)}\))[ \t]+TBD[ \t]*$",
                    lambda match: f"{match.group(1)} {link}",
                    new,
                    flags=re.M,
                )
        if new == body:
            continue
        forge.update_pr(repo, number, {"body": new})
        left = [
            name
            for name in re.findall(r"^\s*-\s*\((\S+)\)\s+TBD\s*$", forge.pr(repo, number).get("body") or "", re.M)
            if name in prs and name != repo
        ]
        if left and not forge.dry_run:
            raise CockpitError(f"read-back: {repo}#{number} still shows TBD for {left}")
        filled.append(f"{repo}#{number}")
        log(f"BACKFILL {ticket} {repo}#{number}")
    return filled
