# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which plugin runs for which pack: the box of the Settings matrix, and what a pack load makes of it.

A box has three states. Not set: the plugin is on when the pack gives it a block, as it always was. On: also for a pack
that gives none, when the plugin supplies its own (`complete` in its cockpit_pack.py). Off: the plugin's page, kickoff
modes, settings and Inbox rows are gone for that pack, while its card kinds and ticket keys stay known, so a card that
runs already ends as usual. The choice is kept in the pack's Settings record, which a loaded pack is stamped with: a
change is seen by the next load, without a restart."""

import os

from .errors import CockpitError, PackError

KEPT_WHEN_OFF = ("card_kinds", "ticket_keys")
NO_BLOCK = "it has no settings of its own to start from: give it a block in pack.yaml"


def _record_path() -> str:
    from .settings import _overlay_path

    return _overlay_path()


def _saved() -> dict:
    from .settings import _record

    found = _record(_record_path()).get("plugins")
    return {name: on for name, on in found.items() if isinstance(on, bool)} if isinstance(found, dict) else {}


def chosen(pack_dir: str) -> dict:
    """{plugin: on} as Settings saved it for the pack in that folder. A pack file no binding names has none."""
    from .errors import NeedMigrate
    from .pack import consulted
    from .paths import pack_path

    try:
        if os.path.dirname(os.path.realpath(pack_path())) != os.path.realpath(pack_dir):
            return {}
        consulted(_record_path())
        return _saved()
    except (CockpitError, NeedMigrate, OSError):
        return {}


def settle(data: dict, raw: dict) -> dict:
    """The blocks a pack load works with: {plugin: block}, from the pack's own and from the boxes. `_plugins_off` names
    the ones switched off; `_plugins_refused` says why a ticked plugin does not run. A block the pack wrote is refused
    like any other pack error; a box alone never stops a pack from loading."""
    boxes = chosen(data["_dir"])
    found: dict = {}
    for name in [*raw, *(name for name, on in boxes.items() if name not in raw)]:
        given = name in raw
        block = dict(raw.get(name) or {})
        if boxes.get(name, given):
            _on(data, name, block, given, found)
        else:
            data["_plugins_off"].append(name)
            found[name] = _off(data, name, block)
    return found


def _on(data: dict, name: str, block: dict, given: bool, found: dict) -> None:
    from .pack import checked_block

    try:
        found[name] = checked_block(data, name, block, given)
    except PackError as exc:
        if given:
            raise
        data["_plugins_refused"][name] = str(exc).removeprefix(f"plugins.{name}: ")


def _off(data: dict, name: str, block: dict) -> dict:
    """What stays of a plugin that is switched off: what its running cards are read by."""
    from .pack import completed_block

    try:
        block = completed_block(data, name, block)[0]
    except PackError:
        pass  # it cannot run here: what the pack itself wrote is all there is to keep
    return {key: block[key] for key in KEPT_WHEN_OFF if block.get(key)}


def installed() -> list:
    """The plugins of the root home that read a pack: those with a cockpit_pack.py."""
    from .pack import PLUGIN_NAME, VALIDATOR
    from .paths import hermes_home

    folder = os.path.join(hermes_home(), "plugins")
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    return [
        name
        for name in names
        if name != "cockpit" and PLUGIN_NAME.match(name) and os.path.isfile(os.path.join(folder, name, VALIDATOR))
    ]


def _loaded() -> dict:
    """{pack: the loaded pack, or why it does not load}, for every bound pack."""
    from . import paths
    from .pack import load

    found: dict = {}
    for name in paths.packs():
        try:
            with paths.use_pack(name):
                found[name] = load(paths.pack_path())
        except (CockpitError, OSError) as exc:
            found[name] = str(exc)
    return found


def _cell(pack: dict, name: str) -> dict:
    """One box: whether the plugin is on in the pack acted for, whether it can be, and the tickets it works on."""
    from .owners import owned
    from .pack import checked_block

    off, refused = name in pack["_plugins_off"], pack["_plugins_refused"].get(name, "")
    on = not off and name in (pack.get("plugins") or {})
    why = refused
    if not on and not refused:
        given = (pack["_plugins_given"] or {}).get(name)
        try:
            checked_block(pack, name, dict(given or {}), given is not None)
        except PackError as exc:
            why = str(exc).removeprefix(f"plugins.{name}: ")
    return {
        "on": on,
        "chosen": _saved().get(name),
        "can": not why,
        "why": why,
        "tickets": sorted(ticket for ticket, owner in owned().items() if owner == name),
    }


def matrix() -> dict:
    """The Settings matrix: a row per plugin that reads a pack, a box per bound pack."""
    from . import paths

    loaded = _loaded()
    packs = {name: found for name, found in loaded.items() if isinstance(found, dict)}
    configured = {name for found in packs.values() for name in found["_plugins_given"]}
    rows = []
    for plugin in sorted({*installed(), *configured}):
        boxes = {}
        for name, found in packs.items():
            with paths.use_pack(name):
                boxes[name] = _cell(found, plugin)
        rows.append({"plugin": plugin, "packs": boxes})
    unread = {name: found for name, found in loaded.items() if isinstance(found, str)}
    return {"packs": list(loaded), "plugins": rows, "unread": unread}


def switch(name: str, on) -> dict:
    """Set the box of one plugin for the pack acted for: true, false, or None for as the pack file says. A choice the
    pack would no longer load with, or that the plugin refuses, is put back and its reason is the answer."""
    from .pack import PLUGIN_NAME, load
    from .paths import current_pack, installation, pack_path
    from .settings import _record
    from .store import dump_json, locked_file

    if not isinstance(name, str) or not PLUGIN_NAME.match(name) or name == "cockpit":
        raise CockpitError("name a plugin")
    if on is not None and not isinstance(on, bool):
        raise CockpitError("on is true, false, or null for as the pack file says")
    path = _record_path()
    with locked_file(installation("settings.json")):
        before = _record(path)
        boxes = {key: value for key, value in (before.get("plugins") or {}).items() if key != name}
        if on is not None:
            boxes[name] = on
        os.makedirs(os.path.dirname(path), exist_ok=True)
        dump_json(path, {**before, "plugins": boxes})
        try:
            refused = load(pack_path())["_plugins_refused"].get(name, "")
        except CockpitError as exc:
            refused = str(exc)
        if refused and on:
            dump_json(path, before)
            raise CockpitError(f"{name} cannot run for {current_pack()}: {refused}")
    said = {True: "on", False: "off", None: "as its pack file says"}[on]
    return {"ok": True, "out": f"{name} is {said} for {current_pack()}"}
