# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The two-pack harness: both fixture packs in one installation, each with its own places, the same ticket key in both."""

import json
import os
import subprocess
import sys

from cockpitlib import paths
from cockpitlib.pack import load
from tests.support.two_packs import NAMES, TICKET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_both_packs_load_in_one_process_with_places_of_their_own(two_packs):
    assert paths.packs() == list(NAMES)
    loaded = {name: load(paths.pack_path(name)) for name in NAMES}
    assert [loaded[name]["name"] for name in NAMES] == list(NAMES)
    for place in (paths.workspace, paths.root, paths.records, paths.wt, paths.volumes):
        assert len({place(name) for name in NAMES}) == 2, place.__name__
    assert loaded["acme"]["tracker"]["url"] != loaded["bravo"]["tracker"]["url"]
    assert loaded["acme"]["forge"]["org"] != loaded["bravo"]["forge"]["org"]
    ports = [set(loaded[name]["slots"]["ports"].values()) for name in NAMES]
    assert ports[0] and ports[1] and not ports[0] & ports[1]
    assert paths.qa_of(TICKET, pack="acme") != paths.qa_of(TICKET, pack="bravo")


def test_both_packs_load_in_a_child_process(two_packs):
    code = (
        "import json, sys\n"
        f"sys.path.insert(0, {os.path.join(ROOT, 'kernel')!r})\n"
        "from cockpitlib import paths\n"
        "from cockpitlib.pack import load\n"
        "print(json.dumps({name: load(paths.pack_path(name))['name'] for name in paths.packs()}))\n"
    )
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(ran.stdout) == {name: name for name in NAMES}
