# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs bound, the person's own chat is no pack's seat: it keeps its tools, under every pack's rules."""

from cockpitlib.egress import check_tool


def test_an_ordinary_command_of_ones_own_chat_runs(two_packs, monkeypatch):
    for name in ("COCKPIT_LANE", "COCKPIT_PACK_NAME"):
        monkeypatch.delenv(name, raising=False)
    assert check_tool("terminal", {"command": "ls -la"}) == ""
    assert check_tool("read_file", {"path": "README.md"}) == ""


def test_a_rule_of_either_pack_still_refuses_it(two_packs, monkeypatch):
    for name in ("COCKPIT_LANE", "COCKPIT_PACK_NAME"):
        monkeypatch.delenv(name, raising=False)
    for command in ("fleet drain now", "vaultctl purge all"):
        said = check_tool("terminal", {"command": command})
        assert said.startswith("bravo: " if command.startswith("fleet") else "acme: "), said
    assert check_tool("terminal", {"command": "git push origin main"})
