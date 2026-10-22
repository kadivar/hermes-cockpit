"""Commands the page and the watchers run. Each one writes its record."""
import datetime
import json
import os
import time

from .intents import all_intents
from .paths import platform_dir, watch_dir
from .worktree import add, list_worktrees


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        if isinstance(data, str):
            handle.write(data)
            return
        json.dump(data, handle)


def _health(name, detail):
    record = {"name": name, "ok": True, "last_run": int(time.time()), "last_ok": int(time.time()), "detail": detail, "summary": "ok", "fails": 0}
    _write(os.path.join(watch_dir(), f"{name}.json"), record)
    return record


def record_crash(name: str) -> None:
    """A watcher that raised is a red row. The sentence is plain. The traceback stays behind it."""
    import traceback
    record = _health_hold(name, "the watcher crashed")
    record["trace"] = True
    record["output"] = traceback.format_exc()
    _write(os.path.join(watch_dir(), f"{name}.json"), record)


def _health_hold(name, detail):
    """A watcher that ran and refused its act. The Inbox shows it as a fix watcher until the next ok run."""
    path = os.path.join(watch_dir(), f"{name}.json")
    previous = _read_json(path)
    now = int(time.time())
    record = {
        "name": name,
        "ok": False,
        "last_run": now,
        "last_error": now,
        "last_ok": previous.get("last_ok"),
        "detail": detail,
        "summary": detail,
        "output": detail,
        "fails": int(previous.get("fails") or 0) + 1,
    }
    _write(path, record)
    return record


def _announce_green(pack, ticket, sha) -> None:
    from .notify import notify
    notify(pack, "ci_green", f"{ticket}@{sha}", f"{ticket}: CI is green on {sha}\n", ticket=ticket, sha=sha)


def _repos(pack):
    return [repo for repo in pack["repos"]["repos"] if repo.get("name")]


def watch_pr(pack=None, runner=None):
    from .acts import scan_prs
    from .pack import load
    from .paths import pack_path
    if pack is None:
        pack = load(pack_path())
    return _finish("pr-watch", scan_prs(pack, runner=runner))


class _Checks(list):
    """Check rows plus any forge read errors. An empty row list still compares equal to []."""

    def __init__(self, rows=None, errors=None):
        super().__init__(rows or [])
        self.errors = list(errors or [])


def _open_heads(pack) -> list:
    """Open pull-request heads already on disk. A merged or closed pull is left out."""
    from .paths import platform_dir, qa
    found = []
    folders = []
    root = qa()
    if os.path.isdir(root):
        for ticket in os.listdir(root):
            folder = os.path.join(root, ticket, "pr")
            if os.path.isdir(folder):
                folders.append(folder)
    platform = os.path.join(platform_dir(), "pr")
    if os.path.isdir(platform):
        folders.append(platform)
    for folder in folders:
        for name in os.listdir(folder):
            if not name.endswith(".json"):
                continue
            path = os.path.join(folder, name)
            try:
                record = json.load(open(path, encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict):
                continue
            if str(record.get("state") or "").upper() != "OPEN":
                continue
            repo = str(record.get("repo") or "")
            sha = str(record.get("head_sha") or "")
            if not repo or not sha:
                continue
            found.append({"ticket": str(record.get("ticket") or ""), "repo": repo, "sha": sha})
    return found


def _ask_runs(org, repo, sha, ticket, run, rows, errors) -> None:
    """One read of the forge's check runs. The command does not write."""
    import subprocess
    try:
        done = run(
            ["gh", "run", "list", "--repo", f"{org}/{repo}", "--commit", sha, "--json", "conclusion,headSha,name"],
            capture_output=True, text=True, timeout=8, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        errors.append(f"{org}/{repo}: {exc}")
        return
    if getattr(done, "returncode", 1) != 0:
        detail = (getattr(done, "stderr", "") or getattr(done, "stdout", "") or "forge read failed").strip()
        errors.append(f"{org}/{repo}: {detail}")
        return
    try:
        listed = json.loads(getattr(done, "stdout", "") or "[]")
    except json.JSONDecodeError:
        errors.append(f"{org}/{repo}: forge read failed")
        return
    if not isinstance(listed, list):
        errors.append(f"{org}/{repo}: forge read failed")
        return
    for item in listed:
        if not isinstance(item, dict):
            continue
        rows.append({
            "ticket": ticket,
            "sha": item.get("headSha") or sha,
            "conclusion": item.get("conclusion") or "",
        })


def forge_checks(pack, runner=None):
    """Read check runs for published pushes and open pull-request heads. Nothing is written to the forge."""
    import subprocess
    rows = []
    errors = []
    org = pack.get("github_org") or ""
    run = runner or subprocess.run
    asked = set()
    for intent in all_intents():
        if intent.get("status") != "published":
            continue
        payload = intent.get("payload") or {}
        repo = payload.get("repo") or ""
        sha = (intent.get("ci") or {}).get("sha") or payload.get("sha") or ""
        if not repo or not sha or (repo, sha) in asked:
            continue
        asked.add((repo, sha))
        _ask_runs(org, repo, sha, intent.get("ticket") or "", run, rows, errors)
    for head in _open_heads(pack):
        key = (head["repo"], head["sha"])
        if key in asked:
            continue
        asked.add(key)
        _ask_runs(org, head["repo"], head["sha"], head["ticket"], run, rows, errors)
    return _Checks(rows, errors)


def watch_ci(pack=None, runner=None):
    from .acts import note_green, open_analyst
    failed = []
    announced = []
    errors = []
    if runner is not None:
        checks = runner(pack) or []
    elif pack is not None and not os.environ.get("PYTEST_CURRENT_TEST"):
        checks = forge_checks(pack)
        errors = list(getattr(checks, "errors", []) or [])
    else:
        checks = []
    for check in checks or []:
        conclusion = check.get("conclusion") or ""
        ticket = check.get("ticket") or ""
        sha = check.get("sha") or ""
        if conclusion in ("failure", "failed"):
            failed.append({"ticket": ticket, "sha": sha})
            if pack is not None and ticket:
                open_analyst(pack, "ci", ticket, repos=[check.get("repo") or ""], sha=sha)
        if conclusion in ("success", "green") and sha and note_green(ticket, sha):
            announced.append(sha)
            _announce_green(pack, ticket, sha)
    for intent in all_intents():
        ci = intent.get("ci") or {}
        ticket = intent.get("ticket") or ""
        sha = ci.get("sha") or ""
        if ci.get("state") == "failed" and not ci.get("handled"):
            failed.append({"ticket": ticket, "sha": sha})
            if pack is not None and ticket:
                open_analyst(pack, "ci", ticket, repos=[(intent.get("payload") or {}).get("repo") or ""], sha=sha)
        if ci.get("state") == "success" and sha and note_green(ticket, sha):
            announced.append(sha)
            _announce_green(pack, ticket, sha)
    _write(os.path.join(platform_dir(), "ci-watch.json"), {"failed": failed, "announced": announced, "errors": errors})
    house_failed = ""
    if pack is not None:
        from .housekeeping import run as house
        house(pack)
        record = _read_json(os.path.join(watch_dir(), "housekeeping.json"))
        if record.get("ok") is False:
            house_failed = record.get("summary") or "housekeeping failed"
    if errors or house_failed:
        parts = []
        if errors:
            parts.append("forge " + "; ".join(errors))
        if house_failed:
            parts.append(house_failed)
        detail = "; ".join(parts)
        _health_hold("ci-watch", detail)
        return detail
    detail = f"{len(failed)} failures"
    if announced:
        detail = detail + " announced " + " ".join(announced)
    _health("ci-watch", detail)
    return f"ci-watch {len(failed)}"


def _once(action):
    """A timeout or a 5xx gets one more try. Any other result is returned as it is."""
    from .health import transient
    message = action()
    if transient(str(message)):
        return action()
    return message


def _finish(name, message) -> str:
    from .health import transient
    if str(message).startswith("forge ") or transient(str(message)):
        _health_hold(name, message)
        return message
    _health(name, message)
    return message


def watch_base(pack):
    from .acts import scan_base
    return _finish("base-watch", _once(lambda: scan_base(pack)))


def bumps_scan(pack):
    from .acts import scan_bumps
    return _finish("bumps", _once(lambda: scan_bumps(pack)))


def _stamp(text: str):
    """An ISO moment named in the text. None when the text has no moment."""
    import datetime
    import re
    match = re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})", str(text or ""))
    if not match:
        return None
    return datetime.datetime.fromisoformat(match.group(0).replace("Z", "+00:00"))


def _since(moment, start) -> bool:
    if moment is None:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment.astimezone() >= start.astimezone()


def standup_draft(pack):
    from .paths import outbox
    from .window import pack_standup, window_start
    hour, days = pack_standup(pack)
    start = window_start(hour=hour, working=days)
    lines = [f"# Standup {pack['name']}", "", f"Since {start.isoformat()}", ""]
    for intent in all_intents():
        if intent.get("status") != "published":
            continue
        receipt = intent.get("receipt") if isinstance(intent.get("receipt"), dict) else {}
        when = _stamp(str(receipt.get("time") or "")) or _stamp(str(intent.get("created_at") or ""))
        if not _since(when, start):
            continue
        lines.append(f"- {intent.get('ticket')} {intent.get('type')}")
    receipt_log = os.path.join(outbox(), "_published.log")
    if os.path.isfile(receipt_log):
        for line in open(receipt_log, encoding="utf-8"):
            text = line.strip()
            if text and _since(_stamp(text), start):
                lines.append(f"- receipt {text}")
    changes = os.path.join(platform_dir(), "changes")
    if os.path.isdir(changes):
        for name in sorted(os.listdir(changes)):
            if not name.endswith(".json"):
                continue
            row = _read_json(os.path.join(changes, name))
            if row.get("status") in ("relevant", "unmapped") and _since(_stamp(str(row.get("merged_at") or "")), start):
                lines.append(f"- merge {row.get('repo')}#{row.get('number')}")
    text = "\n".join(lines) + "\n"
    _write(os.path.join(platform_dir(), "standup.md"), text)
    _health("standup", "draft")
    return "standup draft"


def vault_put(pack, origin, email, password="", otp=None, lane=""):
    """The credentials form: a login for its owning lane, or for the seats a shared login names."""
    from .vault import store_login
    return store_login(origin, email, password, pack.get("github_org") or "", otp=otp, lane=lane, pack=pack)


def session_open(pack, slot, ticket):
    from .acts import session_open as open_session
    return open_session(pack, slot, ticket)


def _mounted(pack) -> bool:
    """The pack says the runtime is already mounted, so the ticket branch is checked out there."""
    runtime = str((pack or {}).get("runtime") or "")
    if runtime == "mounted":
        return True
    if runtime == "worktree":
        return False
    return (pack.get("slot_provider") or "none") in ("none", "")


def worktree_add(pack, ticket, repo="", branch_from=""):
    from .halt import refuse
    refuse(ticket)
    names = [repo] if repo else [item["name"] for item in _repos(pack)]
    made = []
    root = os.environ.get("COCKPIT_ROOT") or os.path.dirname(pack["_dir"])
    for name in names:
        source = ""
        setup = {}
        for item in _repos(pack):
            if item["name"] == name:
                setup = item
                source = item.get("path") or ""
                if source and not os.path.isabs(source):
                    source = os.path.join(root, source)
        if source:
            made.append(add(ticket, name, pack.get("branch_prefix") or "work", source, branch_from=branch_from, in_place=_mounted(pack),
                            base=setup.get("base") or pack.get("base_branch") or "", setup=setup))
    return made or list_worktrees(ticket)


def ide_open(pack, ticket):
    record = {"ticket": ticket, "org": pack["github_org"], "repos": [repo["name"] for repo in _repos(pack)]}
    path = os.path.join(platform_dir(), f"ide-{ticket or 'own'}.json")
    _write(path, record)
    return path


def map_build(pack):
    from .mapbuild import MISSING, compiled_tree, summary
    path = os.path.join(platform_dir(), "map.json")
    record = _read_json(path)
    tree = compiled_tree(pack)
    message = MISSING
    if tree is not None:
        message = summary(tree)
    record["root"] = pack["name"]
    record["map"] = tree or {"nodes": [], "built": None, "repos": []}
    record["base"] = pack.get("base_branch") or "main"
    if not isinstance(record.get("counts"), dict):
        record["counts"] = {}
    if not isinstance(record.get("inherited"), dict):
        record["inherited"] = {}
    if not isinstance(record.get("changes"), list):
        record["changes"] = []
    if not isinstance(record.get("state"), dict):
        record["state"] = {}
    _write(path, record)
    return message


def _read_json(path):
    if not os.path.isfile(path):
        return {}
    try:
        data = json.load(open(path, encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def workspace_watch(pack):
    from .statecommit import state_commit as commit_state
    message = commit_state(pack)
    if message.startswith("HOLD "):
        text = message[5:]
        _health_hold("workspace-watch", text)
        return text
    _health("workspace-watch", message)
    return message


def state_commit(pack):
    return workspace_watch(pack)


def require_record(name, path, message) -> str:
    """A script that exits 0 without its expected record is a failure."""
    if not os.path.isfile(path):
        _health_hold(name, "exit 0 with no record")
        return "failed"
    _health(name, message)
    return message


def with_retry(action):
    """A weekly job retries once on a timeout or a 5xx. The second result is returned as it is."""
    import subprocess
    from .health import should_retry, transient
    try:
        message = action()
    except (OSError, subprocess.TimeoutExpired) as exc:
        if not should_retry(str(exc), 0):
            raise
        return action()
    if transient(str(message)):
        return action()
    return message


def morning_digest(pack) -> str:
    """One screen: pending outbox, blocked cards, and the review column."""
    from .kanban import board_cards
    pending = [row for row in all_intents() if row.get("status") in ("pending", "endorsed", "held", "returned", "posted")]
    cards = board_cards(pack["board"])
    blocked = [card for card in cards if card.get("status") == "blocked"]
    review = [card for card in cards if card.get("status") == "review"]
    lines = [
        f"# Digest {pack['name']}",
        "",
        f"Pending outbox: {len(pending)}",
        f"Blocked: {len(blocked)}",
        f"Review: {len(review)}",
        "",
    ]
    for card in blocked[:8]:
        lines.append(f"- blocked {card.get('ticket') or ''} {card.get('title') or ''}".rstrip())
    for card in review[:8]:
        lines.append(f"- review {card.get('ticket') or ''} {card.get('title') or ''}".rstrip())
    for row in pending[:8]:
        lines.append(f"- outbox {row.get('ticket') or ''} {row.get('type') or ''} {row.get('status') or ''}".rstrip())
    path = os.path.join(platform_dir(), "digest.md")
    _write(path, "\n".join(lines).rstrip() + "\n")
    return require_record("morning-digest", path, "digest")


def _approvals() -> list:
    from .paths import qa
    found = []
    root = qa()
    if not os.path.isdir(root):
        return found
    for ticket in sorted(os.listdir(root)):
        folder = os.path.join(root, ticket, "pr")
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            record = _read_json(os.path.join(folder, name))
            sha = str(record.get("reviewed_sha") or "")
            if not sha:
                continue
            found.append({
                "ticket": ticket,
                "repo": record.get("repo") or "",
                "number": record.get("number") or 0,
                "sha": sha,
            })
    return found


def perf_sync(pack) -> str:
    """Tracker writes, pull requests, and approvals already on this machine."""
    tracker = []
    pull_requests = []
    for row in all_intents():
        payload = row.get("payload") or {}
        kind = str(row.get("type") or "")
        if kind.startswith("jira-"):
            tracker.append({"ticket": row.get("ticket") or "", "type": kind})
        if kind == "open-pr":
            pull_requests.append({
                "ticket": row.get("ticket") or "",
                "repo": payload.get("repo") or "",
                "number": payload.get("number") or 0,
            })
    path = os.path.join(platform_dir(), "perf.json")
    _write(path, {
        "name": pack["name"],
        "tracker": tracker[:20],
        "pull_requests": pull_requests[:20],
        "approvals": _approvals()[:20],
    })
    return require_record("perf-sync", path, "perf")


def export_keep(pack, keep=4):
    from .vault import backup_vault, needs_seal

    def go():
        record = {"keep": keep, "name": pack["name"], "org": pack["github_org"]}
        _write(os.path.join(platform_dir(), "export.json"), record)
        return backup_vault(keep)

    import subprocess
    try:
        copied = with_retry(go)
    except (OSError, subprocess.TimeoutExpired) as exc:
        _health_hold("export", str(exc))
        return "export"
    from .health import transient
    if transient(str(copied)):
        _health_hold("export", str(copied))
        return "export"
    if needs_seal():
        _health_hold("export", "vault key not sealed")
        return "export"
    if str(copied).strip() == "vault backup 0":
        _health_hold("export", "exit 0 with no record")
        return "failed"
    _health("export", f"keep {keep}")
    return "export"


def slot_gc(pack):
    from .slots import provider_for
    provider = provider_for(pack.get("slot_provider"), pack)
    idle = ((pack.get("slots") or {}).get("idle_minutes"))
    collected = provider.gc(60 if idle is None else idle, max(1, pack["seats"]["slots"]))
    _health("slot-gc", f"{len(collected)} collected")
    return f"slot-gc {len(collected)}"
