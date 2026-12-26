# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The barrier as a Hermes terminal backend: what a seat's `terminal.backend: cockpit_barrier` runs in. Everything
Hermes runs for that seat through its terminal (commands, background commands, the file tools) starts inside
`barrier.command`. Imported only on a Hermes that has host sandboxes."""

import os
import sys

from agent.terminal_env_provider import HostSandbox, TerminalEnvironmentProvider
from hermes_cli.config import get_hermes_home

from . import barrier, board_gate, docker_gate, paths
from .barrier_seat import BACKEND
from .errors import CockpitError


def seat_pack(seat_home: str) -> str:
    """The pack a seat was rendered for, from its own .env; the process's name only when that file has none. One Hermes
    process serves seats of every pack, so the process's name may be another seat's."""
    named = ""
    try:
        with open(os.path.join(seat_home, ".env"), encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(paths.PACK_ENV + "="):
                    named = line.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    named = named or os.environ.get(paths.PACK_ENV, "")
    if not named:
        raise CockpitError(f"this seat names no pack ({paths.PACK_ENV}): run cockpit setup; no command runs")
    return named


def start_folder(sandbox, asked: str) -> str:
    """Where a session starts: what Hermes asked for when the lane can enter it, else where this process is, else the
    pack's workspace. Hermes's default for a backend of a plugin is a folder of a container, which is not there."""
    for folder in (asked, os.getcwd(), paths.workspace(sandbox.pack)):
        if folder and os.path.isdir(folder) and os.access(folder, os.X_OK) and sandbox.accept_cwd(folder):
            return folder
    return sandbox.scratch


def scratch_folder(pack: str) -> str:
    """Where Hermes keeps a session's shell state: the pack's own, at one path inside the barrier and outside."""
    folder = os.path.join(paths.hermes_home(), "cockpit-barrier", pack, "scratch")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


class Sandbox(HostSandbox):
    # Each call has a process namespace of its own, which ends with it and takes along whatever it left running.
    supports_background = False
    background_refusal = (
        "A lane beside another pack runs no background command: each call ends with everything it started. "
        "Run it in the foreground, with a timeout long enough for it."
    )

    def __init__(self, pack: str, seat_home: str) -> None:
        self.pack = pack
        self.seat_home = seat_home
        self.scratch = scratch_folder(pack)

    def prefix(self, launch) -> tuple:
        """Raises rather than answer with no barrier: Hermes then runs nothing. A lane that has no Docker gate or no
        board gate runs all the same, and its Docker commands or its card writes fail."""
        for gate in (docker_gate, board_gate):
            try:
                gate.ensure(self.pack)
            except (CockpitError, OSError) as exc:
                print(f"cockpit: {exc}", file=sys.stderr)
        return tuple(barrier.command(self.pack, self.seat_home, keep=[self.scratch], cwd=launch.cwd))

    def accept_cwd(self, cwd: str) -> bool:
        return os.access(cwd, os.X_OK) and barrier.visible(self.pack, cwd, keep=[self.seat_home, self.scratch])


class Barrier(TerminalEnvironmentProvider):
    name = BACKEND
    display_name = "cockpit barrier"
    is_remote = False  # commands run on this machine, on the host's own files
    is_container = False  # so Hermes keeps asking before a dangerous command

    @property
    def default_cwd(self) -> str:
        """The worker's own folder, as a command would start with no barrier: the card's. Hermes's answer for a plugin's
        backend is /root, a container's folder."""
        try:
            return os.getcwd()
        except OSError:
            return "/"

    def is_available(self) -> bool:
        return not barrier.unavailable()

    def create_environment(self, *, cwd: str, timeout: int, **kwargs):
        seat_home = str(get_hermes_home())
        sandbox = Sandbox(seat_pack(seat_home), seat_home)
        start = start_folder(sandbox, cwd)
        return sandbox.open(cwd=start, timeout=timeout, scratch=sandbox.scratch)
