# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A copy of a fixture pack that names `agent_credentials`, and the stand-in programs its commands run."""

import os
import shutil

import yaml

BLOCK = "agent_credentials"


def program(folder, name: str, body: str) -> str:
    path = os.path.join(str(folder), name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"#!/bin/sh\n{body}\n")
    os.chmod(path, 0o755)
    return path


def copied(pack_file: str, tmp_path, block: dict) -> str:
    """The pack.yaml of a copy of that fixture pack with the block written into it."""
    name = os.path.basename(os.path.dirname(pack_file))
    folder = tmp_path / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), folder)
    raw = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    raw[BLOCK] = block
    (folder / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(folder / "pack.yaml")


class Switch:
    """A locked/unlocked machine as the pack's commands see it: a file stands for the filled keyring."""

    def __init__(self, folder):
        os.makedirs(str(folder), exist_ok=True)
        self.folder = str(folder)
        self.filled = os.path.join(self.folder, "filled")
        self.key = os.path.join(self.folder, "key")
        self.log = os.path.join(self.folder, "unlock.log")
        with open(self.key, "w", encoding="utf-8") as handle:
            handle.write("vault-key-" + "k" * 30 + "\n")
        locked = 'echo "secrets_locked: unlock first" >&2; exit 3'
        self.status = program(folder, "status", f'[ -e "{self.filled}" ] || {{ {locked}; }}')
        self.vault_key = program(
            folder, "vault-key-of-this-test", f'[ -e "{self.filled}" ] || {{ {locked}; }}\ncat "{self.key}"'
        )
        self.unlock_button = program(
            folder, "unlock", f'echo "lane=${{COCKPIT_LANE:-none}}" >> "{self.log}"; echo "unlock started: approve it"'
        )

    def block(self, **extra) -> dict:
        return {"status": [self.status], "unlock": [self.unlock_button], "vault_key": [self.vault_key], **extra}

    def unlock(self) -> None:
        open(self.filled, "w", encoding="utf-8").close()

    def lock(self) -> None:
        if os.path.exists(self.filled):
            os.remove(self.filled)
