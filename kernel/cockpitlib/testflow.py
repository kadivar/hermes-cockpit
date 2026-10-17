"""When a test run is finished enough to leave the machine."""
import os
import re

PASS = re.compile(r"✅")
FAIL = re.compile(r"❌")


def row_state(cell: str) -> str:
    text = cell or ""
    if PASS.search(text):
        return "pass"
    if FAIL.search(text):
        return "fail"
    if "Not run" in text or "Blocked" in text or text.strip() == "":
        return "open"
    return "open"  # a result that is neither pass, fail, nor an open marker


def unfinished(rows) -> list:
    """rows are dicts with keys n, result, evidence."""
    open_rows = []
    for row in rows:
        state = row_state(row.get("result") or "")
        if state == "open":
            open_rows.append(f"{row.get('n')}·open")
            continue
        evidence = row.get("evidence") or ""
        if "evidences/" not in evidence or not evidence.endswith(".png"):
            open_rows.append(f"{row.get('n')}·screenshot")
    return open_rows


def screenshot_exists(workspace: str, evidence: str) -> bool:
    if "evidences/" not in (evidence or ""):
        return False
    relative = evidence.split("qa/", 1)[-1]
    return os.path.isfile(os.path.join(workspace, "hermes", "qa", relative)) if evidence.startswith("qa/") else True


def banner(rows) -> str:
    if unfinished(rows):
        return "In progress"
    if any(row_state(row.get("result") or "") == "fail" for row in rows):
        return "Tested and Not Ok"
    return "Tested and Ok"
