# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two packs both have a `worker-1`, so the seats get their pack's name when a second pack is added: all of them, with
the files they had kept, or none. A step that fails leaves every seat under its old name, and nothing is renamed while a
card is open or a seat is in use."""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest
import yaml

from cockpitlib import paths, record_table, seat_names, seat_rename, setup
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from cockpitlib.kanban import place_card
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load
from cockpitlib.store import write_json
from tests.support.two_packs import bind

SEATS = [("intake", "intake"), ("worker", "worker-1"), ("worker", "worker-2")]
# Every other word goes on to the Hermes the run already has.
HERMES = """#!/bin/sh
[ "$1 $2" = "profile rename" ] || exec "@OTHER@" "$@"
[ -e "$HERMES_HOME/fail-$3" ] && { echo "no such luck" >&2; exit 1; }
mv "$HERMES_HOME/profiles/$3" "$HERMES_HOME/profiles/$4"
"""


@pytest.fixture
def seats(env, tmp_path, monkeypatch):
    """One bound pack with three seats rendered, and a `hermes` that renames a profile as Hermes does."""
    folder = tmp_path / "hermes-bin"
    folder.mkdir()
    other = shutil.which("hermes") or "false"
    (folder / "hermes").write_text(HERMES.replace("@OTHER@", other), encoding="utf-8")
    (folder / "hermes").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    pack = load(paths.pack_path())
    pack.setdefault("lanes", {})["browser_session"] = True  # the seat's .env names a folder of the profile
    for kind, lane in SEATS:
        setup._profile(pack, lane, kind)
        setup._seat_plugin(lane, pack, kind)
    os.makedirs(os.path.join(paths.hermes_home(), "profiles", "my_helper"))
    return pack


def _names() -> list:
    return sorted(os.listdir(os.path.join(paths.hermes_home(), "profiles")))


def _files() -> dict:
    found = {}
    for name in _names():
        for part in setup.SEAT_FILES:
            path = os.path.join(paths.hermes_home(), "profiles", name, part)
            if os.path.isfile(path):
                with open(path, "rb") as handle:
                    found[name, part] = handle.read()
    return found


BEFORE = ["intake", "my_helper", "worker-1", "worker-2"]
AFTER = ["intake_acme", "my_helper", "worker-1_acme", "worker-2_acme"]


def _paths_of(old: str) -> list:
    """The files that still name the profile folder a seat had."""
    folder = os.path.join(paths.hermes_home(), "profiles", old)
    return [key for key, data in _files().items() if f"{folder}{os.sep}".encode() in data]


def test_no_file_of_a_renamed_seat_names_its_old_folder_and_back_is_byte_for_byte(seats):
    jobs = os.path.join(profile_dir("worker-1"), "cron", "jobs.json")
    os.makedirs(os.path.dirname(jobs))
    with open(jobs, "w", encoding="utf-8") as out:
        json.dump({"jobs": [{"script": os.path.join(profile_dir("worker-1"), "scripts", "x.sh")}]}, out)
    env_file = os.path.join(profile_dir("worker-1"), ".env")
    with open(env_file, encoding="utf-8") as handle:
        assert "BH_HOME=" + profile_dir("worker-1") in handle.read()
    before = _files()
    seat_rename.run(seats, True)
    assert not [hit for old in ("intake", "worker-1", "worker-2") for hit in _paths_of(old)]
    with open(os.path.join(profile_dir("worker-1"), "cron", "jobs.json"), encoding="utf-8") as handle:
        assert "worker-1_acme" in handle.read()
    seat_rename.run(seats, False)
    assert _files() == before


def test_an_interrupt_leaves_no_seat_half_renamed(seats, monkeypatch):
    before = _files()

    def interrupted(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(setup, "_profile", interrupted)
    with pytest.raises(KeyboardInterrupt):
        seat_rename.run(seats, True)
    assert _names() == BEFORE and _files() == before and not seat_names.suffixed()


def test_a_seat_that_cannot_go_back_is_named_and_the_others_still_go(seats):
    for broken in ("worker-2", "worker-1_acme"):
        open(os.path.join(paths.hermes_home(), f"fail-{broken}"), "w", encoding="utf-8").close()
    with pytest.raises(CockpitError, match="not everything could be put back: worker-1:") as refused:
        seat_rename.run(seats, True)
    assert "files as they were are in" in str(refused.value)
    assert _names() == ["intake", "my_helper", "worker-1_acme", "worker-2"] and not seat_names.suffixed()


def test_the_seats_get_the_packs_name_and_lose_it_again(seats, capsys):
    before = _files()
    assert main(["migrate", "seats"]) == 0 and "rename worker-1 to worker-1_acme" in capsys.readouterr().out
    assert _names() == BEFORE and not seat_names.suffixed()
    assert main(["migrate", "seats", "--write"]) == 0, capsys.readouterr().err
    assert _names() == AFTER and profile_dir("worker-1").endswith("worker-1_acme")
    stamps = os.listdir(os.path.join(paths.hermes_home(), "backups", "profiles"))
    assert len(stamps) == 1
    assert main(["migrate", "seats", "--write"]) == 0 and "named that way already" in capsys.readouterr().out
    assert main(["migrate", "seats", "--back", "--write"]) == 0, capsys.readouterr().err
    assert _names() == BEFORE and not seat_names.suffixed()
    assert set(_files()) == set(before)


@pytest.mark.parametrize("broken", ["intake", "worker-1", "worker-2"])
def test_a_rename_that_fails_leaves_every_seat_as_it_was(seats, broken):
    before = _files()
    open(os.path.join(paths.hermes_home(), f"fail-{broken}"), "w", encoding="utf-8").close()
    with pytest.raises(CockpitError, match="each is back under its old name.*no such luck"):
        seat_rename.run(seats, True)
    assert _names() == BEFORE and _files() == before and not seat_names.suffixed()


@pytest.mark.parametrize("step", ["_profile", "_seat_plugin"])
def test_a_render_that_fails_leaves_every_seat_as_it_was(seats, monkeypatch, step):
    before = _files()
    real, calls = getattr(setup, step), []

    def fails_on_the_second(*args):
        calls.append(args)
        real(*args)
        if len(calls) == 2:
            with open(os.path.join(profile_dir(args[0] if step == "_seat_plugin" else args[1]), "SOUL.md"), "w") as out:
                out.write("half written")
            raise OSError("disk full")

    monkeypatch.setattr(setup, step, fails_on_the_second)
    with pytest.raises(CockpitError, match="each is back under its old name: disk full"):
        seat_rename.run(seats, True)
    assert _names() == BEFORE and _files() == before and not seat_names.suffixed()


def test_nothing_is_renamed_while_a_card_is_open(seats):
    place_card(seats["board"], "ABC-1 build", "worker-1", "ready")
    with pytest.raises(CockpitError, match="1 open card"):
        seat_rename.run(seats, True)
    assert _names() == BEFORE


def test_nothing_is_renamed_while_the_gateway_runs_or_a_name_is_taken(seats):
    with open(os.path.join(paths.hermes_home(), "gateway.pid"), "w", encoding="utf-8") as out:
        json.dump({"pid": os.getpid()}, out)
    os.makedirs(os.path.join(paths.hermes_home(), "profiles", "worker-1_acme"))
    with pytest.raises(CockpitError) as refused:
        seat_rename.run(seats, True)
    assert "gateway is running" in str(refused.value) and "worker-1_acme is a profile already" in str(refused.value)


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="processes are read from /proc")
@pytest.mark.parametrize("how", ["home", "flag"])
def test_nothing_is_renamed_while_a_process_works_as_a_seat(seats, how):
    env = dict(os.environ)
    words = [sys.executable, "-c", "import time; time.sleep(60)"]
    if how == "home":
        env["HERMES_HOME"] = profile_dir("worker-2")
    else:
        words += ["--profile", "worker-2"]
    busy = subprocess.Popen(words, env=env)  # noqa: S603
    try:
        for _ in range(50):
            if seat_rename.blockers(seats, True):
                break
            time.sleep(0.1)
        with pytest.raises(CockpitError, match="worker-2 is in use"):
            seat_rename.run(seats, True)
    finally:
        busy.kill()
        busy.wait()
    assert _names() == BEFORE


def test_adding_a_second_pack_renames_the_seats_first(seats, env, monkeypatch, tmp_path, capsys, repos_template):
    from tests.support.two_packs import build

    two = build(env, monkeypatch, str(repos_template), tmp_path)
    bind({"acme": two["acme"]})
    write_json(record_table.marker(), {})
    bravo = two["bravo"]
    line = ["pack", "add", "bravo", "--workspace", bravo["workspace"], "--pack", bravo["pack"], "--root", bravo["root"]]
    assert main(line) == 0 and "rename the seats intake to intake_acme" in capsys.readouterr().out
    card = place_card("acme", "ABC-1 build", "worker-1", "ready")
    assert main([*line, "--write"]) != 0 and "open card" in capsys.readouterr().err
    assert paths.packs() == ["acme"] and _names() == BEFORE
    from cockpitlib.kanban import BoardWrites

    with paths.use_pack("acme"):
        writes = BoardWrites("acme")
        writes.archive(card)
        writes.flush()
    assert main([*line, "--write"]) == 0, capsys.readouterr().err
    assert paths.packs() == ["acme", "bravo"] and _names() == AFTER


def _backends(pack: str) -> list:
    """The terminal backend of two seats of this pack; a leftover seat stays refused until it is set up."""
    found = []
    with paths.use_pack(pack):
        for lane in ("intake", "worker-1"):
            with open(os.path.join(profile_dir(lane), "config.yaml"), encoding="utf-8") as handle:
                found.append((yaml.safe_load(handle).get("terminal") or {}).get("backend"))
    return found


def test_the_seats_that_were_there_are_written_again_beside_a_second_pack(
    seats, env, monkeypatch, tmp_path, capsys, repos_template
):
    from tests.support.two_packs import build

    two = build(env, monkeypatch, str(repos_template), tmp_path)
    bind({"acme": two["acme"]})
    write_json(record_table.marker(), {})
    bravo = two["bravo"]
    line = ["pack", "add", "bravo", "--workspace", bravo["workspace"], "--pack", bravo["pack"], "--root", bravo["root"]]
    assert main([*line, "--write"]) == 0
    assert _backends("acme") == [None, None]  # written again, and no barrier unless one is asked for


def test_adding_a_pack_and_removing_it_again_leaves_the_seats_as_they_were(
    seats, env, monkeypatch, tmp_path, capsys, repos_template
):
    from tests.support.two_packs import build

    two = build(env, monkeypatch, str(repos_template), tmp_path)
    bind({"acme": two["acme"]})
    write_json(record_table.marker(), {})
    with paths.use_pack("acme"):  # written for this binding, as cockpit setup leaves them
        seat_rename.render_again(load(paths.pack_path()))
    before = _files()
    bravo = two["bravo"]
    line = ["pack", "add", "bravo", "--workspace", bravo["workspace"], "--pack", bravo["pack"], "--root", bravo["root"]]
    assert main([*line, "--write"]) == 0, capsys.readouterr().err
    assert _names() == AFTER
    assert main(["pack", "remove", "bravo", "--write"]) == 0, capsys.readouterr().err
    assert main(["migrate", "seats", "--back", "--write"]) == 0, capsys.readouterr().err
    assert _names() == BEFORE and _files() == before
