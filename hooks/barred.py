#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts a seat's program inside the barrier between packs: a browser script, the browser, an MCP server."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from _boot import boot  # noqa: E402

boot(__file__)


def main() -> int:
    from cockpitlib.barrier_seat import run
    from cockpitlib.errors import CockpitError

    try:
        run(sys.argv[1:])
    except CockpitError as exc:
        print(exc, file=sys.stderr)
    return 1  # run replaces this process; coming back means nothing was started


if __name__ == "__main__":
    raise SystemExit(main())
