# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The dashboard's routes tell what is on disk and on the board as it is: a file that cannot be read never hides the
newest one, a restart is named after where the process runs, a PR row takes only the comments of its own ticket,
the capacity page marks the last free seat of several, and a kickoff's own words for what started stay its own."""

import io
import os

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cockpitlib.pack import load
from dashboard.cockpit import router as dashboard_router
from dashboard.cockpit.router import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_a_python_file_that_cannot_be_read_never_hides_the_newest_one(tmp_path, monkeypatch):
    kernel = tmp_path / "kernel" / "cockpitlib"
    kernel.mkdir(parents=True)
    old, new = kernel / "old.py", kernel / "new.py"
    old.write_text("x = 1\n", encoding="utf-8")
    new.write_text("x = 2\n", encoding="utf-8")
    os.utime(old, (1_000, 1_000))
    os.utime(new, (2_000, 2_000))
    os.symlink(tmp_path / "gone.py", kernel / "dangling.py")  # listed by the folder, its time cannot be read
    (kernel / "notes.txt").write_text("not python\n", encoding="utf-8")
    monkeypatch.setattr("cockpitlib.paths.PLUGIN_ROOT", str(tmp_path))
    assert dashboard_router.code_stamp() == 2_000


def test_the_restart_command_names_where_the_process_runs(monkeypatch):
    def cgroup(text):
        def reader(path, *args, **kwargs):
            assert path == "/proc/self/cgroup"
            if text is None:
                raise OSError("no cgroup file here")
            return io.StringIO(text)

        return reader

    monkeypatch.setattr(dashboard_router, "served_by_gateway", lambda: False)
    monkeypatch.setattr(dashboard_router, "open", cgroup("0::/user.slice/hermes-gateway.service\n"), raising=False)
    assert dashboard_router.restart_command() == "systemctl --user restart hermes-gateway.service"
    monkeypatch.setattr(dashboard_router, "open", cgroup(None), raising=False)
    assert dashboard_router.restart_command() == "hermes dashboard --stop, then hermes dashboard"
    monkeypatch.setattr(dashboard_router, "served_by_gateway", lambda: True)
    assert dashboard_router.restart_command() == "hermes gateway restart"


def test_a_pr_row_takes_the_new_comments_of_its_own_ticket_and_not_another_tickets(bare):
    item = {"ticket": "TASK-1001", "payload": {"repo": "api", "number": 7}}
    inbox = [
        {"repo": "api", "number": 7, "ticket": "TASK-1002", "new": [{"id": "other"}]},
        {"repo": "api", "number": 7, "ticket": "TASK-1001", "new": [{"id": "mine"}, "not a comment"]},
    ]
    row = dashboard_router._with_new_comments(item, inbox=inbox)
    assert row["new_count"] == 2
    assert row["new"] == [{"id": "mine"}]
    assert (row["repo"], row["number"]) == ("api", 7)


def test_the_last_free_seat_of_several_is_amber_on_the_capacity_page(env):
    from cockpitlib.plan import init
    from cockpitlib.settings import load as load_settings
    from cockpitlib.settings import save as save_settings

    pack = load(os.environ["COCKPIT_PACK"])
    save_settings(pack, {"seats": {**load_settings(pack)["seats"], "reviewer": 2}})
    client = _client()
    before = {flow["key"]: flow for flow in client.get("/capacity").json()["flows"]}
    assert (before["review"]["free"], before["review"]["of"], before["review"]["tone"]) == (2, 2, "ok")
    init("TASK-1001", "plan", "go")
    assert client.post("/kickoff", json={"ticket": "TASK-1001", "mode": "review"}).status_code == 200
    after = {flow["key"]: flow for flow in client.get("/capacity").json()["flows"]}
    assert (after["review"]["free"], after["review"]["of"], after["review"]["tone"]) == (1, 2, "warn")
    assert after["bump"]["tone"] == "warn" and after["dev"]["tone"] == "ok"


def test_a_kickoff_keeps_the_words_the_start_gave_for_what_started(bare, monkeypatch):
    monkeypatch.setattr(
        "cockpitlib.kickoff.start",
        lambda pack, mode, **kwargs: {"ok": True, "card_id": "t_1", "out": "started by hand"},
    )
    answer = _client().post("/kickoff", json={"mode": "intake", "prompt": "go"})
    assert answer.status_code == 200
    assert answer.json()["out"] == "started by hand"
