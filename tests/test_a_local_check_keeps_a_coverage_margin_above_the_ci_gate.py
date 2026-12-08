# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A CI runner counts coverage a few hundredths of a point lower than a laptop, so a branch that passes the gate by less
than that locally fails in CI. Off CI, scripts/check asks the gate plus a margin (CHECK_COVERAGE_MARGIN, default
LOCAL_MARGIN); under CI the margin is 0 and the gate is pyproject.toml's figure alone."""

import json

import pytest

from tests.test_one_command_runs_everything_ci_runs import _check, _tree, check

CLOSE = """........
Required test coverage of 99.2% reached. Total coverage: 99.21%
============================= 2689 passed in 301.22s =============================
"""


def _margin(environ) -> float:
    return check.margin(check.margin_text(environ))


def test_the_margin_is_the_knob_else_zero_under_ci_and_the_local_default_elsewhere():
    assert _margin({}) == float(check.LOCAL_MARGIN) == 0.03
    assert _margin({"CI": "true"}) == 0.0
    assert _margin({"CI": "true", "CHECK_COVERAGE_MARGIN": "0.05"}) == 0.05
    assert _margin({"CHECK_COVERAGE_MARGIN": "0"}) == 0.0
    for wrong in ("much", "-0.1", "1"):
        with pytest.raises(check.argparse.ArgumentTypeError, match="takes percentage points from 0 to under 1"):
            _margin({"CHECK_COVERAGE_MARGIN": wrong})


def test_a_total_that_reaches_the_gate_but_not_the_margin_fails_and_says_both_figures():
    tests, coverage = check.suite_checks(0, CLOSE, "", True, True, 0.03)
    assert tests["status"] == "pass" and coverage["status"] == "fail"
    assert coverage["summary"] == "99.21% of the 99.2% required · 0.03 points of margin off CI"
    assert coverage["failures"][0]["message"] == (
        "total coverage 99.21% reaches CI's 99.2% but not the 99.23% asked here: a CI runner counts a little lower, "
        "so this run keeps a margin of 0.03 points (CHECK_COVERAGE_MARGIN; 0 in CI)"
    )


def test_the_same_total_passes_with_no_margin_and_at_the_margin_exactly():
    assert check.suite_checks(0, CLOSE, "", True, True, 0.0)[1]["status"] == "pass"
    assert check.suite_checks(0, CLOSE, "", True, True, 0.01)[1]["status"] == "pass"
    assert check.short_of_margin((True, "99.23", "99.2"), 0.03) == ""


def test_a_total_under_the_gate_is_still_named_as_under_the_gate():
    under = CLOSE.replace("reached. Total coverage: 99.21%", "not reached. Total coverage: 99.10%")
    coverage = check.suite_checks(1, under, "", True, True, 0.03)[1]
    assert coverage["status"] == "fail" and coverage["failures"][0]["message"] == "total coverage 99.10% is under 99.2%"
    assert check.short_of_margin(None, 0.03) == ""


def test_the_script_reads_the_knob_and_refuses_a_value_it_cannot_use(tmp_path):
    tree = _tree(tmp_path)
    (tree / "junit.xml").write_text("<testsuites/>", encoding="utf-8")
    (tree / "output.txt").write_text(CLOSE, encoding="utf-8")
    (tree / "status.txt").write_text("0", encoding="utf-8")
    kept = _check(tree, "--only", "coverage", "--json", CHECK_COVERAGE_MARGIN="0.03")
    assert kept.returncode == 1 and kept.stdout.strip().splitlines()[-1] == "CHECK fail · coverage"
    row = json.loads((tree / "check-result.json").read_text(encoding="utf-8"))["checks"][1]
    assert row["id"] == "coverage" and "not the 99.23% asked here" in row["failures"][0]["message"]
    assert _check(tree, "--only", "coverage", CHECK_COVERAGE_MARGIN="0", CI="true").returncode == 0
    assert _check(tree, "--only", "coverage", CI="true").returncode == 0  # a CI runner keeps no margin
    wrong = _check(tree, "--only", "coverage", CHECK_COVERAGE_MARGIN="lots")
    assert wrong.returncode == 2 and "CHECK_COVERAGE_MARGIN takes percentage points" in wrong.stderr
    flag = _check(tree, "--only", "coverage", "--coverage-margin", "0", CHECK_COVERAGE_MARGIN="0.03")
    assert flag.returncode == 0 and "-- coverage: pass · 99.21% of the 99.2% required" in flag.stdout


def test_ci_runs_the_gate_with_no_margin():
    ci = open(check.os.path.join(check.ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8").read()
    assert 'CHECK_COVERAGE_MARGIN: "0"' in ci
