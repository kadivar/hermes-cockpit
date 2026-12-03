# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The commit-msg rule: a subject is one present-tense sentence, and the messages git writes itself pass."""

import pytest

from tests.support.git_rules import load

rules = load()


@pytest.mark.parametrize(
    "subject",
    [
        "An empty day still gives a standup note.",
        "Release 0.2.0",
        'Revert "An empty day still gives a standup note."',
        "Merge branch 'topic' into work",
        "fixup! An empty day still gives a standup note.",
    ],
)
def test_a_sentence_a_release_a_merge_and_a_fixup_pass(subject):
    assert rules.message_problems(subject + "\n") == []


@pytest.mark.parametrize(
    ("subject", "fragment"),
    [
        ("an empty day still gives a standup note.", "capital"),
        ("An empty day still gives a standup note", "full stop"),
        ("feat: an empty day gives a note.", "prefix"),
        ("Fix(note): an empty day gives a note.", "prefix"),
        ("WIP an empty day.", "unfinished"),
        ("A" + " word" * 20 + ".", "at most 72"),
    ],
)
def test_a_subject_that_is_not_a_sentence_is_named_and_refused(subject, fragment):
    found = rules.message_problems(subject + "\n")
    assert any(fragment in line for line in found), found


def test_an_empty_message_and_a_message_of_comments_are_refused():
    assert rules.message_problems("") == ["the message is empty"]
    assert rules.message_problems("# only a comment\n") == ["the message is empty"]


def test_the_body_is_set_apart_by_a_blank_line_and_wrapped():
    ok = "An empty day still gives a standup note.\n\nThe note was empty.\n\nTests: one.\n"
    assert rules.message_problems(ok) == []
    glued = "An empty day still gives a standup note.\nThe note was empty.\n"
    assert any("blank line" in line for line in rules.message_problems(glued))
    long = "An empty day still gives a standup note.\n\n" + "word " * 40 + "\n"
    assert any("wrap the body" in line for line in rules.message_problems(long))


def test_a_long_link_a_trailer_and_an_indented_line_are_not_wrapped():
    body = "An empty day still gives a standup note.\n\nSee https://example.test/" + "a" * 130 + "\n"
    body += "Co-authored-by: Someone <someone@example.test> " + "x " * 70 + "\n    " + "code " * 40 + "\n"
    assert rules.message_problems(body) == []


def test_the_diff_git_shows_in_the_editor_is_not_part_of_the_message():
    message = "An empty day still gives a standup note.\n\n# comment\n" + rules.SCISSORS + "\n+ " + "x " * 200 + "\n"
    assert rules.message_problems(message) == []


def test_a_bots_subject_is_left_alone_but_its_text_is_still_read_for_leaks():
    assert rules.message_problems("Bump a from 1 to 2\n", bot=True) == []
