# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lane, ticket key and pack name: str subclasses, so nothing written changes, each with its one reading rule."""

import glob
import json
import os
import re

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.ids import Lane, PackName, TicketKey
from cockpitlib.paths import segment
from tests.support.both_packs import ROOT


@pytest.mark.parametrize(
    "text", ["", "worker", "worker-2", "worker-", "tester-1", "reviewer-1", "intake", "-x", "a-b-c", "-"]
)
def test_a_lanes_role_is_what_stands_before_its_first_dash(text):
    assert Lane.parse(text).role == text.split("-")[0]
    assert Lane.parse(text) == text and json.dumps({Lane(text): Lane(text)}) == json.dumps({text: text})


@pytest.mark.parametrize("text, slot", [("worker-2", 2), ("worker", 0), ("a-b-c", 0), ("", 0), ("-7", 7)])
def test_a_lanes_slot(text, slot):
    assert Lane(text).slot == slot


@pytest.mark.parametrize(
    "text, role, slot, pack",
    [
        ("worker-2_alpha", "worker", 2, "alpha"),
        ("intake_my-pack", "intake", 0, "my-pack"),
        ("reviewer_alpha", "reviewer", 0, "alpha"),
        ("worker-2", "worker", 2, ""),
        ("_alpha", "_alpha", 0, ""),
    ],
)
def test_a_seat_name_may_end_in_its_pack(text, role, slot, pack):
    lane = Lane.parse(text)
    assert (lane.role, lane.slot, lane.pack) == (role, slot, pack) and str(lane) == text


@pytest.mark.parametrize("given", ["", ".", "..", "a/b", "a\\b", "a\x00", None, 4])
def test_a_ticket_key_is_refused_as_a_path_segment_is(given):
    with pytest.raises(CockpitError) as typed:
        TicketKey(given)
    with pytest.raises(CockpitError) as plain:
        segment(given, "ticket")
    assert str(typed.value) == str(plain.value)
    assert TicketKey("TASK-101") == "TASK-101"


def test_a_pack_name_is_a_slug():
    assert PackName("acme-2") == "acme-2"
    for given in ("", "-a", "Acme", "a b", "a\n", None):
        with pytest.raises(CockpitError, match="bad pack name"):
            PackName(given)


def test_no_kernel_module_reads_a_lanes_role_for_itself():
    own = re.compile(r"""split\(\s*["']-["'](?:\s*,\s*(?:maxsplit\s*=\s*)?1)?\s*\)\[0\]""")
    found = []
    for path in glob.glob(os.path.join(ROOT, "kernel", "cockpitlib", "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as handle:
            for number, line in enumerate(handle, 1):
                name = os.path.basename(path)
                # ids.py holds the rule; demo.py takes the project off its own ticket key, not a role off a lane
                if own.search(line) and name not in ("ids.py", "demo.py") and ".rsplit(" not in line:
                    found.append(f"{name}:{number}")
    assert not found
