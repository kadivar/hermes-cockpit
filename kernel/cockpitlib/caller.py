# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which seat a hook's call is from. Hermes serves many profiles from one process and does not put a seat's .env in that
process's environment, nor in a command hook's: the call's own Hermes home says it. A variable the process did inherit
may be another seat's, so the seat's file wins."""

import contextlib
import os

from . import paths

KEYS = ("COCKPIT_LANE", paths.PACK_ENV)


def home() -> str:
    """The Hermes home of the call: Hermes's own answer inside Hermes, the environment's in a command hook."""
    try:
        from hermes_constants import get_hermes_home
    except ImportError:
        return os.environ.get("HERMES_HOME") or ""
    return str(get_hermes_home())


def seat() -> dict:
    """{COCKPIT_LANE, COCKPIT_PACK_NAME} of the call's seat, from its .env; {} for a home that is no seat's."""
    folder = home()
    if not folder:
        return {}
    try:
        with open(os.path.join(folder, ".env"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line)
    found = {name.strip(): value.strip().strip("'\"") for name, value in pairs if name.strip() in KEYS}
    return found if found.get("COCKPIT_LANE") else {}


def lane() -> str:
    return seat().get("COCKPIT_LANE") or os.environ.get("COCKPIT_LANE") or ""


def pack() -> str:
    return seat().get(paths.PACK_ENV) or os.environ.get(paths.PACK_ENV) or ""


def board() -> str:
    """The kanban board Hermes gave this session; "" when it says none."""
    try:
        from gateway.session_context import get_session_env
    except ImportError:
        return os.environ.get("HERMES_KANBAN_BOARD") or ""
    return str(get_session_env("HERMES_KANBAN_BOARD") or os.environ.get("HERMES_KANBAN_BOARD") or "")


def adopt() -> None:
    """For a command hook, a process of its own for one call: its environment says the seat from here on."""
    os.environ.update(seat())


def pack_context():
    """Inside the plugin, where the process's environment is shared by every seat: the call's pack for this call only."""
    named = seat().get(paths.PACK_ENV)
    if named and paths.several():
        return paths.use_pack(named)
    return contextlib.nullcontext()
