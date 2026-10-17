"""What one pr-patch-apply intent does with each judged thread."""


def actions(rows) -> list:
    planned = []
    for row in rows or []:
        kind = row.get("type")
        if kind in ("Code", "GitHub housekeeping"):
            planned.append({"id": row.get("thread"), "react": True, "resolve": True, "reply": False, "leave_open": False})
            continue
        if kind == "Deferred":
            planned.append({"id": row.get("thread"), "react": False, "resolve": False, "reply": True, "leave_open": True, "body": row.get("reply") or ""})
            continue
        planned.append({"id": row.get("thread"), "react": False, "resolve": False, "reply": False, "leave_open": True})
    return planned


def leave_open(row, newer_comment: bool) -> bool:
    """A thread that gained a comment after the plan stays open."""
    if newer_comment:
        return True
    return row.get("type") == "Deferred"
