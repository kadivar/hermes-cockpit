# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A vault sealed with a key of the pack's (`agent_credentials.vault_key`) in place of a public key.

A file sealed this way says so in its first bytes; the vault's file names and indexes stay as they were, so a record is
read from either seal and no record changes its shape. The vault's recipient file names the key by a hash of it, as it
named a public key. The key is read from the pack's command when a file is sealed or opened and is written nowhere; the
cipher runs in Hermes's own interpreter (hermes_bridge/seal.py).

Files that are to be read together are opened in one helper process (`primed`); what was opened is held in memory only
for that block.
"""

import base64
import contextlib
import contextvars
import hashlib
import os

from .agent_credentials import vault_key
from .errors import CockpitError

MAGIC = b"cockpit-key-1\n"  # hermes_bridge/seal.py writes the same
PREFIX = "key:"
_PRIMED: contextvars.ContextVar = contextvars.ContextVar("cockpit_primed", default=None)


def is_key(recipient: str) -> bool:
    return str(recipient or "").startswith(PREFIX)


def key_id(material: bytes) -> str:
    """What the recipient file says of a key: a hash of it, never the key."""
    return PREFIX + hashlib.sha256(b"cockpit vault key id\0" + material).hexdigest()[:32]


def sealed_file(path: str) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def _run(op: str, items: list, material: bytes) -> list:
    """One helper process for the batch: each item's bytes sealed or opened, or None where it could not be."""
    from .hermes_runtime import run_helper

    answered = run_helper(
        "seal",
        {
            "key": base64.b64encode(material).decode(),
            "ops": [{"op": op, "data": base64.b64encode(item).decode()} for item in items],
        },
    )
    if answered.get("error"):
        raise CockpitError(f"vault: {answered['error']}")
    return [base64.b64decode(row["data"]) if "data" in row else None for row in answered["results"]]


def seal_many(payloads: list, material: bytes) -> list:
    made = _run("seal", payloads, material)
    if any(item is None for item in made):
        raise CockpitError("vault: a file could not be sealed")
    return made


def open_many(blobs: list, material: bytes) -> list:
    """Each file's content, or None where this key does not open it."""
    return _run("open", blobs, material)


def seal(payload: bytes, recipient: str) -> bytes:
    material = vault_key()
    if key_id(material) != recipient:
        raise CockpitError("agent_credentials.vault_key gives another key than the one this vault is sealed with")
    return seal_many([payload], material)[0]


def _stamp(path: str) -> tuple:
    seen = os.stat(path)
    return (os.path.realpath(path), seen.st_mtime_ns, seen.st_size, seen.st_ino)


def _blob(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _unreadable() -> CockpitError:
    return CockpitError("vault is unreadable: the key does not open this file")


def read(path: str) -> bytes:
    known = _PRIMED.get()
    if known is not None and _stamp(path) in known:
        return known[_stamp(path)]
    opened = open_many([_blob(path)], vault_key())[0]
    if opened is None:
        raise _unreadable()
    return opened


@contextlib.contextmanager
def primed(paths):
    """Open the key-sealed files among these at once; a read of one inside the block costs no further process."""
    wanted = [path for path in paths if sealed_file(path)]
    if len(wanted) < 2 or _PRIMED.get() is not None:
        yield
        return
    opened = open_many([_blob(path) for path in wanted], vault_key())
    token = _PRIMED.set({_stamp(path): data for path, data in zip(wanted, opened) if data is not None})
    try:
        yield
    finally:
        _PRIMED.reset(token)
