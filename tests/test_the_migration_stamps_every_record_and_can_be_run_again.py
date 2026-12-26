# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit migrate packs` counts before it writes, keeps what it changes, keeps each file's own form and time, and
only then lets a second pack join."""

import json
import os
import subprocess

import pytest
import yaml

from cockpitlib import pack_stamp, paths, record_table, self_update
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError

# One record of several stamped types, each in a form cockpit or a plugin writes, and a map that is never stamped.
RECORDS = {
    "outbox/ABC-1/001-infra-note.json": json.dumps(
        {"id": "ABC-1/001-infra-note", "status": "published", "ticket": "ABC-1", "type": "infra-note"}, indent=2
    )
    + "\n",
    "qa/ABC-1/halt.json": '{"note": "one"}',
    "qa/ABC-1/pr/api-7.json": '{"ticket":"ABC-1","repo":"api","number":7}',
    "watch/pr-watch.json": '{\n "ok": true,\n "at": "2026-01-01T00:00:00Z",\n "title": "caf\u00e9"\n}',
    "watch/tracker-titles.json": '{"ABC-1": "a title"}',
}
MAP = "watch/tracker-titles.json"


@pytest.fixture
def old(env, monkeypatch):
    """One pack, bound in the one-pack form, with records written before any carried a pack."""
    pack = os.environ["COCKPIT_PACK"]
    binding = {"workspace": str(env["workspace"]), "pack": pack, "root": str(env["root"])}
    for variable in paths.OVERRIDES:
        monkeypatch.delenv(variable, raising=False)
    os.makedirs(paths.hermes_home(), exist_ok=True)
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        yaml.safe_dump(binding, handle)
    base = paths.records()
    for relative, text in RECORDS.items():
        path = os.path.join(base, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    return base


def _text(base: str, relative: str) -> str:
    with open(os.path.join(base, relative), encoding="utf-8") as handle:
        return handle.read()


def test_without_write_it_counts_by_type_and_changes_nothing(old, capsys):
    assert main(["migrate", "packs"]) == 0
    said = capsys.readouterr().out
    report = json.loads(said[: said.rindex("}") + 1])
    assert report["unstamped"] == {"acme": {"intent": 1, "halt": 1, "pr": 1, "watcher": 1}} and report["total"] == 4
    assert not paths.configured() and not os.path.isfile(record_table.marker())
    assert {relative: _text(old, relative) for relative in RECORDS} == RECORDS


def test_a_write_stamps_each_record_in_its_own_form_and_time_and_keeps_the_old_one(old, capsys):
    assert main(["migrate", "packs", "--write"]) == 0, capsys.readouterr().err
    done = json.loads(capsys.readouterr().out)
    for relative, before in RECORDS.items():
        after = _text(old, relative)
        if relative == MAP:
            assert after == before
            continue
        assert json.loads(after) == {**json.loads(before), "pack": "acme"}
        assert after.endswith("\n") == before.endswith("\n") and ('":"' in after) == ('":"' in before)
        assert os.stat(os.path.join(old, relative)).st_mtime_ns == 1_700_000_000_000_000_000
        assert _text(os.path.join(done["backup"], "acme"), relative) == before
    assert "caf\u00e9" in _text(old, "watch/pr-watch.json")
    assert list(paths.configured()) == ["acme"] and os.path.isfile(record_table.marker())
    assert _text(done["backup"], "cockpit.yaml").startswith("pack:")
    assert pack_stamp.report()["total"] == 0 and pack_stamp.apply()["stamped"] == {"acme": 0}


def test_an_interrupted_run_is_finished_by_running_it_again(old, monkeypatch):
    real, seen = pack_stamp._stamp, []

    def stops_after_one(name, kind, path):
        if seen:
            raise OSError("no space left on device")
        seen.append(path)
        real(name, kind, path)

    monkeypatch.setattr(pack_stamp, "_stamp", stops_after_one)
    with pytest.raises(OSError):
        pack_stamp.apply()
    assert not os.path.isfile(record_table.marker())
    for relative, before in RECORDS.items():
        assert json.loads(_text(old, relative)).keys() >= json.loads(before).keys()
    monkeypatch.setattr(pack_stamp, "_stamp", real)
    assert pack_stamp.apply()["stamped"] == {"acme": 3}
    assert pack_stamp.report()["total"] == 0


@pytest.mark.parametrize("why", ["gateway", "seat"])
def test_nothing_is_written_while_a_lane_could_write_without_its_pack(old, why):
    home = paths.hermes_home()
    if why == "gateway":
        with open(os.path.join(home, "gateway.pid"), "w", encoding="utf-8") as handle:
            json.dump({"pid": os.getpid()}, handle)
    else:
        os.makedirs(os.path.join(home, "profiles", "worker-1"))
        with open(os.path.join(home, "profiles", "worker-1", ".env"), "w", encoding="utf-8") as handle:
            handle.write("COCKPIT_LANE=worker-1\n")
    with pytest.raises(CockpitError, match="gateway is running" if why == "gateway" else "run cockpit setup first"):
        pack_stamp.apply()
    assert {relative: _text(old, relative) for relative in RECORDS} == RECORDS


def test_a_lane_does_not_run_the_migration(old, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    assert main(["migrate", "packs", "--write"]) != 0
    assert "stay with the human" in capsys.readouterr().err


def test_doctor_reports_a_record_written_without_its_pack_after_the_migration(old):
    pack_stamp.apply()
    assert pack_stamp.missing() == []
    path = os.path.join(old, "qa", "ABC-2", "halt.json")
    os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"note": "from an older writer"}')
    assert pack_stamp.missing() == [path]


def test_an_older_cockpit_gets_the_one_pack_binding_back(old, tmp_path):
    pack_stamp.apply()
    older = tmp_path / "older"
    older.mkdir()
    for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "an older cockpit"]):
        who = ("-c", "user.name=Dev", "-c", "user.email=dev@example.test")  # a test machine has no identity
        subprocess.run(["git", "-C", str(older), *who, *args], check=True)
    was = self_update._older_binding(str(older), "HEAD")
    assert was.startswith("default: acme")
    with open(paths.binding_file(), encoding="utf-8") as handle:
        assert set(yaml.safe_load(handle)) == {"workspace", "pack", "root"}


def test_an_older_cockpit_is_refused_while_two_packs_are_bound(two_packs):
    with pytest.raises(CockpitError, match="unbind the others"):
        pack_stamp.flat_binding()
