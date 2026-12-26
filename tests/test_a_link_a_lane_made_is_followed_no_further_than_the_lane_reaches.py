# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""With several packs the person's processes read and write in folders lanes write. A link a lane puts there, planted
here from inside its barrier, leads them nowhere the lane does not reach itself."""

import os
import subprocess
import sys

import pytest

from cockpitlib import barrier_seat, links, outbox, paths, store
from tests.support.two_packs import bar
from tests.test_a_lane_cannot_widen_what_it_reaches import _write, lane  # noqa: F401

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the barrier is Linux only")
if os.environ.get("COCKPIT_NO_BARRIER_TESTS") == "1":
    pytestmark = pytest.mark.skip(reason="NOT VERIFIED: this machine says it cannot run the barrier")


@pytest.fixture
def two_packs(two_packs):
    """The two packs with their barriers on."""
    bar()
    return two_packs


@pytest.fixture
def places(lane, env, tmp_path):  # noqa: F811
    """(acme's records folder, a file of the person's no lane writes, bravo's secret, the lane)."""
    records = paths.records("acme")
    os.makedirs(os.path.join(records, "qa", "T-1"), exist_ok=True)
    mine = _write(os.path.expanduser("~/.startup"), "as it was\n")
    theirs = os.path.join(paths.workspace("bravo"), "secret.txt")
    return records, mine, theirs, lane


def _content(path) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _planted(lane, target, at):  # noqa: F811
    assert lane(f"ln -sfn {target} {at}")[0] == 0 and os.path.islink(at)


def test_an_appended_record_does_not_follow_a_lanes_link_to_the_persons_file(places):
    records, mine, _theirs, run = places
    _planted(run, mine, f"{records}/qa/T-1/reads.log")
    with paths.use_pack("acme"), pytest.raises(links.LaneLink):
        outbox.note_read("T-1", "a line")
    assert _content(mine) == "as it was\n"


def test_one_read_is_one_line(places):
    records, _mine, _theirs, _run = places
    with paths.use_pack("acme"):
        outbox.note_read("T-1", "one\ntwo")
    assert _content(f"{records}/qa/T-1/reads.log") == "one two\n"


def test_a_folder_on_the_way_swapped_for_a_link_takes_no_write_into_another_pack(places):
    records, _mine, _theirs, run = places
    _planted(run, paths.workspace("bravo"), f"{records}/qa/T-2")
    for write in (
        lambda: store.write_json(f"{records}/qa/T-2/x.json", {}),
        lambda: store.append_line(f"{records}/qa/T-2/deep/x.log", "x"),
        lambda: store.locked_file(f"{records}/qa/T-2/x.json").__enter__(),
    ):
        with pytest.raises(links.LaneLink):
            write()
    assert not {"x.json", "deep", ".x.json.lock"} & set(os.listdir(paths.workspace("bravo")))


def test_nothing_is_read_to_be_sent_through_a_lanes_link(places):
    records, _mine, theirs, run = places
    _planted(run, theirs, f"{records}/qa/T-1/evidence.txt")
    with pytest.raises(links.LaneLink):
        links.read_bytes(f"{records}/qa/T-1/evidence.txt")
    _planted(run, theirs, f"{records}/qa/T-1/record.json")
    assert store.read_json(f"{records}/qa/T-1/record.json") is None


def test_a_link_within_what_the_lane_reaches_is_followed(places):
    records, _mine, _theirs, run = places
    _planted(run, "kept.txt", f"{records}/qa/T-1/latest")
    store.write_text(f"{records}/qa/T-1/latest", "new\n")
    assert os.path.islink(f"{records}/qa/T-1/latest") and _content(f"{records}/qa/T-1/kept.txt") == "new\n"
    _planted(run, "/etc/hostname", f"{records}/qa/T-1/host")
    assert links.read_bytes(f"{records}/qa/T-1/host")  # the lane reads it itself
    with pytest.raises(links.LaneLink):
        store.append_line(f"{records}/qa/T-1/host", "x")


def test_a_link_of_the_persons_own_is_followed(places, tmp_path):
    records, _mine, _theirs, _run = places
    aside = tmp_path / "aside"
    aside.mkdir()
    os.symlink(aside, tmp_path / "mine")
    store.write_text(tmp_path / "mine" / "note", "x\n")
    assert _content(aside / "note") == "x\n" and not os.path.islink(aside)


def test_a_second_name_of_a_file_is_not_added_to(places):
    records, _mine, _theirs, _run = places
    _write(f"{records}/qa/T-1/a.log", "a\n")
    os.link(f"{records}/qa/T-1/a.log", f"{records}/qa/T-1/b.log")
    with pytest.raises(links.LaneLink):
        store.append_line(f"{records}/qa/T-1/b.log", "x")


def test_a_cockpit_process_opens_nothing_through_a_lanes_link_however_it_opens_it(places):
    records, mine, _theirs, run = places
    _planted(run, mine, f"{records}/qa/T-1/notes")
    _planted(run, "kept.txt", f"{records}/qa/T-1/latest")
    script = (
        "from cockpitlib import links, paths\n"
        "links.guard()\n"
        f"open({records!r} + '/qa/T-1/latest', 'a').write('kept\\n')\n"
        "try:\n"
        f"    open({records!r} + '/qa/T-1/notes', 'a').write('planted\\n')\n"
        "except PermissionError:\n"
        "    print('refused')\n"
    )
    kernel = os.path.join(os.path.dirname(os.path.dirname(__file__)), "kernel")
    done = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": kernel},
    )
    assert "refused" in done.stdout, done.stderr
    assert _content(mine) == "as it was\n" and _content(f"{records}/qa/T-1/kept.txt") == "kept\n"


def test_a_seats_process_leaves_a_folder_its_lanes_do_not_reach(places, env, monkeypatch):
    records, _mine, _theirs, run = places
    _planted(run, paths.workspace("bravo"), f"{records}/qa/T-3")
    monkeypatch.chdir(f"{records}/qa/T-3")
    monkeypatch.setenv("TERMINAL_CWD", paths.workspace("bravo"))
    monkeypatch.setenv("HERMES_KANBAN_WORKSPACE", paths.workspace("acme"))
    barrier_seat.start_inside("acme")
    assert os.getcwd() == str(env["home"].resolve() / "cockpit-barrier" / "acme" / "scratch")
    assert "TERMINAL_CWD" not in os.environ and os.environ["HERMES_KANBAN_WORKSPACE"] == paths.workspace("acme")


def test_with_one_pack_everything_opens_as_it_did(env, tmp_path):
    assert links.territory() == {}
    os.symlink(tmp_path / "target", tmp_path / "link")
    store.write_text(tmp_path / "link", "x\n")
    assert _content(tmp_path / "target") == "x\n"


def test_a_folder_moved_while_it_is_walked_leads_the_walk_no_higher(places, monkeypatch):
    """A lane renames a folder the walk is in: a `..` from it would come out somewhere else than it went in."""
    records, _mine, _theirs, _run = places
    deep = f"{records}/qa/T-1/a/b/c"
    os.makedirs(deep)
    os.symlink("a/b/c/../../../kept.txt", f"{records}/qa/T-1/latest")
    real = os.stat

    def moving(path, *args, **kwargs):
        if path == "c" and kwargs.get("dir_fd") is not None and os.path.isdir(deep):
            found = real(path, *args, **kwargs)
            monkeypatch.setattr(os, "stat", real)
            moved.append(deep)
            return found
        return real(path, *args, **kwargs)

    moved: list = []
    opened = os.open

    def after(path, *args, **kwargs):
        handle = opened(path, *args, **kwargs)
        if moved and path == "c":
            os.rename(moved.pop(), f"{records}/c")  # now two folders higher than where it was entered
        return handle

    monkeypatch.setattr(os, "stat", moving)
    monkeypatch.setattr(os, "open", after)
    store.append_line(f"{records}/qa/T-1/latest", "x")
    assert _content(f"{records}/qa/T-1/kept.txt") == "x\n" and not os.path.exists(f"{records}/kept.txt")


def test_a_guarded_process_imports_all_of_cockpit(places):
    """The hook sees the opens an import makes: one that imports a half-imported module would break the import."""
    script = (
        "import importlib, pkgutil\n"
        "from cockpitlib import links, paths\n"
        "links.guard()\n"
        "import cockpitlib\n"
        "from cockpitlib import barrier\n"  # as a seat does: reading these sources is itself an open
        "barrier.every_pack()\n"
        "failed = []\n"
        "for found in pkgutil.walk_packages(cockpitlib.__path__, 'cockpitlib.'):\n"
        "    if found.name == 'cockpitlib.barrier_backend':  # loaded by Hermes only, whose modules it names\n"
        "        continue\n"
        "    try:\n"
        "        importlib.import_module(found.name)\n"
        "    except Exception as exc:\n"
        "        failed.append(f'{found.name}: {exc}')\n"
        "print(links._KNOWN.get('guarded'), failed)\n"
    )
    kernel = os.path.join(os.path.dirname(os.path.dirname(__file__)), "kernel")
    env = {**os.environ, "PYTHONPATH": kernel, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False)
    assert done.stdout.strip() == "True []", done.stdout + done.stderr
