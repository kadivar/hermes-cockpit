"""Intent types, status table, and files. The registry is the source of truth."""
import os
import re

from .errors import CockpitError
from .paths import outbox
from .store import log, read_json, write_json

TYPES = [
    "push-branch",
    "open-pr",
    "pr-edit",
    "pr-patch-apply",
    "pr-comment",
    "pr-review-submit",
    "jira-comment",
    "jira-create",
    "jira-transition",
    "infra-note",
    "ci-rerun",
    "ticket-done",
]
ORDER = {name: index for index, name in enumerate([
    "push-branch", "pr-edit", "open-pr", "pr-patch-apply", "pr-comment",
    "pr-review-submit", "jira-create", "jira-comment", "jira-transition",
    "ci-rerun", "infra-note", "ticket-done",
])}
MANUAL_TYPES = ("infra-note", "ticket-done")
PUSHES = ("push-branch", "pr-patch-apply")
OPEN_STATUSES = ("pending", "endorsed", "held", "returned", "posted")
TRANSITIONS = {
    "pending": {"endorsed", "held", "returned", "dropped", "pending", "published-manually", "acknowledged", "reopened"},
    "endorsed": {"published", "posted", "returned", "held", "dropped", "pending", "published-manually"},
    "held": {"pending", "endorsed", "returned", "dropped", "held"},
    "returned": {"pending", "endorsed", "dropped", "returned"},
    "posted": {"published", "endorsed"},
    "published": {"endorsed", "pending"},
    "published-manually": {"endorsed", "pending"},
    "acknowledged": {"reopened"},
    "reopened": set(),
    "dropped": {"pending"},
}
ID_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+/[0-9]{3}-[a-z-]+$")
TICKET_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
FILE_KEYS = ("body_file", "threads_file", "patch_file", "patch_comments", "review_body_update")


def is_intent_file(name: str) -> bool:
    return re.match(r"^\d{3}-(" + "|".join(TYPES) + r")\.json$", name) is not None


def path_of(iid: str) -> str:
    ticket, name = iid.split("/", 1)
    return os.path.join(outbox(), ticket, name + ".json")


def load(iid: str):
    data = read_json(path_of(iid))
    if data is None:
        raise FileNotFoundError(f"no intent {iid}")
    return data


def save(data) -> None:
    write_json(path_of(data["id"]), data)


def all_intents(ticket=None):
    root = outbox()
    found = []
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        if name.startswith("_"):
            continue
        if ticket and name != ticket:
            continue
        folder = os.path.join(root, name)
        if not os.path.isdir(folder):
            continue
        for filename in sorted(os.listdir(folder)):
            if is_intent_file(filename):
                record = read_json(os.path.join(folder, filename))
                if record is not None:
                    found.append(record)
    return found


def can_move(status: str, to: str) -> bool:
    return to in TRANSITIONS.get(status, set())


def advance(data, to: str, actor: str = "") -> None:
    current = data.get("status")
    if not can_move(current, to):
        log(f"TRANSITION? {data.get('id')} {current} → {to}" + (f" by {actor}" if actor else ""))
    data["status"] = to


def next_seq(ticket: str) -> str:
    folder = os.path.join(outbox(), ticket)
    highest = 0
    if os.path.isdir(folder):
        for filename in os.listdir(folder):
            match = re.match(r"^(\d{3})-", filename)
            if match:
                highest = max(highest, int(match.group(1)))
    if highest >= 999:
        raise CockpitError(f"{ticket}: intent sequence exhausted")
    return f"{highest + 1:03d}"


def check_ticket(ticket: str, pattern: str) -> str:
    if not TICKET_RE.match(ticket or ""):
        raise CockpitError(f"bad ticket {ticket!r}")
    if pattern and not re.match(pattern, ticket):
        raise CockpitError(f"bad ticket {ticket!r}")
    return ticket
