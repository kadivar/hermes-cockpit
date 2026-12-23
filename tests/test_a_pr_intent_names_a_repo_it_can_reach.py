# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An intent that names a pull request names a repo the forge can reach, or is refused when it is written.

`_rules` refuses at write time what the forge would refuse at publish. A comment on a repo that is not one of the pack's
and has no record of that PR was accepted, retried against the forge for ever, and kept the pull request watch red:
the watch follows every PR an intent names, and leaves one only once that exact repo and number is recorded as merged.
"""

import json
import os

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.outbox import create
from cockpitlib.pack import load
from cockpitlib.paths import qa_of
from tests.support.both_packs import PACKS

KINDS = ("pr-comment", "pr-edit")


def _payload(kind: str, repo: str) -> dict:
    return {"repo": repo, "number": 7, **({"body": "hi"} if kind == "pr-comment" else {"title": "A title."})}


def _pack(pack_file):
    return load(pack_file)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("pack_file", PACKS)
def test_an_intent_naming_a_repo_the_pack_does_not_have_is_refused_when_written(env, pack_file, kind):
    pack = _pack(pack_file)
    names = [repo["name"] for repo in pack["repos"]["repos"]]
    with pytest.raises(CockpitError) as refused:
        create(pack, "TASK-1001", kind, "c", "note", _payload(kind, "no-such-repo"))
    assert "no-such-repo" in str(refused.value)
    assert all(name in str(refused.value) for name in names), "the refusal lists the repos it would take"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_refusal_names_the_pack_repo_that_the_short_name_starts(env, pack_file):
    pack = _pack(pack_file)
    pack["repos"]["repos"][0]["name"] = "api.example.test"
    with pytest.raises(CockpitError) as refused:
        create(pack, "TASK-1001", "pr-comment", "c", "note", _payload("pr-comment", "api"))
    assert "did you mean api.example.test" in str(refused.value)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("pack_file", PACKS)
def test_an_intent_naming_a_pack_repo_is_written_as_before(env, pack_file, kind):
    pack = _pack(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    assert create(pack, "TASK-1001", kind, "c", "note", _payload(kind, repo))["status"] in ("pending", "held")


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_intent_naming_a_repo_outside_the_pack_is_written_when_that_pr_was_already_read(env, pack_file):
    """A PR the human reviews can be in a repo the pack does not list: the watch has its record, so it is not unknown."""
    pack = _pack(pack_file)
    path = qa_of("TASK-1001", "pr", "elsewhere-7.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"repo": "elsewhere", "number": 7, "role": "reviewer", "state": "open"}, handle)
    row = create(pack, "TASK-1001", "pr-comment", "c", "note", _payload("pr-comment", "elsewhere"))
    assert row["payload"]["repo"] == "elsewhere"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_that_lists_no_repos_keeps_taking_any_repo_name(env, pack_file):
    pack = _pack(pack_file)
    pack["repos"] = {**pack["repos"], "repos": []}
    row = create(pack, "TASK-1001", "pr-comment", "c", "note", _payload("pr-comment", "anything"))
    assert row["payload"]["repo"] == "anything"


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_amend_that_moves_an_intent_to_an_unknown_repo_is_refused_and_leaves_it_as_it_was(env, pack_file):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import amend

    pack = _pack(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    row = create(pack, "TASK-1001", "pr-comment", "c", "note", _payload("pr-comment", repo))
    with pytest.raises(CockpitError) as refused:
        amend(row["id"], payload={"repo": "no-such-repo"}, pack=pack)
    assert "no-such-repo" in str(refused.value)
    assert load_intent(row["id"])["payload"]["repo"] == repo


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_dropped_intent_no_longer_keeps_its_pr_in_the_watch(env, pack_file):
    """An intent is kept for ever with status `dropped`; a PR only a dropped intent names is not read on every pass."""
    from cockpitlib.outbox import drop
    from cockpitlib.pr_watch import watched

    pack = _pack(pack_file)
    repo = pack["repos"]["repos"][0]["name"]
    row = create(pack, "TASK-1001", "pr-comment", "c", "note", _payload("pr-comment", repo))
    assert ("TASK-1001", repo, 7) in watched(), "an open intent keeps its PR in the watch"
    drop(row["id"], "not needed")
    assert ("TASK-1001", repo, 7) not in watched()


def test_a_dropped_ticket_done_still_ends_the_watch_of_its_merged_prs(bare):
    """Only the intents that name a PR are left out when dropped: a dropped ticket-done still says the lifecycle is over."""
    from cockpitlib.paths import outbox
    from cockpitlib.pr_watch import record_path, watched

    folder = os.path.join(outbox(), "TASK-100")
    os.makedirs(folder)
    rows = {
        "001-pr-comment.json": {"type": "pr-comment", "payload": {"repo": "api", "number": 4}},
        "002-ticket-done.json": {"type": "ticket-done", "status": "dropped", "payload": {}},
    }
    for name, data in rows.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            json.dump({"ticket": "TASK-100", **data}, handle)
    path = record_path("TASK-100", "api", 4)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"repo": "api", "number": 4, "state": "merged", "merged": True, "role": "author"}, handle)
    assert ("TASK-100", "api", 4) not in watched()
