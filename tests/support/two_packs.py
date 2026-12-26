# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Both fixture packs bound in one installation: acme where the `env` fixture stands, bravo in a workspace and a root of
its own, with its own repos, records folder, forge, tracker and ports, and the same ticket key in both."""

import os
import shutil

import yaml

from cockpitlib import barrier_seat, paths, sandbox

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NAMES = ("acme", "bravo")
TICKET = "ABC-1"


def bind(entries: dict, default: str = "acme") -> None:
    """Write the binding's several-packs form into this test's Hermes home."""
    os.makedirs(paths.hermes_home(), exist_ok=True)
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        yaml.safe_dump({"default": default, "packs": entries}, handle, sort_keys=False)


def pack_copy(name: str, workspace: str) -> str:
    """The fixture pack copied into the workspace. Its folder stays under packs/, where a fixture pack's short paths hold."""
    folder = os.path.join(workspace, "packs", name)
    shutil.copytree(os.path.join(ROOT, "packs", name), folder)
    return os.path.join(folder, "pack.yaml")


def build(made: dict, monkeypatch, template: str, tmp_path) -> dict:
    """From the `env` fixture's workspace: {name: {workspace, root, pack}} of the two packs, bound."""
    side = tmp_path / "side"
    (side / "ws" / "homes" / "bravo").mkdir(parents=True)
    sandbox.copy_repos(template, str(side / "root"), ("ledger", "site"))
    homes = {"acme": (str(made["workspace"]), str(made["root"])), "bravo": (str(side / "ws"), str(side / "root"))}
    entries = {
        name: {"workspace": workspace, "root": root, "pack": pack_copy(name, workspace)}
        for name, (workspace, root) in homes.items()
    }
    for variable in (*paths.OVERRIDES, paths.PACK_ENV):
        monkeypatch.delenv(variable, raising=False)
    bind(entries)
    no_hermes(monkeypatch)
    return entries


def no_hermes(monkeypatch) -> None:
    """A test machine has no Hermes to ask whether it can hold a seat in a barrier."""
    monkeypatch.setattr(barrier_seat, "hermes_unable", lambda: "")


def bar(*names: str) -> None:
    """Turn the barrier on for these packs (all of them when none is named), in the binding file."""
    data = paths.load_binding()
    for name, entry in data["packs"].items():
        if not names or name in names:
            entry["barrier"] = True
    bind(data["packs"], data["default"])
