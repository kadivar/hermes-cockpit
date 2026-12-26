# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs, Settings has two parts: what the installation decides (the default pack, the budget, the
machine's totals, the Desktop fixes) and what is one pack's own (its worktree pass and its cap on the seats). A list
joined from every pack shows what is the installation's once and says whose every other row is."""

import os

import pytest
import yaml

from cockpitlib import doctor, notify, paths, settings, usage
from cockpitlib.capacity import caps_for
from cockpitlib.errors import CockpitError, PackError
from cockpitlib.machine import reserve
from cockpitlib.pack import load
from cockpitlib.pack_binding import unusable_default
from dashboard.cockpit.pack_scope import JOINED, joined
from tests.support.both_packs import _client
from tests.support.two_packs import NAMES, pack_copy


def _pack(name: str):
    with paths.use_pack(name):
        return load(paths.pack_path())


def _rewrite(entry: dict, change) -> None:
    with open(entry["pack"], encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    change(data)
    with open(entry["pack"], "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False)


def test_an_installation_save_changes_the_default_pack_and_keeps_each_packs_own(two_packs):
    client = _client()
    own = {"scope": "pack", "pack": "bravo", "worktree_gc": {"enabled": True, "days": 9}, "seats_max": {"intake": 0}}
    assert client.post("/settings", json=own).status_code == 200
    body = {
        "scope": "installation",
        "pack": "bravo",
        "default_pack": "bravo",
        "budget": {"monthly_usd": 75, "plan_window_max_pct": 60},
        "desktop_overrides": ["opaque-window"],
    }
    assert client.post("/settings", json=body).status_code == 200
    assert paths.default_pack() == "bravo"
    for name in NAMES:
        shown = client.get("/settings", params={"pack": name}).json()
        assert shown["settings"]["budget"]["monthly_usd"] == 75
        assert shown["installation"]["default_pack"] == "bravo"
        assert shown["installation"]["desktop_overrides"] == ["opaque-window"]
    theirs = client.get("/settings", params={"pack": "bravo"}).json()
    assert theirs["pack_settings"]["seats_max"] == {"intake": 0} and theirs["settings"]["worktree_gc"]["days"] == 9
    assert client.get("/settings", params={"pack": "acme"}).json()["pack_settings"]["seats_max"] == {}
    assert client.get("/desktop-overrides").json() == {"overrides": ["opaque-window"]}


@pytest.mark.parametrize(
    "body",
    [
        {"scope": "other"},
        {"scope": "pack", "seats_max": {"advisor": 1}},
        {"scope": "pack", "seats_max": {"intake": 9}},
        {"scope": "installation", "desktop_overrides": ["anything"]},
        {"scope": "installation", "default_pack": "gamma"},
    ],
)
def test_a_save_that_names_something_unknown_writes_nothing(two_packs, body):
    before = paths.default_pack()
    with paths.use_pack("acme"), pytest.raises(CockpitError):
        settings.save(_pack("acme"), body)
    assert paths.default_pack() == before


def test_a_packs_cap_holds_its_seats_and_leaves_the_other_packs(two_packs):
    _rewrite(two_packs["bravo"], lambda data: data["seats"].update(max={"intake": 0, "slots": 0}))
    for name, expected in (("acme", True), ("bravo", False)):
        with paths.use_pack(name):
            pack = _pack(name)
            seats = settings.load(pack)["seats"]
            assert "max" not in seats
            assert (caps_for(pack, seats, seats["slots"], {})["dev"] > 0) is expected
    with paths.use_pack("bravo"), pytest.raises(CockpitError, match="seats.max"):
        reserve(1, _pack("bravo"))


def test_a_cap_saved_as_none_lifts_the_packs_own(two_packs):
    _rewrite(two_packs["bravo"], lambda data: data["seats"].update(max={"intake": 0}))
    with paths.use_pack("bravo"):
        assert settings.seat_caps(_pack("bravo")) == {"intake": 0}
        settings.save(_pack("bravo"), {"scope": "pack", "seats_max": {"intake": None}})
        assert settings.seat_caps(_pack("bravo")) == {}


def test_a_cap_that_is_not_a_whole_number_is_refused_by_the_pack_check(env, tmp_path):
    copy = pack_copy("acme", str(tmp_path / "copy"))  # the env fixture's pack is the repository's own file
    _rewrite({"pack": copy}, lambda data: data["seats"].update(max={"intake": "1"}))
    with pytest.raises(PackError, match="seats.max takes"):
        load(copy)


def test_the_installations_budget_wins_and_doctor_says_so(two_packs):
    for name, month in (("acme", 10), ("bravo", 20)):
        _rewrite(two_packs[name], lambda data, month=month: data.update(budget={"monthly_usd": month}))
    with paths.use_pack("acme"):
        settings.seed_installation(_pack("acme"))
    for name in NAMES:
        with paths.use_pack(name):
            assert settings.load(_pack(name))["budget"]["monthly_usd"] == 10
    said = [line for check, line, _seat in doctor._several_pack_problems() if check == "packs.settings"]
    assert any(line.startswith("bravo: budget is set in installation settings") for line in said)


def test_a_default_pack_that_cannot_be_read_is_said_once(two_packs):
    assert unusable_default() == ""
    os.remove(two_packs["acme"]["pack"])
    assert "the default pack acme cannot be read" in unusable_default()
    answer = _client().get("/needs-you").json()
    assert list(answer["pack_errors"]) == ["acme"]
    assert [row["name"] for row in answer["rows"]].count("default-pack") == 1


def test_a_row_of_the_installation_is_shown_once_and_the_others_say_their_pack():
    gateway = {"name": "gateway", "all_packs": True}
    answers = {name: {"rows": [dict(gateway), {"name": "watch-pr"}]} for name in NAMES}
    assert joined(JOINED["/needs-you"], answers, "acme")["rows"] == [
        gateway,
        {"name": "watch-pr", "pack": "acme"},
        {"name": "watch-pr", "pack": "bravo"},
    ]


def test_a_repo_of_the_same_name_in_two_packs_keeps_its_name_on_each_row():
    answers = {name: {"repos": {"api": [{"number": 4}]}, "started": {}} for name in NAMES}
    assert joined(JOINED["/bumps"], answers, "acme")["repos"] == {
        "api": [{"number": 4, "pack": "acme", "repo": "api"}],
        "bravo/api": [{"number": 4, "pack": "bravo", "repo": "api"}],
    }


def test_a_ticket_that_is_only_a_key_says_whose_it_is():
    answers = {name: {"qa": ["ABC-1"]} for name in NAMES}
    assert joined(JOINED["/screen"], answers, "acme")["qa"] == [
        {"ticket": "ABC-1", "pack": "acme"},
        {"ticket": "ABC-1", "pack": "bravo"},
    ]


def test_a_message_starts_with_its_pack(two_packs, tmp_path):
    told = tmp_path / "told"
    pack = {"notify": {"standup": ["tee", str(told)]}}
    with paths.use_pack("bravo"):
        assert notify.run(pack, "standup", "done")[0]
    assert told.read_text(encoding="utf-8") == "[bravo] done"


def test_usage_splits_by_pack_and_shows_one_packs_consumption(two_packs, monkeypatch):
    rows = [
        {
            "who": "worker-1",
            "ticket": "",
            "model": "m",
            "epoch": 1.0,
            "session": name,
            "input": size,
            "output": 0,
            "cache_read": 0,
            "cache_write": 0,
            "cost": 0.0,
            "pack": name,
        }
        for name, size in (("acme", 5), ("bravo", 7))
    ]
    monkeypatch.setattr(usage, "usage_rows", lambda: rows)
    with paths.use_pack("acme"):
        everything = usage.report(_pack("acme"), period="all")
        one = usage.report(_pack("acme"), period="all", of="bravo")
    assert {row["key"]: row["total"] for row in everything["by_pack"]} == {"acme": 5, "bravo": 7}
    assert everything["totals"]["all"]["total"] == 12 and one["totals"]["all"]["total"] == 7
    assert one["of"] == "bravo" and one["providers"] == everything["providers"]


def test_a_verb_that_creates_something_says_which_pack_took_it(two_packs, capsys):
    from cockpitlib.cli import _handled

    with paths.use_pack("acme"):
        assert _handled(lambda words: 0, ["outbox", "new"]) == 0
    assert capsys.readouterr().err == "pack: acme\n"
    assert _handled(lambda words: 2, ["outbox", "new"]) == 2 and _handled(lambda words: 0, ["outbox", "list"]) == 0
    assert capsys.readouterr().err == ""


def test_with_one_pack_a_verb_says_nothing_of_packs(env, capsys):
    from cockpitlib.cli import _handled

    assert _handled(lambda words: 0, ["outbox", "new"]) == 0
    assert capsys.readouterr().err == ""
