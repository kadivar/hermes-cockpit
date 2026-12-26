# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs a request names its pack and runs inside it; one that names none is refused. Every route says in
the contract where its pack comes from."""

import json
import os
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cockpitlib import paths
from cockpitlib.pack import load
from cockpitlib.test_flow import next_run_dir
from dashboard.cockpit.pack_scope import AGGREGATE, JOINED, NONE, SOURCES, joined
from dashboard.cockpit.router import router
from tests.support.both_packs import _client
from tests.support.two_packs import NAMES, TICKET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_every_route_says_where_its_pack_comes_from():
    with open(os.path.join(ROOT, "dashboard", "routes.contract.json"), encoding="utf-8") as handle:
        entries = json.load(handle)["routes"]
    assert [entry["path"] for entry in entries if entry.get("pack_source") not in SOURCES] == []


def _repos(client, name: str) -> list:
    response = client.get("/repos", params={"pack": name})
    assert response.status_code == 200, response.text
    return response.text


def test_a_read_shows_the_pack_it_names(two_packs):
    client = _client()
    assert "ledger" in _repos(client, "bravo") and "ledger" not in _repos(client, "acme")


def test_a_request_that_names_no_pack_or_an_unknown_one_is_refused(two_packs):
    client = _client()
    for params in ({}, {"pack": "gamma"}):
        response = client.get("/repos", params=params)
        assert response.status_code == 400 and "2 packs are bound (acme, bravo)" in response.json()["detail"]
    assert client.post("/upload", json={"ticket": TICKET, "text": "x"}).status_code == 400


def test_a_write_that_names_its_pack_in_the_body_lands_in_that_pack(two_packs):
    client = _client()
    response = client.post("/upload", json={"ticket": TICKET, "name": "note.txt", "text": "x", "pack": "bravo"})
    assert response.status_code == 200, response.text
    assert os.path.isdir(paths.qa_of(TICKET, pack="bravo")) and not os.path.isdir(paths.qa_of(TICKET, pack="acme"))


def test_requests_for_both_packs_at_once_stay_apart(two_packs):
    client = _client()
    asked = [NAMES[index % 2] for index in range(24)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        answers = list(pool.map(lambda name: (name, _repos(client, name)), asked))
    assert all(("ledger" in text) == (name == "bravo") for name, text in answers)


def test_with_one_pack_a_request_needs_no_name(env):
    assert _client().get("/repos").status_code == 200


def _listed():
    with open(os.path.join(ROOT, "dashboard", "routes.contract.json"), encoding="utf-8") as handle:
        return [entry["path"] for entry in json.load(handle)["routes"] if entry["pack_source"] == AGGREGATE]


def test_every_list_route_says_how_two_answers_become_one():
    assert sorted(_listed()) == sorted(JOINED)


def test_every_list_route_answers_for_both_packs_at_once(two_packs):
    client = _client()
    for path in _listed():
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert response.json()["packs"] == list(NAMES) and response.json()["pack_errors"] == {}, path


def _mounted(prefix: str):
    """A client of the routes under a prefix, each made again with its full path: what the host's older FastAPI does
    when it includes a router, whichever version runs this test."""
    app = FastAPI()
    for route in router.routes:
        app.router.add_api_route(
            prefix + route.path, route.endpoint, methods=list(route.methods), route_class_override=type(route)
        )
    return TestClient(app)


def test_a_route_mounted_under_the_hosts_prefix_keeps_its_rule(two_packs):
    prefix = "/api/plugins/cockpit"
    client = _mounted(prefix)
    for path in _listed():
        response = client.get(prefix + path)
        assert response.status_code == 200, (path, response.text)
        assert response.json()["packs"] == list(NAMES), path
    with open(os.path.join(ROOT, "dashboard", "routes.contract.json"), encoding="utf-8") as handle:
        entries = json.load(handle)["routes"]
    own = [entry["path"] for entry in entries if entry["pack_source"] == NONE and entry["method"] == "GET"]
    refused = [path for path in own if "no pack given" in client.get(prefix + path).text]
    assert own and refused == []
    assert client.get(prefix + "/repos").status_code == 400
    assert client.get(prefix + "/repos", params={"pack": "bravo"}).status_code == 200


def test_a_joined_list_says_whose_each_row_is(two_packs):
    for name, path in ((name, two_packs[name]["pack"]) for name in NAMES):
        with paths.use_pack(name):
            run = next_run_dir(load(path), paths.qa_of(TICKET, pack=name))
        os.makedirs(run)
        with open(os.path.join(run, "shot.png"), "wb") as handle:
            handle.write(b"x")
    rows = _client().get("/qa").json()["tickets"]
    assert sorted((row["pack"], row["ticket"]) for row in rows) == [("acme", TICKET), ("bravo", TICKET)]


def test_a_broken_pack_file_leaves_the_other_packs_lists(two_packs):
    with open(two_packs["bravo"]["pack"], "a", encoding="utf-8") as handle:
        handle.write("\nnot_a_key: [\n")
    answer = _client().get("/tickets").json()
    assert (
        answer["packs"] == list(NAMES) and answer["default_pack"] == "acme" and list(answer["pack_errors"]) == ["bravo"]
    )


def test_counts_are_added_and_the_installations_own_keys_stay():
    rule = {"rows": ("rows",), "count": ("counts",), "maps": ("repos",)}
    answers = {
        "a": {"limit": 3, "rows": [{"id": 1}], "counts": {"held": 1}, "repos": {"web": {"n": 1}}},
        "b": {"limit": 9, "rows": [{"id": 1}], "counts": {"held": 2, "sent": 1}, "repos": {"web": {"n": 2}}},
    }
    assert joined(rule, answers, "a") == {
        "limit": 3,
        "rows": [{"id": 1, "pack": "a"}, {"id": 1, "pack": "b"}],
        "counts": {"held": 3, "sent": 1},
        "repos": {"web": {"n": 1, "pack": "a"}, "b/web": {"n": 2, "pack": "b"}},
    }


def test_no_route_of_the_contract_is_left_without_a_pack(two_packs):
    client = _client()
    with open(os.path.join(ROOT, "dashboard", "routes.contract.json"), encoding="utf-8") as handle:
        entries = json.load(handle)["routes"]
    lost = []
    for entry in entries:
        path, source = entry["path"], entry["pack_source"]
        if path in (
            "/update-check",
            "/update-apply",
            "/setup",
        ):  # they act on the plugin's own checkout and the machine
            continue
        named = {"pack": "bravo"} if source in ("row", "form") else {}
        try:
            if entry["method"] == "GET":
                answer = client.get(path, params=named).text
            else:
                answer = client.request(entry["method"], path, json=named, params=named).text
        except Exception as exc:  # noqa: BLE001 - an empty request may fail in the route; only a missing pack matters here
            answer = str(exc)
        if "no pack given" in answer:
            lost.append((entry["method"], path, source))
    assert lost == []


def test_a_list_asked_about_one_ticket_needs_its_pack(two_packs):
    client = _client()
    assert client.get("/qa", params={"ticket": TICKET}).status_code == 400
    assert client.get("/qa", params={"ticket": TICKET, "pack": "bravo"}).status_code == 200


def test_the_lent_browser_is_shown_from_the_pack_that_lent_it():
    answers = {"a": {"ticket": "", "until": 0}, "b": {"ticket": "ABC-1", "until": 9}}
    assert joined({"first": ("ticket",)}, answers, "a") == {
        "ticket": "ABC-1",
        "until": 9,
        "pack": "b",
    }
