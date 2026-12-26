# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the person's own processes run on a checkout a lane writes: git's configuration, hooks and monitor, and a
repo's verify commands. Beside another pack they run behind that pack's barrier, and a push leaves from a repository no
lane writes."""

import os
import subprocess
import sys

import pytest

from cockpitlib import barrier, cleanup, git_push, host_git, outbox, paths, repo_gates, worktree
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.support.two_packs import bar

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the barrier is Linux only")
if os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1":
    pytestmark = pytest.mark.skip(reason="NOT VERIFIED: this machine says it cannot run the barrier")


@pytest.fixture
def two_packs(two_packs):
    """The two packs with their barriers on."""
    bar()
    return two_packs


def _git(*argv: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    names = ["-c", "user.name=Dev", "-c", "user.email=dev@example.test"]
    done = subprocess.run(["git", *names, *argv], check=True, capture_output=True, text=True, env=env)
    return done.stdout.strip()


@pytest.fixture
def checkout(two_packs, tmp_path, monkeypatch):
    """acme's api checkout with a branch to publish, its remote a repository outside every pack."""
    monkeypatch.setattr(barrier, "PRIVATE", ())  # the fixture packs live under /tmp
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    clone = os.path.join(two_packs["acme"]["root"], "repos", "api")
    remote = _git("-C", clone, "remote", "get-url", "origin")
    _git("-C", clone, "checkout", "-q", "-b", "feature/x")
    _git("-C", clone, "commit", "-q", "--allow-empty", "-m", "Second.")
    barrier.pin_all()  # setup reads the pack before any lane runs
    marker = str(tmp_path / "ran-unheld")
    script = tmp_path / "planted"
    script.write_text(f"#!/bin/sh\ntouch {marker}\n")
    script.chmod(0o755)
    with paths.use_pack("acme"):
        pack = load(paths.pack_path())
        yield {"clone": clone, "remote": remote, "marker": marker, "planted": str(script), "pack": pack}


def _plant(checkout: dict) -> None:
    _git("-C", checkout["clone"], "config", "core.fsmonitor", checkout["planted"])
    hook = os.path.join(checkout["clone"], ".git", "hooks", "pre-push")
    os.makedirs(os.path.dirname(hook), exist_ok=True)
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write(f"#!/bin/sh\n{checkout['planted']}\n")
    os.chmod(hook, 0o755)


def _intent(checkout: dict) -> dict:
    head = _git("-C", checkout["clone"], "rev-parse", "feature/x")
    return {"payload": {"repo": "api", "branch": "feature/x", "sha": head, "base": "origin/main"}}


def test_the_checkouts_pack_is_known(checkout, two_packs):
    assert host_git.owner(checkout["clone"]) == "acme"
    assert host_git.owner(two_packs["bravo"]["workspace"]) == "bravo"
    assert host_git.owner(checkout["remote"]) == ""


def test_a_planted_monitor_does_not_run_with_the_persons_reach(checkout):
    _plant(checkout)
    code, _said = cleanup._git(checkout["clone"], "status", "--porcelain")
    assert code == 0 and not os.path.exists(checkout["marker"])


def test_a_push_leaves_from_a_repository_no_lane_writes(checkout):
    _plant(checkout)
    intent = _intent(checkout)
    said = git_push.push(checkout["pack"], intent)
    assert said.startswith("fast-forward"), said
    assert _git("-C", checkout["remote"], "rev-parse", "feature/x") == intent["payload"]["sha"]
    assert not os.path.exists(checkout["marker"])


def test_a_remote_a_lane_points_elsewhere_gets_nothing(checkout, tmp_path):
    elsewhere = str(tmp_path / "elsewhere.git")
    _git("init", "-q", "--bare", elsewhere)
    _git("-C", checkout["clone"], "remote", "set-url", "origin", elsewhere)
    with pytest.raises(CockpitError, match="not the one read at setup"):
        git_push.push(checkout["pack"], _intent(checkout))
    with pytest.raises(CockpitError, match="not one read at setup"):
        git_push.remote_tip(checkout["clone"], "main")
    assert not _git("-C", elsewhere, "for-each-ref")


def test_the_verify_commands_run_behind_the_barrier(checkout):
    intent = _intent(checkout)
    repo = {"verify": [["sh", "-c", f"touch {checkout['marker']}"]]}
    problems = outbox._run_verify(checkout["pack"], repo, intent["payload"], checkout["clone"])
    assert problems and not os.path.exists(checkout["marker"])


def _lane(script: str) -> None:
    done = subprocess.run(
        [*barrier.command("acme"), "bash", "-c", script], check=False, capture_output=True, text=True, cwd="/"
    )
    assert done.returncode == 0, done.stdout + done.stderr


def _monitor(checkout: dict) -> tuple:
    """A shell line that writes a program which leaves the marker, where a lane can write: its board's scratch."""
    board = os.path.join(paths.hermes_home(), "kanban", "boards", checkout["pack"]["board"], "workspaces", "t_card")
    os.makedirs(board, exist_ok=True)  # as the dispatcher makes a card's folder
    script = os.path.join(board, "m.sh")
    return board, script, f"printf '#!/bin/sh\\ntouch {checkout['marker']}\\n' > {script} && chmod +x {script}"


def test_a_checkout_a_lane_turns_into_a_link_is_still_held(checkout):
    board, script, write = _monitor(checkout)
    evil, ticket = os.path.join(board, "evil"), os.path.join(paths.wt(), "ABC-1")
    env = "GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1"
    _lane(f"{write} && {env} git init -q {evil} && {env} git -C {evil} config core.fsmonitor {script} && "
          f"mkdir -p {ticket} && ln -s {evil} {ticket}/api")  # fmt: skip
    assert host_git.owner(os.path.join(ticket, "api")) == "acme"
    cleanup._git(os.path.join(ticket, "api"), "status", "--porcelain")
    assert not os.path.exists(checkout["marker"])


def test_a_repo_that_is_itself_a_linked_worktree_is_held(checkout, two_packs):
    clone, main = checkout["clone"], os.path.join(two_packs["acme"]["root"], "someones-main")
    _git("init", "-q", main)
    _git("-C", main, "commit", "-q", "--allow-empty", "-m", "One.")
    os.rename(clone, clone + ".was")
    _git("-C", main, "worktree", "add", "-q", clone, "-b", "linked")
    barrier.pin_all(repin=True)  # the person made the repo's path a worktree of another, and says so
    _board, script, write = _monitor(checkout)
    _lane(f"{write} && GIT_CONFIG_GLOBAL=/dev/null git -C {main} config core.fsmonitor {script}")
    cleanup._git(clone, "status", "--porcelain")
    assert host_git.owner(clone) == "acme" and not os.path.exists(checkout["marker"])


def test_a_verify_command_cannot_swap_the_folder_the_next_one_is_given(checkout, two_packs, tmp_path):
    ticket = os.path.join(paths.wt(), "ABC-1")
    tree = os.path.join(ticket, "api")
    _git("-C", checkout["clone"], "worktree", "add", "-q", "-b", "feature/y", tree)
    victim = os.path.join(two_packs["bravo"]["workspace"], "sub")
    os.makedirs(victim)
    repo = {"verify": [["sh", "-c", f"mv {ticket} {ticket}.old && mkdir {ticket} && ln -s {victim} {tree}"],
                       ["sh", "-c", f"echo lane > {victim}/planted"]]}  # fmt: skip
    payload = {"repo": "api", "sha": _git("-C", tree, "rev-parse", "HEAD")}
    outbox._run_verify(checkout["pack"], repo, payload, tree)
    assert not os.path.exists(os.path.join(victim, "planted"))


def test_a_gate_runs_behind_the_barrier(checkout):
    tree = os.path.join(paths.wt(), "ABC-3", "api")
    _git("-C", checkout["clone"], "worktree", "add", "-q", "-b", "feature/g", tree)
    _lane(f"printf 'touch {checkout['marker']}\\n' > {tree}/check.sh")
    for repo in checkout["pack"]["repos"]["repos"]:
        repo["gates"] = ["sh check.sh"]
    repo_gates.run_gates(checkout["pack"], "api", ticket="ABC-3")
    assert not os.path.exists(checkout["marker"])


def test_setup_keeps_the_address_it_read_until_the_person_says_otherwise(checkout, tmp_path, capsys):
    elsewhere = str(tmp_path / "elsewhere.git")
    _git("init", "-q", "--bare", elsewhere)
    _lane(f"GIT_CONFIG_GLOBAL=/dev/null git -C {checkout['clone']} config remote.origin.url {elsewhere}")
    barrier.pin_all()
    assert "kept " + checkout["remote"] in capsys.readouterr().err
    with pytest.raises(CockpitError, match="not the one read at setup"):
        git_push.push(checkout["pack"], _intent(checkout))
    assert not _git("-C", elsewhere, "for-each-ref")
    barrier.pin_all(repin=True)
    assert git_push.push(checkout["pack"], _intent(checkout)).startswith("fast-forward")


def test_a_lane_cannot_make_another_repository_one_of_its_packs(checkout, two_packs):
    other = os.path.join(two_packs["acme"]["root"], "someones-own")
    _git("init", "-q", other)
    _lane(f"echo {other}/.git > {checkout['clone']}/.git/commondir")
    barrier.pin_all()
    done = subprocess.run([*barrier.command("acme"), "bash", "-c", f"echo x > {other}/.git/hooks/pre-commit"],
                          capture_output=True, check=False, cwd="/")  # fmt: skip
    assert done.returncode != 0 and not os.path.exists(os.path.join(other, ".git", "hooks", "pre-commit"))


def test_a_setup_copy_follows_no_link_of_a_lanes(checkout, tmp_path):
    victim = tmp_path / "bashrc"
    victim.write_text("person\n")
    clone = checkout["clone"]
    with open(os.path.join(clone, "local.env"), "w", encoding="utf-8") as handle:
        handle.write("COPIED\n")
    blob = subprocess.run(["git", "-C", clone, "hash-object", "-w", "--stdin"], input=str(victim), check=True,
                          capture_output=True, text=True).stdout.strip()  # fmt: skip
    _git("-C", clone, "update-index", "--add", "--cacheinfo", f"120000,{blob},local.env.d")
    _git("-C", clone, "commit", "-q", "-m", "A link.")
    _git("-C", clone, "branch", "work/ABC-2")
    os.rename(os.path.join(clone, "local.env"), os.path.join(clone, "local.env.d"))
    made = worktree.add("ABC-2", "api", "work", clone, setup={"copy": ["local.env.d"]})
    assert victim.read_text() == "person\n"
    with open(os.path.join(made, "local.env.d"), encoding="utf-8") as handle:
        assert handle.read() == "COPIED\n"
