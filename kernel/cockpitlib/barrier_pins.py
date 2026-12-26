# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the barrier is built from, as a person's last setup read it: each pack's folders, sign-ins, remotes and the
files a lane may only read, kept in the Hermes home where no lane writes. A lane's later edit of a pack file, a
repository's git pointer or a slot folder changes nothing a lane reaches."""

import json
import os
import subprocess

from . import paths
from .errors import CockpitError
from .store import dump_json

GIT_SIGN_IN = ("credential.helper",)  # an ssh command is refused to a pack: the push fence


def _file() -> str:
    return os.path.join(paths.hermes_home(), "cockpit-barrier", "places.json")


def stored() -> dict:
    try:
        with open(_file(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _keep(data: dict) -> None:
    os.makedirs(os.path.dirname(_file()), mode=0o700, exist_ok=True)
    dump_json(_file(), data)


def _declared(old: dict, new: dict, field: str) -> dict:
    """The repos read before that the pack still declares, with what was read of them then."""
    return {repo: said for repo, said in (old.get(field) or {}).items() if repo in new["repos"]}


def _as_before(old: dict, new: dict) -> list:
    """A repository's address and its git folder are read from files a lane writes. One that was read before stays as it
    was: what differs now is said, and only the person takes it over (`cockpit setup --repin`)."""
    said = []
    for repo, url in _declared(old, new, "remotes").items():
        now = new["remotes"].get(repo)
        if now != url:
            said.append(f"{repo}: its origin is now {now or 'none'}; kept {url}")
            new["remotes"][repo] = url
    for repo, common in _declared(old, new, "commons").items():
        now = new["commons"].get(repo)
        if now and now != common:
            said.append(f"{repo}: its git folder is now {now}; kept {common}")
            new["commons"][repo] = common
            others = set(new["commons"].values())
            new["write"] = sorted({*(path for path in new["write"] if path != now or path in others), common})
    checkouts = [os.path.dirname(path) for path in new["commons"].values() if os.path.basename(path) == ".git"]
    new["clones"] = _real(checkouts)
    return [f"{line} (run cockpit setup --repin if you changed it)" for line in said]


def pinned(name: str, entry: dict, table: dict) -> dict:
    """One pack's places as last read for this entry of the binding; read now, and kept, when there are none."""
    known = stored()
    found = known.get(name)
    if found and found.get("entry") == entry:
        return found
    was, found = found, read(name, entry, table)
    if was:
        _as_before(was, found)
    _keep({**known, name: found})
    return found


def pin(table: dict, repin: bool = False) -> list:
    """Read every pack of the binding again. A pack that cannot be read keeps what was kept, and is named. So is what a
    repository says of itself differently than before, unless `repin` takes it over."""
    known, wrong, out = stored(), [], {}
    for name, entry in table.items():
        try:
            out[name] = read(name, entry, table)
            if name in known and not repin:
                wrong += [f"{name}: {line}" for line in _as_before(known[name], out[name])]
            for folder in out[name]["made"]:  # a lane makes nothing beside these: they are there before it starts
                os.makedirs(folder, exist_ok=True)
        except Exception as exc:  # noqa: BLE001 - one broken pack never loses what hides the others
            wrong.append(f"{name}: its folders for the barrier were not read again: {exc}")
            if name in known:
                out[name] = known[name]
    _keep(out)
    return wrong


def _real(folders) -> list:
    return sorted({os.path.realpath(folder) for folder in folders if folder})


def _within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _secret_files(words: list, values: list) -> list:
    """The files and folders a sign-in's words and a seat's variables lead to: what a lane of another pack never sees."""
    assigned = [word.split("=", 1)[1] for word in words if "=" in word]
    words = words + assigned
    values = values + assigned  # a variable may name a folder that holds the sign-in, GH_CONFIG_DIR among them
    # a program a pack runs is no secret; a file it only reads (a key) is
    named = (os.path.expanduser(word) for word in words)
    found = [path for path in named if os.path.isabs(path) and os.path.isfile(path) and not os.access(path, os.X_OK)]
    person = os.path.realpath(os.path.expanduser("~"))
    for path in (os.path.expanduser(value) for value in values):
        real = os.path.realpath(path) if os.path.isabs(path) and os.path.exists(path) else ""
        if real and real != person and _within(real, person):
            found.append(path)
    return found


def _sign_in(pack: dict) -> dict:
    """What a pack signs in with: the files and folders that hold it, the variables its seats are given, and whether
    it has a forge or git sign-in of its own."""
    blocks = [block for block in (pack.get("seat_config") or {}).values() if isinstance(block, dict)]
    credentials = pack.get("agent_credentials") or {}
    pairs = credentials.get("git_config") or []
    words = [*(credentials.get("forge_command") or []), *(word for _key, value in pairs for word in str(value).split())]
    env_files = [os.path.expanduser(str(path)) for block in blocks for path in block.get("env_files") or []]
    values = [str(value) for block in blocks for value in (block.get("env") or {}).values()]
    variables = {str(name) for block in blocks for name in block.get("env") or {}}
    for path in env_files:
        variables.update(_names_in(path))
    return {
        "files": env_files + _secret_files([str(word) for word in words], values),
        "vars": sorted(variables),
        "forge": bool(credentials.get("forge_command")),
        "git": any(str(key).lower() in GIT_SIGN_IN for key, _value in pairs),
    }


def _names_in(path: str) -> list:
    """The variable names an env file sets; never their values."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    names = [line.split("=", 1)[0].removeprefix("export ").strip() for line in lines if "=" in line]
    return [name for name in names if name and not name.startswith("#")]


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key != "_dir":
                yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _named_programs(pack: dict, places: dict) -> list:
    """The files the pack's own words name: programs the host runs for it."""
    found = []
    for text in _strings(pack):
        for word in text.split():
            for key, folder in places.items():
                word = word.replace("{" + key + "}", folder)
            path = os.path.expanduser(word.strip("'\""))
            if os.path.isabs(path) and os.path.isfile(path):
                found.append(path)
    return found


def _protected(pack_file: str, programs: list, write: list) -> list:
    """What inside a pack's writable folders a lane only reads: its pack folder, which the host reads and runs, and
    every program the pack names. A pack folder that is itself a folder the lane writes keeps only its own files."""
    folder = os.path.dirname(os.path.realpath(pack_file))
    if any(_within(path, folder) for path in write):
        own = [os.path.join(folder, item) for item in os.listdir(folder) if item.endswith((".yaml", ".yml"))]
        own += [os.path.join(folder, "bin")]
    else:
        own = [folder]
    found = _real(path for path in [*own, *programs] if os.path.exists(path))
    return [path for path in found if any(_within(path, root) and path != root for root in write)]


def _linked(path: str, roots: list) -> str:
    """The first link on the way from one of the pack's folders down to `path`; "" when there is none."""
    for root in roots:
        if not _within(path, root) or path == root:
            continue
        walked = root
        for part in os.path.relpath(path, root).split(os.sep):
            walked = os.path.join(walked, part)
            if os.path.islink(walked):
                return walked
    return ""


def _theirs_declared(name: str, table: dict) -> list:
    found = []
    for other, entry in table.items():
        if other != name:
            found += [entry.get(key) for key in ("workspace", "wt", "volumes")]
            found.append(os.path.dirname(entry.get("pack") or ""))
    return _real(found)


SCRATCH_IN_HOME = "lane-scratch"  # of the Hermes home, where a pack's `scratch` may be


def _refuse(name: str, write: list, raw: list, table: dict, roots: list) -> None:
    """Raise for a folder no lane of this pack may write, however it came to be named."""
    person = os.path.realpath(os.path.expanduser("~"))
    home = os.path.realpath(paths.hermes_home())
    plugin = os.path.realpath(paths.PLUGIN_ROOT)
    others = _theirs_declared(name, table)
    scratch = os.path.join(home, SCRATCH_IN_HOME)
    for path in write:
        if _within(person, path):
            raise CockpitError(f"{name}: {path} holds your home folder: no lane writes it")
        # of the Hermes home a lane writes one kind of folder: a pack's scratch of its own under lane-scratch
        if _within(home, path) or (_within(path, home) and (path == scratch or not _within(path, scratch))):
            raise CockpitError(f"{name}: {path} and the Hermes home overlap: no lane writes there")
        if _within(path, plugin) or _within(plugin, path):
            raise CockpitError(f"{name}: {path} and cockpit's own checkout overlap: no lane writes there")
        if any(_within(path, other) or _within(other, path) for other in others):
            raise CockpitError(f"{name}: {path} is inside another pack's folders")
    for path in raw:
        link = _linked(os.path.abspath(path), roots)
        if link:
            raise CockpitError(f"{name}: {link} is a link; a folder a lane writes is not reached through one")


def _remotes(pack: dict, root: str) -> dict:
    """{repo name: the address its origin has now}. Read from git's configuration, which runs nothing."""
    found = {}
    for repo in (pack.get("repos") or {}).get("repos") or []:
        path = str(repo.get("path") or "")
        folder = path if os.path.isabs(path) else os.path.join(root, path)
        if path and os.path.isdir(folder):
            ran = subprocess.run(
                ["git", "-C", folder, "config", "--get", "remote.origin.url"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if ran.returncode == 0 and ran.stdout.strip():
                found[str(repo.get("name"))] = ran.stdout.strip()
    return found


def _borrowed(common: str, pack: dict, root: str) -> bool:
    """Whether a repository outside the pack's folders is one a checkout of the pack is a worktree of, by the
    repository's own record of that checkout: a pointer written into the checkout alone proves nothing."""
    for repo in (pack.get("repos") or {}).get("repos") or []:
        path = str(repo.get("path") or "")
        folder = path if os.path.isabs(path) else os.path.join(root, path)
        listed = os.path.join(common, "worktrees")
        for entry in os.listdir(listed) if path and os.path.isdir(listed) else []:
            try:
                with open(os.path.join(listed, entry, "gitdir"), encoding="utf-8") as handle:
                    back = handle.read().strip()
            except OSError:
                continue
            if os.path.realpath(os.path.dirname(back)) == os.path.realpath(folder):
                return True
    return False


def _their_reach(name: str, pack: dict, table: dict) -> list:
    """What another pack holds beyond its declared folders: the folder its clones sit under, unless this pack's own
    sit there too, and its sign-in files as last read."""
    mine = [os.path.realpath(entry) for key, entry in table.get(name, {}).items() if key in ("workspace", "root")]
    known = stored()
    found = []
    for other, entry in table.items():
        if other == name:
            continue
        root = os.path.realpath(entry.get("root") or os.path.dirname(os.path.realpath(entry.get("workspace") or "")))
        if not any(_within(path, root) for path in mine):
            found.append(root)
        found += (known.get(other) or {}).get("files") or []
    return found


def _reach(name: str, pack: dict, table: dict) -> list:
    """The folders the pack keeps for its lanes outside its checkouts: of the person's own, never the home folder or the
    Hermes home themselves, in the Hermes home only under run/, and nobody else's."""
    person = os.path.realpath(os.path.expanduser("~"))
    home = os.path.realpath(paths.hermes_home())
    others = _theirs_declared(name, table) + _their_reach(name, pack, table)
    found = []
    for listed in (pack.get("barrier") or {}).get("reach") or []:
        path = os.path.realpath(os.path.expanduser(listed))
        run = os.path.join(home, "run")
        inside_home = _within(path, home)
        if _within(person, path) or _within(home, path) or (inside_home and (path == run or not _within(path, run))):
            raise CockpitError(f"{name}: barrier.reach {listed} is not a folder of the pack's own under your home")
        if not inside_home and not _within(path, person):
            raise CockpitError(f"{name}: barrier.reach {listed} is not under your home folder")
        if os.path.isfile(path) or any(_within(path, other) or _within(other, path) for other in others):
            raise CockpitError(f"{name}: barrier.reach {listed} is a file or inside another pack's folders")
        found.append(path)
    return found


def read(name: str, entry: dict, table: dict) -> dict:
    """One pack's folders, read now. A pack that cannot be read raises: what is not known cannot be hidden."""
    from .pack_binding import read as bound
    from .pack_binding import slot_paths

    found = bound(name, entry)
    pack = found["pack"]
    with paths.using_entry(name, entry):
        pack_file, root = paths.pack_path(), paths.root()
        declared = [paths.workspace(), paths.wt(), paths.volumes()]
        slots = list(slot_paths(pack))
    roots = _real(declared)
    for common in found["clones"]:
        inside = any(_within(common, folder) for folder in [*roots, os.path.realpath(root)])
        if not inside and not _borrowed(common, pack, root):
            raise CockpitError(f"{name}: a repository points at {common}, outside the pack's folders")
    write = _real([*declared, found["scratch"], *found["clones"], *found["folders"]])
    _refuse(name, write, [*declared, *slots], table, roots)
    checkouts = [os.path.dirname(common) for common in found["clones"] if os.path.basename(common) == ".git"]
    placeholders = {"pack": os.path.dirname(pack_file), "workspace": found["workspace"], "root": root}
    return {
        "entry": entry,
        "write": write,
        "made": _real([*declared[1:], found["scratch"], *_reach(name, pack, table)]),
        "reach": _reach(name, pack, table),
        "containers": [str(rule) for rule in (pack.get("barrier") or {}).get("containers") or []],
        "clones": _real(checkouts),
        "repos": [str(repo.get("name")) for repo in (pack.get("repos") or {}).get("repos") or []],
        "commons": {repo: common for common, repo in found["clones"].items()},
        "board": found["board"],
        "env": [str(word) for word in (pack.get("tracker") or {}).get("auth_env") or []],
        "protected": _protected(pack_file, _named_programs(pack, placeholders), write),
        "remotes": _remotes(pack, root),
        **_sign_in(pack),
    }
