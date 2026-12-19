# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The test flow reads what a run really left: the results of the newest run that has any, the media of a failed row
wherever the link resolves (the run, the ticket's folder or the workspace) and never a link that points nowhere, and a
plan offered before its init comment is not blocked by a board whose index cannot be read."""

import json
import os

import pytest

from cockpitlib import test_flow
from cockpitlib.errors import CockpitError
from cockpitlib.kanban import _index_path
from cockpitlib.paths import qa, workspace

TICKET = "TASK-1001"
RESULTS = test_flow.results_file({})


def _run(number: int, rows=None) -> str:
    """The ticket's run folder with that number, with a results table of those rows when it has any."""
    folder = os.path.join(qa(), TICKET)
    run = os.path.join(folder, test_flow.run_pattern({}).format(n=number))
    os.makedirs(run, exist_ok=True)
    if rows is not None:
        table = ["## Summary", "", "| # | Scenario | Result | Evidence |", "|---|---|---|---|", *rows]
        with open(os.path.join(run, RESULTS), "w", encoding="utf-8") as handle:
            handle.write("# Results\n\n" + "\n".join(table) + "\n")
    return run


def _file(path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(b"x")
    return path


def test_the_results_are_the_newest_runs_that_has_a_results_file_not_an_empty_newer_run(bare):
    _run(1, ["| 1 | login | ✅ Pass | |"])
    _run(2)

    assert "login" in test_flow.results_text({}, TICKET)
    assert test_flow.results_text({}, "TASK-9999") == ""


def test_a_failed_rows_media_is_found_where_its_link_resolves_and_a_link_to_nothing_is_passed_over(bare):
    run = _run(1, ["| 1 | export | ❌ Fail | [gone](evidence/gone.png) [clip](evidence/clip.mp4) [note](notes.txt) |"])
    _file(os.path.join(run, "evidence", "clip.mp4"))

    assert test_flow.failed_media({}, TICKET) == [
        os.path.relpath(os.path.join(run, "evidence", "clip.mp4"), workspace())
    ]


def test_a_failed_rows_media_may_sit_beside_the_ticket_instead_of_inside_its_run(bare):
    run = _run(1, ["| 1 | export | ❌ Fail | [shot](shots/1.png) |"])
    kept = _file(os.path.join(qa(), TICKET, "shots", "1.png"))

    assert test_flow.failed_media({}, TICKET) == [os.path.relpath(kept, workspace())]
    assert not os.path.exists(os.path.join(run, "shots"))


def test_a_failed_row_whose_only_media_link_points_nowhere_is_refused(bare):
    _run(1, ["| 1 | export | ❌ Fail | [shot](evidence/missing.png) |"])

    with pytest.raises(CockpitError, match="row 1 failed without a screenshot or video"):
        test_flow.failed_media({}, TICKET)


def test_a_plan_offered_while_the_board_index_is_unreadable_is_not_held_for_a_missing_init(bare):
    path = _index_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pack = {"board": "main", "testflow": {"test_run_posts": "kickoff"}}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"main": ["not", "a", "table"]}, handle)

    assert test_flow.init_missing(pack, TICKET, "Test plan ready: go?", card="t_abc123") is False
