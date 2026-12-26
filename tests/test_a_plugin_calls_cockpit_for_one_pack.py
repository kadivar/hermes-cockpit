# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The functions another plugin calls act for the pack it names: the same ticket key in two packs stays two tickets."""

import pytest

from cockpitlib import plugin_api, registry
from cockpitlib.errors import CockpitError
from tests.support.two_packs import TICKET


def test_the_bound_packs_are_listed(two_packs):
    assert plugin_api.packs() == ["acme", "bravo"]


def test_what_a_plugin_writes_for_one_pack_the_other_does_not_see(two_packs):
    plugin_api.own_tickets("supervisor", [TICKET], pack="acme")
    plugin_api.halt.write  # noqa: B018 - the module stays reachable for the callers that have it
    assert plugin_api.ticket_owner(TICKET, pack="acme") == "supervisor"
    assert plugin_api.ticket_owner(TICKET, pack="bravo") == ""
    assert plugin_api.records_root(pack="acme") != plugin_api.records_root(pack="bravo")
    row = {"id": "one", "what": "x", "action_label": "Open", "href": "/x", "tone": "info"}
    plugin_api.inbox_row("supervisor", row, pack="bravo")
    assert not plugin_api.drop_inbox_row("supervisor", "one", pack="acme")
    assert plugin_api.drop_inbox_row("supervisor", "one", pack="bravo")


def test_a_call_that_names_no_pack_is_refused_when_two_are_bound(two_packs):
    with pytest.raises(CockpitError, match="no pack given"):
        plugin_api.records_root()


def test_a_kind_registered_for_one_pack_is_not_the_others(two_packs, monkeypatch):
    for name in ("_kinds", "_modes", "_pack_kinds", "_pack_modes"):
        monkeypatch.setattr(registry, name, {})
    plugin_api.register_card_kind("only-acme", "{ticket}: a", owner="supervisor", pack="acme")
    plugin_api.register_kickoff_mode("both", "worker", owner="supervisor")
    assert "only-acme" in registry.card_kinds({"name": "acme"})
    assert "only-acme" not in registry.card_kinds({"name": "bravo"})
    assert all("both" in registry.kickoff_modes({"name": name}) for name in ("acme", "bravo"))
    assert registry.registered() == 2
