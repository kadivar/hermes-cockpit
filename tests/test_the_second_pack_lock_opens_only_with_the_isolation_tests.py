# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A second pack may be bound only while the separation between packs has its tests. Removing the lock without them,
or removing one of them later, fails here."""

import os

import pytest

from cockpitlib import paths

pytestmark = pytest.mark.structure

TESTS = os.path.dirname(os.path.abspath(__file__))
ISOLATION = (
    "test_a_lane_reaches_nothing_of_another_pack.py",
    "test_the_barrier_hides_every_other_pack.py",
    "test_a_card_goes_only_to_a_lane_of_its_pack.py",
    "test_one_packs_vault_and_tokens_are_not_anothers.py",
    "test_a_lane_names_no_board_but_its_own.py",
    "test_records_of_two_packs_stay_apart.py",
)


def test_a_binding_of_two_packs_is_allowed_only_with_every_isolation_test_in_place():
    if paths.second_pack_refusal().endswith("is not finished"):
        return  # the lock is closed: nothing to prove yet
    missing = [name for name in ISOLATION if not os.path.isfile(os.path.join(TESTS, name))]
    assert missing == [], "the second-pack lock is open and these isolation tests are missing"
