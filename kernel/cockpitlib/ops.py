"""Commands the page and the watchers run. Each one writes its record."""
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


def _repos(pack):
    return [repo for repo in pack["repos"]["repos"] if repo.get("name")]


def watch_pr(pack=None):
    from .acts import scan_prs
    from .pack import load
    from .paths import pack_path
    if pack is None:
        pack = load(pack_path())
    message = scan_prs(pack)
    _health("pr-watch", message)
    return message


def watch_ci(pack=None):
    failed = []
    for intent in all_intents():
        ci = intent.get("ci") or {}
        if ci.get("state") == "failed" and not ci.get("handled"):
            failed.append({"ticket": intent.get("ticket"), "sha": ci.get("sha") or ""})
    _write(os.path.join(platform_dir(), "ci-watch.json"), {"failed": failed})
    _health("ci-watch", f"{len(failed)} failures")
    return f"ci-watch {len(failed)}"


def watch_base(pack):
    from .acts import scan_base
    message = scan_base(pack)
    _health("base-watch", message)
    return message


def bumps_scan(pack):
    from .acts import scan_bumps
    message = scan_bumps(pack)
    _health("bumps", message)
    return message


def standup_draft(pack):
    from .window import window_start
    start = window_start(hour=int(pack.get("standup_hour") or 11), working=tuple(pack.get("working_days") or (0, 1, 2, 3, 4)))
    lines = [f"# Standup {pack['name']}", "", f"Since {start.isoformat()}", ""]
    for intent in all_intents():
        if intent.get("status") == "published":
            lines.append(f"- {intent.get('ticket')} {intent.get('type')}")
    text = "\n".join(lines) + "\n"
    _write(os.path.join(platform_dir(), "standup.md"), text)
    _health("standup", "draft")
    return "standup draft"


def vault_put(pack, origin, email, password="", otp=None):
    from .vault import store_login
    return store_login(origin, email, password, pack.get("github_org") or "", otp=otp)


def session_open(pack, slot, ticket):
    from .acts import session_open as open_session
    return open_session(pack, slot, ticket)


def worktree_add(pack, ticket, repo=""):
    names = [repo] if repo else [item["name"] for item in _repos(pack)]
    made = []
    root = os.environ.get("COCKPIT_ROOT") or os.path.dirname(pack["_dir"])
    for name in names:
        source = ""
        for item in _repos(pack):
            if item["name"] == name:
                source = item.get("path") or ""
                if source and not os.path.isabs(source):
                    source = os.path.join(root, source)
        if source:
            in_place = (pack.get("slot_provider") or "none") in ("none", "")
            made.append(add(ticket, name, pack.get("branch_prefix") or "work", source, in_place=in_place, base=pack.get("base_branch") or ""))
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


def export_keep(pack, keep=4):
    record = {"keep": keep, "name": pack["name"], "org": pack["github_org"]}
    _write(os.path.join(platform_dir(), "export.json"), record)
    from .vault import backup_vault, needs_seal
    backup_vault(keep)
    if needs_seal():
        _health_hold("export", "vault key not sealed")
        return "export"
    _health("export", f"keep {keep}")
    return "export"


def slot_gc(pack):
    from .slots import provider_for
    provider = provider_for(pack.get("slot_provider"))
    collected = provider.gc(60, max(1, pack["seats"]["slots"]))
    _health("slot-gc", f"{len(collected)} collected")
    return f"slot-gc {len(collected)}"
