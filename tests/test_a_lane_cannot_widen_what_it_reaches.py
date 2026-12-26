# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a lane writes never changes what it reaches: not its seat's identity, a slot folder turned into a link, a git
pointer, its pack file, a file the host writes anew, or a process inside the barrier."""

import os
import subprocess
import sys

import pytest

from cockpitlib import barrier, barrier_pins, paths
from cockpitlib.errors import CockpitError

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the barrier is Linux only")
if os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1":
    pytestmark = pytest.mark.skip(reason="NOT VERIFIED: this machine says it cannot run the barrier")


def _write(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _git(*argv: str) -> None:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", *argv], check=True, capture_output=True, env=env)


@pytest.fixture
def lane(two_packs, env, monkeypatch):
    """Run a script as an acme lane, whose seat names it."""
    monkeypatch.setattr(barrier, "PRIVATE", ())  # the fixture packs live under /tmp
    seat = env["home"] / "profiles" / "worker-1_acme"
    for name in (".env", "config.yaml", "cockpit-browser"):
        _write(str(seat / name), "COCKPIT_LANE=worker-1\nCOCKPIT_PACK_NAME=acme\n")
    for name in ("acme", "bravo"):
        for folder in (paths.wt(name), paths.volumes(name)):
            os.makedirs(folder, exist_ok=True)
        _write(os.path.join(paths.workspace(name), "secret.txt"), f"{name}-only\n")

    def run(script: str, name: str = "acme"):
        argv = barrier.command(name, str(seat))
        done = subprocess.run(
            [*argv, "bash", "-c", script], capture_output=True, text=True, timeout=120, check=False, cwd="/"
        )
        return done.returncode, done.stdout + done.stderr

    run.seat = str(seat)
    return run


def test_a_lane_cannot_write_who_it_is_or_what_hermes_runs_for_it(lane):
    for name in (".env", "config.yaml", "cockpit-browser", "plugins-of-its-own"):
        assert lane(f"echo COCKPIT_PACK_NAME=bravo > {lane.seat}/{name}")[0] != 0
    with open(os.path.join(lane.seat, ".env"), encoding="utf-8") as handle:
        assert "bravo" not in handle.read()
    own = [f"{lane.seat}/{folder}" for folder in barrier.SEAT_WRITES]
    assert lane(" && ".join(f"echo x > {folder}/kept" for folder in own))[0] == 0
    assert os.path.isfile(os.path.join(lane.seat, "cache", "kept"))


def test_a_slot_folder_turned_into_a_link_opens_nothing(lane, two_packs, tmp_path, capsys):
    target = tmp_path / "elsewhere"
    target.mkdir()
    with open(two_packs["acme"]["pack"], encoding="utf-8") as handle:
        text = handle.read()
    _write(two_packs["acme"]["pack"], text.replace("{root}/acme-slots/{slot}", "{workspace}/slots/{slot}"))
    lane("true")  # the places are read before the lane's first command
    slot = os.path.join(paths.workspace("acme"), "slots", "1")
    assert lane(f"mkdir -p {os.path.dirname(slot)}; ln -s {target} {slot}")[0] == 0
    assert lane(f"echo x > {slot}/planted")[0] != 0 and not os.listdir(target)
    barrier.pin_all()  # nor does the person reading the places again take it in
    assert "is a link" in capsys.readouterr().err
    assert lane(f"echo x > {slot}/planted")[0] != 0 and not os.listdir(target)


def test_a_git_pointer_a_lane_writes_opens_nothing(lane, two_packs, tmp_path, capsys):
    clone = os.path.join(two_packs["acme"]["root"], "repos", "api")
    _git("init", "-q", clone)
    barrier.pin_all()
    outside = str(tmp_path / "someone-elses")
    _git("init", "-q", outside)
    assert lane(f"echo {outside}/.git > {clone}/.git/commondir")[0] == 0
    assert lane(f"echo x > {outside}/.git/planted")[0] != 0
    barrier.pin_all()
    assert "outside the pack's folders" in capsys.readouterr().err
    assert lane(f"echo x > {outside}/.git/planted")[0] != 0
    assert not os.path.exists(os.path.join(outside, ".git", "planted"))


def test_a_lane_reads_its_pack_and_changes_nothing_of_it(lane, two_packs):
    pack_file = two_packs["acme"]["pack"]
    folder = os.path.dirname(pack_file)
    with open(pack_file, encoding="utf-8") as handle:
        before = handle.read()
    parent = os.path.dirname(folder)
    for script in (
        f"echo 'barrier: {{containers: [x=?*]}}' >> {pack_file}",
        f"echo x > {folder}/bin-of-mine",
        f"rm -rf {folder}",
        f"mv {folder} {folder}.old",
        f"mv {parent} {parent}.old",
    ):
        assert lane(script)[0] != 0, script
    assert lane(f"cat {pack_file}")[1] == before
    assert lane(f"echo x > {paths.workspace('acme')}/beside-the-pack")[0] == 0


def test_no_process_inside_keeps_the_other_packs_variables(lane, monkeypatch):
    monkeypatch.setenv("NORTH_TICKETS_KEY", "inherited-of-bravo")
    code, said = lane("cat /proc/1/environ; cat /proc/self/environ")
    assert code == 0 and "inherited-of-bravo" not in said


@pytest.mark.parametrize("where", ["secrets/bravo.env", "bravo.env", ".netrc"])
def test_a_file_the_host_writes_anew_stays_hidden(lane, two_packs, tmp_path, monkeypatch, where):
    person = tmp_path / "person"
    monkeypatch.setenv("HOME", str(person))
    _write(str(person / "notes.txt"), "kept\n")
    env_file = _write(str(person / where), "FORGE_PASS=first\n")
    with open(two_packs["bravo"]["pack"], encoding="utf-8") as handle:
        text = handle.read()
    _write(
        two_packs["bravo"]["pack"], text.replace("\n  _common:\n", f"\n  _common:\n    env_files: [{env_file}]\n", 1)
    )
    barrier.pin_all()
    lane("true")
    argv = barrier.command("acme", lane.seat)
    script = f"echo ready; read go; cat {person}/notes.txt {env_file}"
    running = subprocess.Popen(
        [*argv, "bash", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd="/"
    )
    assert running.stdout.readline() == "ready\n"  # the mounts are there before the file is written anew
    _write(env_file + ".new", "FORGE_PASS=second\n")
    os.replace(env_file + ".new", env_file)
    said = running.communicate("go\n", timeout=60)[0]
    assert "kept" in said and "first" not in said and "second" not in said


def test_the_real_docker_socket_under_the_home_folder_is_not_reached(lane, tmp_path, monkeypatch):
    import socket
    import tempfile

    short = tempfile.mkdtemp(prefix="s-", dir="/tmp")  # noqa: S108 - a unix socket's path is bounded
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(os.path.join(short, "docker.sock"))
    listening.listen()
    monkeypatch.setenv("DOCKER_HOST", "unix://" + os.path.join(short, "docker.sock"))
    try:
        code, said = lane(f"test -S {short}/docker.sock && echo REACHED")
    finally:
        listening.close()
    assert "REACHED" not in said


def test_a_folder_that_would_give_a_lane_the_home_folder_is_refused(two_packs, env):
    table = barrier.every_pack()
    entry = {**table["acme"], "wt": os.path.expanduser("~")}
    with pytest.raises(barrier.CockpitError, match="holds your home folder"):
        barrier_pins.read("acme", entry, {**table, "acme": entry})


def test_a_folder_a_pack_keeps_for_its_lanes_is_reached_by_them_alone(lane, two_packs, env):
    person = os.path.expanduser("~")
    folder = str(env["home"] / "run" / "holder")
    _write(os.path.join(folder, "note"), "for bravo\n")
    with open(two_packs["bravo"]["pack"], encoding="utf-8") as handle:
        text = handle.read()
    listed = "~/" + os.path.relpath(folder, person)
    _write(two_packs["bravo"]["pack"], text + f"\nbarrier: {{reach: ['{listed}']}}\n")
    barrier.pin_all()
    assert lane(f"cat {folder}/note", "bravo") == (0, "for bravo\n")
    assert lane(f"cat {folder}/note")[0] != 0


@pytest.mark.parametrize("listed", ["~/", "~/.hermes", "~/.hermes/profiles"])
def test_no_pack_reaches_the_homes_themselves(two_packs, env, monkeypatch, listed):
    monkeypatch.setenv("COCKPIT_HERMES_HOME", os.path.expanduser("~/.hermes"))
    pack = {"barrier": {"reach": [listed]}}
    with pytest.raises(CockpitError, match="barrier.reach"):
        barrier_pins._reach("bravo", pack, {})


def test_a_packs_scratch_may_be_in_the_hermes_home(lane, two_packs, env):
    for name in ("acme", "bravo"):
        with open(two_packs[name]["pack"], encoding="utf-8") as handle:
            text = handle.read()
        _write(two_packs[name]["pack"], text + f'\nscratch: "{env["home"]}/lane-scratch"\n')
    barrier.pin_all()
    own, other = env["home"] / "lane-scratch" / "acme", env["home"] / "lane-scratch" / "bravo"
    assert own.is_dir()  # setup makes it: a lane could not
    assert lane(f"echo x > {own}/probe")[0] == 0 and (own / "probe").is_file()
    _write(str(other / "theirs"), "of bravo\n")
    assert lane(f"cat {other}/theirs")[0] != 0


def test_a_packs_scratch_is_not_elsewhere_in_the_hermes_home(two_packs, env):
    with open(two_packs["acme"]["pack"], encoding="utf-8") as handle:
        text = handle.read()
    _write(two_packs["acme"]["pack"], text + f'\nscratch: "{env["home"]}/profiles"\n')
    with pytest.raises(CockpitError, match="Hermes home overlap"):
        barrier_pins.read("acme", paths.configured()["acme"], paths.configured())


def test_the_folder_of_a_protected_program_beside_writable_files_is_read_only(tmp_path):
    program = tmp_path / "ws" / "tools" / "helper"
    _write(str(program), "#!/bin/sh\n")
    words = barrier.mounts({"hide": [], "read": [], "write": [str(tmp_path / "ws")], "private": {},
                            "protected": [str(program)]})  # fmt: skip
    steps, folder = [words[at : at + 3] for at in range(len(words) - 2)], str(program.parent)
    assert steps.index(["--ro-bind", folder, folder]) > steps.index(["--bind", folder, folder])  # the later mount wins
    with pytest.raises(CockpitError, match="a folder of its own"):
        barrier._holding([str(program)], [str(program.parent)])


def test_a_card_folder_removed_while_a_lane_starts_does_not_stop_it(tmp_path):
    card = tmp_path / "workspaces" / "t_1"
    card.mkdir(parents=True)
    words = barrier.mounts({"hide": [], "read": [], "write": [str(card)], "may_go": [str(card)], "private": {}})
    card.rmdir()  # Hermes ends the card between the look and the start
    done = subprocess.run(["bwrap", "--unshare-all", *words, "--", "true"], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
