# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs a row and a press that lie in one pack's records and are stamped for another are not acted on. A
halt stops its ticket whatever its stamp says: a record that cannot be trusted must never let work go on."""

import json
import os

import pytest

from cockpitlib import halt, inbox, own_rows, paths, record_table
from cockpitlib.errors import CockpitError, Conflict
from cockpitlib.pack import load

ROW = {"id": "r-1", "what": "a row", "detail": {"actions": [{"label": "Unlock", "act": {"do": "unlock-credentials"}}]}}


def _file(*parts: str, data: dict) -> str:
    path = os.path.join(paths.records(), *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return path


def test_a_row_stamped_for_another_pack_is_neither_shown_nor_pressed(two_packs):
    with paths.use_pack("acme"):
        _file("inbox", "cockpit", "r-1.json", data={**ROW, "pack": "bravo"})
        assert inbox.rows(load(paths.pack_path())) == []
        with pytest.raises(CockpitError, match="stamped for the pack bravo"):
            inbox.queue_act("cockpit", "r-1", 0)


def test_a_queued_press_stamped_for_another_pack_runs_nothing(two_packs, monkeypatch):
    ran = []
    monkeypatch.setitem(own_rows.HANDLERS, "unlock-credentials", lambda pack, act: ran.append(act) or "done")
    with paths.use_pack("acme"):
        path = _file(
            "acts", "cockpit", "r-1-0.json", data={"row": "r-1", "act": {"do": "unlock-credentials"}, "pack": "bravo"}
        )
        done = own_rows.drain(load(paths.pack_path()))
        assert not ran and not os.path.exists(path)
        assert [row["ok"] for row in done] == [False] and "bravo" in done[0]["out"]


@pytest.mark.parametrize("stamp", [{}, {"pack": "bravo"}])
def test_a_halt_holds_whatever_its_stamp_says(two_packs, stamp):
    os.makedirs(os.path.dirname(record_table.marker()), exist_ok=True)
    with open(record_table.marker(), "w", encoding="utf-8") as handle:
        handle.write("{}")
    with paths.use_pack("acme"):
        ticket = load(paths.pack_path())["tracker"]["project"] + "-7"
        _file("qa", ticket, "halt.json", data={"note": "stop", **stamp})
        with pytest.raises(Conflict, match="halted"):
            halt.refuse(ticket)


def test_a_row_another_plugin_wrote_by_the_file_contract_names_no_pack_and_is_its_folders(two_packs):
    os.makedirs(os.path.dirname(record_table.marker()), exist_ok=True)
    with open(record_table.marker(), "w", encoding="utf-8") as handle:
        handle.write("{}")
    with paths.use_pack("acme"):
        _file("inbox", "other-plugin", "r-1.json", data=ROW)
        assert [row["id"] for row in inbox.rows(load(paths.pack_path()))] == ["r-1"]
        assert inbox.queue_act("other-plugin", "r-1", 0)["queued"]
