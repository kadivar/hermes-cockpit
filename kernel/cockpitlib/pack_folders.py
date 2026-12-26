# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Whose folder a path is, once several packs are bound. A lane that names a file, a folder to work in or a place to
search of another pack is refused, so that one pack's knowledge does not reach another's work by mistake. It reads the
arguments as they are written: it is a guard against mixing packs up, not a wall (that is the barrier)."""

import glob
import json
import os
import re

from . import caller, paths
from .errors import CockpitError, NeedMigrate

# Arguments that name one file or folder.
NAMED = ("path", "file_path", "workdir", "image_url")
# Arguments that are text in which a path may be written out: a command, a script, what a card says and sends.
WRITTEN = ("command", "code", "patch", "summary", "result", "artifacts", "metadata", "images")
SEARCHES = frozenset({"search_files"})  # they read everything below where they start
_PATH = re.compile(r"""(?<![\w.:/~-])(?:~|\$HOME|\$\{HOME\})?/[^\s'"`;|&<>(){}\[\],\\]+""")


def _clones(pack: dict) -> list:
    root = paths.root()
    named = [str(repo.get("path") or "") for repo in (pack.get("repos") or {}).get("repos") or []]
    return [path if os.path.isabs(path) else os.path.join(root, path) for path in named if path]


def _of(name: str) -> list:
    """The folders that are this pack's alone. Not its root: several packs may sit under one."""
    from .pack import load

    home = paths.hermes_home()
    found = glob.glob(os.path.join(glob.escape(home), "profiles", f"*_{glob.escape(name)}"))
    entry = paths.binding_for(name)
    found += [str(entry.get("workspace") or ""), os.path.dirname(str(entry.get("pack") or ""))]
    try:
        with paths.using_entry(name, entry):  # read, not acted for: a lane may act for no pack but its own
            found += [paths.wt(), paths.volumes()]
            pack = load(paths.pack_path())
            found += _clones(pack)
            found.append(os.path.join(home, "kanban", "boards", str(pack["board"])))
    except (CockpitError, NeedMigrate, OSError, KeyError, ValueError):
        pass  # a pack that does not load still has the folders its binding names
    return [os.path.realpath(folder) for folder in found if folder]


def _within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def owner(path: str, folders: dict) -> str:
    """The pack whose folder `path` is in, the closest folder deciding; "" for a place that is no pack's."""
    inside = [(len(folder), name) for name, found in folders.items() for folder in found if _within(path, folder)]
    return max(inside)[1] if inside else ""


def _resolve(named: str) -> str:
    home = os.path.expanduser("~")
    spelled = named.replace("${HOME}", home).replace("$HOME", home)
    base = os.environ.get("TERMINAL_CWD") or os.getcwd()
    return os.path.realpath(os.path.join(base, os.path.expanduser(spelled)))


def _named_paths(tool: str, given: dict) -> list:
    """(the path, whether everything below it is read) of each path this call names."""
    found = []
    for key in NAMED:
        value = given.get(key)
        if isinstance(value, str) and value and "://" not in value:
            found.append((_resolve(value), tool in SEARCHES and key == "path"))
    if tool in SEARCHES and not given.get("path"):
        found.append((_resolve("."), True))
    for key in WRITTEN:
        value = given.get(key)
        if value:
            text = value if isinstance(value, str) else json.dumps(value, default=str)
            found += [(_resolve(match), False) for match in _PATH.findall(text)]
    return found


def other_folder(tool: str, tool_input) -> str:
    """Why this call reaches into another pack's folder; "" when it does not."""
    given = tool_input if isinstance(tool_input, dict) else {}
    named = _named_paths(tool, given)
    if not named:
        return ""
    own = caller.pack()
    folders = {name: _of(name) for name in paths.packs()}
    for path, below in named:
        theirs = owner(path, folders)
        if theirs and theirs != own:
            return f"{path} is a folder of the pack {theirs}: a lane works only the files of its own pack"
        if below:
            inside = [name for name, found in folders.items() if name != own and any(_within(f, path) for f in found)]
            if inside:
                return f"a search from {path} reads the pack {inside[0]} too: search a folder of your own pack"
    return ""
