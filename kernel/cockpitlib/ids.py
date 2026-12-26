# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Value types for the names cockpit passes around. Each is a str, so what is written to JSON, YAML and paths does not
change; what differs is that the rule for reading one is here. Imports nothing of the kernel but errors."""

import re

from .errors import CockpitError

PACK_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\Z")


def segment(name, what: str = "name") -> str:
    """A name that is one path segment. An empty name, a dot name, or one with a separator or a NUL is refused: joined
    to a folder it would name another place."""
    text = name if isinstance(name, str) else ""
    if not text or text in (".", "..") or any(mark in text for mark in ("/", "\\", "\x00")):
        raise CockpitError(f"bad {what} {name!r}")
    return text


class Lane(str):
    """A lane's name, `<role>-<slot>` for a seat that has slots, else the role; a seat's name outside cockpit may end
    in `_<pack>` (no role, slot or pack name has an underscore). Any text parses."""

    @classmethod
    def parse(cls, text: str) -> "Lane":
        return cls(text)

    @property
    def bare(self) -> "Lane":
        """The name without the pack."""
        head, sep, tail = self.rpartition("_")
        return Lane(head) if sep and head and tail else self

    @property
    def pack(self) -> str:
        """The pack after the last underscore, or ""."""
        head, sep, tail = self.rpartition("_")
        return tail if sep and head else ""

    @property
    def role(self) -> str:
        return self.bare.split("-", 1)[0]

    @property
    def slot(self) -> int:
        """The number after the first dash, or 0."""
        number = self.bare.partition("-")[2]
        return int(number) if number.isdecimal() else 0


class TicketKey(str):
    """A ticket key that may name a folder."""

    def __new__(cls, text):
        return super().__new__(cls, segment(text, "ticket"))


class PackName(str):
    """A pack's name as a slug: lower case, digits and dashes."""

    def __new__(cls, text):
        if not isinstance(text, str) or not PACK_NAME.match(text):
            raise CockpitError(f"bad pack name {text!r}")
        return super().__new__(cls, text)
