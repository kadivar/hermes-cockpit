# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The barrier run for real: a lane's commands inside bubblewrap, against a second pack's folders. A machine without
bubblewrap fails here rather than skipping, unless it says it has none (COCKPIT_NO_BARRIER_TESTS=1)."""

import os
import subprocess
import sys

import pytest

from cockpitlib import barrier, paths

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the barrier is Linux only")
if os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1":
    pytestmark = pytest.mark.skip(reason="NOT VERIFIED: this machine says it cannot run the barrier")


@pytest.fixture
def lane(two_packs, env, monkeypatch):
    """Run a script as a lane of a pack: its exit status and everything it printed. The fixture packs live under /tmp,
    which the barrier gives each pack a copy of its own: here it is left as the host's, or it alone would hide them."""
    monkeypatch.setattr(barrier, "PRIVATE", ())
    seat = env["home"] / "profiles" / "worker-1_acme"
    seat.mkdir(parents=True)
    for name in ("acme", "bravo"):
        for folder in (paths.wt(name), paths.volumes(name)):
            os.makedirs(folder, exist_ok=True)
        with open(os.path.join(paths.workspace(name), "secret.txt"), "w", encoding="utf-8") as handle:
            handle.write(f"{name}-only\n")

    def run(script: str, name: str = "acme"):
        argv = barrier.command(name, str(seat))
        done = subprocess.run(
            [*argv, "bash", "-c", script], capture_output=True, text=True, timeout=120, check=False, cwd="/"
        )
        return done.returncode, done.stdout + done.stderr

    return run


def test_this_machine_can_hold_a_lane_in():
    assert barrier.unavailable() == ""


@pytest.mark.parametrize("own, other", [("acme", "bravo"), ("bravo", "acme")])
def test_a_lane_reads_its_own_pack_and_nothing_of_the_other(lane, own, other):
    code, said = lane(f"cat {paths.workspace(own)}/secret.txt", own)
    assert (code, said) == (0, f"{own}-only\n")
    code, said = lane(f"cat {paths.workspace(other)}/secret.txt; ls -A {paths.workspace(other)}", own)
    assert f"{other}-only" not in said and "secret.txt" not in said.replace(f"{paths.workspace(other)}/secret.txt", "")


def test_a_link_and_a_background_command_reach_no_further(lane, tmp_path):
    theirs = f"{paths.workspace('bravo')}/secret.txt"
    link = f"{paths.workspace('acme')}/link"
    code, said = lane(f"ln -s {theirs} {link}; cat {link}; (cat {theirs} &); sleep 1")
    assert "bravo-only" not in said


def test_a_lane_writes_its_own_folders_and_nothing_else(lane, env):
    own = paths.workspace("acme")
    assert lane(f"echo x > {own}/written && echo x > {paths.wt('acme')}/written")[0] == 0
    assert os.path.isfile(os.path.join(own, "written"))
    for target in (f"{os.path.expanduser('~')}/barrier-test", f"{barrier.paths.PLUGIN_ROOT}/barrier-test"):
        assert lane(f"echo x > {target}")[0] != 0 and not os.path.exists(target)
    assert lane(f"echo x > {env['home']}/config.yaml; cat {env['home']}/config.yaml")[0] == 0
    assert not (env["home"] / "config.yaml").exists()  # written into the empty stand-in, gone with the command


def test_a_lane_keeps_its_own_tmp_between_commands_and_the_other_packs_is_not_it(lane, monkeypatch):
    monkeypatch.setattr(barrier, "PRIVATE", ("/tmp",))
    assert lane("echo kept > /tmp/note")[0] == 0
    assert lane("cat /tmp/note")[1] == "kept\n"
    assert lane("cat /tmp/note", "bravo")[0] != 0


def test_the_hosts_sockets_other_processes_and_drives_are_not_there(lane):
    code, said = lane(f"ls -A /run /mnt; ls /proc/{os.getpid()}/root; test -S /var/run/docker.sock && echo DOCKER")
    assert "DOCKER" not in said and "No such file" in said
    code, said = lane("cat /etc/resolv.conf")
    assert code == 0 or not os.path.exists("/etc/resolv.conf")
    code, said = lane("ls /mnt/c/Windows/System32/wsl.exe")
    assert code != 0


def test_without_bubblewrap_no_lane_command_is_built(two_packs, monkeypatch):
    monkeypatch.setattr(barrier.shutil, "which", lambda _name: None)
    with pytest.raises(barrier.CockpitError, match="not started outside the barrier"):
        barrier.command("acme")


def test_a_pack_the_closed_lock_does_not_run_is_hidden_all_the_same(lane, monkeypatch):
    monkeypatch.setattr(paths, "second_pack_refusal", lambda: "closed")
    assert paths.packs() == ["acme"]
    theirs = paths.load_binding()["packs"]["bravo"]["workspace"]
    code, said = lane(f"cat {theirs}/secret.txt")
    assert code != 0 and "bravo-only" not in said


def test_a_pack_whose_file_breaks_stays_hidden_and_the_other_goes_on(lane, two_packs):
    theirs = paths.workspace("bravo")
    assert lane("true")[0] == 0  # seen once
    with open(two_packs["bravo"]["pack"], "a", encoding="utf-8") as handle:
        handle.write("\nnot_a_key: [\n")
    code, said = lane(f"cat {paths.workspace('acme')}/secret.txt; cat {theirs}/secret.txt")
    assert "acme-only" in said and "bravo-only" not in said


def test_a_pack_never_read_stops_every_lane(two_packs, env):
    with open(two_packs["bravo"]["pack"], "a", encoding="utf-8") as handle:
        handle.write("\nnot_a_key: [\n")
    with pytest.raises(Exception):  # noqa: B017, PT011 - whatever the pack loader says, no command is built
        barrier.command("acme")
