# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A command says what it did in the shape the caller asked for, and says why it refused instead of saying nothing.

`--json` prints one document and no prose, an amend that cannot be taken prints why, a slot release by a lane is
refused aloud, the digest prints nothing it did not record, and pace prints one line per window.
"""

import json
import os
import subprocess
import time

import pytest
import yaml

from cockpitlib import cli, intents, scaffold
from tests.support.both_packs import PACKS

HOST = r"app\.example\.test"


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A Hermes home that names a provider, a workspace folder with one repo in it, and nothing bound."""
    home = tmp_path / "h"
    home.mkdir()
    (home / "config.yaml").write_text("model:\n  provider: alpha\n  default: big-1\n", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_HERMES_HOME", str(home))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    monkeypatch.setattr(scaffold, "CODING_TOOLS", ("no-such-coding-tool",))
    for name in ("COCKPIT_WORKSPACE", "COCKPIT_PACK", "COCKPIT_ROOT"):
        monkeypatch.delenv(name, raising=False)
    workspace = tmp_path / "w" / "ws"
    (workspace / "api").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(workspace / "api")], check=True)
    return workspace


def test_init_as_json_without_write_prints_one_document_and_no_prose(machine, capsys):
    assert cli.main(["init", str(machine), "--production-host", HOST, "--json"]) == 0
    printed = capsys.readouterr()
    document = json.loads(printed.out)
    assert document["written"] is False and document["production"] == [HOST]
    assert "nothing was written" not in printed.out and not (machine / "cockpit-pack").exists()


def test_init_as_json_with_write_prints_one_document_and_no_next_step_prose(machine, capsys):
    assert cli.main(["init", str(machine), "--production-host", HOST, "--json", "--write"]) == 0
    printed = capsys.readouterr()
    assert json.loads(printed.out)["written"] is True
    assert "next: cockpit setup" not in printed.out and (machine / "cockpit-pack" / "pack.yaml").is_file()


def test_an_amend_that_would_pair_a_stage_prints_why_it_is_not_taken_and_changes_nothing(bare, capsys):
    stage = {
        "id": "TASK-1001/002-open-pr",
        "ticket": "TASK-1001",
        "type": "open-pr",
        "status": "pending",
        "payload": {"waits_for": "TASK-1001/001-push-branch"},
    }
    intents.save(stage)
    before = intents.load(stage["id"])
    assert cli.main(["outbox", "amend", stage["id"], "--after", "TASK-1001/003-push-branch"]) == 1
    printed = capsys.readouterr().out
    assert "is a stage: it waits for TASK-1001/001-push-branch" in printed
    assert "amend with --waits-for '' --after TASK-1001/003-push-branch" in printed
    assert intents.load(stage["id"]) == before


def test_a_lane_that_releases_a_slot_is_told_it_is_the_humans_act(bare, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_LANE", "worker")
    assert cli.main(["slot", "release", "1"]) == 1
    assert capsys.readouterr().out.strip() == "slot release is the human's"


def test_a_human_that_releases_a_free_slot_is_told_it_is_free(bare, monkeypatch, capsys):
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    assert cli.main(["slot", "release", "1"]) == 0
    assert capsys.readouterr().out.strip() == "slot 1 is free"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_digest_with_no_recorded_digest_prints_nothing_of_its_own(bare, pack_file, monkeypatch, capsys):
    """When the morning digest records no file the command prints no digest and returns what the run returned."""
    from cockpitlib import ops
    from cockpitlib.paths import platform_dir

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setattr(ops, "morning_digest", lambda pack: "nothing recorded")
    path = os.path.join(platform_dir(), "digest.md")
    if os.path.exists(path):
        os.remove(path)
    assert cli.cmd_digest([]) == 0
    assert capsys.readouterr().out == "nothing recorded\n"


@pytest.fixture
def sub_pack(request, env, monkeypatch):
    """A copy of the fixture pack with every seat on the subscription provider."""
    import shutil

    dest = env["root"] / "packs" / os.path.basename(os.path.dirname(request.param))
    shutil.copytree(os.path.dirname(request.param), dest)
    data = yaml.safe_load(open(dest / "pack.yaml", encoding="utf-8"))
    for entry in data["providers"].values():
        if isinstance(entry, dict) and entry.get("hermes_provider"):
            entry["hermes_provider"] = "claude-subscription-directsdk-experimental"
    open(dest / "pack.yaml", "w", encoding="utf-8").write(yaml.safe_dump(data))
    monkeypatch.setenv("COCKPIT_PACK", str(dest / "pack.yaml"))
    return str(dest / "pack.yaml")


@pytest.mark.parametrize("sub_pack", PACKS, indirect=True)
def test_pace_without_json_prints_one_line_per_window_and_no_error_line(sub_pack, monkeypatch, capsys):
    from cockpitlib import plan_windows

    sub = "claude-subscription-directsdk-experimental"
    unreadable = {sub: {"unavailable": "the coding tool skips the usage fetch with nonessential traffic off"}}
    with open(os.path.join(os.environ["COCKPIT_ROOT"], "fake-usage.json"), "w", encoding="utf-8") as handle:
        json.dump(unreadable, handle)
    now = time.time()

    def fixed(fetch=None):
        from datetime import UTC, datetime

        def stamp(offset):
            return datetime.fromtimestamp(now + offset, UTC).isoformat()

        return {
            "windows": [
                {"label": "Current session", "used_percent": 21, "resets_at": stamp(2 * 3600), "scope": "account"},
                {"label": "Current week", "used_percent": 16, "resets_at": stamp(4 * 86400), "scope": "account"},
            ],
            "error": "",
        }

    monkeypatch.setattr(plan_windows, "read", fixed)
    assert cli.main(["pace", "--fresh"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines] == ["Current session", "Current week"]
    assert lines[0].startswith("Current session: 21% used, ideal ") and "% at reset, " in lines[0]
    assert not any(line.startswith("pace:") for line in lines)
