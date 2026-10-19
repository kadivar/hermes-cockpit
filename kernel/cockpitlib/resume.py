"""Progress for a respawned card. Tool output never enters the note."""
import os

from .pack import plugin_root

NORMAL = {"completed", "blocked", "review_requested", "done"}
MAX_CHARS = 6000


def hook_path() -> str:
    return os.path.join(plugin_root(), "hooks", "resume-context.sh")


def hook_installed() -> bool:
    return os.path.isfile(hook_path())


def hook_registered() -> bool:
    """The host pre-model call lists the resume hook. A file on disk is not registration."""
    from .paths import hermes_home
    path = os.path.join(hermes_home(), "config.yaml")
    if not os.path.isfile(path):
        return False
    return "resume-context.sh" in open(path, encoding="utf-8").read()


def _clip(text, limit) -> str:
    flat = " ".join(str(text or "").split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"


def unfinished(runs) -> list:
    """Runs that ended abnormally since the last run that ended on purpose."""
    pending = []
    for run in runs or []:
        if not run.get("ended"):
            continue
        if (run.get("outcome") or "") in NORMAL:
            pending = []
            continue
        pending.append(run)
    return pending


def events_from_transcript(path: str) -> list:
    """Narration, notes, and commands from a transcript. A finished run contributes nothing."""
    if not path or not os.path.isfile(path):
        return []
    events = []
    outcome = ""
    for line in open(path, encoding="utf-8"):
        text = line.strip()
        if not text:
            continue
        try:
            import json
            row = json.loads(text)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        if row.get("outcome"):
            outcome = row.get("outcome") or ""
        if row.get("output") or row.get("type") == "tool_result":
            events.append({"output": row.get("output") or "tool"})
            continue
        if row.get("command"):
            events.append({"command": row.get("command"), "exit": row.get("exit")})
            continue
        note = row.get("text") or row.get("note") or ""
        if note:
            events.append({"text": note})
    if outcome in NORMAL:
        return []
    return events


def note_from_transcript(path: str) -> str:
    return progress_note(events_from_transcript(path))


def latest_transcript() -> str:
    """The newest transcript under the workspace. Empty when the lane has none."""
    from .paths import workspace
    roots = (
        os.path.join(workspace(), "hermes", "watch", "transcripts"),
        os.path.join(workspace(), "transcripts"),
    )
    newest = ""
    stamp = -1.0
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, _dirs, names in os.walk(root):
            for name in names:
                if not name.endswith(".jsonl"):
                    continue
                path = os.path.join(dirpath, name)
                try:
                    mtime = os.path.getmtime(path)
                except OSError:
                    continue
                if mtime >= stamp:
                    stamp = mtime
                    newest = path
    return newest


def write_resume_log(note: str) -> None:
    """The resume log lives under the workspace, never in the plugin tree."""
    from .paths import watch_dir
    folder = watch_dir()
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "resume.log"), "a", encoding="utf-8") as handle:
        handle.write((note or "") + "\n")


def progress_note(events, max_chars: int = MAX_CHARS) -> str:
    """Narration, notes, and commands with exit status. A tool result's text is dropped."""
    lines = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        if event.get("output"):
            continue
        command = event.get("command") or ""
        if command:
            status = event.get("exit")
            suffix = f" exit {status}" if status not in (None, 0, "0") else ""
            lines.append(_clip(f"{command}{suffix}", 180))
            continue
        text = event.get("text") or event.get("note") or ""
        if text:
            lines.append(_clip(text, 300))
    note = "\n".join(lines)
    if len(note) <= max_chars:
        return note
    return note[: max_chars - 1].rstrip() + "…"
