# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The update's pre-flight, run before a merge: a pack is loaded by this checkout's kernel and its effective values are
compared with what a base commit's kernel prints for it, by the very functions `cockpit update apply` refuses with
(self_update), so a change the updater would refuse on someone's machine fails here first. A pack is only read: nothing
is written to it, nothing is installed, and the base's tree is an export in a folder of its own, removed after.

Without a pack named, the packs are the fixture packs as the base commit wrote them (every `packs/<name>/pack.yaml` of
its tree): a live pack was written for the installed kernel, and so is that copy."""

import glob
import os
import shutil
import tempfile

from . import self_update
from .errors import CockpitError
from .paths import env_naming

FIXTURES = os.path.join("packs", "*", "pack.yaml")
MARKS = {"undeclared": "UNDECLARED", "refused": "REFUSED"}


def base_commit(root: str, ref: str) -> str:
    """The commit to compare with: the merge base of the ref and HEAD, which is what the branch changes; the ref's own
    commit when they share none. A ref that is no commit of the checkout is refused."""
    commit = self_update._commit(root, ref)
    done = self_update._git(root, "merge-base", commit, "HEAD")
    shared = done.stdout.strip() if done.returncode == 0 else ""
    return shared or commit


def run(root: str, ref: str, packs=None, python: str = "") -> dict:
    """{base, packs: [one per pack]}: each pack checked under this checkout (`root`, its working tree as it is) against
    the base commit's kernel. `packs` are pack files read for both kernels; none means the base's fixture packs."""
    base = base_commit(root, ref)
    python = python or self_update._python(root)
    folder = tempfile.mkdtemp(prefix="cockpit-dry-run-")
    try:
        tree = self_update._export(root, base, folder)
        home = os.path.join(folder, "hermes-home")  # the run reads no installation's own state
        os.makedirs(home)
        chosen = [os.path.abspath(pack) for pack in packs] if packs else sorted(glob.glob(os.path.join(tree, FIXTURES)))
        named = {pack: os.path.relpath(pack, tree) if pack.startswith(tree + os.sep) else pack for pack in chosen}
        return {"base": base, "packs": [_one(root, tree, base, pack, python, home, named[pack]) for pack in chosen]}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _one(root: str, tree: str, base: str, pack: str, python: str, home: str, name: str) -> dict:
    """One pack: whether this checkout loads it, and the effective values it changes against the base's kernel."""
    env = env_naming({**os.environ, "COCKPIT_HERMES_HOME": home, "PYTHONDONTWRITEBYTECODE": "1"}, pack)
    found = {"pack": name, "error": "", "compared": False, "note": "", "changes": {}, "silent": []}
    checked = self_update._cockpit(root, python, env, "pack", "check")
    if checked.returncode != 0:
        found["error"] = f"does not load under this checkout: {self_update._last_line(checked)}"
        return found
    try:
        compared = self_update._compare(tree, root, python, env, ("this checkout", base[:7]))
    except CockpitError as exc:
        found["error"] = str(exc)
        return found
    found.update({key: compared[key] for key in ("compared", "note", "changes", "silent")})
    return found


def report(result: dict) -> tuple:
    """(exit status, lines): 1 when a pack does not load or a changed value is not declared, each such key on a line
    of its own (`UNDECLARED <pack> <key> (<new | gone | changed>)`, `REFUSED <pack>: <why>`); else 0."""
    lines, failed = [f"compared with {result['base'][:7]}"], False
    for one in result["packs"]:
        pack = one["pack"]
        if one["error"]:
            failed = True
            lines.append(f"{MARKS['refused']} {pack}: {one['error']}")
        elif not one["compared"]:
            lines.append(f"{pack}: not compared: {one['note'] or 'the base prints no effective values'}")
        elif one["silent"]:
            failed = True
            lines += [f"{MARKS['undeclared']} {pack} {key} ({one['changes'][key]})" for key in one["silent"]]
        else:
            lines.append(f"{pack}: loads; {len(one['changes'])} changed values, every one declared")
    if not result["packs"]:
        lines.append("no pack to check")
    if failed:
        lines.append(
            f"a release lists every pack value it adds, changes or removes under effective_changes in "
            f"{self_update.CHANGES_FILE}; `cockpit update apply` refuses it otherwise"
        )
    return (1 if failed else 0), lines
