# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A pack lists a privileged login per environment (privileged.logins): a request lends the login of its own
environment's rule, at that rule's origin, and never another environment's. A pack that writes one login lends it as
before."""

import io
import json
import os
import shutil
import sys

import pytest
import yaml

from cockpitlib.errors import CockpitError, PackError
from cockpitlib.pack import load, policy
from tests.support.both_packs import PACKS

EXTRA = "qa"  # an environment the copies add, without a slot
EXTRA_ORIGIN = "https://app.qa.example.test"


def _copy(pack_file, tmp_path, privileged) -> str:
    """A copy of the fixture pack with one more environment without a slot, and this privileged block (None keeps the
    pack's own). `{remote}` in a rule is the pack's first environment without a slot."""
    copied = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), copied)
    data = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    remote = next(item["name"] for item in data["environments"] if not item.get("slot"))
    data["environments"].append({"name": EXTRA, "slot": False, "origins": {"app": EXTRA_ORIGIN}})
    if privileged is not None:
        data["privileged"] = json.loads(json.dumps(privileged).replace("{remote}", remote))
    (copied / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return str(copied / "pack.yaml")


def _two_rules(name: str) -> dict:
    return {
        "scope": "human",
        "logins": [
            {"environment": "{remote}", "label": f"{name}-remote-admin"},
            {"environment": EXTRA, "label": f"{name}-qa-admin", "origin": EXTRA_ORIGIN, "on_deny": "resume"},
        ],
    }


def _remote_origin(pack) -> str:
    from cockpitlib.environments import remote

    return str(remote(pack)["origins"]["app"]).rstrip("/")


def _lent(card):
    """(origin, identifier, password) of the copy lent to tester-1 for this card."""
    from cockpitlib.lane_vault import items
    from cockpitlib.lanes import profile_dir
    from tests.support.hermes_contract import seat_secret

    (item,) = [item for item in items("tester-1") if item["label"].startswith(f"cockpit lent {card} ")]
    secret = seat_secret(profile_dir("tester-1"), item["label"])
    return item.get("origin") or secret.get("origin"), secret["identifier"], secret["password"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_each_environment_gets_the_login_of_its_own_rule_at_that_rules_origin(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.lend import approve, inbox_rows, note_block, request_line
    from cockpitlib.paths import watch_dir
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral

    name = load(pack_file)["name"]
    path = _copy(pack_file, tmp_path, _two_rules(name))
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    remote = policy(pack)["privileged_env"]
    assert [rule["environment"] for rule in policy(pack)["privileged_rules"]] == [remote, EXTRA]
    seal_ephemeral(monkeypatch, str(env["home"]))
    person = f"boss@{name}.test"  # one person, an account on each environment under the same e-mail
    note_block(request_line(pack, "open the users page", "the row needs it", EXTRA), "card-qa")
    # nothing stored yet: the row names its environment, says how to store the login, and offers only Deny
    (row,) = inbox_rows(pack)
    assert row["environment"] == EXTRA and row["options"] == ["Deny"]
    assert EXTRA_ORIGIN in row["unavailable"] and f"--title '{name}-qa-admin'" in row["unavailable"]
    store_login(_remote_origin(pack), person, f"remote-{name}", privileged=True, title=f"{name}-remote-admin")
    store_login(EXTRA_ORIGIN, person, f"qa-{name}", privileged=True, title=f"{name}-qa-admin")
    assert inbox_rows(pack)[0]["options"] == ["Approve this step", "Deny"]
    assert approve("card-qa", "tester-1", 1, pack) == "lent"
    assert _lent("card-qa") == (EXTRA_ORIGIN, person, f"qa-{name}")
    note_block(request_line(pack, "open the users page", "the row needs it", remote), "card-remote")
    assert approve("card-remote", "tester-1", 1, pack) == "lent"
    assert _lent("card-remote") == (_remote_origin(pack), person, f"remote-{name}")
    lends = {row["card"]: row for row in json.load(open(os.path.join(watch_dir(), "admin-lends.json")))}
    assert (lends["card-qa"]["environment"], lends["card-remote"]["environment"]) == (EXTRA, remote)


@pytest.mark.parametrize("pack_file", PACKS)
def test_an_environment_no_rule_lends_for_is_refused_and_its_row_offers_only_deny(
    env, pack_file, monkeypatch, tmp_path
):
    from cockpitlib.lend import approve, inbox_rows, note_block, request_line, rule_for
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral

    name = load(pack_file)["name"]
    path = _copy(pack_file, tmp_path, _two_rules(name))
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    seal_ephemeral(monkeypatch, str(env["home"]))
    store_login(_remote_origin(pack), f"boss@{name}.test", "remote", privileged=True, title=f"{name}-remote-admin")
    assert rule_for(pack, "moon") is None and rule_for(pack, EXTRA)["origin"] == EXTRA_ORIGIN
    note_block(request_line(pack, "a step", "why", "moon"), "card-moon")
    (row,) = inbox_rows(pack)
    assert row["environment"] == "moon" and row["options"] == ["Deny"] and "privileged.logins" in row["unavailable"]
    with pytest.raises(CockpitError, match="lends no privileged login for moon"):
        approve("card-moon", "tester-1", 1, pack)
    # a rule's login that is not stored is refused too: the other environment's login is never lent in its place
    note_block(request_line(pack, "a step", "why", EXTRA), "card-qa")
    with pytest.raises(CockpitError, match=f"no privileged login stored for {EXTRA}"):
        approve("card-qa", "tester-1", 1, pack)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_with_one_login_lends_it_for_any_environment_as_before(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.lend import approve, inbox_rows, note_block, request_line, rule_for
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral

    name = load(pack_file)["name"]
    path = _copy(pack_file, tmp_path, {"environment": "{remote}", "label": f"{name}-admin", "scope": "human"})
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    assert rule_for(pack, "moon") == rule_for(pack, policy(pack)["privileged_env"])  # one login: any request
    seal_ephemeral(monkeypatch, str(env["home"]))
    store_login(_remote_origin(pack), f"boss@{name}.test", f"one-{name}", privileged=True, title=f"{name}-admin")
    note_block(request_line(pack, "a step", "why", "moon"), "card-any")
    assert inbox_rows(pack)[0]["options"] == ["Approve this step", "Deny"]
    assert approve("card-any", "tester-1", 1, pack) == "lent"
    assert _lent("card-any") == (_remote_origin(pack), f"boss@{name}.test", f"one-{name}")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_denial_follows_the_on_deny_of_its_environments_rule(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.kanban import BoardWrites, board_cards, place_card
    from cockpitlib.lend import deny, request_line
    from cockpitlib.paths import watch_dir

    name = load(pack_file)["name"]
    path = _copy(pack_file, tmp_path, _two_rules(name))
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    ticket = f"{pack['tracker']['project']}-31"
    cards = {}
    for environment in (policy(pack)["privileged_env"], EXTRA):
        cards[environment] = place_card(pack["board"], f"{ticket}: test {environment}", "tester-1", "ready")
        writes = BoardWrites(pack["board"])
        writes.block(cards[environment], request_line(pack, "a step", "why", environment))
        writes.flush()
        assert deny(cards[environment], pack) == "denied"
    status = {card["id"]: card["status"] for card in board_cards(pack["board"])}
    assert status[cards[policy(pack)["privileged_env"]]] == "blocked"  # the block's on_deny: the row stays blocked
    assert status[cards[EXTRA]] in ("ready", "todo")  # the qa rule's own on_deny: resume
    denied = json.load(open(os.path.join(watch_dir(), "denies.json")))
    assert [row["environment"] for row in denied] == [policy(pack)["privileged_env"], EXTRA]


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_block_lines_name_the_cards_environment_else_the_first_rules(env, pack_file, monkeypatch):
    from cockpitlib.acts import answer_card
    from cockpitlib.environments import lines, of_card, pick
    from cockpitlib.kanban import place_card
    from cockpitlib.lend import request_line
    from cockpitlib.vault import block_text

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    first = policy(pack)["privileged_env"]
    assert request_line(pack, "a step", "why").startswith(f"PRIVILEGED LOGIN NEEDED · {first} · a step")
    assert request_line(pack, "a step", "why", "moon").startswith("PRIVILEGED LOGIN NEEDED · moon · a step")
    assert (
        block_text(pack, "a@example.test", "login rejected")
        == f"CREDENTIALS NEEDED · {first} · a@example.test · login rejected"
    )
    assert block_text(pack, "", "", "moon") == "CREDENTIALS NEEDED · moon"
    remote = next(item for item in [pick(pack, item["name"]) for item in pack["environments"]] if not item["slot"])
    ticket = f"{pack['tracker']['project']}-32"
    card = place_card(pack["board"], f"{ticket}: test", "tester-1", "blocked", body=lines(remote))
    assert of_card(pack, card) == remote["name"] and of_card(pack, "missing") == ""
    # a lifted rule whose value no lane path reaches asks for the privileged login in the card's own environment
    asked = answer_card(pack, card, "go with changes: path /nowhere/at/all read 1")
    assert asked["blocked"] and asked["text"].startswith(f"PRIVILEGED LOGIN NEEDED · {remote['name']} · read the value")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_privileged_login_is_stored_with_the_title_a_rule_names(env, pack_file, monkeypatch, capsys):
    from cockpitlib.cli import main
    from cockpitlib.vault import _items
    from tests.test_vault import seal_ephemeral

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    seal_ephemeral(monkeypatch, str(env["home"]))
    title = f"{pack['name']} qa admin"
    monkeypatch.setattr(sys, "stdin", io.StringIO("human-pw-1\n\n"))
    assert main(["vault", "human-add", EXTRA_ORIGIN, f"boss@{pack['name']}.test", "--title", title]) == 0
    (item,) = [item for item in _items() if item.get("privileged")]
    assert (item["title"], item["origin"], item["email"]) == (title, EXTRA_ORIGIN, f"boss@{pack['name']}.test")
    assert "human-pw-1" not in capsys.readouterr().out
    assert main(["vault", "human-add", EXTRA_ORIGIN, "x@example.test", "--title"]) == 2
    assert main(["vault", "human-add", EXTRA_ORIGIN, "x@example.test", "--title", " "]) == 2


@pytest.mark.parametrize("pack_file", PACKS)
def test_doctor_names_a_rule_it_cannot_lend_and_the_line_that_stores_its_login(env, pack_file, monkeypatch, tmp_path):
    from cockpitlib.doctor import _privileged_problems
    from cockpitlib.vault import store_login
    from tests.test_vault import seal_ephemeral

    name = load(pack_file)["name"]
    rules = _two_rules(name)
    rules["logins"].append({"environment": "moon", "label": f"{name}-moon-admin"})
    path = _copy(pack_file, tmp_path, rules)
    monkeypatch.setenv("COCKPIT_PACK", path)
    pack = load(path)
    assert _privileged_problems(pack) == [
        ("privileged.unknown-environment", "privileged login moon: no environment of that name")
    ]  # a vault not in use yet is not read
    seal_ephemeral(monkeypatch, str(env["home"]))
    store_login(_remote_origin(pack), f"boss@{name}.test", "remote", privileged=True, title=f"{name}-remote-admin")
    found = dict((line.split(":", 1)[0], (check, line)) for check, line in _privileged_problems(pack))
    assert f"privileged login {policy(pack)['privileged_env']}" not in found
    check, line = found[f"privileged login {EXTRA}"]
    assert check == "privileged.login-missing"
    assert line.endswith(f"vault human-add {EXTRA_ORIGIN} <email> --title '{name}-qa-admin'")


def test_a_privileged_block_is_one_login_or_a_list_of_rules_and_nothing_between():
    from cockpitlib.pack import privileged_rules

    assert privileged_rules({}) == []
    assert privileged_rules({"environment": "lab", "label": "x", "scope": "human", "on_deny": "resume"}) == [
        {"environment": "lab", "label": "x", "origin": "", "on_deny": "resume"}
    ]
    assert privileged_rules(
        {"on_deny": "resume", "logins": [{"environment": "a"}, {"environment": "b", "on_deny": "block"}]}
    ) == [
        {"environment": "a", "label": "", "origin": "", "on_deny": "resume"},
        {"environment": "b", "label": "", "origin": "", "on_deny": "block"},
    ]
    for wrong, message in (
        ([], "must be mappings"),
        ({"environment": "a", "logins": []}, "privileged is"),
        ({"origin": "https://x.example.test"}, "privileged is"),
        ({"logins": []}, "privileged.logins is a list"),
        ({"logins": {"environment": "a"}}, "privileged.logins is a list"),
        ({"logins": [{"label": "x"}]}, "names its environment"),
        ({"logins": [{"environment": "a", "scope": "other"}]}, "each privileged login is"),
        ({"logins": ["a"]}, "each privileged login is"),
        ({"logins": [{"environment": "a"}, {"environment": "a"}]}, "listed twice"),
        ({"logins": [{"environment": "a", "on_deny": "never"}]}, "on_deny"),
        ({"logins": [{"environment": "a", "origin": "ftp://x"}]}, "http"),
    ):
        with pytest.raises(PackError, match=message):
            privileged_rules(wrong)
