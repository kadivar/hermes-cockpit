# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The scheduled operations leave alone what is already right: a map record another writer filled in, a repo that names
no checkout, a pack with no perf command, a program called by name, a moment that already carries its zone."""

import datetime
import json
import os

from cockpitlib import ops
from cockpitlib.pack import load
from cockpitlib.paths import platform_dir


def _pack():
    return load(os.environ["COCKPIT_PACK"])


def test_a_moment_with_its_own_zone_is_compared_as_it_is_and_one_without_is_read_as_utc():
    start = datetime.datetime(2026, 1, 1, 12, 0, tzinfo=datetime.UTC)
    zoned = datetime.timezone(datetime.timedelta(hours=2))
    assert ops._since(datetime.datetime(2026, 1, 1, 13, 0, tzinfo=zoned), start) is False  # 11:00 UTC
    assert ops._since(datetime.datetime(2026, 1, 1, 15, 0, tzinfo=zoned), start) is True  # 13:00 UTC
    assert ops._since(datetime.datetime(2026, 1, 1, 12, 0), start) is True  # no zone: UTC, the same instant
    assert ops._since(datetime.datetime(2026, 1, 1, 11, 59), start) is False
    assert ops._since(None, start) is False


def test_a_map_record_that_holds_its_counts_changes_and_state_keeps_them(bare):
    pack = _pack()
    path = os.path.join(platform_dir(), "map.json")
    os.makedirs(platform_dir(), exist_ok=True)
    kept = {
        "counts": {"api": 3},
        "inherited": {"web": ["node-a"]},
        "changes": [{"repo": "api", "number": 4}],
        "state": {"node-a": "seen"},
    }
    json.dump(kept, open(path, "w", encoding="utf-8"))
    ops.map_build(pack)
    written = json.load(open(path, encoding="utf-8"))
    assert {name: written[name] for name in kept} == kept
    assert written["root"] == pack["name"]


def test_a_map_record_with_the_wrong_shapes_is_given_empty_ones(bare):
    pack = _pack()
    path = os.path.join(platform_dir(), "map.json")
    os.makedirs(platform_dir(), exist_ok=True)
    json.dump({"counts": [1], "inherited": "x", "changes": {}, "state": []}, open(path, "w", encoding="utf-8"))
    ops.map_build(pack)
    written = json.load(open(path, encoding="utf-8"))
    assert (written["counts"], written["inherited"], written["changes"], written["state"]) == ({}, {}, [], {})


def test_a_repo_that_names_no_checkout_gets_no_worktree(bare):
    pack = {**_pack(), "repos": {"repos": [{"name": "ghost"}]}}
    assert ops.worktree_add(pack, "TASK-2301") == []
    assert ops.worktree_add(pack, "TASK-2301", "ghost") == []


def test_a_pack_with_no_perf_command_writes_the_record_and_runs_nothing(bare):
    pack = {**_pack(), "perf": {}}
    assert ops.perf_sync(pack) == "perf"
    record = json.load(open(os.path.join(platform_dir(), "perf.json"), encoding="utf-8"))
    assert record["name"] == pack["name"] and record["pull_requests"] == [] and record["tracker"] == []


def test_a_pack_command_named_by_program_or_by_absolute_path_runs_as_written(bare, tmp_path):
    pack = _pack()
    assert ops._pack_command(pack, ["true"]) == ""
    assert ops._pack_command(pack, ["sh", "-c", "echo went wrong >&2; exit 3"]) == "went wrong"
    assert ops._pack_command(pack, ["sh", "-c", "exit 4"]) == "exit 4"
    marker = tmp_path / "ran"
    assert ops._pack_command(pack, ["touch", "{record}"], str(marker)) == "" and marker.exists()
