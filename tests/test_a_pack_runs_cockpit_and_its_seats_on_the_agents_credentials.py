# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pack with `agent_credentials`: its forge command stands before every forge call cockpit makes, its git settings
reach cockpit's remote and commit commands and every seat's .env, and the pack is refused when the block could reopen a
push. Over copies of both fixture packs."""

import os
import re
import subprocess

import pytest

from cockpitlib import acts, agent_credentials, doctor, egress, fence, git_push, state_commit, worktree
from cockpitlib.errors import CockpitError, PackError
from cockpitlib.forges.github import GitHubForge
from cockpitlib.pack import load, seat_env
from cockpitlib.sandbox import AUTHOR
from tests.support.agent_credentials import Switch, copied, program
from tests.support.both_packs import PACKS

REMOTE = "https://forge.example.test/org/"


def pack_with(env, tmp_path, monkeypatch, pack_file, block) -> dict:
    path = copied(pack_file, tmp_path, block)
    monkeypatch.setenv("COCKPIT_PACK", path)
    return load(path)


def git(folder, *args, **extra) -> str:
    done = subprocess.run(
        ["git", "-C", str(folder), *args], capture_output=True, text=True, check=True, env={**os.environ, **extra}
    )
    return done.stdout.strip()


# --- the forge ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_forge_call_runs_behind_the_packs_command(env, tmp_path, monkeypatch, pack_file):
    wrapper = ["/srv/example/bin/with-token", "--"]
    pack = pack_with(env, tmp_path, monkeypatch, pack_file, {"forge_command": wrapper})
    seen = []

    def runner(argv, **_kwargs):
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, "[]", "")

    monkeypatch.setattr(subprocess, "run", runner)
    forge = GitHubForge(pack, runner=runner)
    forge.get("user")
    forge.get_if_changed("user")
    forge.list_prs("api", "open", runner=runner)
    forge.compare_diff("api", "main", "topic")
    forge.pr_diff("api", 7)
    assert len(seen) == 5 and all(argv[:3] == [*wrapper, "gh"] for argv in seen), seen


def test_the_wrapper_may_name_a_file_of_the_pack(env, tmp_path, monkeypatch):
    pack = pack_with(env, tmp_path, monkeypatch, PACKS[0], {"forge_command": ["{pack}/bin/with-token"]})
    assert agent_credentials.forge_argv(["gh"], pack) == [os.path.join(pack["_dir"], "bin", "with-token"), "gh"]
    assert agent_credentials.forge_argv(["gh"]) == [os.path.join(pack["_dir"], "bin", "with-token"), "gh"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_relative_command_is_read_from_the_pack_folder_and_a_bare_one_from_the_path(
    env, tmp_path, monkeypatch, pack_file
):
    block = {"forge_command": ["env", "--"], "status": ["bin/credentials", "status"], "vault_key": ["bin/vault-key"]}
    pack = pack_with(env, tmp_path, monkeypatch, pack_file, block)
    filled = agent_credentials.settings(pack)
    assert filled["forge_command"] == ["env", "--"]
    assert filled["status"] == [os.path.join(pack["_dir"], "bin/credentials"), "status"]
    assert filled["vault_key"] == [os.path.join(pack["_dir"], "bin/vault-key")]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_command_that_is_not_there_is_named_by_doctor_and_by_what_tried_it(env, tmp_path, monkeypatch, pack_file):
    gone = str(tmp_path / "nowhere" / "helper")
    block = {name: [gone] for name in agent_credentials.COMMANDS}
    pack = pack_with(env, tmp_path, monkeypatch, pack_file, block)
    found = doctor._forge_problems(False, pack)
    lines = [line for check, line in found if check == "credentials.unusable"]
    assert lines == [
        f"agent_credentials.{name}: {gone} is not a program that can be run" for name in agent_credentials.COMMANDS
    ]
    with pytest.raises(CockpitError, match=re.escape(gone)):
        agent_credentials.unlock(pack)
    with pytest.raises(CockpitError, match=re.escape(gone)):
        agent_credentials.vault_key(pack)
    with pytest.raises(CockpitError, match=re.escape(gone)):
        GitHubForge(pack).get("user")
    assert not agent_credentials.locked(pack), "no answer is not read as locked"


@pytest.mark.parametrize(
    "said, warned",
    [("git version 2.30.2", True), ("git version 2.31.0", False), ("git version 2.39.3 (Apple Git-146)", False)],
)
def test_doctor_says_when_git_is_too_old_to_take_the_settings(env, tmp_path, monkeypatch, said, warned):
    pack = pack_with(env, tmp_path, monkeypatch, PACKS[0], {"git_config": [["commit.gpgsign", "false"]]})
    program(tmp_path, "git", f"echo '{said}'")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    found = [line for check, line in doctor._forge_problems(False, pack) if check == "credentials.unusable"]
    assert bool(found) == warned and all(said in line for line in found)
    assert agent_credentials.unusable({}) == [], "a pack without the block asks nothing"


def test_doctor_asks_the_sign_in_behind_the_packs_command(env, tmp_path, monkeypatch):
    asked = tmp_path / "asked"
    wrapper = program(tmp_path, "with-token", f'echo "$@" >> "{asked}"; TOKEN_GIVEN=1 exec "$@"')
    program(tmp_path, "gh", '[ "$TOKEN_GIVEN" = 1 ]')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    pack = pack_with(env, tmp_path, monkeypatch, PACKS[0], {"forge_command": [wrapper]})
    assert doctor._forge_problems(True, pack) == []
    assert asked.read_text().strip().endswith("auth status")
    assert doctor._forge_problems(True, {})[0][0] == "forge.cli-login"


# --- git ------------------------------------------------------------------------------------------------------------


def https_remote(env) -> list:
    """The api repo's origin as an address only the pack's git settings can reach."""
    repo = env["root"] / "repos" / "api"
    git(repo, "remote", "set-url", "origin", f"{REMOTE}api.git")
    return [[f"url.{env['root']}/remotes/.insteadOf", REMOTE]]


def push_pack(env, tmp_path, monkeypatch, pack_file, pairs) -> dict:
    pack = pack_with(env, tmp_path, monkeypatch, pack_file, {"git_config": pairs})
    pack["repos"] = {"repos": [{"name": "api", "path": str(env["root"] / "repos" / "api")}]}
    pack["base_branch"] = "main"
    return pack


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_push_and_its_read_backs_reach_the_remote_through_the_packs_settings(env, tmp_path, monkeypatch, pack_file):
    pairs = https_remote(env)
    pack = push_pack(env, tmp_path, monkeypatch, pack_file, pairs)
    repo = env["root"] / "repos" / "api"
    git(repo, "checkout", "-q", "-b", "work/topic")
    (repo / "new").write_text("x\n")
    git(repo, "add", "new")
    git(repo, "commit", "-q", "-m", "topic", **AUTHOR)
    head = git(repo, "rev-parse", "HEAD")
    intent = {"payload": {"repo": "api", "branch": "work/topic", "sha": head, "base": "origin/main"}}
    assert git_push.push(pack, intent).startswith("fast-forward")
    assert git_push.remote_tip(str(repo), "work/topic") == head


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_checkout_and_a_fetch_reach_the_remote_through_the_packs_settings(env, tmp_path, monkeypatch, pack_file):
    pairs = https_remote(env)
    pack = push_pack(env, tmp_path, monkeypatch, pack_file, pairs)
    repo = env["root"] / "repos" / "api"
    other = tmp_path / "other"
    git(env["root"], "clone", "-q", str(env["root"] / "remotes" / "api.git"), str(other))
    (other / "later").write_text("y\n")
    git(other, "add", "later")
    git(other, "commit", "-q", "-m", "later", **AUTHOR)
    git(other, "push", "-q", "origin", "HEAD:main", **AUTHOR)
    newest = git(other, "rev-parse", "HEAD")
    target = worktree.add("TASK-100", "api", "work", str(repo), base="main")
    assert git(target, "rev-parse", "HEAD") == newest, "the fetch before the checkout reached the remote"
    assert git(target, "config", "--get", "remote.origin.pushurl") == "DISABLED"
    assert git(repo, "config", "--get", "remote.origin.url") == f"{REMOTE}api.git", "no remote is rewritten"
    again = worktree.add("TASK-100", "api", "work", str(repo), branch_from="origin/main")
    assert again == target
    assert acts.fetch_ref(pack, "api", "main")["fetched"]


def test_without_the_settings_that_address_is_not_reached(env, tmp_path, monkeypatch):
    """The control for the two tests above: only the pack's settings make the address answer."""
    https_remote(env)
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    pack = push_pack(env, tmp_path, monkeypatch, PACKS[0], [["commit.gpgsign", "false"]])
    assert not acts.fetch_ref(pack, "api", "main")["fetched"]


def signing_machine(tmp_path, monkeypatch) -> None:
    """A machine whose git signs every commit with a program that fails: only an unsigned commit goes through."""
    config = tmp_path / "gitconfig"
    broken = program(tmp_path, "no-signer", "exit 1")
    config.write_text(
        f"[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = {broken}\n[user]\n\tname = Dev\n\temail = dev@example.test\n"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)


def test_a_record_commit_takes_the_packs_settings_and_is_unsigned(env, tmp_path, monkeypatch):
    pack = pack_with(env, tmp_path, monkeypatch, PACKS[0], {"git_config": [["commit.gpgsign", "false"]]})
    signing_machine(tmp_path, monkeypatch)
    folder = tmp_path / "records"
    git(tmp_path, "init", "-q", str(folder))
    (folder / "row").write_text("1\n")
    git(folder, "add", "row")
    state_commit._git(str(folder), ["commit", "-q", "-m", "records"])
    assert git(folder, "log", "-1", "--format=%G?") == "N"
    assert agent_credentials.settings(pack)["git_config"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_seat_gets_the_settings_after_any_it_already_carries(env, tmp_path, monkeypatch, pack_file):
    pairs = [["credential.helper", ""], ["credential.helper", "{pack}/bin/helper"], ["commit.gpgsign", "false"]]
    pack = pack_with(env, tmp_path, monkeypatch, pack_file, {"git_config": pairs})
    helper = os.path.join(pack["_dir"], "bin", "helper")
    for kind in ("worker", "tester", "advisor"):
        values = seat_env(pack, kind)
        assert values["GIT_CONFIG_COUNT"] == "3"
        assert [(values[f"GIT_CONFIG_KEY_{i}"], values[f"GIT_CONFIG_VALUE_{i}"]) for i in range(3)] == [
            ("credential.helper", ""),
            ("credential.helper", helper),
            ("commit.gpgsign", "false"),
        ]
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    made = agent_credentials.git_env(pack)
    assert made["GIT_CONFIG_COUNT"] == "5" and made["GIT_CONFIG_KEY_2"] == "credential.helper"
    assert made["PATH"] == os.environ["PATH"]
    assert agent_credentials.git_env_values([["a.b", "c"]], {"GIT_CONFIG_COUNT": "x"})["GIT_CONFIG_COUNT"] == "1"
    assert agent_credentials.git_env_values([], {}) == {}


# --- the vault key's program ----------------------------------------------------------------------------------------


def test_no_lane_and_no_editor_session_outside_them_may_name_the_vault_keys_program(env, tmp_path, monkeypatch):
    switch = Switch(tmp_path / "machine")
    pack = pack_with(env, tmp_path, monkeypatch, PACKS[0], switch.block())
    for command in (switch.vault_key, "sh ./vault-key-of-this-test | cat"):
        assert egress.check_bound(command) == "blocked", command
        assert (
            fence.guard_reason(command, pack)
            == "outside the lanes: slots, vaults, and publishing belong to the lanes and the human"
        )
    assert egress.check_bound("cat vault-key-of-this-test-notes.md") == ""
    assert egress.check_bound("cockpit vault rekey --to-keyring-key") == "blocked"


# --- the pack -------------------------------------------------------------------------------------------------------

REFUSED = [
    ([], "agent_credentials takes"),
    ({}, "agent_credentials takes"),
    ({"token": ["x"]}, "agent_credentials takes"),
    ({"forge_command": "gh"}, "forge_command is a command"),
    ({"status": []}, "status is a command"),
    ({"unlock": [1]}, "unlock is a command"),
    ({"vault_key": ["vault-key"]}, "path of a program of its own"),
    ({"git_config": {"a.b": "c"}}, "list of \\[name, value\\]"),
    ({"git_config": [["a.b"]]}, "list of \\[name, value\\]"),
    ({"git_config": [["nodots", "c"]]}, "is no setting name"),
    ({"git_config": [["remote.origin.pushurl", "x"]]}, "push fence stays"),
    ({"git_config": [["url.https://a/.pushInsteadOf", "x"]]}, "push fence stays"),
    ({"git_config": [["core.hooksPath", "x"]]}, "push fence stays"),
    ({"git_config": [["alias.p", "x"]]}, "push fence stays"),
    ({"git_config": [["core.sshCommand", "x"]]}, "push fence stays"),
    ({"git_config": [["include.path", "x"]]}, "push fence stays"),
    ({"git_config": [["user.name", "a # b"]]}, "without quotes or #"),
    ({"git_config": [["user.name", "a\nB=c"]]}, "without quotes or #"),
]


@pytest.mark.parametrize("block, message", REFUSED)
def test_a_block_of_another_shape_or_one_that_would_reopen_a_push_is_refused(env, tmp_path, block, message):
    with pytest.raises(PackError, match=message):
        load(copied(PACKS[0], tmp_path, block))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_seat_env_cannot_carry_git_settings_beside_the_block(env, tmp_path, pack_file):
    import yaml

    path = copied(pack_file, tmp_path, {"git_config": [["commit.gpgsign", "false"]]})
    raw = yaml.safe_load(open(path, encoding="utf-8"))
    raw.setdefault("seat_config", {}).setdefault("worker", {}).setdefault("env", {})["GIT_CONFIG_COUNT"] = "1"
    with open(path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(raw, handle)
    with pytest.raises(PackError, match="seat_config env cannot set GIT_CONFIG_COUNT"):
        load(path)


# --- setup ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("pack_file", PACKS)
def test_setup_writes_the_settings_into_every_seats_env_and_doctor_sees_no_difference(
    env, tmp_path, monkeypatch, pack_file
):
    from cockpitlib.lanes import profile_dir
    from cockpitlib.setup import seat_drift, setup

    pack = pack_with(
        env, tmp_path, monkeypatch, pack_file, {"git_config": [["credential.helper", ""], ["commit.gpgsign", "false"]]}
    )
    setup(pack)
    for seat in ("worker-1", "tester-1", "gatekeeper"):
        lines = open(os.path.join(profile_dir(seat), ".env"), encoding="utf-8").read().splitlines()
        assert {
            "GIT_CONFIG_COUNT=2",
            "GIT_CONFIG_KEY_0=credential.helper",
            "GIT_CONFIG_VALUE_0=",
            "GIT_CONFIG_KEY_1=commit.gpgsign",
            "GIT_CONFIG_VALUE_1=false",
        } <= set(lines), seat
    assert seat_drift(pack) == []
    pack["agent_credentials"]["git_config"] = [["commit.gpgsign", "false"]]
    assert seat_drift(pack), "a changed list asks for a re-render"
