# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Load scripts/git-rules, the file the hooks call, and build a small checkout that has the hooks installed."""

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COPIED = (
    ".githooks",
    "scripts/git-rules",
    "scripts/headers",
    "tests/guards/grep_tokens.py",
    "tests/guards/forbidden-tokens.txt",
    "tests/guards/ui-vendor-names.txt",
    "tests/guards/process-words.txt",
)


def load():
    loader = importlib.machinery.SourceFileLoader("cockpit_git_rules", os.path.join(ROOT, "scripts", "git-rules"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def git(root, *argv, env=None, stdin=None):
    """git in a throwaway checkout: never the machine's own configuration, so a signing key is never asked for."""
    quiet = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        ["git", "-c", "user.name=Dev", "-c", "user.email=dev@example.test", "-c", "commit.gpgsign=false", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        input=stdin,
        env={
            **os.environ,
            **quiet,
            "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"],
            **(env or {}),
        },
    )


def checkout(tmp_path, branch="topic", check="exit 0"):
    """A checkout with the hooks installed and one commit, whose scripts/check is a stand-in that says `check`."""
    root = str(tmp_path / "work")
    os.makedirs(root)
    for name in COPIED:
        target = os.path.join(root, name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        source = os.path.join(ROOT, name)
        shutil.copytree(source, target) if os.path.isdir(source) else shutil.copy2(source, target)
    with open(os.path.join(root, "tests", "guards", "token-allow.txt"), "w", encoding="utf-8"):
        pass
    with open(os.path.join(root, "scripts", "check"), "w", encoding="utf-8") as out:
        out.write(f"#!/bin/sh\n{check}\n")
    os.chmod(os.path.join(root, "scripts", "check"), 0o755)
    git(root, "init", "-q", "-b", branch)
    git(root, "add", "-A")
    git(root, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "Start the checkout.")
    git(root, "config", "core.hooksPath", ".githooks")
    return root
