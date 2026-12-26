# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Workspace paths, and which pack they are of. Records live under the workspace hermes/ directory.

~/.hermes is the installation: seats, crons, the vault, and vault backups.

The binding holds one pack (`workspace:`, `pack:`) or several (`packs:`, `default:`). Every path function takes the pack,
as its name or as the loaded pack. Without one, the pack is the context's (use_pack), else the process's
(COCKPIT_PACK_NAME), else the only one bound. With two or more bound and none named it is `no pack given`: there is no
silent default. default_pack() is for what a person sees and can change (a form's preselection, a list's filter).
"""

import contextlib
import contextvars
import os

from .errors import CockpitError, NeedMigrate
from .ids import TicketKey, segment

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# What a shell may set to point one command somewhere else; with several packs each needs COCKPIT_PACK_NAME with it.
OVERRIDES = ("COCKPIT_WORKSPACE", "COCKPIT_PACK", "COCKPIT_ROOT", "COCKPIT_WT", "COCKPIT_VOLUMES")
PACK_ENV = "COCKPIT_PACK_NAME"
UNNAMED = "default"  # the only pack of an installation whose pack file names none
_CONTEXT: contextvars.ContextVar = contextvars.ContextVar("cockpit_pack", default="")
# (name, binding entry) of a pack being read from that entry and no other: one that is loaded, or about to be bound.
_ENTRY: contextvars.ContextVar = contextvars.ContextVar("cockpit_pack_entry", default=None)


def hermes_home() -> str:
    return os.path.realpath(os.environ.get("COCKPIT_HERMES_HOME") or os.path.expanduser("~/.hermes"))


def binding_file() -> str:
    return os.path.join(hermes_home(), "cockpit.yaml")


_BINDING = {}  # path -> ((mtime_ns, size), what the file said): the file is read again only when it changed


def load_binding():
    """The binding file as a dict. Every path of the records goes through it, thousands of times while one Outbox list
    is built, so an unchanged file is parsed once; a caller gets its own copy."""
    path = binding_file()
    try:
        seen = os.stat(path)
    except OSError:
        return {}
    stamp = (seen.st_mtime_ns, seen.st_size)
    kept = _BINDING.get(path)
    if kept is None or kept[0] != stamp:
        import yaml

        data = yaml.safe_load(open(path)) or {}
        kept = _BINDING[path] = (stamp, data if isinstance(data, dict) else {})
    return dict(kept[1])


def configured() -> dict:
    """The packs the binding file names in its map form, {name: entry}; {} for the one-pack form and for no binding."""
    table = load_binding().get("packs")
    if not isinstance(table, dict):
        return {}
    return {str(name): dict(entry) for name, entry in table.items() if isinstance(entry, dict)}


_PROPOSED: contextvars.ContextVar = contextvars.ContextVar("cockpit_pack_table", default=None)


@contextlib.contextmanager
def with_table(entries: dict):
    """Resolve as if the binding named these packs, to check a change before it is written."""
    token = _PROPOSED.set(dict(entries))
    try:
        yield
    finally:
        _PROPOSED.reset(token)


def _table() -> dict:
    """The packs in force: those the binding names, or those a change being checked would name."""
    proposed = _PROPOSED.get()
    return configured() if proposed is None else proposed


def is_bound() -> bool:
    """Whether the installation, or this shell, names a pack or a workspace at all."""
    data = load_binding()
    return bool(os.environ.get("COCKPIT_PACK") or data.get("pack") or data.get("workspace") or configured())


def packs() -> list:
    """The names of the bound packs. One name for the one-pack form and for a shell that only names a pack."""
    table = _table()
    if table:
        return list(table)
    return [_only_name()] if is_bound() else []


def several() -> bool:
    return len(_table()) > 1


def barred(name: str) -> bool:
    """Whether the barrier is on for this pack: several packs are bound and its entry in the binding says so. It is off
    by default: without it the packs are kept apart by their folders, seats, records and logins."""
    return several() and _table().get(name, {}).get("barrier") not in (None, False)


def any_barred() -> bool:
    return any(barred(name) for name in _table())


def default_pack() -> str:
    """The pack a form opens on and a list filters by, where the person sees it. Never the pack code acts on."""
    names = packs()
    if not names:
        raise NeedMigrate()
    default = str(load_binding().get("default") or "")
    return default if default in names else names[0]


def _head(path: str) -> dict:
    """`name` and `records_dir` of a pack file, read straight from it so a path lookup needs no loaded pack. Parsed once
    per version of the file (path, size, mtime) and of the personal values beside it."""
    from . import pack_local

    try:
        stat = os.stat(path)
    except OSError:
        return {}
    real = pack_local.real(path, stat)
    key = (stat.st_size, stat.st_mtime_ns, pack_local.stamp(os.path.dirname(real)))
    kept = _HEADS.get(path)
    if kept is None or kept[0] != key:
        data = pack_local.early(real) or {}
        found = data if isinstance(data, dict) else {}
        kept = _HEADS[path] = (key, {name: found.get(name) for name in ("name", "records_dir")})
    return kept[1]


_HEADS: dict = {}  # pack.yaml path -> (its stamp, its name and records_dir)


def _only_name() -> str:
    """The name of the only pack of the one-pack form: the pack file's own `name`."""
    try:
        name = _head(_pack_file(load_binding(), "", False)).get("name")
    except Exception:  # noqa: BLE001 - a pack file that cannot be read has no name to hold anything to
        return UNNAMED
    return str(name).strip() if isinstance(name, str) and name.strip() else UNNAMED


def asked(pack=None) -> str:
    """The pack named here: the argument, else this context's, else the process's; "" for none."""
    if pack:
        return str(pack.get("name") or "") if isinstance(pack, dict) else str(pack)
    return _CONTEXT.get() or os.environ.get(PACK_ENV, "")


def _unknown(name: str, known: list) -> CockpitError:
    return CockpitError(f"no pack named {name}; known: {', '.join(known) or 'none'}")


def _one_of(table: dict, pack) -> str:
    """Which of several bound packs is meant."""
    name = asked(pack)
    if not name:
        known = ", ".join(table)
        raise CockpitError(f"no pack given: {len(table)} packs are bound ({known}); name one with --pack or {PACK_ENV}")
    if name not in table:
        raise _unknown(name, list(table))
    acting = _CONTEXT.get() or os.environ.get(PACK_ENV, "")
    if isinstance(pack, dict) and acting and acting != name:  # a caller mixed two packs up: write nothing anywhere
        raise CockpitError(f"acting for {acting}, handed the pack of {name}")
    return name


def _entry(pack=None) -> tuple:
    """(name, binding entry, whether several are bound) of the pack meant. The name is "" for the one-pack form, where
    nothing needs it. A loaded pack handed to an installation with one pack means that pack, whatever it is called."""
    given = _ENTRY.get()
    if given is not None and (not pack or asked(pack) == given[0]):
        return given[0], given[1], True
    table = _table()
    loaded = isinstance(pack, dict)
    if len(table) > 1:
        meant = _one_of(table, pack)
        return meant, table[meant], True
    name, entry = next(iter(table.items())) if table else ("", load_binding())
    # with one pack there is nothing to choose: a name left in a seat's environment is not held against it
    named = "" if loaded else str(pack or _CONTEXT.get() or "")
    if named and named != (name or _only_name()):
        raise _unknown(named, [name or _only_name()])
    return name, entry, False


@contextlib.contextmanager
def using_entry(name: str, entry: dict):
    """Every path of pack `name` comes from this binding entry until the block ends; the environment changes none."""
    token = _ENTRY.set((name, dict(entry)))
    try:
        yield name
    finally:
        _ENTRY.reset(token)


def _declared_pack_file(entry: dict) -> str:
    """The pack file a binding entry names, without the environment."""
    value = entry.get("pack") or os.path.join(entry.get("workspace") or "", "cockpit-pack", "pack.yaml")
    return os.path.realpath(value)


@contextlib.contextmanager
def owning(pack_file: str):
    """With several packs, everything read while this pack file is loaded resolves to the places of the pack that owns it,
    whichever pack is acted for. A file no bound pack owns changes nothing."""
    table = _table()
    real = os.path.realpath(pack_file)
    owner = ""
    if len(table) > 1 and _ENTRY.get() is None:
        owner = next((name for name, entry in table.items() if _declared_pack_file(entry) == real), "")
    if not owner:
        yield
        return
    with using_entry(owner, table[owner]):
        yield


def current_pack() -> str:
    """The pack this code acts for, by name."""
    name = _entry()[0]
    return name or _only_name()


def _lane_keeps_to_its_pack(name: str) -> None:
    """A lane acts for the pack its seat was rendered for. With several packs, a lane that names none acts for none."""
    if not os.environ.get("COCKPIT_LANE"):
        return
    own = os.environ.get(PACK_ENV, "")
    if own and own != name:
        raise CockpitError(f"a lane of {own} cannot act for {name}")
    if not own and several():
        raise CockpitError(f"a lane that names no pack ({PACK_ENV}) cannot act for {name}: run cockpit setup")


@contextlib.contextmanager
def use_pack(pack):
    """Act for this pack until the block ends. A lane acts for its own pack and no other."""
    name = asked(pack)
    if not name:
        raise CockpitError("no pack given")
    known = packs()
    if known and name not in known:
        if isinstance(pack, dict) and len(known) == 1:
            name = known[0]
        else:
            raise _unknown(name, known)
    _lane_keeps_to_its_pack(name)
    token = _CONTEXT.set(name)
    try:
        yield name
    finally:
        _CONTEXT.reset(token)


def each_pack():
    """Every bound pack in turn, each inside its own context: for what lists all packs."""
    for name in packs():
        with use_pack(name):
            yield name


def in_context(function):
    """`function`, to run on another thread with the pack of this one: a new thread starts with no context."""
    context = contextvars.copy_context()

    def run(*args, **kwargs):
        return context.copy().run(function, *args, **kwargs)

    return run


def child_env(env=None, pack=None) -> dict:
    """The environment of a process started for this pack: it does not inherit the context, so it is told by name."""
    out = dict(os.environ if env is None else env)
    name = asked(pack)
    if name:
        out[PACK_ENV] = name
    return out


def env_naming(env: dict, pack_file: str) -> dict:
    """`env` for a child that is to read this pack file. With one pack bound COCKPIT_PACK names it; with several, the
    bound pack that owns it is named by COCKPIT_PACK_NAME, so its other places stay its own."""
    out = {key: value for key, value in env.items() if key not in (PACK_ENV, "COCKPIT_PACK")}
    table = _table()
    real = os.path.realpath(pack_file)
    owner = ""
    if len(table) > 1:
        owner = next((name for name, entry in table.items() if _declared_pack_file(entry) == real), "")
    if owner:
        out[PACK_ENV] = owner
    else:
        out["COCKPIT_PACK"] = pack_file
    return out


def _override(variable: str, name: str, many: bool) -> str:
    """The environment's value for one path of this pack. With several packs it is the pack COCKPIT_PACK_NAME names that
    it is for; without that name it cannot be told whose it is."""
    value = "" if _ENTRY.get() is not None else os.environ.get(variable, "")
    if not value or not many:
        return value
    own = os.environ.get(PACK_ENV, "")
    if not own:
        raise CockpitError(f"{variable} is set and several packs are bound: name its pack with {PACK_ENV}")
    return value if own == name else ""


def workspace(pack=None) -> str:
    name, entry, many = _entry(pack)
    value = _override("COCKPIT_WORKSPACE", name, many) or entry.get("workspace")
    if value:
        return os.path.realpath(value)
    raise NeedMigrate()


def _root(name: str, entry: dict, many: bool) -> str:
    value = _override("COCKPIT_ROOT", name, many) or entry.get("root")
    if value:
        return os.path.realpath(value)
    return os.path.dirname(workspace(name or None))


def root(pack=None) -> str:
    return _root(*_entry(pack))


def _pack_file(entry: dict, name: str, many: bool) -> str:
    value = _override("COCKPIT_PACK", name, many) or entry.get("pack")
    if value:
        return os.path.realpath(value)
    bound = entry.get("workspace")
    if not many:
        bound = os.environ.get("COCKPIT_WORKSPACE") or load_binding().get("workspace") or bound
    if not bound:
        raise NeedMigrate()
    return os.path.join(os.path.realpath(bound), "cockpit-pack", "pack.yaml")


def pack_path(pack=None) -> str:
    name, entry, many = _entry(pack)
    return _pack_file(entry or load_binding(), name, many)


def _entry_root(entry: dict) -> str:
    return os.path.realpath(entry.get("root") or os.path.dirname(os.path.realpath(entry.get("workspace") or "")))


def _shares_parent(name: str, entry: dict, kind: str) -> bool:
    """Another bound pack puts its `kind` folder in the same parent folder, or names one inside `<that folder>/kind`."""
    own = _entry_root(entry)
    base = os.path.join(own, kind) + os.sep
    return any(
        os.path.realpath(found[kind]).startswith(base) if found.get(kind) else _entry_root(found) == own
        for other, found in _table().items()
        if other != name
    )


def _side_folder(kind: str, pack) -> str:
    """The pack's worktree or volumes folder: named by the binding, else `<root>/<kind>`, with the pack's name under it
    when two packs have one root."""
    name, entry, many = _entry(pack)
    value = _override(f"COCKPIT_{kind.upper()}", name, many)
    if value:
        return value
    if entry.get(kind):
        return os.path.realpath(entry[kind])
    base = os.path.join(_root(name, entry, many), kind)
    return os.path.join(base, name) if many and _shares_parent(name, entry, kind) else base


def wt(pack=None) -> str:
    return _side_folder("wt", pack)


def volumes(pack=None) -> str:
    return _side_folder("volumes", pack)


def binding_for(name: str) -> dict:
    """Every path of one bound pack, by name."""
    known = packs()
    if name not in known:
        raise _unknown(name, known)
    return {
        "name": name,
        "workspace": workspace(name),
        "root": root(name),
        "pack": pack_path(name),
        "wt": wt(name),
        "volumes": volumes(name),
    }


DEFAULT_RECORDS = "hermes"


def scratch_of(pack: dict | None, many: bool | None = None) -> str:
    """The folder the pack's `scratch` names; with several packs bound, the pack's own folder under it."""
    base = str((pack or {}).get("scratch") or "")
    if base and (several() if many is None else many):
        return os.path.join(base, str(pack.get("name") or ""))
    return base


def records_name(pack=None) -> str:
    """The workspace folder the pack names for records (records_dir), or hermes. pack.load validates the value."""
    try:
        path = pack_path(pack)
    except NeedMigrate:
        return DEFAULT_RECORDS
    value = _head(path).get("records_dir")
    if not isinstance(value, str) or not value.strip() or os.path.isabs(value) or ".." in value.split("/"):
        return DEFAULT_RECORDS
    return os.path.normpath(value.strip())


def records(pack=None) -> str:
    """Records live here. Moving an older layout in is a migration step, not something a lookup does."""
    return os.path.join(workspace(pack), records_name(pack))


def outbox(pack=None) -> str:
    return os.path.join(records(pack), "outbox")


def qa(pack=None) -> str:
    return os.path.join(records(pack), "qa")


def watch_dir(pack=None) -> str:
    return os.path.join(records(pack), "watch")


def installation(name: str, of=None) -> str:
    """A file of what the packs share of this machine (totals, budget, quota, holds, the plugin's update): in one folder
    beside the binding. The first use copies what the default pack kept and leaves that file where it was; `of` cuts
    out of the copy what is one pack's own. While one pack is bound, an older cockpit may have written the pack's file
    since (a rollback): the newer of the two is the one in force."""
    path = os.path.join(hermes_home(), "cockpit", "installation", name)
    apart = _apart()
    if apart:
        return os.path.join(apart, name)
    old = _where_it_was(name)
    if not old or not _newer(old, path):
        return path
    return path if _adopt(old, path, of) else old


def machine_places(name: str) -> list:
    """Where a file of the machine is written: the folder beside the binding and, while one pack is bound, first the
    place an older cockpit reads, so a rollback finds what is in force."""
    apart = _apart()
    if apart:
        return [os.path.join(apart, name)]
    places = [os.path.join(hermes_home(), "cockpit", "installation", name)]
    if not several():
        try:
            places.insert(0, os.path.join(watch_dir(), name))
        except (CockpitError, NeedMigrate, OSError):
            pass  # no workspace to keep it in
    return places


def _apart() -> str:
    """The watch folder of a process whose environment points it at another workspace, pack file or root than the bound
    one, or "". What it reads and writes of the machine's files stays there, and nothing there becomes the
    installation's: a lane can set these variables for a command of its own."""
    try:
        if several():
            return ""
        entry = _entry()[1]
        bound = entry.get("workspace")
        if not bound:
            return ""
        kept = {
            "COCKPIT_WORKSPACE": bound,
            "COCKPIT_PACK": _declared_pack_file(entry),
            "COCKPIT_ROOT": entry.get("root") or os.path.dirname(os.path.realpath(bound)),
        }
        moved = any(
            os.environ.get(variable) and os.path.realpath(os.environ[variable]) != os.path.realpath(str(value))
            for variable, value in kept.items()
        )
        return watch_dir() if moved else ""
    except (CockpitError, NeedMigrate, OSError):
        return ""


def hand_back() -> None:
    """Write what the machine holds into the pack's own files, where a cockpit from before this folder reads it: the
    values written while two packs were bound are nowhere else."""
    from .store import write_bytes

    try:
        pack_watch = watch_dir(default_pack())
    except (CockpitError, NeedMigrate):
        return  # no workspace bound: there is no file of a pack to write
    for name in (
        "frozen-seats.json",
        "plan-windows.json",
        "plan-windows-good.json",
        "plugin-update.json",
        "settings.json",
    ):
        kept = os.path.join(hermes_home(), "cockpit", "installation", name)
        old = os.path.join(pack_watch, name)
        if not os.path.isfile(kept):
            continue
        with open(kept, "rb") as handle:
            data = handle.read()
        if name == "settings.json" and os.path.isfile(old):
            data = _over_record(old, data)
        os.makedirs(os.path.dirname(old), exist_ok=True)
        write_bytes(old, data, 0o600)


def _over_record(old: str, data: bytes) -> bytes:
    """A pack's Settings record with the machine's values over its own."""
    import json

    try:
        with open(old, encoding="utf-8") as handle:
            own = json.load(handle)
        return json.dumps({**own, **json.loads(data.decode("utf-8"))}).encode("utf-8")
    except (OSError, ValueError, TypeError):
        return data


def _where_it_was(name: str) -> str:
    """The default pack's file of this name from before the machine had its own folder; "" for none."""
    try:
        old = os.path.join(watch_dir(default_pack()), name)
    except Exception:  # noqa: BLE001 - a pack that cannot be read has no file to copy, and stops nothing here
        return ""
    return old if os.path.isfile(old) else ""


def _newer(old: str, path: str) -> bool:
    try:
        kept = os.stat(path).st_mtime_ns
    except OSError:
        return True
    return not several() and os.stat(old).st_mtime_ns > kept


def _adopt(old: str, path: str, of=None) -> bool:
    """Copy it. False where this process may not write: a lane held to its pack reads the old file."""
    from .store import write_bytes

    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(old, "rb") as handle:
            data = handle.read()
        write_bytes(path, of(data) if of else data, 0o600)
    except OSError:
        return False
    return True


def platform_dir(pack=None) -> str:
    return os.path.join(records(pack), "platform")


def chat_dir(pack=None) -> str:
    return os.path.join(records(pack), "chat")


def inside(root: str, *names, what: str = "name") -> str:
    """The path of those names under the root, each one segment. A path that a link takes out of the root is refused."""
    path = os.path.join(root, *[segment(name, what) for name in names])
    if not os.path.realpath(path).startswith(os.path.realpath(root) + os.sep):
        raise CockpitError(f"bad {what} {names[-1]!r}: it leads outside {root}")
    return path


def within(root: str, relative, what: str = "name") -> str:
    """That relative path under the root (a repository may be named group/name). One that is absolute, holds a NUL, or
    climbs or is linked out of the root is refused."""
    text = relative if isinstance(relative, str) else ""
    path = os.path.join(root, text)
    if (
        not text
        or "\x00" in text
        or os.path.isabs(text)
        or not os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
    ):
        raise CockpitError(f"bad {what} {relative!r}")
    return path


def _of(root: str, key, parts, what: str) -> str:
    """The one checked way from a key to its place under a root: the key is one path segment, its folder is not a link
    that leaves the root, and what is joined below it stays below it. No key at all ("" or None) is the root's own
    level, where the records that belong to no ticket live; it is never a way to another folder."""
    if key in ("", None):
        folder = root
    else:
        folder = os.path.join(root, segment(key, what))
        if os.path.islink(folder) and not os.path.realpath(folder).startswith(os.path.realpath(root) + os.sep):
            raise CockpitError(f"bad {what} {key!r}: it leads outside {root}")
    if not parts:
        return folder
    path = os.path.join(folder, *[str(part) for part in parts])
    if any("\x00" in str(part) for part in parts) or not (os.path.normpath(path) + os.sep).startswith(
        os.path.normpath(folder) + os.sep
    ):
        raise CockpitError(f"bad path {os.path.join(*[str(part) for part in parts])!r} under {what} {key!r}")
    return path


def qa_of(ticket: TicketKey | str, *parts, pack=None) -> str:
    """The ticket's records folder, or a path under it. Every path built from a ticket key goes through here."""
    return _of(qa(pack), ticket, parts, "ticket")


def outbox_of(ticket: TicketKey | str, *parts, pack=None) -> str:
    """The ticket's outbox folder, or a path under it (also the outbox's own files, by name)."""
    return _of(outbox(pack), ticket, parts, "ticket")


def worktree_of(ticket: TicketKey | str, repo: str = "", *, pack=None) -> str:
    """The ticket's checkouts folder, or its checkout of one repository (which may be named group/name)."""
    return _of(wt(pack), ticket, [repo] if repo else [], "ticket")


def receipt_log(pack=None) -> str:
    return os.path.join(outbox(pack), "_published.log")
