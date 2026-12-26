# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The binding with several packs: how each pack's places resolve, what the two forms read as, and what two packs may not
share."""

import json
import os
import threading

import pytest
import yaml

from cockpitlib import pack_binding, paths, record_table
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from cockpitlib.store import write_json


def _packs(path: str, change) -> None:
    """Rewrite one pack file of a fixture copy."""
    data = yaml.safe_load(open(path, encoding="utf-8"))
    change(data)
    open(path, "w", encoding="utf-8").write(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def _found(two_packs) -> str:
    return "\n".join(pack_binding.problems(two_packs, "acme"))


def _flat(env, two_packs) -> None:
    """The one-pack form, as an installation with acme alone has it."""
    entry = two_packs["acme"]
    open(paths.binding_file(), "w", encoding="utf-8").write(
        yaml.safe_dump({"workspace": entry["workspace"], "pack": entry["pack"]})
    )


def test_the_two_fixture_packs_share_nothing(two_packs):
    assert pack_binding.problems(two_packs, "acme") == []


def test_the_one_pack_form_reads_as_one_pack_under_the_packs_own_name(env, two_packs, monkeypatch):
    monkeypatch.setenv("COCKPIT_ROOT", two_packs["acme"]["root"])
    _flat(env, two_packs)
    assert paths.packs() == ["acme"] and paths.current_pack() == "acme" and paths.default_pack() == "acme"
    assert paths.wt("acme") == paths.wt() == os.path.join(two_packs["acme"]["root"], "wt")


def test_with_two_packs_a_path_with_no_pack_named_is_refused(two_packs):
    for ask in (paths.workspace, paths.records, paths.outbox, paths.wt, paths.pack_path, paths.current_pack):
        with pytest.raises(CockpitError, match="no pack given"):
            ask()


def test_the_pack_of_a_call_comes_from_its_argument_then_the_context_then_the_process(two_packs, monkeypatch):
    acme, bravo = (two_packs[name]["workspace"] for name in ("acme", "bravo"))
    with paths.use_pack("bravo"):
        assert paths.workspace() == bravo and paths.workspace("acme") == acme
    assert paths.workspace({"name": "acme"}) == acme
    monkeypatch.setenv("COCKPIT_PACK_NAME", "bravo")
    assert paths.workspace() == bravo
    with paths.use_pack("acme"):
        assert paths.workspace() == acme


def test_a_loaded_pack_of_another_than_the_one_acted_for_is_refused(two_packs):
    with paths.use_pack("bravo"), pytest.raises(CockpitError, match="acting for bravo, handed the pack of acme"):
        paths.outbox({"name": "acme"})


def test_each_pack_is_visited_inside_its_own_context(two_packs):
    seen = {name: paths.workspace() for name in paths.each_pack()}
    assert seen == {name: entry["workspace"] for name, entry in two_packs.items()}


def test_a_worker_thread_sees_the_callers_pack(two_packs):
    seen = []
    with paths.use_pack("bravo"):
        worker = threading.Thread(target=paths.in_context(lambda: seen.append(paths.current_pack())))
    worker.start()
    worker.join()
    assert seen == ["bravo"]


def test_a_lane_acts_for_its_own_pack_and_no_other(two_packs, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    with pytest.raises(CockpitError, match="a lane of acme cannot act for bravo"):
        with paths.use_pack("bravo"):
            pass
    with paths.use_pack("acme"):
        assert paths.current_pack() == "acme"


def test_a_process_started_for_a_pack_is_told_its_name(two_packs):
    with paths.use_pack("bravo"):
        assert paths.child_env({})["COCKPIT_PACK_NAME"] == "bravo"
    assert paths.child_env({}) == {}


def test_an_unknown_pack_is_refused_with_the_ones_there_are(two_packs):
    with pytest.raises(CockpitError, match="no pack named gamma; known: acme, bravo"):
        paths.binding_for("gamma")


def test_an_environment_override_needs_the_pack_it_is_for(two_packs, monkeypatch, tmp_path):
    monkeypatch.setenv("COCKPIT_WT", str(tmp_path / "elsewhere"))
    with pytest.raises(CockpitError, match="name its pack with COCKPIT_PACK_NAME"):
        paths.wt("acme")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    assert paths.wt("acme") == str(tmp_path / "elsewhere")
    assert paths.wt("bravo") == os.path.join(two_packs["bravo"]["root"], "wt")


def test_two_packs_under_one_parent_get_their_own_worktree_and_volumes_folders(two_packs):
    two_packs["bravo"]["root"] = two_packs["acme"]["root"]
    with paths.with_table(two_packs):
        assert paths.wt("acme") == os.path.join(two_packs["acme"]["root"], "wt", "acme")
        assert paths.volumes("bravo") == os.path.join(two_packs["acme"]["root"], "volumes", "bravo")


def test_nested_workspaces_are_refused(two_packs):
    inner = os.path.join(two_packs["acme"]["workspace"], "inner")
    os.rename(two_packs["bravo"]["workspace"], inner)
    two_packs["bravo"] = {
        **two_packs["bravo"],
        "workspace": inner,
        "pack": os.path.join(inner, "packs/bravo/pack.yaml"),
    }
    assert "overlap" in _found(two_packs)


def test_a_shared_worktree_folder_is_refused(two_packs, tmp_path):
    for entry in two_packs.values():
        entry["wt"] = str(tmp_path / "one-wt")
    assert "the wt folder" in _found(two_packs)


def test_one_board_for_two_packs_is_refused(two_packs):
    _packs(two_packs["bravo"]["pack"], lambda data: data.update(board="acme"))
    assert "both use the board acme" in _found(two_packs)


def test_one_local_clone_in_two_packs_is_refused(two_packs):
    theirs = os.path.join(two_packs["bravo"]["root"], "repos", "ledger")
    os.rename(theirs, theirs + ".away")
    os.symlink(os.path.join(two_packs["acme"]["root"], "repos", "api"), theirs)
    assert "the same local clone" in _found(two_packs)


def test_a_default_that_is_not_bound_is_refused(two_packs):
    assert "gamma is not a bound pack" in "\n".join(pack_binding.problems(two_packs, "gamma"))


def test_a_pack_file_under_another_name_is_refused(two_packs):
    entries = {"acme": two_packs["acme"], "beta": two_packs["bravo"]}
    assert "names itself 'bravo'" in "\n".join(pack_binding.problems(entries))


def test_a_seat_name_too_long_for_a_profile_is_refused(two_packs):
    long = "b" * 60
    _packs(two_packs["bravo"]["pack"], lambda data: data.update(name=long))
    entries = {"acme": two_packs["acme"], long: two_packs["bravo"]}
    assert "longer than 64 characters" in "\n".join(pack_binding.problems(entries))


def test_the_same_port_in_two_packs_is_refused_by_name(two_packs):
    _packs(two_packs["bravo"]["pack"], lambda data: data["slots"].update(ports={"web": 8100}))
    found = _found(two_packs)
    assert "port 8101 is slots.ports.app (slot 1) of one and slots.ports.web (slot 1) of the other" in found


def test_ports_that_meet_at_different_slot_numbers_are_refused(two_packs):
    _packs(two_packs["acme"]["pack"], lambda data: data["seats"].update(slots=3))
    _packs(two_packs["bravo"]["pack"], lambda data: data["slots"].update(ports={"web": 8102}))
    assert "port 8103 is slots.ports.app (slot 3) of one and slots.ports.web (slot 1) of the other" in _found(two_packs)


def test_one_slot_folder_reached_through_a_link_is_refused(two_packs, tmp_path):
    shared = tmp_path / "shared-state"
    shared.mkdir()
    (tmp_path / "link").symlink_to(shared)
    for name, folder in (("acme", shared), ("bravo", tmp_path / "link")):
        _packs(
            two_packs[name]["pack"], lambda data, folder=folder: data["slots"].update(state_dir=f"{folder}/{{slot}}")
        )
    assert "share the folder" in _found(two_packs)


def test_one_scratch_folder_becomes_a_folder_of_each_packs_own(two_packs, tmp_path):
    for entry in two_packs.values():
        _packs(entry["pack"], lambda data: data.update(scratch=str(tmp_path / "scratch")))
    assert _found(two_packs) == ""
    assert paths.scratch_of({"name": "bravo", "scratch": "/s"}) == "/s/bravo"
    assert paths.scratch_of({"name": "bravo", "scratch": "/s"}, many=False) == "/s"


def test_a_second_pack_cannot_be_written_while_the_lock_is_closed(env, two_packs, monkeypatch, capsys):
    monkeypatch.undo()
    monkeypatch.setenv("COCKPIT_HERMES_HOME", str(env["home"]))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    _flat(env, two_packs)
    before = open(paths.binding_file(), encoding="utf-8").read()
    write_json(record_table.marker(), {})  # the records name their packs
    bravo = two_packs["bravo"]
    line = ["pack", "add", "bravo", "--workspace", bravo["workspace"], "--pack", bravo["pack"], "--root", bravo["root"]]
    assert main(line) == 0
    assert "plan: bind the pack bravo" in capsys.readouterr().out
    assert main([*line, "--write"]) != 0
    assert "cannot be bound yet" in capsys.readouterr().err
    assert open(paths.binding_file(), encoding="utf-8").read() == before


def test_a_hand_edited_second_pack_is_refused_and_the_one_that_runs_goes_on(env, two_packs, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("COCKPIT_HERMES_HOME", str(env["home"]))
    assert paths.packs() == ["acme"] and paths.workspace() == two_packs["acme"]["workspace"]
    with pytest.raises(CockpitError, match="cannot be bound yet"):
        paths.workspace("bravo")


@pytest.mark.parametrize("variable", ["COCKPIT_UNLOCK", "COCKPIT_SECOND_PACK", "COCKPIT_HUMAN"])
def test_no_variable_of_an_installation_opens_the_lock(variable, monkeypatch):
    monkeypatch.setenv(variable, "1")
    assert paths.second_pack_refusal()


def test_adding_a_pack_writes_the_map_form_and_keeps_the_file_it_replaced(env, two_packs, capsys):
    _flat(env, two_packs)
    before = open(paths.binding_file(), encoding="utf-8").read()
    write_json(record_table.marker(), {})  # the records name their packs
    bravo = two_packs["bravo"]
    line = ["pack", "add", "bravo", "--workspace", bravo["workspace"], "--pack", bravo["pack"], "--root", bravo["root"]]
    assert main([*line, "--write"]) == 0, capsys.readouterr().err
    assert paths.packs() == ["acme", "bravo"] and paths.default_pack() == "acme"
    assert open(paths.binding_file() + ".bak", encoding="utf-8").read() == before
    capsys.readouterr()
    assert main(["pack", "list", "--json"]) == 0
    assert [row["name"] for row in json.loads(capsys.readouterr().out)] == ["acme", "bravo"]


def test_the_default_changes_only_when_written_and_the_default_cannot_be_removed(two_packs, capsys):
    assert main(["pack", "default", "bravo"]) == 0
    assert paths.default_pack() == "acme"
    assert main(["pack", "default", "bravo", "--write"]) == 0
    assert paths.default_pack() == "bravo"
    assert main(["pack", "remove", "bravo", "--write"]) != 0
    assert "is the default pack" in capsys.readouterr().err
    assert main(["pack", "remove", "acme", "--write"]) == 0
    assert paths.packs() == ["bravo"]


def test_a_lane_changes_no_binding(two_packs, monkeypatch, capsys):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    monkeypatch.setenv("COCKPIT_PACK_NAME", "acme")
    assert main(["pack", "default", "bravo", "--write"]) != 0
    assert "stay with the human" in capsys.readouterr().err


@pytest.mark.parametrize(
    "line",
    [
        ["pack", "add", "beta"],
        ["pack", "add", "--workspace", "."],
        ["pack", "add", "beta", "--workspace"],
        ["pack", "list", "extra"],
        ["pack", "remove", "beta", "--force"],
        ["pack", "rename", "acme", "beta"],
    ],
)
def test_a_wrong_pack_command_prints_why_and_changes_nothing(two_packs, line, capsys):
    before = open(paths.binding_file(), encoding="utf-8").read()
    assert main(line) == 2
    assert capsys.readouterr().err
    assert open(paths.binding_file(), encoding="utf-8").read() == before


def test_pack_check_reads_every_pack_and_their_clashes(two_packs, capsys):
    assert main(["pack", "check"]) == 0, capsys.readouterr().err
    assert capsys.readouterr().out.split() == ["pack", "ok", "acme", "pack", "ok", "bravo"]
    _packs(two_packs["bravo"]["pack"], lambda data: data.update(board="acme"))
    assert main(["pack", "check"]) == 2
    assert "both use the board acme" in capsys.readouterr().err


def test_each_pack_has_its_own_scheduled_jobs_and_scripts(env, two_packs):
    from cockpitlib import setup
    from cockpitlib.pack import load

    with paths.use_pack("bravo"):
        pack = load(two_packs["bravo"]["pack"])
        table = setup.cron_table(pack)
        dest = setup._crons(pack)
    assert ("ci-watch-bravo", "1m", "ci-watch.bravo.sh", "ci-watch") in table
    assert all(name.endswith("-bravo") and script.endswith(".bravo.sh") for name, _s, script, _k in table)
    script = open(os.path.join(dest, "ci-watch.bravo.sh"), encoding="utf-8").read()
    assert "COCKPIT_PACK_NAME='bravo'" in script and script.rstrip().endswith('/ci-watch.sh"')
    assert os.access(os.path.join(dest, "ci-watch.bravo.sh"), os.X_OK)


def test_a_job_under_a_name_no_longer_used_is_removed_and_one_of_the_persons_stays(two_packs):
    from cockpitlib import setup
    from cockpitlib.pack import load

    jobs = [
        {"name": "ci-watch", "script": "ci-watch.sh", "id": "1"},
        {"name": "ci-watch-gone", "script": "ci-watch.gone.sh", "id": "2"},
        {"name": "ci-watch-acme", "script": "ci-watch.acme.sh", "id": "3"},
        {"name": "ci-watch-mine", "script": "mine.sh", "id": "4"},
        {"name": "backup", "script": "backup.sh", "id": "5"},
    ]
    with paths.use_pack("bravo"):
        planned = setup.cron_plan(jobs, load(two_packs["bravo"]["pack"]))
    assert sorted(item["id"] for item in planned if item["op"] == "remove") == ["1", "2"]


def test_init_adds_a_pack_beside_the_bound_ones_and_rebind_drops_none(two_packs, tmp_path, monkeypatch):
    from cockpitlib import record_table, seat_rename
    from cockpitlib.scaffold import _binding_of
    from cockpitlib.store import write_json

    new = (str(tmp_path / "new"), str(tmp_path / "new" / "pack.yaml"))
    assert "--rebind would drop all but this one" in _binding_of(*new, True, "third")[1]
    binding, against = _binding_of(*new, False, "third")
    assert binding["add"] == "third" and "run cockpit migrate packs --write first" in against
    write_json(record_table.marker(), {})
    monkeypatch.setattr(seat_rename, "blockers", lambda pack, carry: ["a card is open"])
    assert "cannot be added beside it: a card is open" in _binding_of(*new, False, "third")[1]
    monkeypatch.setattr(seat_rename, "blockers", lambda pack, carry: [])
    assert _binding_of(*new, False, "third")[1] == ""
    assert "a pack named bravo is already bound: name this one with --name" in _binding_of(*new, False, "bravo")[1]
    acme = two_packs["acme"]
    for rebind in (False, True):
        binding, against = _binding_of(acme["workspace"], acme["pack"], rebind, "acme")
        assert binding["kept"] and against == ""


def test_a_sandbox_and_a_child_check_drop_a_seats_pack_name(tmp_path):
    from cockpitlib.sandbox import shell

    dropped = []
    shell(str(tmp_path), lambda *_: None, dropped.append, "pack.yaml")
    assert "COCKPIT_PACK_NAME" in dropped


def test_a_child_that_reads_a_pack_file_is_told_which_bound_pack_it_is(two_packs, tmp_path):
    env = {"COCKPIT_PACK_NAME": "acme", "COCKPIT_PACK": "old"}
    assert paths.env_naming(env, two_packs["bravo"]["pack"]) == {"COCKPIT_PACK_NAME": "bravo"}
    other = str(tmp_path / "pack.yaml")
    assert paths.env_naming(env, other) == {"COCKPIT_PACK": other}


@pytest.mark.parametrize("several", [True, False])
def test_the_seat_job_under_the_name_used_before_is_found_and_removed(two_packs, several):
    from cockpitlib import setup
    from cockpitlib.pack import load

    with paths.use_pack("acme"):
        pack = load(two_packs["acme"]["pack"])
    if not several:
        two_packs.pop("bravo")
    before = ("morning-digest", "morning-digest.sh") if several else ("morning-digest-acme", "morning-digest.acme.sh")
    with paths.with_table(two_packs), paths.use_pack("acme"):
        seat = os.path.join(setup.cron_home(pack, "morning-digest"), "cron")
        os.makedirs(seat, exist_ok=True)
        with open(os.path.join(seat, "jobs.json"), "w", encoding="utf-8") as handle:
            json.dump({"jobs": [{"name": before[0], "script": before[1], "id": "old"}]}, handle)
        planned = setup.cron_plan(setup.registered_jobs(pack), pack)
    assert [item["id"] for item in planned if item["op"] == "remove" and item.get("old")] == ["old"]


def test_a_lane_that_names_no_pack_acts_for_none_when_two_are_bound(two_packs, monkeypatch):
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    with pytest.raises(CockpitError, match="names no pack"), paths.use_pack("acme"):
        pass
