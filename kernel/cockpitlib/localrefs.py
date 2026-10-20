"""Tracker bodies must not name files that exist only on this machine."""
import re

PATTERNS = (
    (re.compile(r"(?:^|[\s`(])qa/", re.M), "a qa path"),
    (re.compile(r"(?:^|[\s`(])outbox/", re.M), "an outbox path"),
    (re.compile(r"\bwt/"), "a worktree path"),
    (re.compile(r"file://"), "a file URL"),
    (re.compile(r"\blocalhost\b|\b127\.0\.0\.1\b|\[::1\]|(?:^|[\s`(])::1\b"), "a loopback host"),
    (re.compile(r"/home/|/Users/|(?:^|[\s`(])~/"), "a home path"),
)


def find_local_refs(text: str) -> list:
    if not text:
        return []
    return [reason for pattern, reason in PATTERNS if pattern.search(text)]
