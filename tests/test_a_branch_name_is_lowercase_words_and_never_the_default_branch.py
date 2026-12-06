# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Branch names: lowercase words joined by hyphens, no ticket key, and no direct work on the default branch."""

import pytest

from tests.support.git_rules import load

rules = load()


@pytest.mark.parametrize("name", ["an-empty-day-gives-a-note", "mo/rules-for-commits", "fix-9", "release-0.2.0", ""])
def test_a_plain_branch_name_passes(name):
    assert rules.branch_problems(name) == []


@pytest.mark.parametrize("name", ["Topic", "a_b", "a--b", "-a", "a-", "has space", "x" * 61, "fix-ts-1234", "ab-123/x"])
def test_an_ill_formed_or_ticket_like_branch_name_is_refused(name):
    assert rules.branch_problems(name), name


@pytest.mark.parametrize("name", ["master", "main"])
def test_the_default_branch_takes_no_direct_work(name):
    assert any("takes no direct" in line for line in rules.branch_problems(name))
