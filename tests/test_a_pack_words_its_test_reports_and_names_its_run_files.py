# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pack may word a test report its own way (testflow.title, testflow.banners) and name a run's files its own way
(testflow.evidence_dir, plan_file, results_file). The report is written and read back by the same words. A pack that
sets none of them is read by the kernel's own, exactly as before the keys existed."""

import os
import shutil

import pytest
import yaml

from cockpitlib import acts, qaview, record, testflow
from cockpitlib.errors import CockpitError, PackError
from cockpitlib.pack import load
from cockpitlib.paths import qa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (os.path.join(ROOT, "packs", "acme", "pack.yaml"), os.path.join(ROOT, "packs", "bravo", "pack.yaml"))
OWN = {
    "title": "Check report",
    "banners": {"ok": "Passed", "not_ok": "Passed with failures", "in_progress": "Running"},
    "evidence_dir": "proof",
    "plan_file": "plan.md",
    "results_file": "results.md",
}
TICKET = "TASK-100"


def _with(pack_file, tmp_path, monkeypatch, block) -> dict:
    """A copy of the fixture pack whose testflow block also has these keys, bound and loaded."""
    folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), folder)
    data = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    data["testflow"] = {**data["testflow"], **block}
    (folder / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("COCKPIT_PACK", str(folder / "pack.yaml"))
    return load(str(folder / "pack.yaml"))


def _run(pack, text, proof=()) -> str:
    """The ticket's first run folder by the pack's own names, with a results file and proof files; its path."""
    folder = testflow.next_run_dir(pack, os.path.join(qa(), TICKET))
    os.makedirs(os.path.join(folder, testflow.evidence_dir(pack)))
    open(os.path.join(folder, testflow.results_file(pack)), "w", encoding="utf-8").write(text)
    for name in proof:
        open(os.path.join(folder, testflow.evidence_dir(pack), name), "w", encoding="utf-8").write("x")
    return folder


def _table(pack, *rows) -> str:
    lines = ["# Results", "", "## Summary", "", "| # | Scenario | Result | Evidence | Notes |", "|---|---|---|---|---|"]
    for number, result in enumerate(rows, 1):
        lines.append(
            f"| {number} | Scenario {number} | {result} | [shot]({testflow.evidence_dir(pack)}/{number}-shot.png) | |"
        )
    return "\n".join(lines) + "\n"


def _post(body, **payload) -> dict:
    return {"type": "jira-comment", "ticket": TICKET, "payload": {"body": body, **payload}}


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_that_sets_none_of_them_is_read_by_the_kernels_own_words(bare, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    assert not set(pack["testflow"]) & set(OWN)
    assert testflow.title(pack) == testflow.title(None) == "Test Run"
    assert (
        testflow.banners(pack)
        == testflow.banners(None)
        == {"ok": "Tested and Ok", "not_ok": "Tested and Not Ok", "in_progress": "In progress"}
    )
    assert (testflow.evidence_dir(pack), testflow.plan_file(pack), testflow.results_file(pack)) == (
        "evidences",
        "test-scenarios.md",
        "test-results.md",
    )
    assert testflow.BANNERS == ("Tested and Not Ok", "Tested and Ok", "In progress")
    passed = [{"n": 1, "result": "✅ Pass", "evidence": "evidences/1.png"}]
    failed = [*passed, {"n": 2, "result": "❌ Fail", "evidence": "evidences/2.png"}]
    for rows, said in (
        (passed, "Tested and Ok"),
        (failed, "Tested and Not Ok"),
        ([{"n": 1, "result": "Not run"}], "In progress"),
        ([{"n": 1, "result": "✅ Pass", "evidence": "proof/1.png"}], "In progress"),
    ):
        assert testflow.banner(rows) == testflow.banner(rows, pack) == said
    assert testflow.complete(failed) == testflow.complete(failed, pack) == "Tested and Not Ok"
    for payload, final in (
        ({"body": "h2. Test Run 1\nTested and Ok"}, True),
        ({"body": "## Test Run\nTested and Not Ok"}, True),
        ({"body": "Tested and Ok", "probe_title": "Test Run"}, True),
        ({"body": "Tested and Ok", "comment_from": "TASK-100/001"}, True),
        ({"body": "Test Run\nIn progress"}, False),
        ({"body": "Test Runner\nTested and Ok"}, False),
        ({"body": "Check report\nPassed", "probe_title": "Check report"}, False),
    ):
        assert testflow.results_post(payload) is testflow.results_post(payload, pack) is final, payload
    _run(pack, _table(pack, "✅ Pass", "❌ Fail"), ("1-shot.png", "2-shot.png"))
    assert testflow.post_problems(pack, _post("Test Run\nTested and Ok")) == [
        "the post says 'Tested and Ok' but the rows call for 'Tested and Not Ok'"
    ]
    assert testflow.post_problems(pack, _post("Test Run\nTested and Not Ok")) == []
    assert (
        testflow.post_problems(pack, _post("Test Run\nIn progress"))
        == []
        == testflow.post_problems(pack, _post("Passed with failures"))
    )
    shown = qaview.ticket(TICKET, pack)
    assert shown["names"] == {
        "title": "Test Run",
        "results": "test-results.md",
        "evidence": "evidences",
        "plan": "test-scenarios.md",
    }
    assert [file["rel"] for file in shown["runs"][0]["files"]] == ["1-shot.png", "2-shot.png"] and shown["runs"][0][
        "results"
    ]["rows"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_report_is_written_and_read_back_by_the_packs_own_words(bare, pack_file, tmp_path, monkeypatch):
    pack = _with(pack_file, tmp_path, monkeypatch, OWN)
    assert testflow.title(pack) == "Check report" and testflow.banners(pack) == OWN["banners"]
    proof = lambda number: {"n": number, "result": "✅ Pass", "evidence": f"proof/{number}.png"}
    assert testflow.banner([proof(1)], pack) == "Passed"
    assert (
        testflow.banner([proof(1), {"n": 2, "result": "❌ Fail", "evidence": "proof/2.png"}], pack)
        == "Passed with failures"
    )
    assert testflow.banner([{"n": 1, "result": "✅ Pass", "evidence": "evidences/1.png"}], pack) == "Running", (
        "the proof is in the pack's folder"
    )
    with pytest.raises(CockpitError, match="unfinished 1·screenshot"):
        testflow.complete([{"n": 1, "result": "✅ Pass", "evidence": "evidences/1.png"}], pack)
    for payload, final in (
        ({"body": "h2. Check report 1\nPassed"}, True),
        ({"body": "# Check report\nPassed with failures"}, True),
        ({"body": "Passed", "probe_title": "Check report"}, True),
        ({"body": "Check report\nRunning"}, False),
        ({"body": "Check reports\nPassed"}, False),
        ({"body": "Test Run\nTested and Ok", "probe_title": "Test Run"}, False),
        ({"body": "Test Run\nPassed"}, False),
    ):
        assert testflow.results_post(payload, pack) is final, payload
    _run(pack, _table(pack, "✅ Pass", "❌ Fail"), ("1-shot.png", "2-shot.png"))
    # one banner is the other's first words: the post is read by the longer one it gives
    assert testflow.post_problems(pack, _post("Check report\nPassed with failures")) == []
    assert testflow.post_problems(pack, _post("Check report\nPassed")) == [
        "the post says 'Passed' but the rows call for 'Passed with failures'"
    ]
    assert testflow.post_problems(pack, _post("Check report\nRunning")) == []
    assert testflow.post_problems(pack, _post("Test Run\nTested and Ok")) == [], (
        "the kernel's own words are no banner of this pack"
    )


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_runs_files_are_found_under_the_packs_own_names(bare, pack_file, tmp_path, monkeypatch):
    pack = _with(pack_file, tmp_path, monkeypatch, OWN)
    folder = os.path.join(qa(), TICKET)
    run = _run(pack, _table(pack, "✅ Pass", "❌ Fail"), ("1-shot.png", "2-shot.png"))
    open(os.path.join(run, "test-results.md"), "w", encoding="utf-8").write(
        "the kernel's own name, which this pack does not read\n"
    )
    open(os.path.join(folder, "plan.md"), "w", encoding="utf-8").write("# The plan\n")
    assert "Scenario 2" in testflow.results_text(pack, TICKET)
    assert testflow._newest_results(pack, TICKET) == os.path.join(run, "results.md")
    assert testflow.run_not_ready(pack, TICKET, "It is ready for your review.") == []
    assert [os.path.basename(path) for path in testflow.failed_media(pack, TICKET)] == ["2-shot.png"]
    shown = qaview.ticket(TICKET, pack)
    assert shown["names"] == {"title": "Check report", "results": "results.md", "evidence": "proof", "plan": "plan.md"}
    assert [file["rel"] for file in shown["runs"][0]["files"]] == ["1-shot.png", "2-shot.png"]
    assert len(shown["runs"][0]["results"]["rows"]) == 2 and "The plan" in shown["scenarios"]
    assert qaview.index(pack)["tickets"][0]["scenarios"] == 2
    # the failure video of a row belongs under the pack's evidence folder, and the gate looks for it there
    assert testflow.failure_videos(pack, TICKET)["missing"] == [("2", "no video")]
    name = os.path.basename(run)
    made = record.video_path(
        pack, os.path.join(qa(), TICKET, name, "proof", "videos", "s2-empty-export-repro.mp4"), TICKET
    )
    assert made["path"].endswith(os.path.join(name, "proof", "videos", "s2-empty-export-repro.mp4"))
    with pytest.raises(CockpitError, match=r"--out must be qa/<ticket>/<run>/proof/videos/<file>"):
        record.video_path(
            pack, os.path.join(qa(), TICKET, name, "evidences", "videos", "s2-empty-export-repro.mp4"), TICKET
        )
    with pytest.raises(CockpitError, match=r"qa/<ticket>/<run>/proof/videos/<scenario>-<slug>-repro.mp4"):
        record.video_path(pack, "", TICKET)
    os.remove(os.path.join(run, "results.md"))
    with pytest.raises(CockpitError, match=f"{TICKET} has no results.md to read the failed rows from"):
        testflow.failed_media(pack, TICKET, name)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_reader_that_is_handed_no_pack_reads_the_bound_ones_names(bare, pack_file, tmp_path, monkeypatch):
    pack = _with(pack_file, tmp_path, monkeypatch, {"results_file": "results.md", "evidence_dir": "proof"})
    assert testflow.bound()["testflow"]["results_file"] == "results.md"
    assert acts._results_path(TICKET) == os.path.join(qa(), TICKET, "results.md")
    os.makedirs(os.path.join(qa(), TICKET, "proof"))
    open(os.path.join(qa(), TICKET, "proof", "1-shot.png"), "w", encoding="utf-8").write("x")
    open(os.path.join(qa(), TICKET, "results.md"), "w", encoding="utf-8").write("| 1 | one | Not run | | |\n")
    with pytest.raises(CockpitError):
        acts.open_test_rows(TICKET)  # the open row is read from the pack's file
    assert acts.attach_evidence(pack, TICKET) == ["1-shot.png"] or acts.attach_evidence(pack, TICKET)[0].endswith(
        "/1-shot.png"
    )
    monkeypatch.delenv("COCKPIT_PACK")
    monkeypatch.delenv("COCKPIT_WORKSPACE")
    assert testflow.bound() is None and testflow.results_file(testflow.bound()) == "test-results.md"
    monkeypatch.setenv("COCKPIT_PACK", str(tmp_path / "broken.yaml"))
    (tmp_path / "broken.yaml").write_text("- not a pack\n", encoding="utf-8")
    assert testflow.bound() is None  # a pack that does not load is read as the kernel's own names


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize(
    "block, said",
    [
        ({"title": "two\nlines"}, "testflow.title is the heading of a test report: one line of text"),
        ({"title": " "}, "testflow.title is the heading"),
        ({"title": 7}, "testflow.title is the heading"),
        ({"banners": ["Passed"]}, "testflow.banners takes ok, not_ok and in_progress"),
        ({"banners": {"good": "Passed"}}, "testflow.banners takes ok, not_ok and in_progress"),
        ({"banners": {"ok": ""}}, "each of ok, not_ok and in_progress is one line of text"),
        (
            {"banners": {"ok": "Passed", "not_ok": "Passed"}},
            "the three lines must differ (Passed, Passed, In progress)",
        ),
        ({"banners": {"ok": "In progress"}}, "the three lines must differ"),
        ({"evidence_dir": "a/b"}, "testflow.evidence_dir is one file or folder name"),
        ({"plan_file": ".."}, "testflow.plan_file is one file or folder name"),
        ({"results_file": ""}, "testflow.results_file is one file or folder name"),
        ({"results_file": 3}, "testflow.results_file is one file or folder name"),
        ({"plan_file": "notes.md", "results_file": "notes.md"}, "must be three names (evidences, notes.md, notes.md)"),
        ({"results_file": "test-scenarios.md"}, "must be three names"),
        ({"heading": "x"}, "testflow takes never_write, run_dir and review_mark"),
    ],
)
def test_a_wording_or_a_name_of_the_wrong_shape_is_refused_with_the_right_one(
    bare, pack_file, tmp_path, monkeypatch, block, said
):
    with pytest.raises(PackError) as refused:
        _with(pack_file, tmp_path, monkeypatch, block)
    assert said in str(refused.value)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_key_named_with_no_value_and_a_partial_banner_map_keep_the_kernels_words(
    bare, pack_file, tmp_path, monkeypatch
):
    pack = _with(
        pack_file,
        tmp_path,
        monkeypatch,
        {
            "title": None,
            "banners": {"ok": "Passed", "not_ok": None},
            "evidence_dir": None,
            "plan_file": None,
            "results_file": None,
        },
    )
    assert testflow.title(pack) == "Test Run" and testflow.banners(pack) == {
        "ok": "Passed",
        "not_ok": "Tested and Not Ok",
        "in_progress": "In progress",
    }
    assert (testflow.evidence_dir(pack), testflow.plan_file(pack), testflow.results_file(pack)) == (
        "evidences",
        "test-scenarios.md",
        "test-results.md",
    )
