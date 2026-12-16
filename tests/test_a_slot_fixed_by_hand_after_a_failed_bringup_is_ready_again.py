# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A failed bring-up leaves the slot's state at failed with its log tail. Once the human fixes the slot by hand (a
reset, a restart of one of its services), its own ready command answers ok again: the next test kickoff, `cockpit slot
ready`, and the sweep that releases a waiting test see that and clear the stored failure, instead of repeating the old
log tail until a new bring-up runs. A slot still broken stays failed, and a slot another process holds is left alone."""

import os

import pytest

from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.support.both_packs import PACKS

MARKER = {"acme": "acme-slot", "bravo": "north"}


def _failed(slot: int, tail: str) -> None:
    from cockpitlib.slots import state_dir

    os.makedirs(state_dir(slot), exist_ok=True)
    open(os.path.join(state_dir(slot), "state"), "w", encoding="utf-8").write("failed\n")
    open(os.path.join(state_dir(slot), "bringup.log"), "w", encoding="utf-8").write(f"started\nready: failed {tail}\n")


def _state(slot: int) -> str:
    from cockpitlib.slots import state_dir

    return open(os.path.join(state_dir(slot), "state"), encoding="utf-8").read().strip()


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_kickoff_after_the_humans_fix_does_not_repeat_the_old_failure(env, pack_file, monkeypatch):
    from cockpitlib.slots import ready_answer, recheck_failed, tester_slot, write_owner, write_ticket

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-301"
    write_owner(1, "lane:tester-1")
    write_ticket(1, ticket)
    broken = env["root"] / f"{MARKER[pack['name']]}-1.dependency"

    # still broken: the slot's ready command says so, the stored failure and its tail stay
    broken.write_text("", encoding="utf-8")
    _failed(1, "its service is off")
    with pytest.raises(CockpitError, match="its service is off"):
        tester_slot(pack, ticket, 1)
    assert _state(1) == "failed"

    # fixed by hand: the kickoff asks again, the failure is cleared, and the log says why
    os.remove(broken)
    tester_slot(pack, ticket, 1)
    assert _state(1) == "ready" and ready_answer(1, pack) == "ready"
    from cockpitlib.slots import state_dir

    assert "asked again after the failure" in open(os.path.join(state_dir(1), "bringup.log"), encoding="utf-8").read()

    # a slot that is not failed is not asked at all
    assert recheck_failed(1, pack) is False


@pytest.mark.parametrize("pack_file", PACKS)
def test_cockpit_slot_ready_answering_ok_clears_a_stored_failure(env, pack_file, monkeypatch, capsys):
    from cockpitlib.cli import main
    from cockpitlib.slots import write_owner, write_ticket

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    write_owner(1, "lane:tester-1")
    write_ticket(1, f"{pack['tracker']['project']}-302")
    broken = env["root"] / f"{MARKER[pack['name']]}-1.dependency"

    broken.write_text("", encoding="utf-8")
    _failed(1, "its service is off")
    assert main(["slot", "ready", "1"]) == 3
    assert _state(1) == "failed"

    os.remove(broken)
    assert main(["slot", "ready", "1"]) == 0
    assert _state(1) == "ready"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_slot_command_that_fails_on_stderr_alone_says_why(env, pack_file, monkeypatch, capsys):
    """`cockpit slot run` prints a command's stdout; one that failed and wrote only to stderr shows that instead of an
    empty line (a restart that refused said nothing at all)."""
    from cockpitlib.cli import main
    from cockpitlib.slots import write_owner, write_ticket

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    write_owner(1, "lane:tester-1")
    write_ticket(1, f"{pack['tracker']['project']}-303")
    (env["root"] / f"{MARKER[pack['name']]}-1.dependency").write_text("", encoding="utf-8")
    capsys.readouterr()
    assert main(["slot", "run", "ready", "1"]) == 3
    said = capsys.readouterr()
    assert said.out.strip() == "" and "is down" in said.err


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failed_slot_whose_lock_another_process_holds_is_left_to_it(env, pack_file, monkeypatch):
    from cockpitlib import slots

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    _failed(1, "its service is off")
    monkeypatch.setattr(slots, "lock_busy", lambda _slot: True)
    assert slots.recheck_failed(1, pack) is False and slots.clear_failed(1) is False
    assert _state(1) == "failed"


class _Provider:
    def __init__(self, verbs, error=None):
        self.verbs, self.error, self.asked = verbs, error, 0

    def has(self, verb):
        return verb in self.verbs

    def run(self, verb, slot):
        self.asked += 1
        raise self.error


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_failed_slot_stays_failed_when_its_ready_command_cannot_answer(env, pack_file, monkeypatch):
    """A provider without a ready command is not asked, and one whose ready command breaks is not believed: either
    way the stored failure stands until a bring-up or a working ready command says otherwise."""
    from cockpitlib import slots

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    _failed(1, "its service is off")

    silent = _Provider(verbs=())
    monkeypatch.setattr(slots, "provider_for", lambda _kind, _pack: silent)
    assert slots.recheck_failed(1, pack) is False and silent.asked == 0
    assert _state(1) == "failed"

    broken = _Provider(verbs=("ready",), error=CockpitError("the ready command did not run"))
    monkeypatch.setattr(slots, "provider_for", lambda _kind, _pack: broken)
    assert slots.recheck_failed(1, pack) is False and broken.asked == 1
    assert _state(1) == "failed"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_waiting_tests_slot_that_was_freed_is_claimed_again_and_one_taken_is_named(env, pack_file, monkeypatch):
    """The sweep that releases a waiting test asks where its slot stands: a slot freed meanwhile is warmed and claimed
    for the ticket once more, one another ticket took is named, and a manual session is said as such."""
    from cockpitlib import housekeeping
    from cockpitlib.slots import write_owner, write_ticket

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    ticket = f"{pack['tracker']['project']}-304"
    warmed, claimed = [], []
    monkeypatch.setattr(housekeeping, "warm_slot", lambda slot, t, who, _pack: warmed.append((slot, t, who)))
    monkeypatch.setattr(housekeeping, "claim", lambda slot: claimed.append(slot))

    write_owner(1, "free")
    assert housekeeping._waited_slot(pack, 1, ticket) == "still warming"
    assert warmed == [(1, ticket, "lane:tester-1")] and claimed == [1]

    other = f"{pack['tracker']['project']}-305"
    write_owner(1, "lane:worker-1")
    write_ticket(1, other)
    assert housekeeping._waited_slot(pack, 1, ticket) == f"is bound to {other}"

    write_owner(1, "human")
    write_ticket(1, ticket)
    assert housekeeping._waited_slot(pack, 1, ticket) == "is a manual session"
    assert len(warmed) == 1
