# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The usage readers book only what a session really says: a session older than a window stays out of that window, a
provider that names no model or whose sessions carry no cost shows no cost, a session that appears twice in a group is
one session, a provider list that is empty asks Hermes nothing, and a subscription whose reader is down is read directly."""

import os
import sqlite3
import time

import pytest

from cockpitlib import hermes_runtime, plan_windows, usage
from cockpitlib.errors import CockpitError
from cockpitlib.paths import hermes_home


def _sessions(rows) -> None:
    """One seat's state database holding those sessions: (model, started_at, actual cost, estimated cost, tokens)."""
    database = os.path.join(hermes_home(), "profiles", "worker-1", "state.db")
    os.makedirs(os.path.dirname(database), exist_ok=True)
    connection = sqlite3.connect(database)
    connection.execute(
        "create table sessions (title text, model text, started_at real, input_tokens integer, output_tokens integer,"
        " actual_cost_usd real, estimated_cost_usd real, duration_seconds real)"
    )
    for model, started, actual, estimated, tokens in rows:
        connection.execute(
            "insert into sessions values ('work', ?, ?, ?, 0, ?, ?, 60)", (model, started, tokens, actual, estimated)
        )
    connection.commit()
    connection.close()


def test_a_session_older_than_a_window_is_counted_in_the_wider_windows_only(bare):
    now = time.time()
    _sessions([("m1", 1000, None, 2.0, 10), ("m1", now - 3 * 86400, None, 3.0, 20), ("m1", now, None, 5.0, 40)])

    totals = usage.collect({})["totals"]

    assert [totals[name]["sessions"] for name in ("today", "week", "month", "all")] == [1, 2, 2, 3]
    assert [totals[name]["total"] for name in ("today", "week", "month", "all")] == [40, 60, 60, 70]
    assert totals["week"]["cost"] == 8.0


def test_a_provider_with_no_model_or_no_costed_session_shows_no_cost(bare):
    now = time.time()
    _sessions([("m-priced", now, 1.5, None, 5), ("m-free", now, None, None, 5)])
    pack = {
        "providers": {
            "fast": {"hermes_provider": "prov-a", "model": "m-priced"},
            "bare": {"hermes_provider": "prov-b"},
            "free": {"hermes_provider": "prov-c", "model": "m-free"},
            "plain": "not a mapping",
        },
        "roles": {"dev": "fast", "review": "bare", "test": "plain"},
    }

    rows = {row["provider"]: row for row in usage.collect(pack)["providers"]}

    assert set(rows) == {"prov-a", "prov-b", "prov-c"}  # the role that names a non-mapping entry adds no provider
    assert rows["prov-a"]["turns"] == 1 and rows["prov-a"]["cost"] == 1.5 and rows["prov-a"]["approximate"] is False
    assert rows["prov-b"]["turns"] == 0 and "cost" not in rows["prov-b"]
    assert rows["prov-c"]["turns"] == 1 and "cost" not in rows["prov-c"] and rows["prov-c"]["time"] == 60


def test_a_session_seen_twice_in_a_group_is_one_session_with_both_of_its_spans_added():
    rows = [
        {"session": "s1", "input": 10, "output": 5, "seconds": 30, "cost": 0.5},
        {"session": "s1", "input": 1, "output": 2, "seconds": 20, "cost": 0.25},
        {"session": "s2", "input": 4, "output": 0, "seconds": 5, "cost": 0},
    ]

    (group,) = usage._aggregate(rows, lambda row: "all")

    assert group["sessions"] == 2
    assert (group["input"], group["output"], group["seconds"], group["cost"]) == (15, 7, 55.0, 0.75)


def test_no_provider_in_use_asks_hermes_nothing_and_reports_no_window(bare, monkeypatch):
    monkeypatch.setattr(
        hermes_runtime, "run_helper", lambda name, request: pytest.fail("Hermes is asked about no provider")
    )

    assert usage.plan_windows({}, now=1_000, fresh=True) == {"windows": [], "error": "", "unmetered": []}


_SUBSCRIPTION = {
    "providers": {"sub": {"hermes_provider": "claude-subscription"}},
    "roles": {"dev": "sub"},
}


def _hermes_is_down(monkeypatch) -> None:
    def down(name, request):
        raise CockpitError("hermes is down")

    monkeypatch.setattr(hermes_runtime, "run_helper", down)


def test_a_subscription_whose_hermes_reader_is_down_is_read_directly_from_the_plan(bare, monkeypatch):
    _hermes_is_down(monkeypatch)
    window = {"label": "Current session", "used_percent": 41.6, "resets_at": None}
    monkeypatch.setattr(plan_windows, "read", lambda *args, **kwargs: {"windows": [window], "error": ""})

    read = usage.plan_windows(_SUBSCRIPTION, now=1_000, fresh=True)

    assert read["error"] == "" and read["unmetered"] == []
    assert [(row["provider"], row["name"], row["used"]) for row in read["windows"]] == [
        ("claude-subscription", "Current session", 42)
    ]


def test_a_subscription_neither_reader_can_answer_for_names_both_reasons(bare, monkeypatch):
    _hermes_is_down(monkeypatch)
    monkeypatch.setattr(plan_windows, "read", lambda *args, **kwargs: {"windows": [], "error": "no login here"})

    read = usage.plan_windows(_SUBSCRIPTION, now=1_000, fresh=True)

    assert read["windows"] == []
    assert read["error"] == "claude-subscription: hermes is down; direct read: no login here"
