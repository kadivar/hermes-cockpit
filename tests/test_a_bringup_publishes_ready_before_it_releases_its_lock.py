# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The order mark_ready keeps: the bring-up's state is written first and its lock removed right after. A reader that
looks between the two sees ready with the lock still held, which only means someone is finishing; the other order would
let a second bring-up take the lock while the state still said warming. A test that looks at both must wait for the
lock, never ask for the two at once."""

import os
import threading

import pytest

from tests.support.both_packs import PACKS


def _seen_from_another_thread(slots, slot) -> dict:
    """What a reader of the slot sees, asked from a thread of its own: the lock's holder is not 'busy' to itself."""
    seen = {}

    def look():
        seen["answer"] = slots.ready_answer(slot)
        seen["lock_busy"] = slots.lock_busy(slot)

    reader = threading.Thread(target=look)
    reader.start()
    reader.join()
    return seen


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_bringup_shows_ready_for_an_instant_while_it_still_holds_its_lock_and_then_releases_it(
    env, pack_file, monkeypatch
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    from cockpitlib import slots

    os.makedirs(slots.state_dir(1), exist_ok=True)
    slots._acquire(1)  # the bring-up holds the lock, as warm_slot hands it over
    between = {}
    written = slots.write_text

    def write_then_look(path, text, *args, **kwargs):
        written(path, text, *args, **kwargs)
        if os.path.basename(str(path)) == "state" and text.strip() == "ready":
            between.update(_seen_from_another_thread(slots, 1))

    monkeypatch.setattr(slots, "write_text", write_then_look)
    slots.mark_ready(1, "ready")
    assert between == {"answer": "ready", "lock_busy": True}
    assert slots.ready_answer(1) == "ready" and slots.lock_busy(1) is False
    assert not os.path.exists(os.path.join(slots.state_dir(1), "lock"))


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failed_bringup_also_releases_its_lock(env, pack_file, monkeypatch):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    from cockpitlib import slots

    os.makedirs(slots.state_dir(1), exist_ok=True)
    slots._acquire(1)
    slots.mark_ready(1, "failed")
    assert slots.lock_busy(1) is False and not os.path.exists(os.path.join(slots.state_dir(1), "lock"))
