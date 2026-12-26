# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit migrate packs`: write `pack` into the records that lack it (record_table), before a second pack is bound.

Without --write it counts. With --write it keeps a copy of every file it will change and of the binding, writes the
binding in its map form, stamps each record in the file's own format and time, counts again, and only then sets the
marker after which several packs refuse an unstamped record. Run again, it stamps what has no stamp yet."""

import datetime
import glob
import json
import os
import re
import stat

import yaml

from . import pack_binding, paths, record_table
from .errors import CockpitError
from .intents import is_intent_file
from .store import copy_file, locked, refuse_claimed, write_bytes, write_json


def _files(name: str):
    """(type, path) of every file of a stamped type that pack `name` has."""
    base = paths.records(name)
    for kind, patterns in record_table.STAMPED.items():
        for pattern in patterns:
            for path in sorted(glob.glob(os.path.join(glob.escape(base), *pattern.split("/")))):
                if kind != "intent" or is_intent_file(os.path.basename(path)):
                    yield kind, path


def _read(path: str):
    """(bytes, record) of a file; the record is None for one that is not JSON. An empty file is a reserved number."""
    with open(path, "rb") as handle:
        raw = handle.read()
    if not raw.strip():
        return raw, {}
    try:
        return raw, json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw, None


def unstamped(name: str) -> tuple:
    """([(type, path)] of pack `name`'s records that name no pack, [the paths that could not be read])."""
    found, unreadable = [], []
    for kind, path in _files(name):
        _raw, data = _read(path)
        if data is None:
            unreadable.append(path)
        elif isinstance(data, dict) and data and not data.get(record_table.FIELD):
            found.append((kind, path))
    return found, unreadable


def seats_without_pack() -> list:
    """The seats whose environment names their lane and no pack: cockpit setup writes the pack, and runs before."""
    wrong = []
    for path in sorted(glob.glob(os.path.join(glob.escape(paths.hermes_home()), "profiles", "*", ".env"))):
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        if re.search(r"^COCKPIT_LANE=.", text, re.M) and not re.search(r"^COCKPIT_PACK_NAME=.", text, re.M):
            wrong.append(os.path.basename(os.path.dirname(path)))
    return wrong


def report() -> dict:
    """What a run would do: the unstamped records of each pack by type, and what stands in the way."""
    counts: dict = {}
    unreadable: list = []
    for name in paths.packs():
        found, broken = unstamped(name)
        unreadable += broken
        counts[name] = {}
        for kind, _path in found:
            counts[name][kind] = counts[name].get(kind, 0) + 1
    return {
        "unstamped": counts,
        "total": sum(sum(kinds.values()) for kinds in counts.values()),
        "unreadable": unreadable,
        "binding": "names its packs" if paths.configured() else "one pack: written in the form that names it",
        "seats_without_pack": seats_without_pack(),
        "stamped_before": os.path.isfile(record_table.marker()),
    }


def _reshaped(raw: bytes, data: dict, name: str) -> bytes:
    """The record with its pack, written the way the file was: indent, key order, separators, escaping, final newline."""
    text = raw.decode("utf-8")
    ordered = list(data) == sorted(data)
    data = {**data, record_table.FIELD: name}
    if ordered:
        data = {key: data[key] for key in sorted(data)}
    lead = re.match(r"\{\r?\n([ \t]+)", text)
    indent = lead.group(1) if lead else None
    compact = indent is None and '": ' not in text
    out = json.dumps(data, indent=indent, separators=(",", ":") if compact else None, ensure_ascii=raw.isascii())
    return (out + ("\n" if text.endswith("\n") else "")).encode("utf-8")


def _stamp_file(name: str, path: str) -> None:
    before = os.stat(path)
    raw, data = _read(path)
    if not isinstance(data, dict) or not data or data.get(record_table.FIELD):
        return
    write_bytes(path, _reshaped(raw, data, name), stat.S_IMODE(before.st_mode))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))  # pages order records by it


def _stamp(name: str, kind: str, path: str) -> None:
    if kind != "intent":
        _stamp_file(name, path)
        return
    ticket = os.path.basename(os.path.dirname(path))
    with paths.use_pack(name), locked(ticket):
        refuse_claimed(ticket, f"{ticket}/{os.path.basename(path)[: -len('.json')]}")
        _stamp_file(name, path)


def _keep(folder: str, name: str, path: str) -> None:
    target = os.path.join(folder, name, os.path.relpath(path, paths.records(name)))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    copy_file(path, target)
    os.chmod(target, 0o600)


def _name_the_packs(folder: str) -> str:
    """The binding in its map form, which is how a second pack can join it; the one that was there is kept."""
    path = paths.binding_file()
    if os.path.isfile(path):
        os.makedirs(folder, exist_ok=True)
        copy_file(path, os.path.join(folder, os.path.basename(path)))
    if paths.configured():
        return ""
    overrides = [variable for variable in paths.OVERRIDES if os.environ.get(variable)]
    if overrides:
        raise CockpitError(f"unset {', '.join(overrides)} first: the binding is written from the file, not the shell")
    entries = pack_binding.table()
    name = next(iter(entries))
    if name == paths.UNNAMED:
        raise CockpitError("the pack file names no pack: give it a name, then run this again")
    pack_binding.write(entries, name)
    return name


def _blockers() -> list:
    from .pack_migration import _gateway_running

    wrong = []
    if _gateway_running():
        wrong.append("Hermes's gateway is running: stop it, then run this again")
    seats = seats_without_pack()
    if seats:
        wrong.append(f"seats that name no pack ({', '.join(seats)}): run cockpit setup first")
    return wrong


def apply(name_packs: bool = True) -> dict:
    """Stamp every record, and say so. {stamped, backup, unreadable}. Refuses, with nothing written, what would leave
    a lane or a record without its pack. name_packs=False leaves the binding as it is: for packs not written there yet."""
    wrong = _blockers()
    if wrong:
        raise CockpitError("; ".join(wrong))
    when = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = os.path.join(paths.hermes_home(), "cockpit", "stamp-backups", when)
    todo = {name: unstamped(name)[0] for name in paths.packs()}
    for name, found in todo.items():
        for _kind, path in found:
            _keep(folder, name, path)
    if name_packs:
        _name_the_packs(folder)
    for name, found in todo.items():
        for kind, path in found:
            _stamp(name, kind, path)
    left, unreadable = {}, []
    for name in paths.packs():
        found, broken = unstamped(name)
        unreadable += broken
        if found:
            left[name] = [path for _kind, path in found]
    if left:
        first = next(iter(left.values()))[0]
        raise CockpitError(f"records still name no pack after the run ({first}): run it again")
    done = {"at": when, "stamped": {name: len(found) for name, found in todo.items()}}
    os.makedirs(os.path.dirname(record_table.marker()), exist_ok=True)
    write_json(record_table.marker(), done)
    return {"stamped": done["stamped"], "backup": folder, "unreadable": unreadable}


def before_another_pack(entries: dict) -> None:
    """A pack is added only to an installation whose records name their packs, the new one's too, and adding it gives
    the seats that are there their pack's name."""
    if not os.path.isfile(record_table.marker()):
        raise CockpitError("the records do not name their pack yet: run cockpit migrate packs --write first")
    # Before anything else changes, and first those that are bound: with two packs in the binding it can no longer be
    # written in its named form from the one-pack form.
    if report()["total"]:
        apply()
    with paths.with_table(entries):
        if report()["total"]:  # what the new pack's workspace already holds
            apply(name_packs=False)
    _share_the_totals()
    _name_the_seats()


def _share_the_totals() -> None:
    """The totals and budget in force become the machine's before a second pack reads them."""
    from .pack import load
    from .settings import seed_installation

    name = paths.default_pack()
    with paths.use_pack(name):
        seed_installation(load(paths.pack_path()))


def _name_the_seats() -> None:
    from .pack import load
    from .seat_rename import run

    with paths.use_pack(paths.default_pack()):
        run(load(paths.pack_path()), True)


def missing() -> list:
    """What doctor says about records without a pack, once a run has said there are none."""
    if not os.path.isfile(record_table.marker()):
        return []
    found = []
    for name in paths.packs():
        try:
            found += [path for _kind, path in unstamped(name)[0]]
        except (OSError, yaml.YAMLError):  # where its records are is in its file: doctor says it does not load
            continue
    return found


def flat_binding() -> dict:
    """The one-pack form of a binding that names one pack, which an older cockpit reads."""
    named = paths.configured()
    if len(named) > 1:
        raise CockpitError(
            f"{paths.binding_file()} names {len(named)} packs, and an older cockpit reads one: unbind the others with "
            "`cockpit pack remove NAME --write`, then roll back"
        )
    return dict(next(iter(named.values()))) if named else {}
