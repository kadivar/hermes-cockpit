"""The one plan file per ticket."""
import os

from .paths import qa
from .timeutil import iso


def plan_path(ticket: str) -> str:
    return os.path.join(qa(), ticket, "plan.md")


def decided(ticket: str) -> bool:
    return "## Decision" in show(ticket)


def init(ticket: str, body: str, decision: str) -> str:
    """Write the plan once. A later go keeps it. A go with changes is applied to that text."""
    path = plan_path(ticket)
    changes = str(decision).startswith("go with changes")
    if decided(ticket) and not changes:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    base = (body or "").rstrip()
    if changes and os.path.isfile(path):
        current = open(path, encoding="utf-8").read()
        if current.startswith("## Decision"):
            current = ""
        elif "\n## Decision" in current:
            current = current.split("\n## Decision", 1)[0]
        base = current.rstrip() or base
    extra = ""
    if changes:
        extra = "\n" + decision.split(":", 1)[-1].strip() + "\n"
    text = (base + extra).rstrip() + f"\n\n## Decision\n{decision} ({iso()})\n"
    open(path, "w", encoding="utf-8").write(text)
    return path


def require_decision(ticket: str) -> None:
    from .errors import CockpitError
    if not decided(ticket):
        raise CockpitError("plan has no decision")


def require_section(ticket: str, section: str) -> None:
    from .errors import CockpitError
    if section not in sections(ticket):
        raise CockpitError(f"missing section {section}")


def append(ticket: str, section: str, body: str) -> str:
    path = plan_path(ticket)
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(f"# Plan {ticket}\n")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"\n## {section}\n\n{body.rstrip()}\n")
    return path


def show(ticket: str) -> str:
    path = plan_path(ticket)
    if not os.path.isfile(path):
        return ""
    return open(path, encoding="utf-8").read()


def sections(ticket: str) -> list:
    return [line[3:].strip() for line in show(ticket).splitlines() if line.startswith("## ")]
