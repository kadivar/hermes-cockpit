# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Python imports this at start when the folder is on PYTHONPATH: a test's child process may bind a second pack."""

import os
import sys

sys.path.append(os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "kernel")))

from cockpitlib import barrier_seat, paths  # noqa: E402 - the kernel is on the path from the line above

paths.second_pack_refusal = lambda: ""
barrier_seat.hermes_unable = lambda: ""  # a test machine has no Hermes to ask
