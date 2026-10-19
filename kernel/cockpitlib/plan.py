"""The one plan file per ticket."""
import os

from .paths import qa
from .timeutil import iso


def plan_path(ticket: str) -> str:
    return os.path.join(qa(), ticket, "plan.md")


def decided(ticket: str) -> bool:
    return "## Decision" in show(ticket)


def init(ticket: str, body: str, decision: str) -> str:
    """Write the plan once. A second go does not overwrite a plan that already has a decision."""
    path = plan_path(ticket)
    if decided(ticket) and not str(decision).startswith("go with changes"):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    extra = ""
    if str(decision).startswith("go with changes"):
        extra = "\n" + decision.split(":", 1)[-1].strip() + "\n"
    text = body.rstrip() + extra + f"\n\n## Decision\n{decision} ({iso()})\n"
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
