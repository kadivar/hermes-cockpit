# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The barrier as a Hermes terminal backend: what a seat's `terminal.backend: cockpit_barrier` runs in. Everything
Hermes runs for that seat through its terminal (commands, background commands, the file tools) starts inside
`barrier.command`. Imported only on a Hermes that has host sandboxes."""

import os

from agent.terminal_env_provider import HostSandbox, TerminalEnvironmentProvider
from hermes_cli.config import get_hermes_home

from . import barrier, paths
from .errors import CockpitError

NAME = "cockpit_barrier"


def seat_pack(seat_home: str) -> str:
    """The pack a seat was rendered for, from its own .env; the process's name only when that file has none. One gateway
    may serve seats of two packs, so the two disagreeing refuses."""
    named = ""
    try:
        with open(os.path.join(seat_home, ".env"), encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(paths.PACK_ENV + "="):
                    named = line.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    own = os.environ.get(paths.PACK_ENV, "")
    if named and own and named != own:
        raise CockpitError(f"this seat is of pack {named} and the process acts for {own}: no command runs")
    if not (named or own):
        raise CockpitError(f"this seat names no pack ({paths.PACK_ENV}): run cockpit setup; no command runs")
    return named or own


def scratch_folder(pack: str) -> str:
    """Where Hermes keeps a session's shell state: the pack's own, at one path inside the barrier and outside."""
    folder = os.path.join(paths.hermes_home(), "cockpit-barrier", pack, "scratch")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


class Sandbox(HostSandbox):
    def __init__(self, pack: str, seat_home: str) -> None:
        self.pack = pack
        self.seat_home = seat_home
        self.scratch = scratch_folder(pack)

    def prefix(self, launch) -> tuple:
        """Raises rather than answer with no barrier: Hermes then runs nothing."""
        return tuple(barrier.command(self.pack, self.seat_home, keep=[self.scratch], cwd=launch.cwd))

    def accept_cwd(self, cwd: str) -> bool:
        return barrier.visible(self.pack, cwd, keep=[self.seat_home, self.scratch])


class Barrier(TerminalEnvironmentProvider):
    name = NAME
    display_name = "cockpit barrier"
    is_remote = False  # commands run on this machine, on the host's own files
    is_container = False  # so Hermes keeps asking before a dangerous command

    def is_available(self) -> bool:
        return not barrier.unavailable()

    def create_environment(self, *, cwd: str, timeout: int, **kwargs):
        seat_home = str(get_hermes_home())
        sandbox = Sandbox(seat_pack(seat_home), seat_home)
        start = cwd if cwd and sandbox.accept_cwd(cwd) else sandbox.scratch
        return sandbox.open(cwd=start, timeout=timeout, scratch=sandbox.scratch)
