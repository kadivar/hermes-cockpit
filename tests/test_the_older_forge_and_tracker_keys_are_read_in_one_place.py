# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""github_org, jira_url and jira_project are read through pack.forge_org, pack.tracker_url and pack.tracker_project
only: a reader that subscripts the pack for one of them misses a pack that spells it forge.org, tracker.url or
tracker.project in a hand-built pack, and is one more place to change when the spelling written to disk does."""

import ast
import glob
import os

import pytest

from cockpitlib import pack as packs
from tests.guards.pack_default_scan import _functions, _own

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TREES = (os.path.join(ROOT, "kernel", "cockpitlib"), os.path.join(ROOT, "dashboard", "cockpit"))
OLDER = tuple(old for old, _, _ in packs.SPELLINGS)
# The accessors themselves, the migration draft, whose `discovery` is what was found on a machine and no pack, and the
# demonstration, which takes the older key out of the pack.yaml text `cockpit init` wrote (a file's lines, no loaded pack).
ALLOWED = {
    ("kernel/cockpitlib/pack.py", "forge_org"),
    ("kernel/cockpitlib/pack.py", "tracker_url"),
    ("kernel/cockpitlib/pack.py", "tracker_project"),
    ("kernel/cockpitlib/migrate.py", "draft"),
    ("kernel/cockpitlib/demo.py", "Demo._local"),
}
READS = ("get", "setdefault", "pop")


def _reads(file: str, text: str) -> list:
    """(file, function, line, key) of every subscript and .get/.setdefault/.pop that names one of the older keys."""
    found = []
    for name, node in _functions(ast.parse(text)):
        for item in _own(node):
            key = None
            if isinstance(item, ast.Subscript) and isinstance(item.slice, ast.Constant):
                key = item.slice.value
            elif (
                isinstance(item, ast.Call)
                and isinstance(item.func, ast.Attribute)
                and item.func.attr in READS
                and item.args
                and isinstance(item.args[0], ast.Constant)
            ):
                key = item.args[0].value
            if isinstance(key, str) and key in OLDER:
                found.append((file, name, item.lineno, key))
    return found


def test_no_kernel_or_dashboard_code_reads_an_older_key_outside_the_accessors():
    found = []
    for tree in TREES:
        for path in sorted(glob.glob(os.path.join(tree, "**", "*.py"), recursive=True)):
            found.extend(_reads(os.path.relpath(path, ROOT), open(path, encoding="utf-8").read()))
    outside = [
        f"{file}:{line} {function} reads {key}"
        for file, function, line, key in found
        if (file, function) not in ALLOWED
    ]
    assert outside == [], "read it through pack.forge_org, pack.tracker_url or pack.tracker_project"
    assert {(file, function) for file, function, _, _ in found} == ALLOWED  # an allowance nothing uses is taken out


def test_the_scan_sees_a_subscript_a_get_and_a_read_inside_a_formatted_text():
    sample = """
def reader(pack, other):
    first = pack["github_org"]
    second = (pack or {}).get("jira_url") or ""
    third = f"{pack.get('jira_project') or 'BATCH'}-X"
    return first, second, third, pack["board"], other.get("name"), {"github_org": 1}, pack.pop("jira_url", None)
"""
    assert [(function, key) for _, function, _, key in sorted(_reads("sample.py", sample), key=lambda row: row[2])] == [
        ("reader", "github_org"),
        ("reader", "jira_url"),
        ("reader", "jira_project"),
        ("reader", "jira_url"),
    ]


@pytest.mark.parametrize("old,block,field", packs.SPELLINGS)
def test_an_accessor_answers_from_either_spelling_of_a_hand_built_pack(old, block, field):
    read = {"github_org": packs.forge_org, "jira_url": packs.tracker_url, "jira_project": packs.tracker_project}[old]
    assert read({old: "one"}) == "one" and read({block: {field: "two"}}) == "two"
    assert (
        read({old: "one", block: {field: "two"}}) == "one"
    )  # given twice: the top-level one, as these readers always read
    assert read({}) == "" and read(None) == "" and read({block: None}) == ""


def test_a_batch_is_named_under_the_tracker_project_and_under_BATCH_without_one():
    assert (
        packs.batch_project({"jira_project": "TASK"}) == "TASK"
        and packs.batch_project({"tracker": {"project": "TASK"}}) == "TASK"
    )
    assert packs.batch_project({"jira_project": ""}) == "BATCH" and packs.batch_project(None) == "BATCH"
