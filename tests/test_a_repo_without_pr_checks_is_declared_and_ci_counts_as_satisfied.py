# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A repo that runs no checks on pull requests is declared in repos.yaml (`pr_checks: none` with `pr_checks_reason`).
Then the CI watch, an approval that waits for green CI and the submit of an APPROVE count CI as satisfied, and say so
with the reason. Without the declaration a pack behaves as before, and what waits says how to declare it."""

import json
import os
import shutil

import pytest
import yaml

from cockpitlib.errors import CockpitError, PackError
from cockpitlib.pack import load
from tests.support.both_packs import PACKS

REASON = "the repo holds documents only"


def _copy_with(pack_file, tmp_path, **keys) -> str:
    """A copy of the fixture pack whose first repo carries these keys."""
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    path = copied / "repos.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["repos"][0].update(keys)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return str(copied / "pack.yaml")


def _declared(pack) -> dict:
    """The loaded pack with its first repo declared to run no PR checks, as a copy with the two keys loads it."""
    pack["repos"]["repos"][0].update(pr_checks="none", pr_checks_reason=REASON)
    return pack


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_without_the_declaration_expects_checks_on_every_repo(env, pack_file):
    from cockpitlib import plugin_api

    pack = load(pack_file)
    for repo in pack["repos"]["repos"]:
        assert plugin_api.repo_checks(repo["name"], pack) == {"repo": repo["name"], "checks": "expected", "reason": ""}
    with pytest.raises(CockpitError, match="not a repo of this pack"):
        plugin_api.repo_checks("no-such-repo", pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_declaration_loads_and_a_plugin_reads_it_by_name_and_by_the_forges_name(env, pack_file, tmp_path):
    from cockpitlib import plugin_api

    pack = load(_copy_with(pack_file, tmp_path, pr_checks="none", pr_checks_reason=REASON))
    first = pack["repos"]["repos"][0]["name"]
    want = {"repo": first, "checks": "none", "reason": REASON}
    assert plugin_api.repo_checks(first, pack) == want
    assert plugin_api.repo_checks(f"{pack['forge']['org']}/{first}", pack) == want
    others = [repo["name"] for repo in pack["repos"]["repos"][1:]]
    assert all(plugin_api.repo_checks(name, pack)["checks"] == "expected" for name in others)


@pytest.mark.parametrize(
    ("keys", "match"),
    (
        ({"pr_checks": "none"}, "go together"),
        ({"pr_checks_reason": REASON}, "go together"),
        ({"pr_checks": "required", "pr_checks_reason": REASON}, "pr_checks is `none`"),
        ({"pr_checks": "none", "pr_checks_reason": "  "}, "pr_checks_reason is a text"),
        ({"pr_checks": "none", "pr_checks_reason": 3}, "pr_checks_reason is a text"),
    ),
)
@pytest.mark.parametrize("pack_file", PACKS)
def test_a_declaration_without_its_reason_or_with_another_value_does_not_load(env, pack_file, tmp_path, keys, match):
    with pytest.raises(PackError, match=match):
        load(_copy_with(pack_file, tmp_path, **keys))


def _published(pack, ticket, branch):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.outbox import create, endorse
    from cockpitlib.publish import execute
    from tests.support import fake_gh

    repo = pack["repos"]["repos"][0]["name"]
    fake_gh.commit(repo, branch, name=f"{branch.replace('/', '-')}.txt")
    row = endorse(
        create(pack, ticket, "push-branch", "c", "push", {"repo": repo, "branch": branch})["id"],
        "low",
        "",
        "gatekeeper",
        "fixture-a",
        "fixture-large",
    )
    assert execute(row, pack=pack)["ok"]
    return load_intent(row["id"])["payload"]["sha"]


def _forge(pack):
    from tests.support import fake_gh

    repo = pack["repos"]["repos"][0]["name"]
    fake_gh.setup(me=pack["forge"]["human_login"], repos=[f"{pack['forge']['org']}/{repo}"])
    return repo


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_ci_watch_settles_a_declared_repos_commit_at_once_with_the_reason(env, pack_file, monkeypatch):
    from cockpitlib import ci_watch

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = _forge(pack)
    ticket = f"{pack['tracker']['project']}-1501"
    sha = _published(pack, ticket, f"work/{ticket}")
    _declared(pack)

    assert ci_watch.watch(pack, now=1000)["none"] == [sha]
    record = json.load(open(ci_watch.record_path(ticket, repo, sha), encoding="utf-8"))
    assert record["state"] == "none" and record["settled"] and REASON in record["summary"]
    assert "pr_checks: none" in record["summary"]
    assert ci_watch.watch(pack, now=1060)["none"] == []  # recorded once
    shown = ci_watch.state_for(ticket, repo, sha, pack)
    assert shown["state"] == "none" and REASON in shown["summary"] and shown["runs"] == []

    # the declaration taken back: the commit is read as any other again, and waits for a run
    pack["repos"]["repos"][0].pop("pr_checks")
    pack["repos"]["repos"][0].pop("pr_checks_reason")
    ci_watch.watch(pack, now=1120)
    record = json.load(open(ci_watch.record_path(ticket, repo, sha), encoding="utf-8"))
    assert record["state"] == "waiting" and "declared" not in record and not record.get("settled")


@pytest.mark.parametrize("pack_file", PACKS)
def test_without_the_declaration_a_commit_with_no_run_waits_as_before_and_says_how_to_declare(
    env, pack_file, monkeypatch
):
    from cockpitlib import ci_watch

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = _forge(pack)
    ticket = f"{pack['tracker']['project']}-1502"
    sha = _published(pack, ticket, f"work/{ticket}")
    quiet = pack["hours"]["no_ci_minutes"] * 60

    assert ci_watch.watch(pack, now=1000)["none"] == []
    record = json.load(open(ci_watch.record_path(ticket, repo, sha), encoding="utf-8"))
    assert record["state"] == "waiting" and "pr_checks: none" in record["summary"]
    assert "pr_checks_reason" in record["summary"]
    assert ci_watch.watch(pack, now=1000 + quiet)["none"] == [sha]
    record = json.load(open(ci_watch.record_path(ticket, repo, sha), encoding="utf-8"))
    assert record["state"] == "none" and record["summary"].startswith("no CI picked this commit up")
    assert not ci_watch.state_for(ticket, repo, sha, pack).get("declared")


def _approval(pack, ticket, sha, waits_for=""):
    from cockpitlib.outbox import create, endorse

    repo = pack["repos"]["repos"][0]["name"]
    payload = {"repo": repo, "number": 1, "sha": sha, "event": "APPROVE"}
    if waits_for:
        payload["waits_for"] = waits_for
    review = create(pack, ticket, "pr-review-submit", "c2", "review", payload)
    endorse(review["id"], "high", "no", "gatekeeper", "fixture-a", "fixture-large")
    return review["id"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_approve_on_a_declared_repo_goes_out_without_checks_and_its_receipt_keeps_the_reason(
    env, pack_file, monkeypatch
):
    from cockpitlib.intents import load as load_intent
    from cockpitlib.publish import execute, forge_for, submit_review
    from tests.support import fake_gh

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    repo = _forge(pack)
    ticket = f"{pack['tracker']['project']}-1503"
    sha = _published(pack, ticket, f"work/{ticket}")
    fake_gh.pull(f"{pack['forge']['org']}/{repo}", 1, f"work/{ticket}", sha)
    posted = load_intent(_approval(pack, ticket, sha))
    assert execute(posted, pack=pack, explicit_approve=True)["stage"] == "pending"

    with pytest.raises(CockpitError, match=r"no checks reported.*pr_checks: none.*pr_checks_reason") as refused:
        submit_review(posted, forge_for(pack), pack=pack)
    assert "APPROVE waits for green checks" in str(refused.value)

    receipt = submit_review(load_intent(posted["id"]), forge_for(pack), pack=_declared(pack))
    assert receipt["ok"] and REASON in receipt["ci"] and "pr_checks: none" in receipt["ci"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failing_check_still_refuses_an_approve_without_the_declaration_hint(env, pack_file, monkeypatch):
    from cockpitlib import publish

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    repo = pack["repos"]["repos"][0]["name"]

    class Forge:
        def checks(self, _repo, _sha):
            return ["e2e: failure"]

    intent = {"id": "T-1/001-pr-review-submit", "payload": {"repo": repo, "number": 5, "sha": "a" * 40}}
    with pytest.raises(CockpitError, match="e2e: failure") as refused:
        publish._approve_checks(intent, Forge(), pack, "APPROVE", True)
    assert "pr_checks" not in str(refused.value)
    assert publish._approve_checks(intent, Forge(), _declared(pack), "APPROVE", True).startswith("no PR checks on")


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_approval_stage_waits_for_ci_with_the_hint_and_goes_at_once_on_a_declared_repo(env, pack_file, monkeypatch):
    from cockpitlib.outbox import create
    from cockpitlib.sequence import said, waits

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    _forge(pack)
    ticket = f"{pack['tracker']['project']}-1504"
    sha = _published(pack, ticket, f"work/{ticket}")
    repo = pack["repos"]["repos"][0]["name"]
    earlier = create(pack, ticket, "pr-comment", "c1", "comment", {"repo": repo, "number": 1, "body": "hi"})
    intent = {
        "id": f"{ticket}/009-pr-review-submit",
        "ticket": ticket,
        "type": "pr-review-submit",
        "status": "endorsed",
        "payload": {"repo": repo, "number": 1, "sha": sha, "event": "APPROVE", "waits_for": earlier["id"]},
    }
    from cockpitlib import sequence

    wait = sequence._ci(intent, pack)
    assert wait == {"id": "CI", "type": "ci", "status": "not seen yet"}
    assert "pr_checks: none" in said(intent, wait) and "pr_checks_reason" in said(intent, wait)
    assert "pr_checks" not in said(intent, {**wait, "status": "running"})
    assert sequence._ci(intent, _declared(pack)) == {}
    assert waits({**intent, "status": "published"}, pack) is None
