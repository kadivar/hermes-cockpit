# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Doctor blames a tracker's environment name only when no process of Hermes would have it: a name already set
needs no search, a name the env file exports counts, comment and unnamed lines are no names, and a secrets command
that cannot run blames nothing, since it is not known what it would give."""

import os

import pytest
import yaml

from cockpitlib import doctor
from cockpitlib.paths import hermes_home

PACK = {"tracker": {"kind": "jira", "auth_env": ["T_USER", "T_TOKEN"]}}


@pytest.fixture
def unset(monkeypatch):
    for name in ("T_USER", "T_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def _env_file(text: str) -> None:
    with open(os.path.join(hermes_home(), ".env"), "w", encoding="utf-8") as handle:
        handle.write(text)


def _secrets_command(command: str) -> None:
    config = os.path.join(hermes_home(), "config.yaml")
    data = (yaml.safe_load(open(config, encoding="utf-8")) if os.path.isfile(config) else None) or {}
    data["secrets"] = {"command": {"enabled": True, "command": command}}
    open(config, "w", encoding="utf-8").write(yaml.safe_dump(data))


def test_names_the_process_already_has_are_not_looked_for_anywhere_else(env, monkeypatch):
    monkeypatch.setenv("T_USER", "someone@example.test")
    monkeypatch.setenv("T_TOKEN", "token-value")
    assert doctor._tracker_env_problems(PACK) == []


def test_an_exported_name_counts_and_comments_blank_and_unnamed_lines_do_not(env, unset):
    _env_file(
        "# the tracker's names\n\n   \nnot a setting\nexport T_USER=someone@example.test\n#T_TOKEN=commented-out\nT_TOKEN=\n"
    )
    assert doctor._env_lines_names(open(os.path.join(hermes_home(), ".env"), encoding="utf-8").read()) == {"T_USER"}
    assert doctor._tracker_env_problems(PACK) == ["T_TOKEN"]


@pytest.mark.parametrize("command", ["/no/such/secrets-program", "'a quote that never closes"])
def test_a_secrets_command_that_cannot_run_blames_no_name(env, unset, command):
    _env_file("T_USER=someone@example.test\n")
    assert doctor._tracker_env_problems(PACK) == ["T_TOKEN"]  # no secrets command: the missing name is blamed
    _secrets_command(command)
    assert doctor._hermes_env_names() is None
    assert doctor._tracker_env_problems(PACK) == []
