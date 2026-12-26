# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs bound, `cockpit setup` and `cockpit doctor` without --pack are about each of them, and one pack
that does not load stops neither for the others."""

import json
import os

import pytest

from cockpitlib import cli, doctor, pack_stamp, paths, record_table

NAMES = ("acme", "bravo")


@pytest.fixture
def setups(two_packs, monkeypatch):
    """Setup stood in for: the packs it was asked to set up, by name."""
    done = []
    monkeypatch.setattr(cli, "do_setup", lambda data, rerender, seat: done.append((paths.asked(None), rerender, seat)))
    monkeypatch.setattr(cli, "doctor_report", lambda data, **_kw: {"findings": []})
    return done


def test_setup_is_each_packs_and_a_named_one_is_its_own(setups, capsys):
    assert cli.main(["setup", "--rerender"]) == 0
    assert setups == [("acme", True, ""), ("bravo", True, "")]
    assert "== acme" in capsys.readouterr().out
    setups.clear()
    assert cli.main(["setup", "--pack", "bravo"]) == 0
    assert setups == [("bravo", False, "")]


def test_one_seat_is_one_packs(setups, capsys):
    assert cli.main(["setup", "--rerender", "--seat", "worker-1"]) == 2
    assert "--pack" in capsys.readouterr().err and setups == []


def test_a_pack_that_does_not_load_leaves_the_others_set_up(two_packs, setups, capsys):
    with open(two_packs["acme"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("not: [a pack")
    assert cli.main(["setup"]) != 0
    assert setups == [("bravo", False, "")] and "cockpit: acme:" in capsys.readouterr().err


def _finding(message: str) -> dict:
    return {
        "id": "prompt.missing",
        "severity": doctor.E,
        "security": False,
        "subject": "",
        "message": message,
        "fix": "",
    }


def test_doctor_tells_a_shared_finding_once_and_names_the_pack_of_the_others(two_packs, monkeypatch, capsys):
    def report(pack, online=False, strict=False):
        own = paths.asked(None)
        return {
            "ok": False,
            "pack": own,
            "hermes": "1.0.8",
            "findings": [_finding("everywhere"), _finding("own")][: 1 + (own == "bravo")],
        }

    monkeypatch.setattr(doctor, "report", report)
    assert cli.main(["doctor", "--json"]) == 1
    told = json.loads(capsys.readouterr().out)
    assert [item["message"] for item in told["findings"]] == ["everywhere", "bravo: own"]
    assert told["errors"] == 2 and told["pack"] == "acme, bravo" and told["hermes"] == "1.0.8"


def test_doctor_says_a_pack_does_not_load_and_still_checks_the_other(two_packs, monkeypatch, capsys):
    passing = {"ok": True, "pack": "bravo", "hermes": "", "findings": []}
    monkeypatch.setattr(doctor, "report", lambda pack, online=False, strict=False: passing)
    with open(two_packs["acme"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("not: [a pack")
    assert cli.main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "acme: " in out and "cockpit pack check" in out


def test_an_update_is_checked_against_every_live_pack(two_packs, monkeypatch):
    from cockpitlib import self_update

    bound = self_update._bound_packs()
    assert bound == [(name, two_packs[name]["pack"]) for name in NAMES]
    checked = []
    monkeypatch.setattr(self_update, "_python", lambda root: "python")
    monkeypatch.setattr(self_update, "_export", lambda root, commit, folder: folder)
    monkeypatch.setattr(
        self_update, "_cockpit", lambda tree, python, env, *words: checked.append(env[paths.PACK_ENV]) or _passed()
    )
    monkeypatch.setattr(
        self_update, "_compare", lambda *_args: {"compared": True, "note": "n", "silent": [], "differs": ["slots"]}
    )
    found = self_update._preflight("/r", "a" * 40)
    assert checked == list(NAMES) and found["effective_changes"] == ["slots"]
    assert found["checks"] == ["pack check", "pack effective"] and [note[:6] for note in found["notes"]] == [
        "acme: ",
        "acme: ",
        "bravo:",
        "bravo:",
    ]


def _passed():
    import subprocess

    return subprocess.CompletedProcess([], 0, "", "")


def test_a_pack_file_that_is_not_yaml_stops_no_look_for_unstamped_records(two_packs):
    os.makedirs(os.path.dirname(record_table.marker()), exist_ok=True)
    with open(record_table.marker(), "w", encoding="utf-8") as handle:
        handle.write("{}")
    with open(two_packs["bravo"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("{not yaml: [\n")
    assert pack_stamp.missing() == []
