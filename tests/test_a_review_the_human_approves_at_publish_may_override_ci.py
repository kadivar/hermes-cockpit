# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Approve is the human's alone: a review the lane proposed as a comment may be published as an approval. That approval
waits for green checks like any other, and the human may override CI on it as on a proposed one: named at publish
(event APPROVE), with a reason, for this commit only, unless the pack sets outbox.ci_override: false. The publish form
offers it beside Publish as approve."""

import os

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.test_session_card import PACKS, _copy_pack

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _comment_review(pack, number: int, sha: str) -> dict:
    from cockpitlib.outbox import create

    repo = pack["repos"]["repos"][0]["name"]
    ticket = f"{pack['tracker']['project']}-71"
    payload = {"repo": repo, "number": number, "sha": sha, "event": "COMMENT"}
    return create(pack, ticket, "pr-review-submit", "c", "r", payload)


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_approval_named_at_publish_may_override_ci_for_its_commit(env, pack_file, monkeypatch):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import ci_overridden, ci_override

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    review = _comment_review(pack, 7, "a" * 40)
    with pytest.raises(CockpitError, match="no approval"):
        ci_override(pack, review["id"], "the review bot is skipped")  # a comment stays a comment
    with pytest.raises(CockpitError, match="no approval"):
        ci_override(pack, review["id"], "x", "COMMENT")
    ci_override(pack, review["id"], "the review bot is skipped", "approve")
    given = load_intent(review["id"])
    assert given["ci_override"]["reason"] == "the review bot is skipped" and ci_overridden(given, pack)
    assert given["payload"]["event"] == "COMMENT"  # the verdict itself is still the human's to name at publish
    moved = {**given, "payload": {**given["payload"], "sha": "b" * 40}}
    assert not ci_overridden(moved, pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_route_passes_the_named_approval_and_the_pack_may_forbid_it(env, pack_file, monkeypatch, tmp_path):
    from fastapi import HTTPException

    from dashboard.cockpit import router

    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    review = _comment_review(pack, 8, "c" * 40)
    with pytest.raises(HTTPException) as refused:
        router.ci_override_route({"id": review["id"], "reason": "x"})
    assert refused.value.status_code == 400 and "no approval" in refused.value.detail
    answer = router.ci_override_route({"id": review["id"], "reason": "the review bot is skipped", "event": "APPROVE"})
    assert answer["ok"] and answer["ci_override"]["sha"] == "c" * 40
    forbidden = _copy_pack(pack_file, tmp_path, lambda data: data.setdefault("outbox", {}).update(ci_override=False))
    monkeypatch.setenv("COCKPIT_PACK", forbidden)
    other = _comment_review(load(forbidden), 9, "d" * 40)
    with pytest.raises(HTTPException, match="does not allow"):
        router.ci_override_route({"id": other["id"], "reason": "x", "event": "APPROVE"})


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_review_says_whether_the_pack_lets_the_human_override_ci(env, pack_file, tmp_path):
    from cockpitlib.intent_view import enrich

    pack = load(pack_file)
    forbidden = load(
        _copy_pack(pack_file, tmp_path, lambda data: data.setdefault("outbox", {}).update(ci_override=False))
    )
    comment = {"id": "X/001-pr-review-submit", "type": "pr-review-submit", "payload": {"event": "COMMENT"}}
    assert enrich(dict(comment), pack)["ci_override_allowed"] is True  # the human may still pick Approve at publish
    assert enrich(dict(comment), forbidden)["ci_override_allowed"] is False
    other = {"id": "X/002-pr-comment", "type": "pr-comment", "payload": {}}
    assert enrich(other, pack)["ci_override_allowed"] is False
