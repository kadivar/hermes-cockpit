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
