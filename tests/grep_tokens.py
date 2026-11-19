#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fail when a denylist token appears in the product tree."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN = ("README.md", "docs", "SECURITY.md", "SUPPORT.md", "CHANGELOG.md", "CODE_OF_CONDUCT.md", "AGENTS.md", ".agents",
        "CONTRIBUTING.md", "CLA.md", "evals", ".github", "starter", "souls", "desktop", "kernel", "dashboard", "skills", "packs",
        "hooks", "bin", "prompts", "hermes_side")
SKIP_FILES = {"ui-vendor-names.txt", "forbidden-tokens.txt", "fence_markers.txt"}
# Where the fixture packs' names are expected: the packs themselves and the test data that uses them.
FIXTURE_HOMES = ("packs", "desktop/test", "desktop/node_modules")


def tokens(path):
    found = []
    if not os.path.isfile(path):
        return found
    for line in open(path, encoding="utf-8"):
        text = line.strip()
        if text and not text.startswith("#"):
            found.append(text)
    return found


def files(skip=(), also=()):
    for name in SCAN + tuple(also):
        if name in skip:
            continue
        path = os.path.join(ROOT, name)
        if os.path.isfile(path):
            yield path
            continue
        for dirpath, dirs, filenames in os.walk(path):
            dirs[:] = [folder for folder in dirs if os.path.relpath(os.path.join(dirpath, folder), ROOT) not in skip]
            for filename in filenames:
                if filename in SKIP_FILES:
                    continue
                yield os.path.join(dirpath, filename)


def lists():
    """Adopter names stay out of everything but the fixture packs. Vendor names stay out of everything.

    COCKPIT_EXTRA_TOKENS names a local, uncommitted file of real adopter names, checked like the fixture names.
    """
    found = [
        ("forbidden-tokens.txt", os.path.join(ROOT, "tests", "forbidden-tokens.txt"), FIXTURE_HOMES, ()),
        ("ui-vendor-names.txt", os.path.join(ROOT, "tests", "ui-vendor-names.txt"), (), ()),
    ]
    extra = os.environ.get("COCKPIT_EXTRA_TOKENS")
    if extra:
        # Real adopter names do not belong in the tests either.
        found.append((os.path.basename(extra), extra, ("desktop/node_modules",), ("tests",)))
    return found


def main() -> int:
    problems = []
    for label, list_path, skip, also in lists():
        words = tokens(list_path)
        if not words:
            problems.append(f"{label} is empty")
        for path in files(skip, also):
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
