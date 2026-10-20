"""Fail-closed command check. Pack denies are appended. Kernel denies cannot be removed."""
import json
import os
import re
import subprocess
import time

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


def _segments(command: str) -> list:
    return [part.strip() for part in re.split(r"&&|\|\||;|\|", str(command or "")) if part.strip()]


def _allowed(command: str, reads) -> bool:
    """An allowed read may run. A later refused command or host in the same line may not."""
    parts = _segments(command)
    allowed = {str(item).strip() for item in (reads or []) if str(item).strip()}
    if not parts or not allowed:
        return False
    return all(part in allowed for part in parts)


def _perl_inplace(word: str) -> bool:
    """perl -i, -i.bak, and clustered flags such as -pi rewrite the file."""
    if word == "-i" or word.startswith("-i"):
        return True
    if len(word) < 2 or not word.startswith("-") or word.startswith("--"):
        return False
    return "i" in word[1:].split(".", 1)[0]


def _editor_target(words: list) -> str:
    """The file an in-place editor rewrites. A filter that only prints is not a write."""
    tool = os.path.basename(words[0])
    if tool == "dd":
        for word in words[1:]:
            if word.startswith("of="):
                return word.split("=", 1)[1]
        return ""
    if tool == "truncate":
        args = [word for word in words[1:] if not word.startswith("-")]
        return args[-1] if args else ""
    if tool not in ("sed", "perl"):
        return ""
    inplace = False
    args = []
    for word in words[1:]:
        if tool == "sed" and (word == "-i" or word.startswith("-i") or word.startswith("--in-place")):
            inplace = True
            continue
        if tool == "perl" and _perl_inplace(word):
            inplace = True
            continue
        if word.startswith("-"):
            continue
        args.append(word)
    if not inplace or not args:
        return ""
    return args[-1]


def _write_targets(command: str) -> list:
    found = []
    text = str(command or "")
    for match in re.finditer(r"(?:>>?|tee)\s+(\S+)", text):
        found.append(match.group(1))
    for segment in re.split(r"&&|\|\||;|\|", text):
        words = segment.split()
        if not words:
            continue
        edited = _editor_target(words)
        if edited:
            found.append(edited)
        tool = os.path.basename(words[0])
        if tool not in ("cp", "mv", "install", "rsync", "ln"):
            continue
        args = [word for word in words[1:] if not word.startswith("-")]
        if args:
            found.append(args[-1])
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
        real = os.path.realpath(os.path.abspath(target))
        allowed = False
        for root in roots:
            base = os.path.realpath(os.path.abspath(root))
            if real == base or real.startswith(base + os.sep):
                allowed = True
                break
        if allowed:
            continue
        return "blocked"
    return ""


def _secret_read(text: str) -> str:
    """A tool may not read the slot login or the vault. The model never receives the secret."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    from .paths import hermes_home, volumes
    vault = os.path.realpath(os.path.join(hermes_home(), "vault"))
    slots = os.path.realpath(volumes())
    for token in raw.split():
        cleaned = token.strip("'\"")
        if cleaned.startswith("http://") or cleaned.startswith("https://"):
            continue
        candidate = cleaned if os.path.isabs(cleaned) else os.path.abspath(cleaned)
        real = os.path.realpath(candidate)
        if real == vault or real.startswith(vault + os.sep):
            return "blocked"
        if os.path.basename(real) == "login.json" and real.startswith(slots + os.sep):
            return "blocked"
    return ""


def check_bound(command: str) -> str:
    if _secret_read(command):
        return "blocked"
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
    literal_hosts = [re.escape(str(item)) for item in (rules.get("hosts") or []) if str(item)]
    literal_commands = [re.escape(str(item)) for item in (rules.get("commands") or []) if str(item)]
    reason = check(command, list(deny) + literal_commands, list(hosts) + literal_hosts, sacred, paths)
    if reason:
        return reason
    shared = _shared_browser(command, pack)
    if shared:
        return shared
    worker = _worker_write(command, pack)
    if worker:
        return worker
    return _readonly_write(command, pack)


def _checkout_roots(pack) -> list:
    """Ticket checkouts a worker may edit. A mounted runtime counts only while it is on a ticket branch."""
    from .paths import wt
    found = []
    base = wt()
    if os.path.isdir(base):
        for ticket in os.listdir(base):
            folder = os.path.join(base, ticket)
            if not os.path.isdir(folder):
                continue
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                if os.path.isdir(path):
                    found.append(os.path.realpath(path))
    runtime = str((pack or {}).get("runtime") or "")
    mounted = runtime == "mounted"
    if not runtime:
        mounted = ((pack or {}).get("slot_provider") or "none") in ("none", "")
    if not mounted:
        return found
    prefix = str((pack or {}).get("branch_prefix") or "work") + "/"
    root_dir = os.environ.get("COCKPIT_ROOT") or ""
    for repo in ((pack or {}).get("repos") or {}).get("repos") or []:
        source = repo.get("path") or ""
        if source and not os.path.isabs(source) and root_dir:
            source = os.path.join(root_dir, source)
        git_dir = os.path.join(source, ".git") if source else ""
        if not source or not (os.path.isdir(git_dir) or os.path.isfile(git_dir)):
            continue
        try:
            done = subprocess.run(["git", "-C", source, "branch", "--show-current"], capture_output=True, text=True, check=False)
        except OSError:
            continue
        if (done.stdout or "").strip().startswith(prefix):
            found.append(os.path.realpath(source))
    return found


READ_TOOLS = {"read", "read_file", "grep", "search", "search_files", "list", "glob"}
WRITE_TOOLS = {"write", "write_file", "edit", "patch", "search_replace", "apply_patch", "str_replace", "strreplace"}


def _edit_path(name: str, tool_input) -> str:
    """A file-edit tool's path. A read tool is not an edit."""
    if not isinstance(tool_input, dict):
        return ""
    if (name or "").lower() in READ_TOOLS:
        return ""
    writing = (name or "").lower() in WRITE_TOOLS
    if not writing and tool_input.get("contents") is None and tool_input.get("new_string") is None and tool_input.get("old_string") is None:
        return ""
    for key in ("path", "file_path", "file"):
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _note_review_read(name, tool_input) -> None:
    """A reviewer read of path and line is the record a finding may cite."""
    lane = os.environ.get("COCKPIT_LANE") or ""
    ticket = os.environ.get("COCKPIT_TICKET") or ""
    if not lane.startswith("reviewer") or not ticket or not isinstance(tool_input, dict):
        return
    if (name or "").lower() not in READ_TOOLS:
        return
    path = ""
    for key in ("path", "file_path", "file"):
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            path = value.strip()
            break
    line = tool_input.get("line")
    if line in (None, "") or not path:
        return
    from .outbox import note_read
    note_read(ticket, f"{path}:{line}")


def check_tool(name: str, tool_input) -> str:
    """Shell commands and file-edit paths. A worker edit outside a ticket checkout is refused."""
    command = ""
    if isinstance(tool_input, dict):
        command = str(tool_input.get("command") or "")
    elif isinstance(tool_input, str):
        command = tool_input
    if _secret_read(command):
        return "blocked"
    if isinstance(tool_input, dict):
        for key in ("path", "file_path", "file"):
            if _secret_read(str(tool_input.get(key) or "")):
                return "blocked"
    reason = check_bound(command)
    if reason:
        return reason
    target = _edit_path(name, tool_input)
    if not target:
        _note_review_read(name, tool_input)
        return ""
    pack = {}
    try:
        from .pack import load
        from .paths import pack_path
        pack = load(pack_path())
    except Exception:
        pack = {}
    fenced = "> " + target
    worker = _worker_write(fenced, pack)
    if worker:
        return worker
    return _readonly_write(fenced, pack)


def _worker_write(command: str, pack) -> str:
    """A worker edit lands in a ticket checkout. Anywhere else is refused."""
    lane = os.environ.get("COCKPIT_LANE") or ""
    if lane.split("-")[0] != "worker":
        return ""
    targets = _write_targets(command)
    if not targets:
        return ""
    roots = _checkout_roots(pack)
    for target in targets:
        real = os.path.realpath(os.path.abspath(target))
        if any(real == root or real.startswith(root + os.sep) for root in roots):
            continue
        return "blocked"
    return ""


def _lend_phrase(text: str) -> bool:
    lowered = (text or "").lower()
    return "browser lent" in lowered or "chrome: shared" in lowered


def _card_says_lent(pack, ticket: str) -> bool:
    """The human browser stays closed until a card for this ticket says it was lent."""
    from .kanban import board_cards, db_path
    slug = str((pack or {}).get("board") or "")
    if not slug or not ticket:
        return False
    matched = []
    for card in board_cards(slug):
        if card.get("ticket") != ticket:
            continue
        matched.append(card["id"])
        if _lend_phrase(card.get("body") or ""):
            return True
    if not matched:
        return False
    path = db_path(slug)
    if not os.path.isfile(path):
        return False
    import sqlite3
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        columns = {row[1] for row in connection.execute("pragma table_info(task_comments)")}
        if "body" not in columns or "task_id" not in columns:
            return False
        for card_id in matched:
            rows = connection.execute("select body from task_comments where task_id = ?", (card_id,)).fetchall()
            for row in rows:
                if _lend_phrase(row[0] or ""):
                    return True
    except sqlite3.Error:
        return False
    finally:
        connection.close()
    return False


def _loan_expired(record, pack) -> bool:
    """The page's loan duration is the timer. A record with no start keeps its stored end."""
    now = int(time.time())
    started = record.get("at") if isinstance(record, dict) else None
    if started in (None, ""):
        deadline = int((record or {}).get("until") or 0)
        return bool(deadline and now > deadline)
    try:
        from .settings import load
        hours = float(load(pack)["shared_chrome_hours"])
    except (TypeError, ValueError, KeyError):
        hours = float((record or {}).get("hours") or 0)
    if hours <= 0:
        return True
    return now > int(started) + int(hours * 3600)


def _shared_browser(command: str, pack) -> str:
    """A lane may use the human browser port only while the card's loan is current. It may close only a tab it opened."""
    if not os.environ.get("COCKPIT_LANE"):
        return ""
    text = str(command or "")
    port = str((pack or {}).get("human_browser_port") or "")
    closing = re.findall(r"\bclose-tab\s+(\S+)", text)
    opening = re.findall(r"\bopen-tab\s+(\S+)", text)
    uses_port = bool(port and port in text)
    if not uses_port and not closing and not opening:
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
    if _loan_expired(record, pack):
        return "blocked"
    if not _card_says_lent(pack, str(record.get("ticket") or "")):
        return "blocked"
    tabs = [str(item) for item in (record.get("tabs") or [])]
    if any(tab not in tabs for tab in closing):
        return "blocked"
    added = [tab for tab in opening if tab not in tabs]
    if added:
        tabs.extend(added)
        record["tabs"] = tabs
        try:
            json.dump(record, open(path, "w", encoding="utf-8"))
        except OSError:
            return "blocked"
    return ""


FILE_TOOLS = ("read_file", "grep")
SEAT_FILE_TOOLS = ("read_file", "grep", "search_files", "write_file", "patch")
DELEGATE_SEATS = ("intake", "analyst", "reviewer")


def _delegate_book() -> tuple:
    from .paths import watch_dir
    folder = watch_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "delegates.json")
    if not os.path.isfile(path):
        return path, {}
    try:
        loaded = json.load(open(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return path, {}
    if not isinstance(loaded, dict):
        return path, {}
    return path, loaded


def _line_number(value):
    from .errors import CockpitError
    if isinstance(value, bool) or value in (None, ""):
        raise CockpitError("a delegate is asked for a file and a line")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise CockpitError("a delegate is asked for a file and a line") from None
    if number < 1:
        raise CockpitError("a delegate is asked for a file and a line")
    return number


def grant_delegate(kind: str, request, open_count: int) -> dict:
    """A read-only seat may ask up to three delegates for a file and a line. No MCP."""
    from .errors import CockpitError
    if kind not in DELEGATE_SEATS:
        raise CockpitError("this seat does not delegate")
    if open_count >= 3:
        raise CockpitError("at most three delegates")
    if not isinstance(request, dict):
        raise CockpitError("a delegate is asked for a file and a line")
    extra = set(request) - {"file", "line", "tools", "mcp"}
    if extra:
        raise CockpitError("a delegate is asked for a file and a line")
    file = str(request.get("file") or "").strip()
    if not file:
        raise CockpitError("a delegate is asked for a file and a line")
    line = _line_number(request.get("line"))
    seat = set(FILE_TOOLS)
    asked = request.get("tools")
    if asked is None:
        tools = list(FILE_TOOLS)
    else:
        tools = [str(tool) for tool in asked if str(tool) in seat]
    return {"file": file, "line": line, "tools": tools, "mcp": False}


def ask_delegate(request, kind: str = "") -> dict:
    """Record one delegate for this lane. The fourth ask is refused."""
    lane = os.environ.get("COCKPIT_LANE") or kind or "intake"
    seat = (kind or lane).split("-")[0]
    path, book = _delegate_book()
    current = book.get(lane) or []
    if not isinstance(current, list):
        current = []
    granted = grant_delegate(seat, request, len(current))
    current.append(granted)
    book[lane] = current
    json.dump(book, open(path, "w", encoding="utf-8"))
    return granted


def check_delegate(request, kind: str = "") -> str:
    from .errors import CockpitError
    try:
        ask_delegate(request, kind)
    except CockpitError as exc:
        return str(exc)
    return ""
