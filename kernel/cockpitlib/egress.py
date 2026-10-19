"""Fail-closed command check. Pack denies are appended. Kernel denies cannot be removed."""
import os
import re

KERNEL_DENY = (
    r"\bgit\s+push\b",
    r"\bgit\s+remote\b",
    r"\bgit\s+config\b.*(pushurl|hooksPath)",
    r"--no-verify",
    r"\bHUSKY=0\b",
    r"\bgh\s+pr\s+(create|comment|review|edit|merge|ready|close)\b",
    r"\bgh\s+release\s+(create|edit|delete)\b",
    r"\bgh\s+api\b.*\s(--method|-X)\s*(POST|PUT|PATCH|DELETE)\b",
    r"\bkubectl\s+delete\b",
    r"\bminikube\s+delete\b",
    r"\bhelm\s+(uninstall|delete)\b",
    r"\bskaffold\s+delete\b",
    r"\bcockpit\s+publish\b",
    r"\bcockpit\s+apply\b",
    r"\bcockpit\s+setup\b",
)
WIDE = {"/", "~", "~/"}
SEARCHERS = {"find", "rg", "fd", "grep", "du", "tree"}


def _wide_search(command: str) -> bool:
    for segment in re.split(r"&&|\|\||;|\|", command):
        words = segment.split()
        if not words:
            continue
        tool = os.path.basename(words[0])
        recursive = tool in SEARCHERS or (tool == "grep" and any(word.startswith("-") and "r" in word for word in words[1:]))
        if not recursive:
            continue
        roots = [word for word in words[1:] if not word.startswith("-")] or ["."]
        if any(root in WIDE or root.startswith("/Volumes") for root in roots):
            return True
    return False


def check(command: str, extra_deny=(), production_hosts=(), sacred=(), infra_paths=()) -> str:
    """Return a block reason, or '' when the command may run."""
    if command is None:
        return "unreadable tool call"
    text = str(command)
    for pattern in list(KERNEL_DENY) + list(extra_deny or []):
        if re.search(pattern, text):
            return "blocked"
    if _wide_search(text):
        return "blocked"
    for pattern in production_hosts or []:
        if pattern and re.search(pattern, text):
            return "blocked"
    for path in infra_paths or []:
        if path and str(path) in text:
            return "blocked"
    for name in sacred or []:
        if name and re.search(rf"\b(docker|kubectl|helm)\b[\s\S]*\b{re.escape(str(name))}\b", text):
            return "blocked"
    return ""


def pack_rules():
    """Denies from the bound pack. A missing pack leaves only the kernel denies."""
    try:
        from .pack import load
        from .paths import pack_path
        egress = load(pack_path()).get("egress") or {}
    except Exception:
        return [], [], [], []
    return (
        list(egress.get("terminal_deny") or []),
        list(egress.get("production_hosts") or []),
        list(egress.get("sacred") or []),
        list(egress.get("infra_paths") or []),
    )


def _allowed(command: str, reads) -> bool:
    text = str(command or "").strip()
    for item in reads or []:
        if item and text.startswith(str(item)):
            return True
    return False


def _write_targets(command: str) -> list:
    found = []
    for match in re.finditer(r"(?:>>?|tee)\s+(\S+)", str(command or "")):
        found.append(match.group(1))
    return found


def _readonly_write(command: str, pack) -> str:
    lane = os.environ.get("COCKPIT_LANE") or ""
    kind = lane.split("-")[0]
    if kind not in ("intake", "analyst", "reviewer"):
        return ""
    from .paths import outbox, qa
    scratch = ""
    if pack:
        from .pack import policy
        scratch = policy(pack)["scratch"]
    roots = [qa(), outbox()]
    if scratch:
        roots.append(scratch)
    for target in _write_targets(command):
        if any(os.path.abspath(target).startswith(os.path.abspath(root)) for root in roots):
            continue
        return "blocked"
    return ""


def check_bound(command: str) -> str:
    pack = {}
    try:
        from .pack import load, policy
        from .paths import pack_path
        pack = load(pack_path())
        rules = policy(pack)
    except Exception:
        rules = {"hosts": [], "commands": [], "reads": []}
    if _allowed(command, rules.get("reads")):
        return ""
    deny, hosts, sacred, paths = pack_rules()
    reason = check(command, list(deny) + list(rules.get("commands") or []), list(hosts) + list(rules.get("hosts") or []), sacred, paths)
    if reason:
        return reason
    shared = _shared_browser(command, pack)
    if shared:
        return shared
    return _readonly_write(command, pack)


def _shared_browser(command: str, pack) -> str:
    """A lane may use the human browser port only while the card's loan is current."""
    if not os.environ.get("COCKPIT_LANE"):
        return ""
    port = str((pack or {}).get("human_browser_port") or "")
    if not port or port not in str(command or ""):
        return ""
    import json
    import time
    from .paths import watch_dir
    path = os.path.join(watch_dir(), "shared-chrome.json")
    record = {}
    if os.path.isfile(path):
        try:
            record = json.load(open(path, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            record = {}
    if not isinstance(record, dict) or not record.get("ticket"):
        return "blocked"
    until = int(record.get("until") or 0)
    if until and int(time.time()) > until:
        return "blocked"
    closing = re.search(r"\bclose-tab\s+(\S+)", str(command or ""))
    opening = re.search(r"\bopen-tab\s+(\S+)", str(command or ""))
    tabs = [str(item) for item in (record.get("tabs") or [])]
    if closing and closing.group(1) not in tabs:
        return "blocked"
    if opening and opening.group(1) not in tabs:
        tabs.append(opening.group(1))
        record["tabs"] = tabs
        try:
            json.dump(record, open(path, "w", encoding="utf-8"))
        except OSError:
            return "blocked"
    return ""
