# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tester's seat is on approve, which answers yes to every question Hermes would ask a person. So while another plugin
or hook on the seat may ask one, and the pack has not accepted it by name, the seat stays on deny."""

import os

import pytest
import yaml

from cockpitlib.pack import load
from tests.support.both_packs import PACKS

HOOKED = "name: refunds\nprovides_hooks:\n  - pre_tool_call\n"


def _seat(env, pack_file, monkeypatch, manifests=(), enabled=(), commands=(), accepted=()):
    """The fixture pack with these plugins and hook commands on its tester seat, and the tester lane."""
    from cockpitlib.lanes import seats_from

    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    pack = load(pack_file)
    for number, manifest in enumerate(manifests):
        folder = env["workspace"] / f"plugin-{number}"
        folder.mkdir(exist_ok=True)
        if manifest is not None:
            (folder / "plugin.yaml").write_text(manifest, encoding="utf-8")
        pack["extra_plugins"].append(
            {"name": f"added-{number}", "path": str(folder), "where": ["tester", "worker"], "provider": False}
        )
    own = pack["seat_config"].setdefault("tester", {}).setdefault("hermes", {})
    if enabled:
        own["plugins"] = {"enabled": list(enabled)}
    if commands:
        own["hooks"] = {"pre_tool_call": [{"command": command} for command in commands]}
    pack["agent"]["tester_asks_accepted"] = list(accepted)
    return pack, seats_from(pack)["tester"][0]


def _mode(pack, lane, kind="tester") -> str:
    from cockpitlib.setup import _seat_settings

    return _seat_settings(pack, lane, kind)["approvals"]["single_query_mode"]


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize(
    "manifest",
    [HOOKED, "name: silent\n", "name: old\nhooks: [pre_tool_call]\n", "provides_hooks: pre_tool_call\n", "][", None],
    ids=["declares it", "declares no hooks", "old spelling", "not a list", "unreadable", "missing"],
)
def test_a_plugin_that_may_ask_holds_the_tester_on_deny(env, pack_file, manifest, monkeypatch):
    pack, lane = _seat(env, pack_file, monkeypatch, manifests=[manifest])

    assert _mode(pack, lane) == "deny"


@pytest.mark.parametrize("pack_file", PACKS)
def test_plugins_that_declare_other_hooks_leave_the_tester_on_approve(env, pack_file, monkeypatch):
    """A second plugin like a supervisor: it declares hooks, and pre_tool_call is not among them."""
    other = "name: watcher\nprovides_hooks: [kanban_task_completed, on_kanban_dispatch_tick]\n"
    pack, lane = _seat(env, pack_file, monkeypatch, manifests=[other, "name: tools\nprovides_hooks: []\n"])

    assert _mode(pack, lane) == "approve"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_name_enabled_without_a_known_manifest_holds_the_tester(env, pack_file, monkeypatch):
    pack, lane = _seat(env, pack_file, monkeypatch, enabled=["from-elsewhere"])

    assert _mode(pack, lane) == "deny"


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_hook_command_holds_the_tester(env, pack_file, monkeypatch):
    pack, lane = _seat(env, pack_file, monkeypatch, commands=["/opt/ask/refunds.sh"])

    assert _mode(pack, lane) == "deny"


@pytest.mark.parametrize("pack_file", PACKS)
def test_what_the_pack_accepts_by_name_leaves_the_tester_on_approve(env, pack_file, monkeypatch):
    pack, lane = _seat(
        env,
        pack_file,
        monkeypatch,
        manifests=[HOOKED],
        commands=["/opt/ask/refunds.sh"],
        accepted=["added-0", "/opt/ask/refunds.sh"],
    )

    assert _mode(pack, lane) == "approve"


@pytest.mark.parametrize("pack_file", PACKS)
def test_every_other_seat_stays_on_deny_whatever_the_pack_accepts(env, pack_file, monkeypatch):
    from cockpitlib.lanes import seats_from

    pack, _lane = _seat(env, pack_file, monkeypatch, manifests=[HOOKED], accepted=["added-0"])

    assert _mode(pack, seats_from(pack)["worker"][0], "worker") == "deny"


def _installed(pack, lane, settings: dict, manifests: dict):
    """The seat's home as setup leaves it, with the pack's plugins linked, then changed by hand."""
    from cockpitlib.lanes import profile_dir
    from cockpitlib.pack import extra_plugins_for

    home = profile_dir(lane)
    os.makedirs(os.path.join(home, "plugins"), exist_ok=True)
    for plugin in extra_plugins_for(pack, "tester"):
        os.symlink(plugin["path"], os.path.join(home, "plugins", plugin["name"]))
    with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump(settings, handle)
    for name, text in manifests.items():
        os.makedirs(os.path.join(home, "plugins", name), exist_ok=True)
        with open(os.path.join(home, "plugins", name, "plugin.yaml"), "w", encoding="utf-8") as handle:
            handle.write(text)


def _lines(pack, check: str) -> list:
    from cockpitlib.doctor import findings

    return [row for row in findings(pack) if row["id"] == check]


@pytest.mark.parametrize("pack_file", PACKS)
def test_doctor_names_what_holds_the_seat_and_both_remedies(env, pack_file, monkeypatch):
    pack, lane = _seat(env, pack_file, monkeypatch, manifests=[HOOKED])
    _installed(pack, lane, {"approvals": {"single_query_mode": "deny"}}, {})

    [line] = _lines(pack, "seat.tester-held")

    assert lane in line["message"] and "added-0" in line["message"], line
    assert "tester_asks_accepted" in line["fix"] and "take it off the seat" in line["fix"], line


@pytest.mark.parametrize("pack_file", PACKS)
def test_doctor_flags_a_seat_on_approve_that_gained_one_since_setup(env, pack_file, monkeypatch):
    pack, lane = _seat(env, pack_file, monkeypatch)
    _installed(
        pack,
        lane,
        {
            "approvals": {"single_query_mode": "approve"},
            "plugins": {"enabled": ["cockpit", "late"]},
            "hooks": {"pre_tool_call": [{"command": "/opt/ask/late.sh"}]},
        },
        {"late": HOOKED},
    )

    lines = _lines(pack, "seat.tester-gained")

    assert sorted(row["message"].split(" may ask")[0].split()[-1] for row in lines) == ["/opt/ask/late.sh", "late"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_doctor_says_nothing_of_a_seat_as_setup_wrote_it(env, pack_file, monkeypatch):
    from cockpitlib.setup import _seat_settings

    pack, lane = _seat(env, pack_file, monkeypatch)
    _installed(pack, lane, _seat_settings(pack, lane, "tester"), {})

    assert not _lines(pack, "seat.tester-held") and not _lines(pack, "seat.tester-gained")


@pytest.mark.parametrize("given", ["refunds", [1], [""]])
def test_the_acceptance_key_is_a_list_of_names(given):
    from cockpitlib.errors import PackError
    from cockpitlib.pack import _agent

    with pytest.raises(PackError, match="tester_asks_accepted"):
        _agent({"agent": {"tester_asks_accepted": given}})


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_copy_installed_in_the_seat_is_read_too(env, pack_file, monkeypatch):
    """A real folder in the seat's home is what Hermes loads there, and setup leaves it in place."""
    from cockpitlib.lanes import profile_dir

    pack, lane = _seat(env, pack_file, monkeypatch, manifests=["name: added-0\nprovides_hooks: []\n"])
    assert _mode(pack, lane) == "approve"
    folder = os.path.join(profile_dir(lane), "plugins", "added-0")
    os.makedirs(folder)
    with open(os.path.join(folder, "plugin.yaml"), "w", encoding="utf-8") as handle:
        handle.write(HOOKED)

    assert _mode(pack, lane) == "deny"
