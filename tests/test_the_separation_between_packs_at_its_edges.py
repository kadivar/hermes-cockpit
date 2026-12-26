# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs, what cannot be told or is not a pack's is refused: a link guard that meets a loop or a pipe, a
board gate asked for more than a board write, a folder no lane may be given, and the pack commands' refusals."""

import json
import os
import sys
import threading

import pytest

from cockpitlib import (
    barrier,
    barrier_pins,
    barrier_seat,
    board_gate,
    cli,
    host_git,
    links,
    pack_binding,
    pack_cli,
    pack_stamp,
    paths,
    setup,
)
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError
from tests.support.two_packs import bar
from tests.test_a_lane_cannot_widen_what_it_reaches import _write, lane  # noqa: F401
from tests.test_a_lane_writes_a_card_only_through_its_packs_gate import gate  # noqa: F401

linux = pytest.mark.skipif(
    not sys.platform.startswith("linux") or os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1",
    reason="NOT VERIFIED off Linux or where the machine says it cannot run the barrier",
)


@pytest.fixture
def two_packs(two_packs):
    """The two packs with their barriers on."""
    bar()
    return two_packs


@pytest.fixture
def records(lane, env):  # noqa: F811
    """(acme's records folder, the lane behind its barrier)."""
    folder = paths.records("acme")
    os.makedirs(os.path.join(folder, "qa", "T-1"), exist_ok=True)
    return folder, lane


@linux
def test_a_loop_of_links_a_pipe_and_a_missing_folder_are_each_refused(records):
    folder, run = records
    assert run(f"ln -s b {folder}/a && ln -s a {folder}/b && mkfifo {folder}/pipe")[0] == 0
    with pytest.raises(links.LaneLink, match="too many links"):
        links.read_bytes(f"{folder}/a")
    with pytest.raises(links.LaneLink, match="not a plain file"):
        links.read_bytes(f"{folder}/pipe")
    with pytest.raises(FileNotFoundError):
        links.read_bytes(f"{folder}/qa/T-9/x")
    assert not os.path.exists(f"{folder}/qa/T-9")


@linux
def test_a_link_that_climbs_past_the_root_stays_at_the_root(records):
    folder, run = records
    assert run(f"ln -s {'../' * 40}etc/hostname {folder}/up")[0] == 0
    assert links.read_bytes(f"{folder}/up") == links.read_bytes("/etc/hostname")


@linux
def test_every_open_removal_and_rename_the_hook_sees_is_held_to_the_rule(records, tmp_path):
    folder, run = records
    mine = _write(os.path.expanduser("~/.startup"), "as it was\n")
    away = os.path.dirname(mine)
    theirs = os.path.join(paths.workspace("bravo"), "secret.txt")
    assert run(f"ln -s {away} {folder}/away && ln -s {mine} {folder}/file && ln -s {theirs} {folder}/theirs")[0] == 0
    for event, args in (
        ("open", (f"{folder}/file", "w", 0)),
        ("open", (f"{folder}/theirs", "r", 0)),
        ("open", (f"{folder}/file", None, os.O_CREAT)),
        ("os.remove", (f"{folder}/away/.startup", None)),
        ("os.rmdir", (f"{folder}/away/x", -1)),
        ("os.rename", (f"{folder}/away/a", f"{folder}/b", None, None)),
    ):
        with pytest.raises(links.LaneLink):
            links._audit(event, args)
    for event, args in (
        ("open", (7, "r", 0)),  # a handle, which names no path
        ("open", (f"{folder}/file", "r", 0)),  # the person's file, which the lane reads itself
        ("open", ("relative", "w", 0)),
        ("open", (str(tmp_path / "elsewhere"), "w", 0)),
        ("open", (f"{folder}/qa/T-9/none", "r", 0)),
        ("os.remove", (f"{folder}/away/x", 5)),  # beside a folder handle
        ("os.mkdir", (f"{folder}/away/x", 0o777, -1)),
    ):
        links._audit(event, args)
    with links._quietly():
        links._audit("open", (f"{folder}/file", "w", 0))  # an open of the guard's own


@linux
def test_the_hook_is_installed_once_and_only_beside_another_pack(records, monkeypatch):
    added: list = []
    monkeypatch.setattr(sys, "addaudithook", added.append)
    monkeypatch.setitem(links._KNOWN, "guarded", False)
    links.guard()
    links.guard()
    assert added == [links._audit]


def test_with_one_pack_nothing_is_watched(env, monkeypatch):
    added: list = []
    monkeypatch.setattr(sys, "addaudithook", added.append)
    monkeypatch.setitem(links._KNOWN, "guarded", False)
    links.guard()
    assert added == [] and links.territory() == {}


@linux
@pytest.mark.parametrize("error", [ValueError, ImportError])
def test_what_cannot_be_told_of_a_pack_guards_its_whole_workspace(records, monkeypatch, error):
    def broken():
        raise error("no")

    monkeypatch.setattr(links, "_KNOWN", {})
    monkeypatch.setattr(host_git, "writes", broken)
    found = links.territory()
    assert os.path.realpath(paths.workspace("bravo")) in found["bravo"]


@linux
def test_a_link_is_refused_when_what_the_lane_sees_cannot_be_told(records, monkeypatch):
    folder, run = records
    assert run(f"ln -s /etc/hostname {folder}/out")[0] == 0

    def broken(*_args):
        raise OSError("no")

    monkeypatch.setattr(barrier, "visible", broken)
    with pytest.raises(links.LaneLink):
        links.read_bytes(f"{folder}/out")


@linux
@pytest.mark.parametrize(
    ("request_", "said"),
    [
        ({"ops": "x"}, "not a list of board writes"),
        ({"ops": [{"op": "purge"}]}, "not a lane's to make"),
        ({"ops": [{"op": "create", "assignee": "worker-1_acme", "extra": 1}]}, "scratch folder of its own"),
        ({"ops": [{"op": "assign", "id": "", "profile": "default"}]}, "seat of its own pack"),
    ],
)
def test_the_gate_takes_only_a_lanes_board_writes(gate, request_, said):  # noqa: F811
    with pytest.raises(CockpitError, match=said):
        board_gate.ask({"board": gate["board"], **request_})


@linux
def test_the_gate_takes_no_oversized_request_and_ends_with_its_socket(gate, monkeypatch):  # noqa: F811
    monkeypatch.setattr(board_gate, "MOST", 10)
    with pytest.raises(CockpitError, match="too large"):
        board_gate.ask({"board": gate["board"], "ops": []})
    server = gate["server"]
    os.remove(gate["path"])
    server.service_actions()
    assert server._BaseServer__shutdown_request


@linux
def test_one_gate_of_a_pack_answers_and_ends_when_its_socket_goes(two_packs, monkeypatch):
    path = board_gate.socket_path("acme")
    thread = threading.Thread(target=board_gate.serve, args=("acme",), daemon=True)
    thread.start()
    deadline = 200
    while not board_gate.answering(path) and deadline:
        thread.join(0.05)
        deadline -= 1
    assert board_gate.answering(path)
    board_gate.serve("acme")  # a second one ends at once
    assert board_gate.ensure("acme") == "running"
    os.remove(path)
    thread.join(10)
    assert not thread.is_alive()
    open(path, "w").close()  # a socket left behind by one that died is replaced
    with board_gate.Gate(path, "acme") as again:
        assert again.pack == "acme"


@linux
def test_a_gate_that_does_not_start_is_said(two_packs, monkeypatch):
    started: list = []
    monkeypatch.setattr(board_gate.subprocess, "Popen", lambda argv, **_kwargs: started.append(argv))
    with pytest.raises(CockpitError, match="did not start"):
        board_gate.ensure("acme", wait=0)
    answers = iter([False, True])
    monkeypatch.setattr(board_gate, "answering", lambda _path: next(answers))
    assert board_gate.ensure("acme") == "started" and len(started) == 2
    monkeypatch.setattr(board_gate, "SOCKET_LIMIT", 1)
    with pytest.raises(CockpitError, match="too long"):
        board_gate.serve("acme")


def test_with_one_pack_no_gate_is_started(env):
    assert board_gate.ensure("acme") == "none needed"


def test_a_folder_no_lane_may_write_is_refused_however_it_is_named(two_packs):
    theirs = two_packs["bravo"]["workspace"]
    for folder, said in ((paths.PLUGIN_ROOT, "cockpit's own checkout"), (theirs, "another pack's folders")):
        with pytest.raises(CockpitError, match=said):
            barrier_pins._refuse("acme", [folder], [], two_packs, [])


def test_a_kept_folder_is_the_persons_own_and_no_file(two_packs):
    _write(os.path.expanduser("~/kept-file"), "x")
    for listed, said in (("/usr/share", "not under your home"), ("~/kept-file", "a file or inside")):
        with pytest.raises(CockpitError, match=said):
            barrier_pins._reach("acme", {"barrier": {"reach": [listed]}}, two_packs)


def test_what_a_sign_in_leads_to_is_hidden_and_an_unreadable_file_names_nothing(env, tmp_path):
    key = _write(os.path.expanduser("~/keys/one"), "x")
    assert key in barrier_pins._secret_files([], [os.path.dirname(key), key])
    assert barrier_pins._names_in(str(tmp_path)) == []


def test_a_pack_folder_a_lane_writes_keeps_its_own_files_read_only(tmp_path):
    folder = tmp_path / "pack"
    for name in ("pack.yaml", "bin/tool", "notes.txt"):
        _write(str(folder / name), "x")
    found = barrier_pins._protected(str(folder / "pack.yaml"), [], [str(folder)])
    assert sorted(os.path.basename(path) for path in found) == ["bin", "pack.yaml"]


def test_a_worktree_is_borrowed_only_where_the_repository_records_it(tmp_path):
    common, checkout = tmp_path / "other.git", tmp_path / "root" / "site"
    checkout.mkdir(parents=True)
    pack = {"repos": {"repos": [{"name": "site", "path": "site"}]}}
    (common / "worktrees" / "empty").mkdir(parents=True)
    assert not barrier_pins._borrowed(str(common), pack, str(tmp_path / "root"))
    _write(str(common / "worktrees" / "site" / "gitdir"), f"{checkout}/.git\n")
    assert barrier_pins._borrowed(str(common), pack, str(tmp_path / "root"))


@linux
def test_an_entry_that_changed_is_read_again(two_packs, monkeypatch):
    monkeypatch.setattr(barrier, "PRIVATE", ())  # the fixture packs live under /tmp
    barrier.pin_all()
    table = barrier.every_pack()
    entry = {**table["acme"], "note": "changed"}
    assert barrier_pins.pinned("acme", entry, table)["entry"] == entry
    assert barrier_pins.stored()["acme"]["entry"] == entry


def test_records_that_are_empty_unreadable_or_stamped_are_told_apart(two_packs):
    records = paths.records("acme")
    empty = _write(os.path.join(records, "inbox", "a", "1.json"), "")
    broken = _write(os.path.join(records, "inbox", "a", "2.json"), "{")
    _write(os.path.join(records, "outbox", "T-1", "notes.json"), "{}")  # no intent file: not a record of that type
    found, unreadable = pack_stamp.unstamped("acme")
    assert unreadable == [broken] and empty not in [path for _kind, path in found]
    assert not [path for _kind, path in found if path.endswith("notes.json")]
    stamped = _write(os.path.join(records, "inbox", "a", "3.json"), '{"pack": "acme"}')
    before = os.stat(stamped).st_mtime_ns
    pack_stamp._stamp_file("bravo", stamped)
    assert os.stat(stamped).st_mtime_ns == before


def test_a_binding_is_not_named_from_the_shell_or_without_a_packs_name(env, monkeypatch, tmp_path):
    monkeypatch.setenv("COCKPIT_WORKSPACE", str(env["workspace"]))
    monkeypatch.setattr(paths, "OVERRIDES", ("COCKPIT_WORKSPACE",))
    with pytest.raises(CockpitError, match="unset COCKPIT_WORKSPACE"):
        pack_stamp._name_the_packs(str(tmp_path / "kept"))
    monkeypatch.delenv("COCKPIT_WORKSPACE")
    monkeypatch.setattr(pack_binding, "table", lambda: {paths.UNNAMED: {}})
    with pytest.raises(CockpitError, match="names no pack"):
        pack_stamp._name_the_packs(str(tmp_path / "kept"))


def test_a_record_that_stays_unstamped_is_said_and_an_unmigrated_install_adds_no_pack(two_packs, monkeypatch):
    with pytest.raises(CockpitError, match="do not name their pack yet"):
        pack_stamp.before_another_pack(two_packs)
    _write(os.path.join(paths.records("acme"), "inbox", "a", "1.json"), '{"id": "1"}')
    monkeypatch.setattr(pack_stamp, "_blockers", lambda: [])
    monkeypatch.setattr(pack_stamp, "_stamp", lambda *_args: None)
    with pytest.raises(CockpitError, match="still name no pack"):
        pack_stamp.apply()


def test_the_pack_commands_say_what_they_refuse(two_packs, monkeypatch, capsys):
    assert main(["pack", "list", "--nope"]) == 2
    assert main(["pack", "add", "beta", "--workspace", "/nowhere-at-all"]) != 0
    assert main(["pack", "add", "acme", "--workspace", two_packs["acme"]["workspace"]]) != 0
    assert main(["pack", "default", "nobody"]) != 0
    assert main(["pack", "remove", "nobody"]) != 0
    said = capsys.readouterr()
    for word in ("unknown option --nope", "no such workspace", "already bound", "no pack named nobody"):
        assert word in said.err
    assert main(["pack", "list"]) == 0
    assert "acme (default) (barrier on): " in capsys.readouterr().out
    assert main(["pack", "remove", "bravo"]) == 0
    assert "nothing written; --write removes it" in capsys.readouterr().out
    with pytest.raises(CockpitError, match="already bound"):
        pack_cli.bind_added("acme", two_packs["acme"]["workspace"], two_packs["acme"]["pack"])
    with pytest.raises(CockpitError, match="no pack named nobody"):
        pack_cli.set_default("nobody")


def test_a_seat_that_cannot_be_written_again_is_said_and_the_pack_stays_bound(two_packs, monkeypatch, capsys):
    from cockpitlib import seat_rename

    def broken(_pack):
        raise OSError("read-only")

    monkeypatch.setattr(seat_rename, "render_again", broken)
    pack_cli._render_the_other_seats("bravo")
    assert "acme: its seats were not written again (read-only)" in capsys.readouterr().err


def test_what_the_root_home_keeps_of_an_unbound_pack_is_said(two_packs, monkeypatch, capsys):
    def broken(_pack):
        raise OSError("read-only")

    monkeypatch.setattr(setup, "pack_removed", broken)
    pack_cli._clear_from_the_root_home(None)
    assert "run cockpit setup" in capsys.readouterr().err


def test_with_one_pack_the_default_is_it_already(env):
    before = os.path.isfile(paths.binding_file()) and open(paths.binding_file(), encoding="utf-8").read()
    pack_cli.set_default(paths.packs()[0])
    after = os.path.isfile(paths.binding_file()) and open(paths.binding_file(), encoding="utf-8").read()
    assert after == before


@pytest.mark.parametrize(
    "line",
    [
        ["migrate", "packs", "--force"],
        ["migrate", "seats", "--force"],
        ["pack", "check", "--write"],
        ["inbox", "--pack"],
    ],
)
def test_a_command_of_several_packs_refuses_a_word_it_does_not_take(two_packs, line, capsys):
    assert main(line) != 0
    assert capsys.readouterr().err


def test_the_person_takes_over_what_a_repository_says_and_a_lane_does_not(two_packs, monkeypatch):
    taken: list = []
    monkeypatch.setattr(barrier, "pin_all", lambda repin=False: taken.append(repin))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    cli._take_over_what_repositories_say()
    monkeypatch.delenv("COCKPIT_HUMAN")
    monkeypatch.setenv("COCKPIT_LANE", "worker-1")
    with pytest.raises(CockpitError):
        cli._take_over_what_repositories_say()
    assert taken == [True]


def test_a_pack_name_that_is_none_is_the_only_thing_said_of_it():
    assert len(pack_binding._own({"name": "Not A Name"})) == 1


def test_a_git_that_cannot_run_names_no_repository(monkeypatch, tmp_path):
    def gone(*_args, **_kwargs):
        raise OSError("no git")

    monkeypatch.setattr(pack_binding.subprocess, "run", gone)
    assert pack_binding._git_common_dir(str(tmp_path)) == ""


def test_a_default_that_is_not_bound_is_said(two_packs):
    with open(paths.binding_file(), encoding="utf-8") as handle:
        text = handle.read()
    with open(paths.binding_file(), "w", encoding="utf-8") as handle:
        handle.write(text.replace("default: acme", "default: gone"))
    assert "the default pack gone is not bound" in pack_binding.unusable_default()


def test_a_default_pack_that_cannot_be_read_is_said_without_the_errors_own_text(two_packs):
    with open(two_packs["acme"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("name: [unclosed\n")
    said = pack_binding.unusable_default()
    assert "the default pack acme cannot be read" in said and "unclosed" not in said and ".yaml" not in said


def test_a_call_that_names_no_folder_or_no_pack_is_refused(two_packs, monkeypatch):
    def gone():
        raise OSError("no folder")

    with monkeypatch.context() as nowhere:
        nowhere.setattr(os, "getcwd", gone)
        barrier_seat.start_inside("acme")  # nothing to move from
    monkeypatch.delenv(paths.PACK_ENV, raising=False)
    with pytest.raises(CockpitError, match="no pack given"):
        paths.records()
    with pytest.raises(CockpitError, match="no pack named"):
        paths.records("nobody")


def test_a_settings_record_that_is_none_is_taken_as_it_is(tmp_path):
    assert paths._over_record(str(tmp_path / "none.json"), b'{"a": 1}') == b'{"a": 1}'
    kept = _write(str(tmp_path / "kept.json"), json.dumps({"b": 2}))
    assert json.loads(paths._over_record(kept, b'{"a": 1}')) == {"a": 1, "b": 2}
    assert paths._adopt(str(tmp_path / "none.json"), str(tmp_path / "to" / "x.json")) is False
