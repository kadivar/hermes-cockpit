# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pack value of the wrong shape is refused by the check that owns it, with the key in the words, and a value of
the right shape is read as written: toggles, stores, provider blocks, the IDE, the agent, the re-review text, the
MCP servers a seat is given, where the agent starts and where the repos are."""

import copy
import os
import re
import shutil

import pytest
import yaml

from cockpitlib.errors import PackError
from cockpitlib.pack import agent_launch, check_repos, load, mcp_config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def written(env, tmp_path):
    """`written(change)` loads a copy of the first fixture pack whose pack.yaml has the change applied to its top keys."""
    copied = tmp_path / "packs" / "acme"
    shutil.copytree(os.path.join(ROOT, "packs", "acme"), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))

    def write(change: dict) -> dict:
        changed = copy.deepcopy(raw)
        changed.update(copy.deepcopy(change))
        (copied / "pack.yaml").write_text(yaml.safe_dump(changed, sort_keys=False), encoding="utf-8")
        return load(str(copied / "pack.yaml"))

    write.raw = raw
    return write


def _refused(written, change: dict, message: str) -> None:
    with pytest.raises(PackError, match=re.escape(message)):
        written(change)


def test_a_toggle_that_is_not_a_mapping_is_refused_by_name(written):
    slots = written.raw["slots"]
    _refused(written, {"slots": {**slots, "toggles": {"mail": "on"}}}, "slots.toggles.mail is {on, off, status}")
    _refused(
        written, {"slots": {**slots, "toggles": {"mail": {"on": ["x"]}}}}, "slots.toggles.mail is {on, off, status}"
    )


def test_a_store_that_has_a_probe_and_no_capacity_is_read_as_written(written):
    slots = {**written.raw["slots"], "stores": [{"name": "db", "probe": ["bin/probe", "{slot}"]}]}
    pack = written({"slots": slots})
    assert pack["slots"]["stores"] == [{"name": "db", "probe": ["bin/probe", "{slot}"]}]


def test_the_provider_blocks_are_refused_when_they_are_not_what_the_lanes_read(written):
    providers = written.raw["providers"]
    coding = {**providers["coding"], "lane_transcript_glob": "transcripts/all.jsonl"}
    _refused(written, {"providers": {**providers, "coding": coding}}, "must name {card} or {card_slug}")
    _refused(written, {"providers": {**providers, "chat": "chat-tool"}}, "providers.chat must be a mapping")
    coding["lane_transcript_glob"] = "transcripts/{card}.jsonl"
    assert written({"providers": {**providers, "coding": coding}})["providers"]["coding"]["lane_transcript_glob"] == (
        "transcripts/{card}.jsonl"
    )


def test_the_ide_and_the_agent_blocks_are_refused_when_they_are_not_mappings_and_flags(written):
    _refused(written, {"ide": ["code", "{ticket}"]}, "ide must be a mapping")
    _refused(written, {"agent": {"home": "homes/acme", "cursor_hooks": "yes"}}, "agent.cursor_hooks is true or false")
    assert written({"agent": {"home": "homes/acme", "cursor_hooks": True}})["agent"]["cursor_hooks"] is True


def test_a_re_review_text_is_refused_when_it_is_blank_or_asks_for_a_field_the_card_does_not_have(written):
    forge = written.raw["forge"]
    _refused(written, {"forge": {**forge, "rereview_job": "   "}}, "forge.rereview_job: empty")
    _refused(written, {"forge": {**forge, "rereview_job": "Look at {nothing_like_this}"}}, "forge.rereview_job")
    assert written({"forge": {**forge, "rereview_job": "Look again at {repo}#{number}"}})["forge"]["rereview_job"]


def test_a_seat_is_given_each_mcp_server_in_the_shape_its_kind_needs():
    data = {
        "seat_config": {"_common": {"mcp": ["local", "remote"]}, "reviewer": {"mcp": ["open", "local", "keyed"]}},
        "mcp_servers": {
            "local": {"command": ["bin/serve", "--stdio"]},
            "remote": {"url": "https://docs.example.test/mcp", "headers_env": {"Authorization": "DOCS_TOKEN"}},
            "open": {"url": "https://open.example.test/mcp"},
            "keyed": {
                "command": ["bin/keyed"],
                "env_keys": ["KEYED_TOKEN"],
                "include_tools": ["read"],
                "exclude_tools": ["write"],
            },
        },
    }
    assert mcp_config(data, "reviewer") == {
        "local": {"command": "bin/serve", "args": ["--stdio"]},
        "remote": {"url": "https://docs.example.test/mcp", "headers": {"Authorization": "${DOCS_TOKEN}"}},
        "open": {"url": "https://open.example.test/mcp"},
        "keyed": {
            "command": "bin/keyed",
            "args": [],
            "env": {"KEYED_TOKEN": "${KEYED_TOKEN}"},
            "tools": {"include": ["read"], "exclude": ["write"]},
        },
    }
    assert list(mcp_config(data, "worker")) == ["local", "remote"]  # only the servers every seat has


def test_the_agent_starts_where_the_pack_says_and_names_its_workspace_once(tmp_path, bare):
    home = str(tmp_path / "agent-home")
    os.makedirs(home)
    absolute = agent_launch({"agent": {"home": home, "add_dirs": ["extra"], "args": []}})
    assert absolute["home"] == os.path.realpath(home)
    assert absolute["args"] == [
        "--workspace",
        os.path.realpath(home),
        "--add-dir",
        os.path.join(os.path.realpath(home), "extra"),
    ]
    named = agent_launch({"agent": {"home": home, "args": ["--workspace", "/elsewhere"]}})
    assert named["args"] == ["--workspace", "/elsewhere"]  # the pack's own --workspace stays the only one
    none = agent_launch({"agent": {"args": ["--quiet"]}})
    assert none["home"] == "" and none["args"] == ["--quiet"] and none["add_dirs"] == []


def test_a_repo_listed_by_an_absolute_path_is_found_there_and_missing_when_it_is_not(tmp_path):
    here = tmp_path / "api"
    here.mkdir()
    check_repos({"repos": {"repos": [{"name": "api", "path": str(here)}]}}, str(tmp_path / "unused-root"))
    with pytest.raises(PackError, match=re.escape(f"repo web: missing {tmp_path / 'web'}")):
        check_repos({"repos": {"repos": [{"name": "web", "path": str(tmp_path / "web")}]}}, str(tmp_path))
