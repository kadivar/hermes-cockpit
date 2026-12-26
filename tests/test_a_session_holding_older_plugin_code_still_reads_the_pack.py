# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A plugin is updated while a session runs: its pack validator is read from disk again on each load, but the modules
that validator imports stay as the session first imported them. A pack using a key the new code added was then refused,
and the session lost every tool that changes anything."""

import os
import sys

import pytest

from cockpitlib import pack as pack_module
from cockpitlib.egress import check_tool

VALIDATOR = """import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from stale_rules import check


def validate(block, pack_dir):
    return check(block)
"""

RULES = """KNOWN = {known}


def check(block):
    unknown = sorted(set(block) - KNOWN)
    if unknown:
        raise ValueError("unknown keys: " + ", ".join(unknown))
    return block
"""


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    folder = tmp_path / "other"
    (folder / "lib").mkdir(parents=True)
    (folder / "cockpit_pack.py").write_text(VALIDATOR, encoding="utf-8")
    monkeypatch.setattr(pack_module, "plugin_dir", lambda _data, _name: str(folder))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    yield folder
    sys.modules.pop("stale_rules", None)
    while str(folder / "lib") in sys.path:
        sys.path.remove(str(folder / "lib"))


def rules(folder, *known):
    (folder / "lib" / "stale_rules.py").write_text(RULES.format(known=set(known)), encoding="utf-8")


def load(block):
    data = {"plugins": {"other": block}, "_dir": "."}
    pack_module._plugin_blocks(data)
    return data["plugins"]["other"]


def test_a_key_the_updated_plugin_added_loads_in_the_running_session(plugin):
    rules(plugin, "a")
    assert load({"a": 1}) == {"a": 1}
    held = sys.modules["stale_rules"]
    rules(plugin, "a", "b")
    assert load({"a": 1, "b": 2}) == {"a": 1, "b": 2}
    assert sys.modules["stale_rules"] is held  # the rest of the session keeps the code it started with


def test_a_block_the_code_on_disk_refuses_too_is_still_refused(plugin):
    rules(plugin, "a")
    load({"a": 1})
    with pytest.raises(pack_module.PackError, match="plugins.other: unknown keys: c"):
        load({"c": 3})
    assert os.path.isfile(plugin / "lib" / "stale_rules.py")


def test_the_refusal_names_what_failed_to_load(monkeypatch, tmp_path):
    broken = tmp_path / "pack.yaml"
    broken.write_text("name: [broken\n", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(broken))
    said = check_tool("terminal", {"command": "git status"})
    assert said.startswith("pack unreadable") and "not valid YAML" in said and "restart" in said
