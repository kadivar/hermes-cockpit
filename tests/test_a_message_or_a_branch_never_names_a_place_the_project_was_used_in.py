# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a commit message, a branch name or an address may not say: a ticket key, a pull-request number, a home
path, a word of the committed lists and a word of the local private list (shown by its place, never its text)."""

import pytest

from tests.support.git_rules import load

rules = load()
SENTENCE = "An empty day still gives a standup note."
KEY = "ABCD-" + "1234"


@pytest.mark.parametrize(
    "text",
    [
        "TS-" + "7",
        "ABC-" + "12",
        "PROJ-" + "12345",
        "Closes (#" + "1234)",
        "/home/" + "real-person/x",
        "t_" + "1a2b3c4d",
    ],
)
def test_a_ticket_key_a_pull_request_number_a_path_and_a_card_id_are_refused(text):
    assert rules.message_problems(f"{SENTENCE}\n\n{text}\n"), text


@pytest.mark.parametrize("text", ["TASK-101", "CVE-2024-12345", "AGPL-3.0-or-later", "SHA-256 and UTF-8", "t_00000001"])
def test_a_fixture_key_a_public_advisory_and_a_standard_are_not_ticket_keys(text):
    assert rules.message_problems(f"{SENTENCE}\n\n{text}\n") == [], text


def test_a_word_of_the_committed_list_is_refused_in_a_message():
    found = rules.message_problems("The acme pack loads.\n")
    assert any("acme" in line for line in found), found


def test_a_private_name_is_refused_and_never_printed(tmp_path, monkeypatch):
    names = tmp_path / "names.txt"
    names.write_text("# local\nzzprivate\n", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_EXTRA_TOKENS", str(names))
    found = rules.message_problems("The zzprivate pack loads.\n") + rules.branch_problems("zzprivate-fix")
    assert found
    assert not any("zzprivate" in line for line in found if "private name" not in line and "zzprivate-fix" not in line)
    assert any("private name 1" in line for line in found)


def test_an_author_identity_without_an_address_or_with_a_private_name_is_refused(tmp_path, monkeypatch):
    names = tmp_path / "names.txt"
    names.write_text("corp.example\n", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_EXTRA_TOKENS", str(names))
    assert rules.identity_problems("Dev <dev@example.test> 1700000000 +0000", "the author") == []
    assert rules.identity_problems("Dev <> 1700000000 +0000", "the author")
    assert rules.identity_problems("Dev <dev@corp.example> 1700000000 +0000", "the author")


def test_a_text_scan_gives_the_rule_and_what_it_found():
    from tests.guards import grep_tokens

    assert grep_tokens.scan_text("fine words only") == []
    assert ("ticket-key", "see " + KEY) in grep_tokens.scan_text("see " + KEY)
