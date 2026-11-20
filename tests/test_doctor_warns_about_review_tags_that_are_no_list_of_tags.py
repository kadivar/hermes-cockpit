# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""finding_labels is a list of short tags. A pack that wrote something else has always loaded, and still does, read
exactly as before; doctor now says so in a warning, which fails nothing."""

import os
import shutil

import pytest
import yaml

from cockpitlib import doctor, pack_keys, pr_watch
from cockpitlib.pack import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = (os.path.join(ROOT, "packs", "acme", "pack.yaml"), os.path.join(ROOT, "packs", "bravo", "pack.yaml"))
STARTER = os.path.join(ROOT, "starter")
OWN_TAGS = "|".join(pr_watch.DEFAULT_TAGS)


def _with(pack_file, tmp_path, value) -> dict:
    folder = tmp_path / "packs" / os.path.basename(os.path.dirname(pack_file))
    shutil.copytree(os.path.dirname(pack_file), folder)
    data = yaml.safe_load((folder / "pack.yaml").read_text(encoding="utf-8"))
    data["finding_labels"] = value
    (folder / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return load(str(folder / "pack.yaml"))


def _tags(pack) -> str:
    return pr_watch._tag_pattern(pack).pattern.rsplit("(?:", 2)[1].rsplit(")", 1)[0]


@pytest.mark.parametrize("pack_file", PACKS)
def test_no_shipped_pack_sets_the_key_and_none_is_warned(pack_file):
    pack = load(pack_file)
    assert "finding_labels" not in pack and pr_watch.finding_labels_problem(pack) == "" and _tags(pack) == OWN_TAGS
    for base, _dirs, files in os.walk(STARTER):
        for name in files:
            if name.endswith(".yaml"):
                assert "finding_labels" not in open(os.path.join(base, name), encoding="utf-8").read()
    assert pr_watch.finding_labels_problem(None) == ""


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize(
    "value, tags, said",
    [
        (["B", "Q"], "B|Q", ""),
        ([], OWN_TAGS, ""),
        (None, OWN_TAGS, ""),
        ("B, Q", OWN_TAGS, "is str 'B, Q', not a list, so the kernel's own tags (B, CS, Q, PP, NTH) are used"),
        ({"B": "blocker"}, OWN_TAGS, "is dict"),
        (7, OWN_TAGS, "is int '7', not a list"),
        (["B", 7], "B|7", "has an item that is not a tag: '7'"),
        (["B", ""], "B|", "has an item that is not a tag: ''"),
        (["B", " Q"], r"B|\ Q", "has an item that is not a tag: ' Q'"),
        (["a tag far too long to be one"], None, "(a tag is a text of 1 to 16 characters"),
    ],
)
def test_a_value_of_another_shape_loads_and_is_read_as_before_and_doctor_says_what_it_is(
    env, pack_file, tmp_path, value, tags, said
):
    pack = _with(pack_file, tmp_path, value)  # it loads, whatever the shape
    if tags is not None:
        assert _tags(pack) == tags
    problem = pr_watch.finding_labels_problem(pack)
    assert (said in problem and problem != "") if said else problem == ""
    found = [item for item in doctor.findings(pack) if item["id"] == "pack.finding-labels"]
    assert [item["message"] for item in found] == ([f"finding_labels {problem}"] if said else [])
    for item in found:
        assert (
            item["severity"] == "warning"
            and item["subject"] == "finding_labels"
            and "finding_labels: [B, Q]" in item["fix"]
        )
    assert not [line for line in doctor.run(pack) if line.startswith("finding_labels")], (
        "a warning born with the tiers fails nothing"
    )


def test_the_registry_says_what_an_empty_list_means():
    entry = pack_keys.find("finding_labels")
    assert entry["when"] == pack_keys.NOT_LIST and "an empty list" in entry["doc"]
    assert (
        pack_keys.defaulted(entry, True, [])
        and pack_keys.defaulted(entry, True, "B")
        and not pack_keys.defaulted(entry, True, ["B"])
    )
    assert doctor.CHECKS["pack.finding-labels"] == {
        "severity": "warning",
        "security": False,
        "born": True,
        "fix": doctor.CHECKS["pack.finding-labels"]["fix"],
    }
