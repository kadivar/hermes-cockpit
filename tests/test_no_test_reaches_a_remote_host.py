# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Some tests run cockpit's own jobs, and those look for an update in the checkout the tests run from. Its origin is a
real forge: each run asked it, and with a login on a hardware key it asked the developer for a touch."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize("remote", ["git@forge.example.test:a/b.git", "https://forge.example.test/a/b.git"])
@pytest.mark.parametrize("started_by", ["the test", "a program the test starts"])
def test_git_asks_no_remote_host(remote, started_by):
    asked = ["git", "ls-remote", remote]
    if started_by != "the test":
        asked = [sys.executable, "-c", f"import subprocess, sys; sys.exit(subprocess.run({asked!r}).returncode)"]
    done = subprocess.run(asked, capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode != 0 and "not allowed" in done.stderr


def test_a_test_that_undoes_its_patches_still_asks_none(monkeypatch):
    monkeypatch.undo()
    done = subprocess.run(
        ["git", "ls-remote", "git@forge.example.test:a/b.git"], capture_output=True, text=True, check=False
    )
    assert "not allowed" in done.stderr
