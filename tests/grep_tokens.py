#!/usr/bin/env python3
"""Fail when a denylist token appears in the product tree."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN = ("README.md", "souls", "desktop", "kernel", "dashboard", "skills", "packs", "hooks", "bin", "prompts")
SKIP_FILES = {"ui-vendor-names.txt", "forbidden-tokens.txt", "fence_markers.txt"}


def tokens(path):
    found = []
    if not os.path.isfile(path):
        return found
    for line in open(path, encoding="utf-8"):
        text = line.strip()
        if text and not text.startswith("#"):
            found.append(text)
    return found


def files():
    for name in SCAN:
        path = os.path.join(ROOT, name)
        if os.path.isfile(path):
            yield path
            continue
        for dirpath, _dirs, filenames in os.walk(path):
            for filename in filenames:
                if filename in SKIP_FILES:
                    continue
                yield os.path.join(dirpath, filename)


def main() -> int:
    problems = []
    for label in ("forbidden-tokens.txt", "ui-vendor-names.txt"):
        words = tokens(os.path.join(ROOT, "tests", label))
        if label == "ui-vendor-names.txt" and not words:
            problems.append("ui-vendor-names.txt is empty")
        for path in files():
            try:
                text = open(path, encoding="utf-8").read()
            except UnicodeError:
                continue
            for word in words:
                if word in text:
                    problems.append(f"{label}: {word} in {os.path.relpath(path, ROOT)}")
    if problems:
        print("\n".join(problems))
        return 1
    print("tokens ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
