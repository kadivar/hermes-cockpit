#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The board gate of one pack: the socket the card writes of a lane of that pack go to (cockpitlib.board_gate)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from _boot import boot  # noqa: E402

boot(__file__)


def main() -> int:
    from cockpitlib.board_gate import serve
    from cockpitlib.errors import CockpitError

    if len(sys.argv) != 2:
        print("usage: board_gate.py <pack>", file=sys.stderr)
        return 2
    try:
        serve(sys.argv[1])
    except CockpitError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
