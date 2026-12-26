# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which pack a request is for. Every route says where its pack comes from, in `dashboard/routes.contract.json`
(`pack_source`): `row` and `form` name it in the request and run inside it; `aggregate` lists every pack's rows;
`none` is the installation's own. With one pack bound, a request is handled as it always was. With several, a request
that needs a pack and names none is refused: there is no silent default. A list route asked about one ticket is such a
request. An installation route runs inside the default pack, where what it reads is kept until it has its own place."""

import json
import os
import re

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from cockpitlib import paths

ROW, FORM, AGGREGATE, NONE = "row", "form", "aggregate", "none"
SOURCES = (ROW, FORM, AGGREGATE, NONE)
# A query naming one thing: the same key names another thing in another pack, so a list route asked with one needs a pack.
ONE_THING = ("ticket",)

# How each list route's answers, one per pack, become one. "rows": lists joined, each item saying its pack; an item that
# is every pack's (`all_packs`) is taken once. "count": numbers added up; "maps": tables joined, a key both have written
# `<pack>/<key>`; "lists": the same for a table of lists, each item saying its pack and the key it was under; "named":
# rows that are bare names, made into items so each says its pack; "first": the whole answer of the first pack that has
# this key filled. Every other key is the installation's and comes from the default pack's answer.
JOINED = {
    "/advisories": {"rows": ("advisories", "notified"), "maps": ("sources",)},
    "/bumps": {"lists": ("repos", "started")},
    "/capacity": {"rows": ("flows", "environments")},
    "/jobs": {"rows": ("jobs",)},
    "/lane-runs": {"rows": ("runs",)},
    "/list": {"rows": ("intents", "rows"), "count": ("counts",)},
    "/needs-you": {
        "rows": ("rows", "cards", "watchers", "privileged", "plugins", "merge_ready", "answers", "tracker_notes")
    },
    "/plugin-pages": {"rows": ("pages",)},
    "/qa": {"rows": ("tickets",)},
    "/refusals": {"rows": ("refusals",)},
    "/screen": {
        "rows": ("inbox", "outbox", "board_cards", "live", "tickets", "qa"),
        "named": ("qa",),
        "count": ("need_you",),
    },
    "/shared-chrome": {"first": ("ticket",)},
    "/slots": {"rows": ("slots",)},
    "/tickets": {"rows": ("tickets",)},
}


def _tagged(items: list, name: str) -> list:
    return [{**item, "pack": name} if isinstance(item, dict) else item for item in items]


def _added(total, value):
    """Two counts, or two tables of counts, added up."""
    if isinstance(value, dict):
        return {key: _added((total or {}).get(key), value.get(key)) for key in {**(total or {}), **value}}
    return (total or 0) + (value or 0)


def _rows(answers: dict, key: str, named: bool) -> list:
    """The pack's lists under `key` as one. A row that is every pack's is each pack's answer alike: taken once."""
    out, once = [], set()
    for name, answer in answers.items():
        for item in answer.get(key) or []:
            item = {"ticket": item} if named else item
            if not (isinstance(item, dict) and item.get("all_packs")):
                out += _tagged([item], name)
            elif item.get("name") not in once:
                once.add(item.get("name"))
                out.append(item)
    return out


def _table(answers: dict, key: str, entry_of) -> dict:
    """The packs' tables under `key` as one; `entry_of(pack, key, value)` says what each value becomes."""
    table: dict = {}
    for name, answer in answers.items():
        for entry, value in (answer.get(key) or {}).items():
            table[f"{name}/{entry}" if entry in table else entry] = entry_of(name, entry, value)
    return table


def _tagged_value(name: str, _entry: str, value):
    return {**value, "pack": name} if isinstance(value, dict) else value


def _tagged_list(name: str, entry: str, value) -> list:
    return [{**item, "pack": name, "repo": entry} for item in value or []]


def joined(rule: dict, answers: dict, default: str) -> dict:
    """One answer from {pack: its answer}, by the route's rule."""
    out = dict(answers.get(default) or next(iter(answers.values()), {}))
    for key in rule.get("first", ()):
        name = next((name for name, answer in answers.items() if answer.get(key)), "")
        out = {**answers[name], "pack": name} if name else out
    for key in [key for key in rule.get("rows", ()) if key in out]:
        out[key] = _rows(answers, key, key in rule.get("named", ()))
    for key in [key for key in rule.get("count", ()) if key in out]:
        total = None
        for answer in answers.values():
            total = _added(total, answer.get(key))
        out[key] = total
    for kind, entry_of in (("maps", _tagged_value), ("lists", _tagged_list)):
        for key in [key for key in rule.get(kind, ()) if key in out]:
            out[key] = _table(answers, key, entry_of)
    return out


async def _every_pack(original, request, rule: dict):
    """The route once inside each pack, joined. A pack that cannot answer is named with why and takes nothing from the
    others; when none can, the first failure is the answer. `packs` names every bound pack, one that failed included (a
    page that saw only those that answered would stop naming the pack its other requests are for), and `default_pack`
    what a form preselects."""
    answers, failed = {}, {}
    for name in paths.packs():
        try:
            with paths.use_pack(name):
                response = await original(request)
            answers[name] = json.loads(response.body)
        except Exception as exc:  # noqa: BLE001 - one broken pack must not empty the other's lists
            failed[name] = exc
    if not answers:
        raise next(iter(failed.values()))
    out = joined(rule, answers, paths.default_pack())
    out["packs"], out["default_pack"] = list(paths.packs()), paths.default_pack()
    out["pack_errors"] = {name: str(getattr(exc, "detail", exc)) for name, exc in failed.items()}
    return JSONResponse(out)


def _contract() -> dict:
    """{(method, path): pack_source}."""
    with open(os.path.join(paths.PLUGIN_ROOT, "dashboard", "routes.contract.json"), encoding="utf-8") as handle:
        return {(entry["method"], entry["path"]): entry["pack_source"] for entry in json.load(handle)["routes"]}


async def named_pack(request) -> str:
    """The pack the request names: `?pack=`, else `pack` in its JSON body."""
    name = request.query_params.get("pack", "")
    if name or request.method != "POST":
        return name
    try:
        body = await request.json()  # kept by the request: the endpoint reads the same bytes
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ""
    value = body.get("pack") if isinstance(body, dict) else None
    return value if isinstance(value, str) else ""


def _own_path(path: str) -> str:
    """The route's path as the contract writes it. The host mounts the routes under /api/plugins/<plugin>, and a FastAPI
    that makes each route again when it includes a router gives it that full path."""
    return re.sub(r"^/api/plugins/[^/]+(?=/)", "", path)


class PackRoute(APIRoute):
    """A route that runs inside the pack its request names."""

    def get_route_handler(self):
        original = super().get_route_handler()
        table, own = _contract(), _own_path(self.path)
        source = next((table.get((method, own), ROW) for method in sorted(self.methods)), ROW)

        async def handler(request):
            if not paths.several():
                return await original(request)
            if source == NONE:
                with paths.use_pack(paths.default_pack()):
                    return await original(request)
            name = await named_pack(request)
            one = any(request.query_params.get(key) for key in ONE_THING)
            if not name and source == AGGREGATE and not one:
                return await _every_pack(original, request, JOINED.get(own, {}))
            known = paths.packs()
            if name not in known:
                reason = f"no pack named {name}" if name else "no pack given"
                raise HTTPException(400, f"{reason}: {len(known)} packs are bound ({', '.join(known)})")
            with paths.use_pack(name):  # a sync endpoint's thread is given a copy of this context
                return await original(request)

        return handler
