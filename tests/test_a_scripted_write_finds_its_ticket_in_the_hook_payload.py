# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hermes starts the command hook (hooks/egress.py) without the card in its environment: the card is only in the hook's
payload (`extra.kanban_task_id`). The guard's ticket comes from there too, so a lane's write that the accepted plan
lists passes in the command hook as it does in the plugin hook. A call whose ticket cannot be found is refused and
named as such; the qa folder's own level is never read as a ticket's plan."""

import json
import os
import subprocess
import sys

import pytest

from cockpitlib.pack import load
from tests.support.both_packs import PACKS, ROOT

ORIGIN = {"acme": "staging.acme.test", "bravo": "qa.north.test"}
NEVER = {"acme": "/billing/", "bravo": "/fleet/"}
NO_TICKET = "no ticket for this call: the guard cannot tell which card this run belongs to"


def _lane_card(pack_file, monkeypatch, number: int):
    """A tester card of a ticket whose plan lists one write, and a lane whose environment names no card."""
    from cockpitlib.acts import post_test_plan
    from cockpitlib.kanban import place_card

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    origin = ORIGIN[pack["name"]]
    ticket = f"{pack['tracker']['project']}-{number}"
    post = f"POST https://{origin}/api/items/7/hooks"
    post_test_plan(pack, ticket, f"rows for {pack['name']}\n{post}\nPOST https://{origin}{NEVER[pack['name']]}refund\n")
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "ready", kind="test", ticket=ticket, pack=pack)
    for name in ("COCKPIT_TICKET", "HERMES_KANBAN_TASK", "HERMES_KANBAN_BOARD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COCKPIT_LANE", "tester-1")
    return pack, ticket, card, origin, post


def _code(method: str, url: str) -> str:
    return (
        f'await fetch("{url}", {{method: "{method}", headers: {{"Content-Type": "application/json"}}, '
        "body: JSON.stringify({ok: 1})})"
    )


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_hook_payload_names_the_ticket_of_a_listed_write(env, pack_file, monkeypatch):
    from cockpitlib.acts import _accept_plan
    from cockpitlib.egress import check_tool, guard_ticket

    pack, ticket, card, origin, post = _lane_card(pack_file, monkeypatch, 51)
    hook = {"extra": {"kanban_task_id": card}}
    url = f"https://{origin}/api/items/7/hooks"
    assert check_tool("browser_exec", {"code": _code("POST", url)}, payload=hook) == "the plan is not accepted: " + post
    _accept_plan(ticket, pack)
    assert check_tool("browser_exec", {"code": _code("POST", url)}, payload=hook) == ""
    from cockpitlib.egress import hook_input

    with hook_input(hook):
        assert guard_ticket(pack) == ticket
    other = f"https://{origin}/api/items/8/hooks"
    assert check_tool("browser_exec", {"code": _code("POST", other)}, payload=hook).startswith(
        "the accepted plan does not list that request"
    )
    # an accepted plan never opens a delete or a never-write path
    assert check_tool("browser_exec", {"code": _code("DELETE", url)}, payload=hook) == f"never written: DELETE {url}"
    refund = f"https://{origin}{NEVER[pack['name']]}refund"
    assert check_tool("browser_exec", {"code": _code("POST", refund)}, payload=hook).startswith("never written")
    # the board's name may come from the environment as Hermes leaves it there
    monkeypatch.setenv("HERMES_KANBAN_BOARD", str(pack["board"]))
    assert check_tool("browser_exec", {"code": _code("POST", url)}, payload=hook) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_call_with_no_ticket_is_refused_and_never_reads_the_qa_level(env, pack_file, monkeypatch):
    from cockpitlib.acts import _plan_marker, run_listed
    from cockpitlib.egress import check_tool
    from cockpitlib.errors import CockpitError
    from cockpitlib.paths import qa_of

    pack, ticket, card, origin, post = _lane_card(pack_file, monkeypatch, 52)
    # a plan at the qa folder's own level, listing the very line: it must not count for a call without a ticket
    os.makedirs(qa_of(""), exist_ok=True)
    open(_plan_marker(""), "w", encoding="utf-8").write("{}")
    open(qa_of("", "test-kickoff.md"), "w", encoding="utf-8").write(f"## Scripted writes (staging)\n{post}\n")
    url = f"https://{origin}/api/items/7/hooks"
    assert check_tool("browser_exec", {"code": _code("POST", url)}) == f"{NO_TICKET}: {post}"
    assert check_tool("browser_exec", {"code": _code("POST", url)}, payload={"extra": {"kanban_task_id": ""}}) == (
        f"{NO_TICKET}: {post}"
    )
    with pytest.raises(CockpitError, match="no ticket for this call"):
        run_listed("", post, pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_other_guard_checks_take_the_same_ticket(env, pack_file, monkeypatch):
    from cockpitlib import egress

    pack, ticket, card, origin, post = _lane_card(pack_file, monkeypatch, 53)
    touched = []
    monkeypatch.setattr("cockpitlib.slots.touch_ticket", lambda key: touched.append(key))
    with egress.hook_input({"extra": {"kanban_task_id": card}}):
        egress._touch_slot(pack)
        hint = egress._browser_session("browser_exec", {"code": "1"}, {**pack, "lanes": {"browser_session": True}})
    assert touched == [ticket]
    assert f'"tester-1-{ticket}"' in hint
    # the environment still comes first: a ticket named there is the one used
    monkeypatch.setenv("COCKPIT_TICKET", f"{pack['tracker']['project']}-54")
    with egress.hook_input({"extra": {"kanban_task_id": card}}):
        assert egress.guard_ticket(pack) == f"{pack['tracker']['project']}-54"
    # outside a lane the hook's card is not read
    monkeypatch.delenv("COCKPIT_TICKET")
    monkeypatch.delenv("COCKPIT_LANE")
    with egress.hook_input({"extra": {"kanban_task_id": card}}):
        assert egress.guard_ticket(pack) == ""


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_guard_asks_for_the_card_without_a_log_line_per_call(env, pack_file, monkeypatch):
    from cockpitlib import egress

    pack, ticket, card, origin, post = _lane_card(pack_file, monkeypatch, 55)
    seen = []
    monkeypatch.setattr("cockpitlib.store.log", lambda line: seen.append(line))
    egress._SEEN_SOURCES.clear()
    with egress.hook_input({"extra": {"kanban_task_id": card}}):
        assert egress.guard_ticket(pack) == ticket
    assert seen == []


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_command_hook_as_hermes_starts_it_lets_a_listed_write_through(env, pack_file, monkeypatch):
    from cockpitlib.acts import _accept_plan

    pack, ticket, card, origin, post = _lane_card(pack_file, monkeypatch, 56)
    _accept_plan(ticket, pack)
    hook = os.path.join(ROOT, "hooks", "egress.py")
    child = {key: value for key, value in os.environ.items() if key != "HERMES_KANBAN_TASK"}
    child["PYTHONPATH"] = os.pathsep.join(sys.path)
    child["HERMES_KANBAN_BOARD"] = str(pack["board"])

    def run(url, card_id):
        payload = {
            "hook_event_name": "pre_tool_call",
            "tool_name": "browser_exec",
            "tool_input": {"code": _code("POST", url), "session": f"tester-1-{ticket}"},
            "session_id": "s1",
            "extra": {"kanban_task_id": card_id},
        }
        return subprocess.run(
            [sys.executable, hook], input=json.dumps(payload), capture_output=True, text=True, env=child, check=False
        )

    listed = run(f"https://{origin}/api/items/7/hooks", card)
    assert listed.returncode == 0, listed.stdout + listed.stderr
    unknown = run(f"https://{origin}/api/items/7/hooks", "")
    assert unknown.returncode == 2 and NO_TICKET in unknown.stdout
