# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A lane's own browser code that posts JSON is not a DevTools connection: "application/json" names no CDP endpoint, so
it needs no loan of the human's Chrome. The real endpoints (/json/version and its siblings, a /devtools/ page or browser
socket, a CDP client) and the human browser's port still need one."""

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS

JSON_POST = (
    'await fetch("https://api.example.test/v1/items/42/hooks", {method: "POST", '
    'headers: {"Content-Type": "application/json"}, body: JSON.stringify({url: "https://example.test/hook"})})'
)


def _lane_without_a_loan(pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    pack = load(pack_file)
    monkeypatch.setenv("COCKPIT_TICKET", f"{pack['tracker']['project']}-73")
    return pack


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_json_fetch_in_browser_code_needs_no_loan(env, pack_file, monkeypatch):
    from cockpitlib.egress import _shared_browser, _uses_human_browser, check_tool

    pack = _lane_without_a_loan(pack_file, monkeypatch)
    assert not _uses_human_browser(JSON_POST, pack)
    assert _shared_browser(JSON_POST, pack) == ""
    assert check_tool("browser_exec", {"code": JSON_POST}) == ""
    accept = "fetch('/v1/items', {headers: {'Accept': 'application/json; charset=utf-8'}})"
    assert check_tool("execute_code", {"code": accept}) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_devtools_endpoints_and_the_port_still_need_a_loan(env, pack_file, monkeypatch):
    from cockpitlib.egress import _shared_browser, check_tool

    pack = _lane_without_a_loan(pack_file, monkeypatch)
    port = pack["human_browser_port"]
    reaching = [
        f"curl http://localhost:{port}/json/list",
        f"curl http://127.0.0.1:{port}/json/version",
        "curl http://localhost/json/version",
        "fetch('/json/list').then(r => r.json())",
        "new WebSocket('ws://localhost/devtools/page/0A1B2C')",
        "new WebSocket(endpoint + '/devtools/browser/abc')",
        "browser = await chromium.connect_over_cdp(endpoint)",
        "await puppeteer.connect({browserWSEndpoint: ws})",
        "chrome-remote-interface list",
        "open -a Chrome --args --remote-debugging-pipe",
        f"the human's Chrome listens on {port}",
    ]
    for text in reaching:
        assert _shared_browser(text, pack) != "", text
        assert check_tool("browser_exec", {"code": text}) != "", text
