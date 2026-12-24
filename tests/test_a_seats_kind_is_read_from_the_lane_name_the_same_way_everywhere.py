# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The kind of a seat is what stands before the first dash of its lane name. Pinned where a refusal hangs on it."""

import pytest

from cockpitlib import approval_gate, egress

LANES = ["", "worker", "worker-2", "worker-", "tester-1", "reviewer-1", "intake", "-x", "a-b-c", "-"]
KINDS = ["", "worker", "worker", "worker", "tester", "reviewer", "intake", "", "a", ""]
PACK = {"egress": {"git_deny": {}, "role_deny": {"worker": ["forbidden-word"], "a": ["forbidden-word"]}}}


@pytest.mark.parametrize("lane, kind", zip(LANES, KINDS))
def test_the_browser_seats_are_told_by_the_kind(lane, kind, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", lane)

    assert approval_gate.guards("terminal") is (kind == "tester")


@pytest.mark.parametrize("lane, kind", zip(LANES, KINDS))
def test_delegating_is_told_by_the_kind(lane, kind, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", lane)
    refused = bool(kind) and kind not in egress.DELEGATE_SEATS

    assert (egress.check_delegate({}) == "this seat does not delegate") is refused


@pytest.mark.parametrize("lane, kind", zip(LANES, KINDS))
def test_the_patterns_of_a_seat_are_told_by_the_kind(lane, kind, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", lane)

    assert bool(egress._role_deny(["a forbidden-word"], PACK)) is (kind in ("worker", "a"))
