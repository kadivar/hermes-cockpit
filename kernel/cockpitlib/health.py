"""Watcher health records and the Inbox sentence for a failure."""
import json
import os

TRANSIENT = ("timeout", "timed out", "429", "502", "503", "504", "unreachable")


def reason(record) -> str:
    if not record:
        return "no successful run yet"
    if record.get("ok"):
        return ""
    text = (record.get("output") or "").lower()
    if "timeout" in text or "timed out" in text:
        return "the run timed out"
    if "401" in text or "403" in text or "token" in text:
        return "the forge rejected the token"
    if any(code in text for code in ("429", "502", "503", "504")):
        return "the forge returned an error"
    if record.get("trace"):
        return "the watcher crashed"
    return record.get("summary") or "the watcher failed"


def transient(output: str) -> bool:
    text = (output or "").lower()
    return any(token in text for token in TRANSIENT)


def should_retry(output: str, attempt: int) -> bool:
    return attempt < 1 and transient(output)


def load(folder: str, name: str):
    path = os.path.join(folder, f"{name}.json")
    if not os.path.isfile(path):
        return None
    return json.load(open(path, encoding="utf-8"))


def save(folder: str, name: str, record) -> None:
    os.makedirs(folder, exist_ok=True)
    json.dump(record, open(os.path.join(folder, f"{name}.json"), "w", encoding="utf-8"))
