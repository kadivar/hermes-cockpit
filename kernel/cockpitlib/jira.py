"""Read-only tracker helper. Writes live in publish."""


def find_comment(comments, title: str):
    for comment in comments or []:
        body = comment.get("body") or ""
        if isinstance(body, dict):
            body = json_text(body)
        if title and title in body:
            return comment.get("id")
    return None


def json_text(node) -> str:
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        parts = [json_text(value) for value in node.values()]
        return " ".join(part for part in parts if part)
    if isinstance(node, list):
        return " ".join(json_text(item) for item in node)
    return ""
