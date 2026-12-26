# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cockpit pack list|add|default|remove|rename`: the packs an installation binds. Each change prints its plan and is
written only with --write, as `init` does; writing is a human act."""

import json
import os
import sys

from . import pack_binding, paths
from .barrier import pin_all
from .errors import CockpitError

VERBS = ("list", "add", "barrier", "default", "remove", "rename")
USAGE = {
    "list": "cockpit pack list [--json]",
    "add": "cockpit pack add NAME --workspace DIR [--pack FILE] [--root DIR] [--barrier] [--write]",
    "barrier": "cockpit pack barrier NAME on|off [--write]",
    "default": "cockpit pack default NAME [--write]",
    "remove": "cockpit pack remove NAME [--write]",
    "rename": "cockpit pack rename OLD NEW",
}
_VALUES = {"add": ("--workspace", "--pack", "--root")}
_SWITCHES = {
    "list": ("--json",),
    "add": ("--barrier", "--write"),
    "barrier": ("--write",),
    "default": ("--write",),
    "remove": ("--write",),
    "rename": (),
}
_WORDS = {"list": 0, "add": 1, "barrier": 2, "default": 1, "remove": 1, "rename": 2}


def _refused(reason: str, verb: str) -> int:
    print(f"{reason}\n{USAGE[verb]}\nExamples:\n  {USAGE[verb]}", file=sys.stderr)
    return 2


def _parse(verb: str, argv: list):
    """(words, values, switches), or a reason why the line is refused."""
    words, values, switches, index = [], {}, set(), 0
    while index < len(argv):
        token = argv[index]
        if token in _VALUES.get(verb, ()):
            if index + 1 >= len(argv) or not argv[index + 1] or argv[index + 1].startswith("--"):
                return f"{token} needs a value"
            values[token] = argv[index + 1]
            index += 2
            continue
        if token.startswith("--"):
            if token not in _SWITCHES[verb]:
                return f"unknown option {token}"
            switches.add(token)
        else:
            words.append(token)
        index += 1
    if len(words) != _WORDS[verb]:
        return "stray argument" if len(words) > _WORDS[verb] else "missing argument"
    return words, values, switches


def run(argv: list) -> int:
    verb = argv[0]
    parsed = _parse(verb, argv[1:])
    if isinstance(parsed, str):
        return _refused(parsed, verb)
    words, values, switches = parsed
    return _RUN[verb](words, values, switches)


def _list(_words, _values, switches) -> int:
    default = paths.default_pack() if paths.packs() else ""
    rows = [{**paths.binding_for(name), "default": name == default} for name in paths.packs()]
    if "--json" in switches:
        print(json.dumps(rows, indent=2))
        return 0
    for row in rows:
        marks = " (default)" if row["default"] else ""
        marks += " (barrier on)" if paths.barred(row["name"]) else ""
        print(f"{row['name']}{marks}: {row['workspace']} · {row['pack']}")
    return 0


def _default_name(entries: dict) -> str:
    bound = str(paths.load_binding().get("default") or "")
    return bound if bound in entries else next(iter(entries))


def _add(words, values, switches) -> int:
    name = words[0]
    workspace = values.get("--workspace", "")
    if not workspace:
        return _refused("missing --workspace", "add")
    if not os.path.isdir(workspace):
        raise CockpitError(f"{workspace}: no such workspace folder")
    entries, wrong = pack_binding.plan_add(name, workspace, values.get("--pack", ""), values.get("--root", ""))
    if "--barrier" in switches:
        entries[name]["barrier"] = True
    print(f"plan: bind the pack {name} at {entries[name]['workspace']}; packs after: {', '.join(entries)}")
    if len(entries) > 1:
        _say_the_renames()
    locked = _cannot_hold(entries)
    for line in wrong:
        print(f"cockpit: {line}", file=sys.stderr)
    if wrong:
        return 2
    if "--write" not in switches:
        print(f"refused with --write: {locked}" if locked else "nothing written; --write binds it")
        return 0
    if locked:
        raise CockpitError(locked)
    from .outbox import human_gate

    human_gate("packs")
    _bind(entries, name)
    return 0


def _bind(entries: dict, name: str) -> None:
    """Write the binding with `name` added. Beside another pack, the records and seats are made ready for it first and
    the seats that were there are written again after."""
    if len(entries) > 1:
        from .pack_stamp import before_another_pack

        before_another_pack(entries)
    kept = pack_binding.write(entries, _default_name(entries))
    print(f"bound {name}" + (f"; the binding that was there is kept as {kept}" if kept else ""))
    if len(entries) > 1:
        _render_the_other_seats(name)
        if any(entry.get("barrier") for entry in entries.values()):
            pin_all()
        print("now run cockpit setup: it sets up every bound pack's seats, board and watchers")


def bind_added(name: str, workspace: str, pack_file: str) -> None:
    """Bind a pack `init` has just written beside the bound ones, as `pack add` does."""
    entries, wrong = pack_binding.plan_add(name, workspace, pack_file)
    if wrong:
        raise CockpitError("; ".join(wrong))
    _bind(entries, name)


def cannot_add(name: str) -> str:
    """Why a pack named `name` cannot be bound beside the bound ones, as far as that can be known before the pack is
    there; "" when it can."""
    from . import record_table
    from .ids import PackName
    from .seat_names import suffixed

    PackName(name)
    if name in paths.configured() or name in pack_binding.table():
        return f"a pack named {name} is already bound: name this one with --name"
    locked = _cannot_hold(pack_binding.table())
    if not locked and not os.path.isfile(record_table.marker()):  # no use stamping records for a pack refused anyway
        return "the records do not name their pack yet: run cockpit migrate packs --write first"
    if locked or suffixed():
        return locked
    from .pack import load
    from .seat_rename import blockers

    with paths.use_pack(paths.default_pack()):
        return "; ".join(blockers(load(paths.pack_path()), True))


def _render_the_other_seats(added: str) -> None:
    """The seats that were there are written again, now that another pack is beside theirs."""
    for name in paths.packs():
        if name != added:
            _render_seats(name)  # bound all the same


def _cannot_hold(entries: dict) -> str:
    """Why this machine cannot keep the barriers these entries ask for; "" when it can, and when none asks."""
    from .barrier_seat import blockers

    if len(entries) < 2 or not any(entry.get("barrier") for entry in entries.values()):
        return ""
    return "; ".join(blockers())


def _barrier(words, _values, switches) -> int:
    name, asked = words
    entries = pack_binding.table()
    if name not in entries:
        raise CockpitError(f"no pack named {name}; known: {', '.join(entries) or 'none'}")
    if asked not in ("on", "off"):
        return _refused("say on or off", "barrier")
    if len(entries) < 2:
        raise CockpitError("a barrier stands between packs: bind a second one first")
    wanted = {**entries, name: {key: value for key, value in entries[name].items() if key != "barrier"}}
    if asked == "on":
        wanted[name]["barrier"] = True
    print(f"plan: the barrier of {name} is {asked}; its seats are written again")
    if "--write" not in switches:
        locked = _cannot_hold(wanted)
        print(f"refused with --write: {locked}" if locked else "nothing written; --write sets it")
        return 0
    locked = _cannot_hold(wanted)
    if locked:
        raise CockpitError(locked)
    from .outbox import human_gate

    human_gate("packs")
    pack_binding.write(wanted, _default_name(wanted))
    if any(entry.get("barrier") for entry in wanted.values()):
        pin_all()
    _render_seats(name)
    print(f"the barrier of {name} is {asked}")
    return 0


def _render_seats(name: str) -> None:
    """A pack's seats written again; one that cannot be is refused by the hook until setup writes it."""
    from .pack import load
    from .seat_rename import render_again

    try:
        with paths.use_pack(name):
            render_again(load(paths.pack_path()))
    except (CockpitError, OSError, ValueError) as exc:
        print(
            f"cockpit: {name}: its seats were not written again ({exc}): run cockpit setup --pack {name} --rerender",
            file=sys.stderr,
        )


def _say_the_renames() -> None:
    """What adding a second pack does to the seats that are there, and what stands in its way."""
    from .pack import load
    from .seat_names import suffixed
    from .seat_rename import blockers, plan

    if suffixed():
        return
    with paths.use_pack(paths.default_pack()):
        pack = load(paths.pack_path())
        renames, wrong = plan(pack, True), blockers(pack, True)
    if renames:
        print("plan: rename the seats " + ", ".join(f"{old} to {new}" for old, new, _lane in renames))
    for line in wrong:
        print(f"before it can be written: {line}")


def _default(words, _values, switches) -> int:
    name = words[0]
    entries = pack_binding.table()
    if name not in entries:
        raise CockpitError(f"no pack named {name}; known: {', '.join(entries) or 'none'}")
    print(f"plan: forms and filters open on {name}")
    if "--write" in switches:
        set_default(name)
        print(f"default is {name}")
    else:
        print("nothing written; --write sets it")
    return 0


def set_default(name: str) -> None:
    """The one place the default pack changes, for the command and the Settings page."""
    from .outbox import human_gate

    human_gate("packs")
    entries = pack_binding.table()
    if name not in entries:
        raise CockpitError(f"no pack named {name}; known: {', '.join(entries) or 'none'}")
    if not paths.configured():  # the one-pack form has one choice, and it is the default already
        return
    pack_binding.write({**paths.configured()}, name)


def _busy(name: str) -> list:
    """Why the pack may not be removed yet. What cannot be read of a broken pack is said, and keeps it bound no longer."""
    import yaml

    from .intents import OPEN_STATUSES, all_intents
    from .kanban import open_cards

    pack, waiting, running = _loaded(name), [], []
    with paths.use_pack(name):
        try:
            waiting = [row["id"] for row in all_intents() if row.get("status") in OPEN_STATUSES]
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            _unchecked(name, "open intents", exc)
        if pack is None:
            _unchecked(name, "running lanes", "it does not load")
        else:
            running = sorted(open_cards(pack["board"], ("running",)))
    found = [f"{len(waiting)} open intents ({', '.join(waiting[:3])}…)"] if waiting else []
    return found + ([f"running lanes: {', '.join(running)}"] if running else [])


def _unchecked(name: str, what: str, why) -> None:
    print(f"cockpit: {name}: its {what} could not be checked ({why})", file=sys.stderr)


def _hand_back(kept: str) -> None:
    """The machine's values into the record of the one pack that stays, which is read over them from then on."""
    import yaml

    try:
        paths.hand_back()
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise CockpitError(
            f"nothing is unbound: {kept} stays, its pack file cannot be read, and the totals and budget in force would "
            f"be lost. Fix {paths.pack_path(kept)} first ({exc})"
        ) from exc


def _remove(words, _values, switches) -> int:
    name = words[0]
    entries = pack_binding.table()
    if name not in entries:
        raise CockpitError(f"no pack named {name}; known: {', '.join(entries) or 'none'}")
    if name == _default_name(entries):
        raise CockpitError(f"{name} is the default pack: choose another with `cockpit pack default NAME --write` first")
    busy = _busy(name)
    if busy:
        raise CockpitError(f"{name} is in use: {'; '.join(busy)}")
    left = _in_place({bound: entry for bound, entry in entries.items() if bound != name})
    print(f"plan: unbind {name}; its workspace and records stay on disk; packs after: {', '.join(left)}")
    for bound, entry in left.items():
        for key in [key for key in ("wt", "volumes") if entry.get(key) != entries[bound].get(key)]:
            print(f"plan: {bound} keeps its {key} folder {entry[key]}, now written in its binding")
    if "--write" not in switches:
        print("nothing written; --write removes it")
        return 0
    from .outbox import human_gate

    human_gate("packs")
    gone = _loaded(name)
    if len(left) == 1:  # before the write: from then on the pack's own record, however old, is read over the machine's
        _hand_back(next(iter(left)))
    kept = pack_binding.write(left, _default_name(left))
    if any(entry.get("barrier") for entry in left.values()) and len(left) > 1:
        pin_all()
    print(f"removed {name}; the binding that was there is kept as {kept}")
    _clear_from_the_root_home(gone)
    return 0


def _folders(entries: dict) -> dict:
    """{name: its wt and volumes folders} as a binding of these entries places them, the environment left out."""
    found = {}
    for name, entry in entries.items():
        with paths.using_entry(name, entry):
            found[name] = {"wt": paths.wt(), "volumes": paths.volumes()}
    return found


def _in_place(left: dict) -> dict:
    """The entries that stay, with `wt` or `volumes` written where unbinding another pack would move that folder: what
    is in it (checkouts, slot state) would be lost from view."""
    before = _folders(left)
    with paths.with_table(left):
        after = _folders(left)
    return {
        name: {**entry, **{key: path for key, path in before[name].items() if after[name][key] != path}}
        for name, entry in left.items()
    }


def _loaded(name: str):
    """A bound pack as it is, or None when it does not load."""
    import yaml

    from .pack import load

    try:
        with paths.use_pack(name):
            return load(paths.pack_path())
    except (CockpitError, OSError, ValueError, yaml.YAMLError):
        return None


def _clear_from_the_root_home(gone) -> None:
    from .setup import pack_removed

    try:
        pack_removed(gone)
    except (CockpitError, OSError) as exc:  # the pack is unbound all the same
        print(f"the root home still holds what it put there ({exc}): run cockpit setup", file=sys.stderr)


def _rename(words, _values, _switches) -> int:
    old, new = words
    print(
        f"a pack cannot be renamed: its records, seats and vault items carry the name {old}. By hand: stop the lanes, "
        f"`cockpit pack remove {old} --write`, and bind it again as {new} only with a workspace that has no records.",
        file=sys.stderr,
    )
    return 2


_RUN = {"list": _list, "add": _add, "barrier": _barrier, "default": _default, "remove": _remove, "rename": _rename}
