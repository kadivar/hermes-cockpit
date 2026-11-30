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
            return self._page(argv, "check_runs", self.check_runs, path)
        if "/jobs" in path:
            ident = int(path.split("/runs/")[1].split("/")[0])
            rows = self.jobs.get(ident, [])
            return self._answer(argv, {"total_count": self.totals.get(ident, len(rows)), "jobs": rows})
        if "actions/runs?" in path:
            return self._answer(
                argv, {"total_count": self.totals.get("runs", len(self.runs)), "workflow_runs": self.runs}
            )
        if path.split("?")[0].endswith("/status"):
            return self._page(argv, "statuses", self.statuses, path)
        return self._answer(argv, {"sha": SHA})

    def _page(self, argv, key, rows, path):
        page = int(path.rsplit("page=", 1)[1])
        return self._answer(
            argv, {"total_count": self.totals.get(key, len(rows)), key: rows[(page - 1) * 100 : page * 100]}
        )

    @staticmethod
    def _answer(argv, body):
        return subprocess.CompletedProcess(argv, 0, json.dumps(body), "")

from cockpitlib.forges.github import APPS_UNKNOWN


@pytest.fixture(params=PACKS)
def checks(env, request, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", request.param)
    pack = load(request.param)
    return lambda host, sha=SHA: GitHubForge(pack, runner=host).checks("api", sha)


def test_refused_check_runs_with_a_failed_job_name_it(checks):
    host = Host(runs=[run(7, conclusion="failure")], jobs={7: [job("lint"), job("unit", conclusion="failure")]})
    assert checks(host) == ["unit: failure", APPS_UNKNOWN]
    assert any("head_sha=" + SHA in path for path in host.asked)


def test_refused_check_runs_are_never_green_even_when_everything_read_is(checks):
    host = Host(
        runs=[run(7)],
        jobs={7: [job("lint"), job("docs", conclusion="skipped")]},
        statuses=[{"context": "deploy-preview", "state": "success"}],
    )
    assert checks(host) == [APPS_UNKNOWN]


@pytest.mark.parametrize(
    "host, said",
    [
        (Host(), ["workflow runs: none read for this commit", "no checks reported"]),
        (
            Host(statuses=[{"context": "deploy-preview", "state": "success"}]),
            ["workflow runs: none read for this commit"],
        ),
        (Host(runs=[run(7, status="queued", conclusion=None)]), ["ci: queued"]),
        (Host(runs=[run(7, status="in_progress", conclusion=None)], jobs={7: [job("lint")]}), ["ci: in_progress"]),
        (Host(runs=[run(7, conclusion="startup_failure")]), ["ci: startup_failure"]),
        (Host(runs=[run(7, conclusion="cancelled")], jobs={7: [job("lint")]}), ["ci: cancelled"]),
        (Host(runs=[run(7)], jobs={7: [job("lint", status="in_progress", conclusion=None)]}), ["lint: in_progress"]),
        (Host(runs=[run(7)], jobs={7: [job("flaky", conclusion="failure")]}), ["flaky: failure"]),
        (
            Host(runs=[run(7)], jobs={7: [job("lint")]}, statuses=[{"context": "deploy-preview", "state": "pending"}]),
            ["deploy-preview: pending"],
        ),
        (
            Host(runs=[run(7)], jobs={7: [job("lint")]}, totals={"runs": 101}),
            ["workflow runs: 101 reported, only 1 read"],
        ),
        (Host(runs=[run(7)], jobs={7: [job("lint")]}, totals={7: 120}), ["ci: jobs: 120 reported, only 1 read"]),
    ],
)
def test_nothing_unread_unfinished_or_missing_is_green(checks, host, said):
    assert checks(host) == [*said, APPS_UNKNOWN]


def test_a_later_run_of_the_same_workflow_clears_no_earlier_one(checks):
    failed = run(7, conclusion="failure")
    later_all_skipped = run(8, conclusion="skipped")
    host = Host(
        runs=[later_all_skipped, failed],
        jobs={7: [job("unit", conclusion="failure")], 8: [job("unit", conclusion="skipped")]},
    )
    assert checks(host) == ["unit: failure", APPS_UNKNOWN]


def test_a_run_of_another_trigger_at_the_same_commit_counts(checks):
    other_trigger = run(6, name="ci on push", event="push", head_branch="other", conclusion="failure")
    host = Host(runs=[run(8), other_trigger], jobs={8: [job("unit")], 6: [job("push-unit", conclusion="failure")]})
    assert checks(host) == ["push-unit: failure", APPS_UNKNOWN]


def test_a_rerun_is_read_at_its_latest_attempt(checks):
    host = Host(runs=[run(7, run_attempt=2)], jobs={7: [job("unit")]})
    assert checks(host) == [APPS_UNKNOWN]
    assert not any("filter=all" in path for path in host.asked)


def test_a_short_commit_id_is_made_whole_before_its_runs_are_listed(checks):
    host = Host(runs=[run(7)], jobs={7: [job("unit")]})
    assert checks(host, "aaaaaaa") == [APPS_UNKNOWN]
    assert any(path.endswith("commits/aaaaaaa") for path in host.asked)
    assert any("head_sha=" + SHA in path for path in host.asked)


def test_a_commit_the_host_cannot_name_is_an_error(checks):
    class Nameless(Host):
        def __call__(self, argv, **kwargs):
            if argv[2].endswith("commits/aaaaaaa"):
                return self._answer(argv, {})
            return super().__call__(argv, **kwargs)

    with pytest.raises(CockpitError, match="names no commit"):
        checks(Nameless(runs=[run(7)]), "aaaaaaa")


@pytest.mark.parametrize("refused", [True, False])
def test_every_page_of_commit_statuses_is_read(checks, refused):
    statuses = [{"context": f"s{n}", "state": "success"} for n in range(150)]
    statuses[120] = {"context": "late", "state": "failure"}
    host = Host(
        runs=[run(7)], jobs={7: [job("unit")]}, statuses=statuses, check_runs=REFUSAL if refused else [job("unit")]
    )
    assert checks(host) == ["late: failure", *([APPS_UNKNOWN] if refused else [])]


def test_every_page_of_check_runs_is_read(checks):
    runs = [job(f"j{n}") for n in range(130)]
    runs[110] = job("late", conclusion="failure")
    assert checks(Host(check_runs=runs)) == ["late: failure"]


def test_a_listing_longer_than_its_pages_is_not_green(checks):
    host = Host(check_runs=[job("unit")], totals={"statuses": 5}, statuses=[{"context": "a", "state": "success"}])
    assert checks(host) == ["statuses: 5 reported, only 1 read"]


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
