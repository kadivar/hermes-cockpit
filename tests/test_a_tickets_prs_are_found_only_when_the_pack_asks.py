# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""forge.find_ticket_prs: without it a pack does exactly what it did before. No candidate is looked for, the forge is
not asked, the add is refused, the ticket page's button stays hidden and the watch list is the one it was. With it set
on a copy of either fixture pack, the pack loads and the page offers Find PRs."""

import os
import shutil

import pytest
import yaml

from cockpitlib.errors import CockpitError, PackError
from cockpitlib.pack import load
from tests.support.both_packs import PACKS, _client


def _copy(pack_file, tmp_path, **forge) -> str:
    folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), folder)
    raw = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    raw["forge"] = {**(raw.get("forge") or {}), **forge}
    (folder / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(folder / "pack.yaml")


class _Asked:
    """A forge that records being asked: without the key it never is."""

    def __init__(self):
        self.asked = []

    def search_prs(self, text):
        self.asked.append(text)
        return []


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_without_the_key_finds_nothing_and_adds_nothing(bare, pack_file, monkeypatch):
    from cockpitlib import ticket_prs
    from cockpitlib.pr_watch import watched

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-100"
    assert "find_ticket_prs" not in (pack.get("forge") or {}) and not ticket_prs.enabled(pack)
    before = watched()
    forge = _Asked()
    with pytest.raises(CockpitError, match="forge.find_ticket_prs"):
        ticket_prs.find_ticket_prs(pack, ticket, forge)
    with pytest.raises(CockpitError, match="forge.find_ticket_prs"):
        ticket_prs.add_ticket_prs(pack, ticket, [{"repo": "api", "number": 1}])
    assert forge.asked == [] and watched() == before
    assert not os.path.isdir(os.path.dirname(ticket_prs._path(ticket, "api", 1))), "no record folder was made"


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_routes_of_a_pack_without_the_key_say_off_and_refuse_the_add(bare, pack_file, monkeypatch):
    from cockpitlib import ticket_prs
    from cockpitlib.pr_watch import watched

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-100"
    monkeypatch.setattr(ticket_prs, "_asked", lambda *_a: pytest.fail("the forge was asked with the key off"))
    before = watched()
    client = _client()
    for look in (False, True):
        answer = client.get("/ticket-prs", params={"ticket": ticket, "look": look})
        assert answer.status_code == 200 and answer.json() == {"ticket": ticket, "enabled": False, "prs": []}
    added = client.post("/ticket-prs-add", json={"ticket": ticket, "prs": [{"repo": "api", "number": 1}]})
    assert added.status_code == 409 and "forge.find_ticket_prs" in added.json()["detail"]
    assert watched() == before


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_copy_of_each_pack_with_the_key_loads_and_offers_find_prs(bare, pack_file, tmp_path, monkeypatch):
    from cockpitlib import ticket_prs

    copy = _copy(pack_file, tmp_path, find_ticket_prs=True)
    monkeypatch.setenv("COCKPIT_PACK", copy)
    pack = load(copy)
    ticket = f"{pack['tracker']['project']}-100"
    assert ticket_prs.enabled(pack) and pack["forge"]["org"] == load(pack_file)["forge"]["org"]
    answer = _client().get("/ticket-prs", params={"ticket": ticket})
    assert answer.status_code == 200 and answer.json() == {"ticket": ticket, "enabled": True, "prs": []}, (
        "without look the page only learns the button is on: the forge is not asked"
    )


@pytest.mark.parametrize("pack_file", PACKS)
def test_the_key_set_to_false_is_the_same_as_absent(bare, pack_file, tmp_path):
    from cockpitlib import ticket_prs

    assert not ticket_prs.enabled(load(_copy(pack_file, tmp_path, find_ticket_prs=False)))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_key_that_is_not_true_or_false_is_refused(pack_file, tmp_path):
    with pytest.raises(PackError, match="forge.find_ticket_prs is true or false"):
        load(_copy(pack_file, tmp_path, find_ticket_prs="yes"))
