# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An intent file that is cut off or is not JSON is no intent: loading it says there is none, and the listing of the
ticket's intents leaves it out and still lists the others."""

import json
import os

import pytest

from cockpitlib import intents


def _write(iid: str, text: str) -> str:
    path = intents.path_of(iid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def test_an_intent_file_cut_off_mid_record_is_read_as_no_intent(bare):
    path = _write("TASK-1001/001-push-branch", '{"id": "TASK-1001/001-push-bra')

    assert intents._read(path) is None
    with pytest.raises(FileNotFoundError, match="no intent TASK-1001/001-push-branch"):
        intents.load("TASK-1001/001-push-branch")


def test_a_ticket_lists_its_intents_without_the_file_that_is_not_json(bare):
    _write("TASK-1001/001-push-branch", "this is not json")
    _write(
        "TASK-1001/002-push-branch",
        json.dumps(
            {
                "id": "TASK-1001/002-push-branch",
                "ticket": "TASK-1001",
                "type": "push-branch",
                "status": "pending",
                "payload": {"repo": "api", "branch": "fix-totals"},
            }
        ),
    )

    assert [row["id"] for row in intents.all_intents("TASK-1001")] == ["TASK-1001/002-push-branch"]
