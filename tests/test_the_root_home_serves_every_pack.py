# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The root Hermes home is shared by every bound pack: each has its own block of the root soul, the root plugins are
their union, the editor hook stays while one wants it, and removing a pack takes only its own."""

import os

import pytest
import yaml

from cockpitlib import fence, pack_binding, paths, plugin_api, setup
from cockpitlib.pack import load

NAMES = ("acme", "bravo")


def _change(pack_file: str, **blocks) -> None:
    with open(pack_file, encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    for key, value in blocks.items():
        data[key] = {**(data.get(key) or {}), **value} if isinstance(value, dict) else value
    with open(pack_file, "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False)


def _plugin(folder, name: str, text: str = "name: helper\n") -> str:
    path = os.path.join(str(folder), name)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "plugin.yaml"), "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


@pytest.fixture
def shared(two_packs, env, tmp_path):
    """Both packs with a root soul and a root plugin of the same files; the person's own text in the root soul."""
    for name in NAMES:
        soul = tmp_path / f"{name}-soul.md"
        soul.write_text(f"Rule of {name}.\n", encoding="utf-8")
        plugin = _plugin(tmp_path / name, "helper")
        own = _plugin(tmp_path / name, f"only-{name}", f"name: only-{name}\n")
        _change(
            two_packs[name]["pack"],
            seat_config={"root": {"soul": str(soul)}},
            extra_plugins=[
                {"name": "helper", "path": plugin, "where": ["root"]},
                {"name": f"only-{name}", "path": own, "where": ["root"]},
            ],
            agent={"cursor_hooks": name == "bravo"},
        )
    (env["home"] / "SOUL.md").write_text("My own words.\n", encoding="utf-8")
    (env["home"] / "config.yaml").write_text("# mine\nplugins:\n  enabled:\n    - theirs\n", encoding="utf-8")
    return two_packs


def _soul(env) -> str:
    return (env["home"] / "SOUL.md").read_text(encoding="utf-8")


def _set_up(name: str) -> None:
    with paths.use_pack(name):
        pack = load(paths.pack_path())
        setup._root_soul(pack)
        setup._root_plugins(pack)
        setup._cursor_hook(pack)


def test_each_pack_has_its_own_block_and_setting_one_up_again_changes_nothing(shared, env):
    _set_up("acme")
    first = _soul(env)
    assert first.startswith("My own words.\n") and first.index("Rule of acme.") < first.index("Rule of bravo.")
    assert "apply to that project only" in first and first.count("root soul of the pack acme begins") == 1
    _set_up("bravo")
    _set_up("acme")
    assert _soul(env) == first


def test_the_root_plugins_are_every_packs_and_the_editor_hook_stays_while_one_wants_it(shared, env):
    _set_up("acme")
    enabled = yaml.safe_load((env["home"] / "config.yaml").read_text(encoding="utf-8"))["plugins"]["enabled"]
    assert sorted(enabled) == ["helper", "only-acme", "only-bravo", "theirs"]
    assert setup.cursor_hook_installed()


def test_a_pack_that_does_not_load_keeps_what_is_in_place_for_it(shared, env):
    _set_up("acme")
    before = _soul(env)
    with open(shared["bravo"]["pack"], "w", encoding="utf-8") as handle:
        handle.write("not: [a pack")
    with paths.use_pack("acme"):
        setup._root_soul(load(paths.pack_path()))
    assert _soul(env) == before


def test_removing_a_pack_takes_only_its_own(shared, env):
    _set_up("acme")
    with paths.use_pack("bravo"):
        gone = load(paths.pack_path())
    pack_binding.write({"acme": pack_binding.table()["acme"]}, "acme")
    setup.pack_removed(gone)
    text = _soul(env)
    assert "Rule of acme." in text and "Rule of bravo." not in text and text.startswith("My own words.\n")
    assert setup.ROOT_SOUL_BEGIN in text  # one pack: the block as one pack writes it
    config = (env["home"] / "config.yaml").read_text(encoding="utf-8")
    assert config.startswith("# mine\n") and "only-bravo" not in config and "helper" in config and "theirs" in config
    assert not os.path.islink(env["home"] / "plugins" / "only-bravo") and os.path.islink(
        env["home"] / "plugins" / "helper"
    )
    assert not setup.cursor_hook_installed()


def test_two_different_plugins_of_one_name_in_the_root_home_refuse_the_binding(shared, tmp_path):
    assert not [line for line in pack_binding.bound_problems() if "root home" in line]
    _plugin(tmp_path / "bravo", "helper", "name: helper\nversion: 2\n")
    assert [line for line in pack_binding.bound_problems() if "a different plugin named helper" in line]


@pytest.mark.parametrize("name", NAMES)
def test_an_editor_session_in_any_packs_checkout_is_a_lanes(shared, env, monkeypatch, name):
    marker = fence.markers()[0]
    environment = {marker: "1"}
    assert not fence.outside(environment, cwd=os.path.join(paths.wt(name), "ABC-1"))
    assert fence.outside(environment, cwd=str(env["home"]))


@pytest.mark.parametrize("name", NAMES)
def test_outside_the_lanes_every_packs_slots_and_accounts_stay_closed(shared, name):
    _change(shared[name]["pack"], logins={"shared": [{"email": f"lane@{name}.test"}]})
    assert "lane's account" in fence.guard_reason_of_every_pack(f"echo lane@{name}.test")
    assert "slots and the vaults" in fence.guard_reason_of_every_pack(f"ls {paths.volumes(name)}/slot-1")
    assert fence.guard_reason_of_every_pack("ls") == ""


@pytest.mark.parametrize("own, other", [NAMES, NAMES[::-1]])
def test_a_plugin_that_serves_both_packs_from_one_process_acts_for_the_one_it_names(two_packs, own, other):
    with plugin_api.using(own):
        assert paths.pack_path() == two_packs[own]["pack"] and plugin_api.records_root() != plugin_api.records_root(
            other
        )
