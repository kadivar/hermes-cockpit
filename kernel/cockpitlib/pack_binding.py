# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Several packs in one binding: what would clash between them, and the one writer of the map form.

Two packs may share a parent folder and a forge. They may not share a workspace, a worktree or volumes folder, a board, a
local clone, a slot's port or folder, or a scratch folder. Every check reads all packs at once, so it runs where all of
them can be read (`pack check`, `pack add`, `setup`, `doctor`, gateway start), never on each read of the binding."""

import contextlib
import hashlib
import os
import subprocess

from . import paths
from .errors import CockpitError, NeedMigrate
from .ids import PackName

SEAT_NAME_MAX = 64  # Hermes takes no longer profile name
_FOLDERS = ("workspace", "wt", "volumes")


def table() -> dict:
    """{name: binding entry} of the packs in force, the one-pack form read as one entry under the pack's own name."""
    names = paths.packs()
    found = paths.configured()
    if found:
        asked = paths._table()  # a second pack being proposed is not in the file yet
        return {name: found.get(name) or asked[name] for name in names}
    if not names:
        return {}
    data = paths.load_binding()
    entry = {"workspace": paths.workspace(), "pack": paths.pack_path()}
    for key in ("root", "wt", "volumes"):
        if data.get(key):
            entry[key] = data[key]
    return {names[0]: entry}


def unusable_default() -> str:
    """With several packs, why the default one cannot be used; "" when it can. Forms then open on a pack that is not the
    one the person chose, so the pages say it."""
    if not paths.several():
        return ""
    from .pack import load

    choose = "choose another with `cockpit pack default NAME --write`"
    named = str(paths.load_binding().get("default") or "")
    if named and named not in paths.packs():
        return f"the default pack {named} is not bound: {choose}"
    name = paths.default_pack()
    try:
        with paths.use_pack(name):
            load(paths.pack_path())
    except (CockpitError, NeedMigrate, OSError):
        # a page shows this: the error's own text, with its paths, is for the person's terminal
        return f"the default pack {name} cannot be read (cockpit pack check says why): fix it, or {choose}"
    return ""


def _git_common_dir(folder: str) -> str:
    """The repository a checkout belongs to: a clone's own .git, and the same for every worktree of it."""
    try:
        ran = subprocess.run(
            ["git", "-C", folder, "rev-parse", "--git-common-dir"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    found = ran.stdout.strip()
    return os.path.realpath(os.path.join(folder, found)) if ran.returncode == 0 and found else ""


def _clones(pack: dict, root: str) -> dict:
    """{git common dir: repo name} of the pack's local clones that are there."""
    found = {}
    for repo in (pack.get("repos") or {}).get("repos") or []:
        path = str(repo.get("path") or "")
        folder = path if os.path.isabs(path) else os.path.join(root, path)
        common = _git_common_dir(folder) if path and os.path.isdir(folder) else ""
        if common:
            found[common] = str(repo.get("name"))
    return found


def _slot_count(pack: dict) -> int:
    """The slots in force: the Settings page's number where it was raised over the pack's."""
    declared = int(pack["seats"]["slots"])  # a required key: pack.load has refused a pack without it
    try:
        from .settings import pack_seats

        return max(declared, int(pack_seats(pack)["slots"]))
    except (CockpitError, OSError, KeyError, ValueError):
        return declared


def _ports(pack: dict) -> dict:
    """{port: "slots.ports.<key> (slot n)"} for every port of every slot."""
    found = {}
    for key, base in ((pack.get("slots") or {}).get("ports") or {}).items():
        for slot in range(1, _slot_count(pack) + 1):
            found[int(base) + slot] = f"slots.ports.{key} (slot {slot})"
    return found


def slot_paths(pack: dict) -> dict:
    """{path as it is named, links not followed: what names it} of every slot's state and data folder."""
    config = pack.get("slots") or {}
    found: dict = {}
    if not config:
        return found
    for slot in range(1, _slot_count(pack) + 1):
        for field in ("state_dir", "data_dir"):
            template = config.get(field)
            if template:
                path = template.format(slot=slot, root=paths.root(), workspace=paths.workspace())
            else:
                path = os.path.join(paths.volumes(), f"slot-{slot}")
            found[os.path.abspath(path)] = f"slots.{field} (slot {slot})"
    return found


def _slot_folders(pack: dict) -> dict:
    """{real path: what names it} of every slot's state and data folder."""
    return {os.path.realpath(path): told for path, told in slot_paths(pack).items()}


def _tree_digest(folder: str) -> str:
    """What a plugin's folder holds, whatever it is called and wherever it is."""
    seen = hashlib.sha256()
    for base, folders, files in os.walk(folder):
        folders[:] = sorted(name for name in folders if name not in ("__pycache__", ".git"))
        for name in sorted(files):
            path = os.path.join(base, name)
            seen.update(os.path.relpath(path, folder).encode() + b"\0")
            with contextlib.suppress(OSError), open(path, "rb") as handle:
                seen.update(hashlib.sha256(handle.read()).digest())
    return seen.hexdigest()


def _root_plugins(pack: dict) -> dict:
    """{name: digest} of the plugins the pack puts in the root home, which every pack shares."""
    from .pack import extra_plugins_for

    return {plugin["name"]: _tree_digest(plugin["path"]) for plugin in extra_plugins_for(pack, "root")}


def _longest_seat(pack: dict) -> str:
    from .lanes import seats_from

    declared = seats_from(pack, {**pack["seats"], "slots": _slot_count(pack)})
    return max((lane for lanes in declared.values() for lane in lanes), key=len, default="")


def read(name: str, entry: dict) -> dict:
    """One pack of a binding, read from that entry: its places, and what of it two packs may not share."""
    from .pack import load

    with paths.using_entry(name, entry):
        pack = load(paths.pack_path())
        scratch = paths.scratch_of(pack, many=True)
        return {
            "name": name,
            "pack": pack,
            "workspace": paths.workspace(),
            "wt": paths.wt(),
            "volumes": paths.volumes(),
            "board": str(pack.get("board") or ""),
            "clones": _clones(pack, paths.root()),
            "root_plugins": _root_plugins(pack),
            "ports": _ports(pack),
            "folders": _slot_folders(pack),
            "scratch": os.path.realpath(scratch) if scratch else "",
        }


def _inside(path: str, other: str) -> bool:
    return path == other or path.startswith(other + os.sep)


def _overlap(first: str, second: str) -> bool:
    return _inside(first, second) or _inside(second, first)


def _own(found: dict) -> list:
    """A sentence for each thing wrong with one pack's own binding."""
    name = found["name"]
    wrong = []
    try:
        PackName(name)
    except CockpitError as exc:
        return [str(exc)]
    own = found["pack"].get("name")
    if own != name:
        wrong.append(f"{name}: its pack file names itself {own!r}; bind it under that name")
    lane = _longest_seat(found["pack"])
    if len(f"{lane}_{name}") > SEAT_NAME_MAX:
        wrong.append(f"{name}: the seat name {lane}_{name} is longer than {SEAT_NAME_MAX} characters")
    return wrong


def _shared_folders(first: dict, second: dict) -> list:
    both = f"{first['name']} and {second['name']}"
    wrong = []
    for mine in _FOLDERS:
        for theirs in _FOLDERS:
            one, two = os.path.realpath(first[mine]), os.path.realpath(second[theirs])
            if _overlap(one, two):
                wrong.append(f"{both}: the {mine} folder {one} and the {theirs} folder {two} overlap")
    for one, told in first["folders"].items():
        for two, other in second["folders"].items():
            if _overlap(one, two):
                wrong.append(f"{both}: {told} and {other} share the folder {min(one, two, key=len)}")
    if first["scratch"] and second["scratch"] and _overlap(first["scratch"], second["scratch"]):
        wrong.append(f"{both}: their scratch folders overlap ({first['scratch']}, {second['scratch']})")
    return wrong


def _clash(first: dict, second: dict) -> list:
    """A sentence for each thing the two packs would share."""
    both = f"{first['name']} and {second['name']}"
    wrong = _shared_folders(first, second)
    if first["board"] and first["board"] == second["board"]:
        wrong.append(f"{both}: both use the board {first['board']}")
    for common in sorted(set(first["clones"]) & set(second["clones"])):
        wrong.append(f"{both}: the same local clone, {common}, is in both packs")
    for plugin in sorted(set(first["root_plugins"]) & set(second["root_plugins"])):
        if first["root_plugins"][plugin] != second["root_plugins"][plugin]:
            wrong.append(f"{both}: each puts a different plugin named {plugin} in the root home, which holds one")
    for port in sorted(set(first["ports"]) & set(second["ports"])):
        wrong.append(f"{both}: port {port} is {first['ports'][port]} of one and {second['ports'][port]} of the other")
    return wrong


def problems(entries: dict, default: str = "") -> list:
    """Every reason these packs may not be bound together; empty when there is none."""
    wrong, found = [], []
    for name, entry in entries.items():
        try:
            found.append(read(name, entry))
        except (CockpitError, NeedMigrate, OSError) as exc:
            wrong.append(f"{name}: cannot be loaded: {exc}")
    for index, first in enumerate(found):
        wrong += _own(first)
        if len(entries) > 1:
            for second in found[index + 1 :]:
                wrong += _clash(first, second)
    if default and default not in entries:
        wrong.append(f"default: {default} is not a bound pack")
    return list(dict.fromkeys(wrong))


def bound_problems() -> list:
    """The clashes of the binding as it stands, with every pack it names, also one the lock keeps out."""
    named = paths.configured()
    if not named:
        return []
    default = str(paths.load_binding().get("default") or "")
    return ([] if default else ["default: the binding names no default pack"]) + problems(named, default)


def _moved(entries: dict, name: str) -> list:
    """The bound packs' folders that would have a new place once `name` joins them, and are not empty."""
    before = {bound: read(bound, entry) for bound, entry in table().items()}
    wrong = []
    with paths.with_table(entries):
        for bound, was in before.items():
            now = {"wt": paths.wt(bound), "volumes": paths.volumes(bound)}
            for kind, place in now.items():
                if place != was[kind] and os.path.isdir(was[kind]) and os.listdir(was[kind]):
                    wrong.append(
                        f"{bound}: binding {name} beside it would move its {kind} folder from {was[kind]}, which is not "
                        f"empty; give {name} a workspace in another parent folder"
                    )
    return wrong


def entry_for(workspace: str, pack_file: str = "", root: str = "") -> dict:
    entry = {"workspace": os.path.realpath(workspace)}
    if pack_file:
        entry["pack"] = os.path.realpath(pack_file)
    if root:
        entry["root"] = os.path.realpath(root)
    return entry


def plan_add(name: str, workspace: str, pack_file: str = "", root: str = "") -> tuple:
    """(the entries after adding, what is wrong with them)."""
    PackName(name)
    current = table()
    if name in paths.configured() or name in current:
        raise CockpitError(f"a pack named {name} is already bound")
    entries = {**current, name: entry_for(workspace, pack_file, root)}
    with paths.with_table(entries):
        wrong = problems(entries)
    if current and not wrong:
        wrong = _moved(entries, name)
    return entries, wrong


def write(entries: dict, default: str) -> str:
    """The map form, whole or not at all; the file it replaces is kept beside it. Returns that copy's path, or ""."""
    import yaml

    from .store import write_text

    path = paths.binding_file()
    kept = ""
    if os.path.isfile(path):
        kept = path + ".bak"
        with open(path, encoding="utf-8") as handle:
            write_text(kept, handle.read())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_text(path, yaml.safe_dump({"default": default, "packs": entries}, sort_keys=False, allow_unicode=True))
    return kept
