# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which of cockpit's records say which pack they are of, and which get their pack from where they are.

A record cockpit writes as an object with its own fields is stamped: `pack` names it, written by the store for every
writer (cockpit's or a plugin's that writes through it). A map keyed by ticket or card, a list, a log and everything a
lane or a tool writes under qa/ get their pack from their folder; the board database is Hermes's and each pack has its
own board. `WRITERS` names every writer of a record, so a new one says which it is (a test fails until it does)."""

import fnmatch
import os

from . import paths
from .errors import CockpitError, NeedMigrate

FIELD = "pack"
FOLDER, BOARD, INSTALL = "by folder", "by board", "the installation's"
# The watcher records under watch/: one object per watcher.
WATCHERS = (
    "advisories",
    "base-watch",
    "bumps",
    "ci-watch",
    "export",
    "housekeeping",
    "morning-digest",
    "perf-sync",
    "pr-watch",
    "slot-gc",
    "standup",
    "workspace-watch",
)
# Stamped types: {name: the patterns of their files under a pack's records folder, one part per folder}.
STAMPED = {
    "intent": ("outbox/*/*.json",),
    "inbox-row": ("inbox/*/*.json",),
    "inbox-press": ("acts/*/*.json",),
    "halt": ("qa/halt.json", "qa/*/halt.json"),
    "pr": ("qa/*/pr/*.json", "platform/pr/*.json"),
    "ci": ("qa/*/ci/*.json",),
    "chat": ("qa/*/chat.json", "chat/own.json"),
    "breakdown": ("qa/*/breakdown.json",),
    "plugin-tickets": ("watch/owners/*.json",),
    "plugin-prs": ("watch/owners/prs/*.json",),
    "watcher": tuple(f"watch/{name}.json" for name in WATCHERS),
}
# Every function of cockpit that writes a JSON record, and what it writes: a stamped type, or how its pack is known.
WRITERS = {
    "accounts._save_state": FOLDER,
    "acts._queue_rework": FOLDER,
    "acts._write": "pr",
    "acts.fail_login": FOLDER,
    "acts.rework_queued": FOLDER,
    "answers.dismiss": FOLDER,
    "answers.use": FOLDER,
    "barrier_pins._keep": INSTALL,
    "chat._write_record": "chat",
    "cleanup._write_record": FOLDER,
    "connector.record_runtime": INSTALL,
    "decompose.decompose": "breakdown",
    "decompose.decompose_or_queue": FOLDER,
    "decompose.decompose_queued": FOLDER,
    "egress._shared_browser": FOLDER,
    "gate._save_passes": FOLDER,
    "gate.announce": FOLDER,
    "gate.base_gone": FOLDER,
    "gate.digest": FOLDER,
    "github._set_pause": FOLDER,
    "halt.write": "halt",
    "health.save": "watcher",
    "helpers._write": FOLDER,
    "housekeeping._answer_other_session": FOLDER,
    "housekeeping._save_logins": FOLDER,
    "housekeeping._save_rates": FOLDER,
    "housekeeping.release_slot_waiters": FOLDER,
    "housekeeping.retry_sweeps": FOLDER,
    "housekeeping.slot_assign": FOLDER,
    "housekeeping.staging_audit": FOLDER,
    "housekeeping.unblock_published": FOLDER,
    "inbox.put_row": "inbox-row",
    "inbox.queue_act": "inbox-press",
    "intents.save": "intent",
    "intents.settle": "intent",
    "kanban._write_index": BOARD,
    "lend._write": FOLDER,
    "local._change": FOLDER,
    "local._save": FOLDER,
    "manifest.load_or_build": FOLDER,
    "notify.notify": FOLDER,
    "ops._write": FOLDER,
    "own_rows._say": "inbox-row",
    "owners.own": "plugin-tickets",
    "owners.own_prs": "plugin-prs",
    "pack_stamp.apply": INSTALL,
    "pages._write": FOLDER,
    "plugin_switch.switch": FOLDER,
    "quota._write": FOLDER,
    "record._write_json": FOLDER,
    "record.accepted": FOLDER,
    "record.run_recorder": FOLDER,
    "record.start": FOLDER,
    "record_write._dump": "pr",
    "refusals._save": FOLDER,
    "repo_gates._write": FOLDER,
    "resume.mark_resume": FOLDER,
    "scan.ack": FOLDER,
    "scan.run": FOLDER,
    "scrub.rebuild": INSTALL,
    "seat_names.set_form": INSTALL,
    "self_update._write_check": INSTALL,
    "settings._refreeze": INSTALL,
    "settings._save": INSTALL,
    "settings._save_pack": FOLDER,
    "settings.lend_chrome": FOLDER,
    "settings.seed_installation": INSTALL,
    "slots._write_stores": FOLDER,
    "slots.apply_capacity": FOLDER,
    "slots.capture_baseline": FOLDER,
    "slots.start_slot_runtime": FOLDER,
    "slots.write_slot_secret": FOLDER,
    "ticket_prs._add_one": "pr",
    "tracker.titles": FOLDER,
    "tracker_watch.dismiss": FOLDER,
    "tracker_watch.watch": FOLDER,
    "usage._keep": INSTALL,
}


def type_of(relative: str) -> str:
    """The stamped type of a file of this path under a records folder; "" for a file that is not stamped."""
    parts = relative.split(os.sep)
    for name, patterns in STAMPED.items():
        for pattern in patterns:
            wanted = pattern.split("/")
            if len(wanted) == len(parts) and all(fnmatch.fnmatchcase(*pair) for pair in zip(parts, wanted)):
                return name
    return ""


def record_roots() -> list:
    """(pack, its records folder) of every bound pack; [] where that cannot be told."""
    import yaml

    unread = (CockpitError, NeedMigrate, OSError, ValueError, yaml.YAMLError)
    try:
        names = paths.packs()
    except unread:
        return []  # no pack can be told: the record is written as it is, and the migration stamps it
    found = []
    for name in names:
        try:
            found.append((name, os.path.abspath(paths.records(name))))
        except unread:
            continue  # this pack's file cannot be read: the records of the others are stamped all the same
    return found


def owner(path: str, roots: list | None = None) -> tuple:
    """(pack, path under its records folder) of a file, by the folder it is in; ("", "") outside every pack's records."""
    real = os.path.abspath(path)
    for name, root in record_roots() if roots is None else roots:
        if real.startswith(root + os.sep):
            return name, real[len(root) + 1 :]
    return "", ""


def stamp(path, data) -> None:
    """Write `pack` into a record of a stamped type before it is written to this file. A record that names a pack keeps
    it: a rewrite never moves one to another pack."""
    if not isinstance(data, dict) or data.get(FIELD):
        return
    name, relative = owner(os.fspath(path))
    if name and name != paths.UNNAMED and type_of(relative):
        data[FIELD] = name


def marker() -> str:
    """The file that says the records of this installation were stamped (`cockpit migrate packs`)."""
    return os.path.join(paths.hermes_home(), "cockpit", "records-stamped.json")


def refusals():
    """`refusal` for one pass over many records: where each pack keeps its records is found once for all of them. A list
    of hundreds of records would otherwise spend most of its time finding that again for every one."""
    if not paths.several():
        return lambda _path, _data: ""
    roots, stamped = record_roots(), os.path.isfile(marker())
    return lambda path, data: _refused(path, data, roots, stamped)


def refusal(path: str, data) -> str:
    """Why a record read from this file is not to be acted on; "" when it is. With one pack nothing is refused: the pack
    is not in doubt. With several, a record stamped for another pack than its folder's, or, once the migration ran, not
    stamped at all."""
    return refusals()(path, data)


def _refused(path: str, data, roots: list, stamped: bool) -> str:
    if not isinstance(data, dict):
        return ""
    name, _relative = owner(path, roots)
    said = str(data.get(FIELD) or "")
    if not name or said == name:
        return ""
    if said:
        return f"{path} is stamped for the pack {said} and lies in {name}'s records"
    if stamped:
        return f"{path} names no pack: cockpit migrate packs --write stamps it"
    return ""
