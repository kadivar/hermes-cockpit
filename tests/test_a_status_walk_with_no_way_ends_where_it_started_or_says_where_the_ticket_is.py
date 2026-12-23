# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A status walk that finds no way never leaves the ticket somewhere it cannot say: it is walked back to the start, or the
error names the status it is stuck at."""

import pytest

from cockpitlib.trackers.walk import NoWay, Walk


def _walk(graph, start="A", category="new"):
    """A walk over a fake tracker: `graph` maps a status to its moves, each a (status, category) pair."""
    state = {"at": start, "taken": []}

    def look():
        return None, graph.get(state["at"], [])

    def take(row):
        state["at"] = row[0]
        state["taken"].append(row[0])
        return f"now {row[0]}"

    walk = Walk(start, category, graph.get(start, []), look, take, lambda row: row[0], lambda row: row[1])
    return walk, state


def test_a_ticket_with_no_moves_at_all_is_not_moved_and_the_error_names_the_start():
    walk, state = _walk({"A": []})

    with pytest.raises(NoWay) as error:
        walk.run()

    assert state["taken"] == []
    assert error.value.tried == []
    assert error.value.at == "A"


def test_a_dead_end_with_no_way_back_stops_the_walk_and_names_where_the_ticket_is_stuck():
    graph = {"A": [("B", "indeterminate"), ("C", "indeterminate")], "B": [], "C": [("A", "new")]}
    walk, state = _walk(graph)

    with pytest.raises(NoWay) as error:
        walk.run()

    # B was entered and offers no move back, so C (a sibling) cannot be reached and the ticket cannot be walked home
    assert state["taken"] == ["B"]
    assert error.value.tried == ["B"]
    assert error.value.at == "B"
    assert "no way back" in str(error.value)


def test_a_walk_that_finds_nothing_walks_the_ticket_back_to_the_start():
    graph = {
        "A": [("B", "indeterminate"), ("C", "indeterminate")],
        "B": [("A", "new")],
        "C": [("A", "new")],
    }
    walk, state = _walk(graph)

    with pytest.raises(NoWay) as error:
        walk.run()

    assert error.value.tried == ["B", "C"]
    assert state["taken"] == ["B", "A", "C", "A"]
    assert state["at"] == "A"
    assert error.value.at == "A"
