# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Setup writes only what it owns into a config and a seat, and a config edit never loses a line a person wrote.

A backup holds no secret value, a config that cannot be read is left as it is, a provider plugin is linked but never
enabled in the root config, a text edit keeps a trailing blank line out of the result, and a copied script keeps its mode.
"""

import json
import os
import stat

import pytest
import yaml

from cockpitlib import setup
from cockpitlib.lanes import profile_dir
from cockpitlib.pack import load
from cockpitlib.paths import hermes_home
from tests.support.both_packs import PACKS


def test_a_seat_backup_copies_the_files_the_seat_has_and_keeps_no_secret_value(bare):
    folder = profile_dir("worker-1")
    os.makedirs(folder)
    with open(os.path.join(folder, "config.yaml"), "w", encoding="utf-8") as handle:
        handle.write("model: demo\n")
    with open(os.path.join(folder, ".env"), "w", encoding="utf-8") as handle:
        handle.write("# a note\nTOKEN_A=secret-value-1\n\nOTHER=2\n")
    dest = setup._back_up_seat("worker-1", "stamp-1")
    assert sorted(os.listdir(dest)) == [".env", "config.yaml"], "a file the seat does not have is not invented"
    kept = open(os.path.join(dest, ".env"), encoding="utf-8").read()
    assert kept == "# a note\nTOKEN_A=\n\nOTHER=\n" and "secret-value" not in kept
    assert stat.S_IMODE(os.stat(os.path.join(dest, ".env")).st_mode) == 0o600


def test_a_seat_config_that_cannot_be_read_as_yaml_is_rendered_as_it_is(tmp_path):
    current = tmp_path / "config.yaml"
    current.write_text("model: [unclosed\n", encoding="utf-8")
    assert setup._with_stamped("model: demo\n", str(current)) == "model: demo\n"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_without_agent_arguments_leaves_no_agent_argument_line_in_a_seat_env(bare, pack_file):
    pack = load(pack_file)
    pack["agent"] = {}
    env_path = os.path.join(profile_dir("worker-1"), ".env")
    os.makedirs(os.path.dirname(env_path))
    with open(env_path, "w", encoding="utf-8") as handle:
        handle.write("HERMES_CURSOR_AGENT_ARGS=--old\nMINE=1\n")
    setup._write_seat_env(pack, "worker-1", env_path, "worker")
    lines = open(env_path, encoding="utf-8").read().splitlines()
    assert "COCKPIT_LANE=worker-1" in lines and "MINE=1" in lines
    assert not any(line.startswith("HERMES_CURSOR_AGENT_ARGS=") for line in lines)


def test_a_provider_plugin_of_the_root_is_linked_and_never_enabled_in_the_root_config(bare, tmp_path):
    for name in ("tracer", "viewer"):
        os.makedirs(tmp_path / name)
    config = os.path.join(hermes_home(), "config.yaml")
    with open(config, "w", encoding="utf-8") as handle:
        handle.write("model: demo\n")
    pack = {
        "extra_plugins": [
            {"name": "tracer", "path": str(tmp_path / "tracer"), "where": ["root"], "provider": True},
            {"name": "viewer", "path": str(tmp_path / "viewer"), "where": ["root"], "provider": False},
        ]
    }
    setup._root_plugins(pack)
    assert os.path.islink(os.path.join(hermes_home(), "plugins", "model-providers", "tracer"))
    assert os.path.islink(os.path.join(hermes_home(), "plugins", "viewer"))
    assert yaml.safe_load(open(config, encoding="utf-8"))["plugins"]["enabled"] == ["viewer"]


def _tree(root, files):
    for name, text in files.items():
        path = root / name
        os.makedirs(path.parent, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(root)


def test_a_soul_is_the_kinds_template_alone_when_the_plugin_has_no_common_rules(tmp_path, monkeypatch):
    files = {"souls/worker.md": "You are {{LANE}} on slot {{SLOT}}.\n"}
    monkeypatch.setattr(setup, "plugin_root", lambda: _tree(tmp_path, files))
    assert setup._soul(None, "worker-3", "worker") == "You are worker-3 on slot 3.\n"
    files["souls/_common.md"] = "Shared rule.\n"
    assert setup._soul(None, "worker-3", "worker") == "You are worker-3 on slot 3.\n\nShared rule.\n"


def test_a_config_line_that_is_not_a_key_is_kept_and_does_not_start_a_section():
    text = "a stray line: 1\nkanban:\n  keep: 1\n"
    merged = setup._merge_kanban(text)
    assert merged.splitlines()[0] == "a stray line: 1"
    assert yaml.safe_load("\n".join(merged.splitlines()[1:])) == {
        "kanban": {"keep": 1, "auto_decompose": False, "review_dispatch": False}
    }


def test_a_second_kanban_block_is_folded_in_and_the_first_one_keeps_its_nested_keys():
    text = "kanban:\n  keep:\n    deeper: x\nmodel: m\nkanban:\n  # a note\n  extra: 2\n"
    merged = setup._merge_kanban(text)
    assert merged.count("kanban:") == 1
    assert yaml.safe_load(merged) == {
        "kanban": {"keep": {"deeper": "x"}, "extra": 2, "auto_decompose": False, "review_dispatch": False},
        "model": "m",
    }


def test_a_kanban_edit_of_a_config_ending_in_a_blank_line_ends_in_one_newline():
    merged = setup._merge_kanban("kanban:\n  x: 1\nmodel: m\n\n")
    assert merged == "kanban:\n  review_dispatch: false\n  auto_decompose: false\n  x: 1\nmodel: m\n"


def test_a_hook_registered_into_a_config_ending_in_a_blank_line_ends_in_one_newline():
    hook = os.path.join(setup.plugin_root(), "hooks", "resume-context.sh")
    merged = setup._ensure_resume("hooks:\n  other: 1\nmodel: m\n\n")
    assert merged == f"hooks:\n  other: 1\n  pre_llm_call:\n    - command: {hook}\nmodel: m\n"


def test_a_plugins_block_without_an_enabled_list_gets_one_and_ends_in_one_newline():
    merged = setup._ensure_plugin("plugins:\n  clone_timeout_seconds: 1\nmodel: m\n\n")
    assert merged == "plugins:\n  enabled:\n    - cockpit\n  clone_timeout_seconds: 1\nmodel: m\n"


def test_an_enabled_list_gets_the_plugin_after_the_others_and_the_text_ends_in_one_newline():
    merged = setup._ensure_plugin("plugins:\n  enabled:\n    - other\nmodel: m\n\n")
    assert merged == "plugins:\n  enabled:\n    - other\n    - cockpit\nmodel: m\n"


def test_the_cron_scripts_are_copied_with_their_own_mode_and_folders_are_left_out(bare, tmp_path, monkeypatch):
    root = tmp_path / "plugin"
    (root / "cron" / "old").mkdir(parents=True)
    (root / "cron" / "plain.sh").write_text("echo plain\n", encoding="utf-8")
    (root / "cron" / "runs.sh").write_text("echo runs\n", encoding="utf-8")
    os.chmod(root / "cron" / "plain.sh", 0o644)
    os.chmod(root / "cron" / "runs.sh", 0o755)
    monkeypatch.setattr(setup, "plugin_root", lambda: str(root))
    dest = setup._crons(None)
    assert sorted(os.listdir(dest)) == ["plain.sh", "runs.sh"]
    assert not os.access(os.path.join(dest, "plain.sh"), os.X_OK)
    assert os.access(os.path.join(dest, "runs.sh"), os.X_OK)


def test_a_plugin_without_a_cron_folder_leaves_the_scripts_folder_empty(bare, tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "plugin_root", lambda: str(tmp_path / "plugin"))
    dest = setup._crons(None)
    assert os.path.isdir(dest) and os.listdir(dest) == []


def test_an_approval_of_a_hook_script_that_does_not_exist_records_no_script_time(bare, tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "plugin_root", lambda: str(tmp_path / "plugin"))
    path = setup._allow_hook_at(str(tmp_path))
    approval = json.load(open(path, encoding="utf-8"))["approvals"][0]
    assert approval["command"] == str(tmp_path / "plugin" / "hooks" / "egress.py")
    assert approval["event"] == "pre_tool_call" and approval["script_mtime_at_approval"] is None
