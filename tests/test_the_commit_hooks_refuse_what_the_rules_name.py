# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hooks in a real checkout: git itself runs them, so the rules hold for every commit and not only for the script."""

import os

from tests.support.git_rules import checkout, git

GOOD = "An empty day still gives a standup note."


def _commit(root, message, name="notes.txt", text="a line\n"):
    with open(os.path.join(root, name), "w", encoding="utf-8") as out:
        out.write(text)
    git(root, "add", name)
    return git(root, "commit", "-q", "-m", message)


def test_a_commit_with_a_sentence_subject_on_a_branch_goes_through(tmp_path):
    done = _commit(checkout(tmp_path), GOOD)
    assert done.returncode == 0, done.stderr


def test_a_subject_that_is_no_sentence_is_refused_with_the_rule_named(tmp_path):
    root = checkout(tmp_path)
    done = _commit(root, "fix: stuff")
    assert done.returncode != 0
    assert "commit-msg refused" in done.stderr and "full stop" in done.stderr
    assert git(root, "log", "--format=%s").stdout.strip() == "Start the checkout."


def test_a_commit_on_the_default_branch_is_refused(tmp_path):
    done = _commit(checkout(tmp_path, branch="master"), GOOD)
    assert done.returncode != 0 and "takes no direct commit" in done.stderr


def test_trailing_whitespace_is_refused_before_the_commit(tmp_path):
    done = _commit(checkout(tmp_path), GOOD, text="a line \n")
    assert done.returncode != 0 and "git diff --check" in done.stderr


def test_a_staged_python_file_that_ruff_would_reformat_is_refused(tmp_path):
    done = _commit(checkout(tmp_path), GOOD, name="tool.py", text="# x\nx = {  'a':1 }\n")
    assert done.returncode != 0 and "ruff" in done.stderr


def test_a_new_source_file_without_its_header_is_refused(tmp_path):
    done = _commit(checkout(tmp_path), GOOD, name="tool.py", text="x = 1\n")
    assert done.returncode != 0 and "headers" in done.stderr


def test_a_private_name_in_the_message_is_refused_and_its_text_is_not_printed(tmp_path):
    root = checkout(tmp_path)
    names = tmp_path / "names.txt"
    names.write_text("zzprivate\n", encoding="utf-8")
    git(root, "config", "cockpit.extraTokens", str(names))
    done = _commit(root, "The zzprivate pack loads.")
    assert done.returncode != 0 and "private name 1" in done.stderr
    assert "zzprivate" not in done.stderr.replace(str(names), "")


def test_a_list_of_private_names_that_is_not_a_file_stops_the_hook_instead_of_passing(tmp_path):
    root = checkout(tmp_path)
    git(root, "config", "cockpit.extraTokens", str(tmp_path / "missing.txt"))
    done = _commit(root, GOOD)
    assert done.returncode != 0 and "does not run blind" in done.stderr


def test_a_commit_in_the_middle_of_a_merge_is_left_to_the_push_check(tmp_path):
    root = checkout(tmp_path)
    head = git(root, "rev-parse", "HEAD").stdout.strip()
    with open(os.path.join(root, ".git", "MERGE_HEAD"), "w", encoding="utf-8") as out:
        out.write(head + "\n")
    done = _commit(root, "not a sentence")
    assert "refused" not in done.stderr
