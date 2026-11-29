# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A code-host token that is refused check runs (a fine-grained personal access token, whatever its permissions): a
commit's checks are read from its workflow runs, their jobs and its statuses. Only that refusal switches, and nothing
unread, unfinished or missing counts as green. Over both fixture packs."""

import json
import subprocess

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.forges.github import GitHubForge
from cockpitlib.pack import load
from tests.support.both_packs import PACKS

SHA = "a" * 40
REFUSAL = "gh: Resource not accessible by personal access token (HTTP 403)"


def run(ident, name="ci", status="completed", conclusion="success", **extra) -> dict:
    return {
        "id": ident,
        "name": name,
        "workflow_id": 1,
        "event": "pull_request",
        "run_number": ident,
        "run_attempt": 1,
        "status": status,
        "conclusion": conclusion,
        **extra,
    }


def job(name, status="completed", conclusion="success") -> dict:
    return {"name": name, "status": status, "conclusion": conclusion}


class Host:
    """The code host behind `gh api`: check runs refused (or failing as told), workflow runs, jobs and statuses."""

    def __init__(self, runs=(), jobs=None, statuses=(), check_runs=REFUSAL, broken="", totals=None):
        self.runs, self.jobs, self.statuses = list(runs), jobs or {}, list(statuses)
        self.check_runs, self.broken, self.totals, self.asked = check_runs, broken, totals or {}, []

    def __call__(self, argv, **_kwargs):
        path = argv[2]
        self.asked.append(path)
        if self.broken and self.broken in path:
            return subprocess.CompletedProcess(argv, 1, "", "gh: Server Error (HTTP 500)")
        if "/check-runs" in path:
            if isinstance(self.check_runs, str):
                return subprocess.CompletedProcess(argv, 1, "", self.check_runs)
            return self._answer(argv, {"check_runs": self.check_runs})
        if "/jobs" in path:
            ident = int(path.split("/runs/")[1].split("/")[0])
            rows = self.jobs.get(ident, [])
            return self._answer(argv, {"total_count": self.totals.get(ident, len(rows)), "jobs": rows})
        if "actions/runs?" in path:
            return self._answer(
                argv, {"total_count": self.totals.get("runs", len(self.runs)), "workflow_runs": self.runs}
            )
        return self._answer(argv, {"statuses": self.statuses})

    @staticmethod
    def _answer(argv, body):
        return subprocess.CompletedProcess(argv, 0, json.dumps(body), "")


@pytest.fixture(params=PACKS)
def checks(env, request, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", request.param)
    pack = load(request.param)
    return lambda host: GitHubForge(pack, runner=host).checks("api", SHA)


def test_refused_check_runs_with_a_failed_job_name_it(checks):
    host = Host(runs=[run(7, conclusion="failure")], jobs={7: [job("lint"), job("unit", conclusion="failure")]})
    assert checks(host) == ["unit: failure"]
    assert any("head_sha=" + SHA in path for path in host.asked)


def test_refused_check_runs_with_everything_green_are_green(checks):
    host = Host(
        runs=[run(7)],
        jobs={7: [job("lint"), job("docs", conclusion="skipped")]},
        statuses=[{"context": "deploy-preview", "state": "success"}],
    )
    assert checks(host) == []


@pytest.mark.parametrize(
    "host, said",
    [
        (Host(), ["no checks reported"]),
        (Host(runs=[run(7, status="queued", conclusion=None)]), ["ci: queued"]),
        (Host(runs=[run(7, status="in_progress", conclusion=None)], jobs={7: [job("lint")]}), ["ci: in_progress"]),
        (Host(runs=[run(7, conclusion="startup_failure")]), ["ci: startup_failure"]),
        (Host(runs=[run(7, conclusion="cancelled")], jobs={7: [job("lint")]}), ["ci: cancelled"]),
        (Host(runs=[run(7)], jobs={7: [job("lint", status="in_progress", conclusion=None)]}), ["lint: in_progress"]),
        (Host(runs=[run(7)], jobs={7: [job("flaky", conclusion="failure")]}), ["flaky: failure"]),
        (Host(statuses=[{"context": "deploy-preview", "state": "pending"}]), ["deploy-preview: pending"]),
        (
            Host(runs=[run(7)], jobs={7: [job("lint")]}, totals={"runs": 101}),
            ["workflow runs: 101 reported, only 1 read"],
        ),
        (Host(runs=[run(7)], jobs={7: [job("lint")]}, totals={7: 120}), ["ci: jobs: 120 reported, only 1 read"]),
    ],
)
def test_nothing_unread_unfinished_or_missing_is_green(checks, host, said):
    assert checks(host) == said


def test_only_the_newest_run_of_a_workflow_and_trigger_counts(checks):
    superseded = run(7, conclusion="failure")
    again = run(8)
    other_trigger = run(6, name="ci on push", event="push", conclusion="failure")
    host = Host(
        runs=[superseded, again, other_trigger], jobs={8: [job("unit")], 6: [job("push-unit", conclusion="failure")]}
    )
    assert checks(host) == ["push-unit: failure"]
    assert not any("/runs/7/jobs" in path for path in host.asked)


@pytest.mark.parametrize("broken", ["/check-runs", "actions/runs?", "/jobs", "/status"])
def test_a_read_that_fails_otherwise_is_an_error_and_never_an_answer(checks, broken):
    host = Host(runs=[run(7)], jobs={7: [job("unit")]}, broken=broken)
    with pytest.raises(CockpitError, match="500"):
        checks(host)


@pytest.mark.parametrize(
    "refusal", ["gh: Resource not accessible by integration (HTTP 403)", "gh: Not Found (HTTP 404)"]
)
def test_another_refusal_does_not_switch_to_the_workflow_runs(checks, refusal):
    host = Host(runs=[run(7)], jobs={7: [job("unit")]}, check_runs=refusal)
    with pytest.raises(CockpitError):
        checks(host)
    assert not any("actions/runs" in path for path in host.asked)


def test_a_token_that_reads_check_runs_asks_no_workflow_run(checks):
    host = Host(check_runs=[job("unit", conclusion="failure"), job("lint")])
    assert checks(host) == ["unit: failure"]
    assert not any("actions/runs" in path for path in host.asked)
