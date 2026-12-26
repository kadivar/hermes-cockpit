# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`dashboard/routes.contract.json` is the list of the app's routes, both ways: a route added without its entry, and an
entry left after its route went, both fail here."""

import json
import os

import pytest

from dashboard.cockpit.router import router

pytestmark = pytest.mark.structure

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _declared() -> set:
    return {(method, route.path) for route in router.routes for method in route.methods if method != "HEAD"}


def _listed() -> list:
    with open(os.path.join(ROOT, "dashboard", "routes.contract.json"), encoding="utf-8") as handle:
        return [(entry["method"], entry["path"]) for entry in json.load(handle)["routes"]]


def test_every_route_of_the_app_is_in_the_contract():
    assert sorted(_declared() - set(_listed())) == []


def test_every_route_in_the_contract_is_a_route_of_the_app():
    assert sorted(set(_listed()) - _declared()) == []


def test_the_contract_lists_a_route_once():
    listed = _listed()
    assert sorted({entry for entry in listed if listed.count(entry) > 1}) == []
