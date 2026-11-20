# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""tracker-comment, tracker-create and tracker-transition are other names of jira-comment, jira-create and
jira-transition. Wherever a type comes in from outside (the command line, a pack, a plugin) either name is taken; the
type in memory and every file name, id and `type` field written stays the jira one, so a record reads as it always did."""

import json
import os
import re
import shutil

import pytest
import yaml

from cockpitlib import intents
from cockpitlib.cli import main
from cockpitlib.errors import CockpitError, PackError
from cockpitlib.pack import load
from cockpitlib.store import scratch
from tests.support.both_packs import PACKS, _client

OTHER = {"jira-comment": "tracker-comment", "jira-create": "tracker-create", "jira-transition": "tracker-transition"}
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T[0-9:.]+(?:Z|[+-]\d{2}:\d{2})?")


def _spelled(node, names):
    """A pack file's data with every intent type that has another name written under it (keys and values alike)."""
    if isinstance(node, dict):
        return {
            names.get(key, key) if isinstance(key, str) else key: _spelled(value, names) for key, value in node.items()
        }
    if isinstance(node, list):
        return [_spelled(item, names) for item in node]
    return names.get(node, node) if isinstance(node, str) else node


def _copy(pack_file, tmp_path, folder, names) -> str:
    """A copy of the fixture that also publishes two types by itself, with its types written under `names`."""
    name = os.path.basename(os.path.dirname(pack_file))
    copied = tmp_path / folder / "packs" / name
    shutil.copytree(os.path.dirname(pack_file), copied)
    raw = yaml.safe_load((copied / "pack.yaml").read_text(encoding="utf-8"))
    raw["outbox"] = {
        **(raw.get("outbox") or {}),
        "auto": [{"scope": "release", "types": ["jira-comment", "pr-comment"]}],
    }
    for key in ("grooming", "bump_sequence", "outbox"):
        if key in raw:
            raw[key] = _spelled(raw[key], names)
    (copied / "pack.yaml").write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    skills = yaml.safe_load((copied / "skills.yaml").read_text(encoding="utf-8"))
    skills["intent"] = _spelled(skills["intent"], names) if names else skills["intent"]
    (copied / "skills.yaml").write_text(yaml.safe_dump(skills, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return str(copied / "pack.yaml")


def test_the_table_maps_each_other_name_to_a_real_type_and_a_file_is_an_intent_only_under_the_real_one():
    assert intents.ALIASES == {other: kind for kind, other in OTHER.items()}
    assert all(kind in intents.TYPES and other not in intents.TYPES for other, kind in intents.ALIASES.items())
    assert [intents.canonical(name) for name in ("tracker-comment", "jira-comment", "push-branch", "no-such")] == [
        "jira-comment",
        "jira-comment",
        "push-branch",
        "no-such",
    ]
    assert intents.canonical(None) is None and intents.canonical(["jira-create"]) == ["jira-create"]
    assert intents.is_intent_file("001-jira-comment.json")
    assert not intents.is_intent_file("001-tracker-comment.json") and not intents.is_intent_file("001-body.md")


@pytest.mark.parametrize("pack_file", PACKS)
@pytest.mark.parametrize(
    "kind,flags",
    (
        ("jira-comment", ["--issue", "TASK-1", "--body", "the run passed"]),
        ("jira-create", ["--summary", "Bump the parser"]),
        ("jira-transition", ["--issue", "TASK-1", "--to", "In Review"]),
    ),
)
def test_outbox_new_writes_the_same_intent_file_under_either_name(
    env, pack_file, kind, flags, monkeypatch, capsys, jira
):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    from cockpitlib.intents import path_of

    jira.issues["TASK-1"] = {"key": "TASK-1", "fields": {"summary": "one", "status": {"name": "To Do"}}}
    written = []
    for ticket, name in (
        ("TASK-100", kind),
        ("TASK-200", OTHER[kind]),
    ):  # a ticket each: a second move of one issue would chain to the first
        assert main(["outbox", "new", ticket, name, "--card", "c", "--summary", "from the lane", *flags]) == 0
        written.append(capsys.readouterr().out.splitlines()[0])
    assert written == [f"TASK-100/001-{kind}", f"TASK-200/001-{kind}"]
    # the folder's lock is no record: it is left out, as every listing of records leaves it out
    assert [[name for name in os.listdir(os.path.dirname(path_of(iid))) if not scratch(name)] for iid in written] == [
        [f"001-{kind}.json"]
    ] * 2
    first, second = (open(path_of(iid), encoding="utf-8").read() for iid in written)
    assert json.loads(second)["type"] == kind and OTHER[kind] not in second
    # byte for byte the same file, but for the ticket it is under and the moment it was written
    assert STAMP.sub("<when>", first) == STAMP.sub("<when>", second).replace("TASK-200", "TASK-100")


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_record_written_before_lists_shows_endorses_and_dry_runs_as_it_did(env, pack_file, monkeypatch, capsys, jira):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    pack = load(pack_file)
    from cockpitlib.intents import all_intents, path_of, save
    from cockpitlib.intents import load as load_intent
    from cockpitlib.publish import execute

    # the record as an older kernel left it: written by hand, with the type's own name everywhere
    record = {
        "id": "TASK-100/001-jira-create",
        "ticket": "TASK-100",
        "type": "jira-create",
        "status": "pending",
        "card_id": "c",
        "created_by": "human",
        "agent_summary": "ticket",
        "payload": {"summary": f"open {pack['name']}"},
    }
    os.makedirs(os.path.dirname(path_of(record["id"])), exist_ok=True)
    save(record)
    assert [row["id"] for row in all_intents("TASK-100")] == [record["id"]]
    assert main(["outbox", "list", "TASK-100"]) == 0 and json.loads(capsys.readouterr().out) == [record["id"]]
    assert main(["outbox", "show", record["id"]]) == 0 and json.loads(capsys.readouterr().out)["type"] == "jira-create"
    listed = _client().get("/list").json()
    assert [(row["id"], row["type"]) for row in listed["rows"]] == [(record["id"], "jira-create")]
    assert _client().get("/intent", params={"id": record["id"]}).json()["type"] == "jira-create"
    assert main(["outbox", "endorse", record["id"], "low"]) == 0
    endorsed = load_intent(record["id"])
    assert endorsed["status"] == "endorsed" and endorsed["type"] == "jira-create" and endorsed["id"] == record["id"]
    filed = execute(endorsed, pack=pack, dry_run=True)
    assert filed["dry_run"] is True and filed["actions"][0]["body"]["fields"]["summary"] == f"open {pack['name']}"
    assert jira.issues == {} and [
        name for name in os.listdir(os.path.dirname(path_of(record["id"]))) if not scratch(name)
    ] == ["001-jira-create.json"]


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_pack_that_names_its_types_the_other_way_loads_to_the_same_pack(env, pack_file, tmp_path):
    older = load(_copy(pack_file, tmp_path, "older", {}))
    newer = load(_copy(pack_file, tmp_path, "newer", OTHER))
    raw = yaml.safe_load(open(newer["_path"], encoding="utf-8"))
    assert "tracker-" in json.dumps(raw) and "jira-" not in json.dumps(
        [raw.get("grooming"), raw.get("bump_sequence"), raw["outbox"]]
    )
    for key in ("grooming", "grooming_rules", "bump_sequence", "outbox"):
        assert newer.get(key) == older.get(key), key
    assert newer["skills"]["intent"] == older["skills"]["intent"] and list(newer["skills"]["intent"]) == list(
        older["skills"]["intent"]
    )
    assert newer["outbox"]["auto"] == [{"scope": "release", "types": ["jira-comment", "pr-comment"]}]
    assert "jira-" in json.dumps(
        [older.get("grooming_rules"), older.get("bump_sequence")]
    )  # the fixtures do name such a type


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_type_named_the_other_way_in_skills_yaml_requires_the_same_skills(env, pack_file, tmp_path, monkeypatch):
    from cockpitlib.gate import _required_skills
    from cockpitlib.skill_log import missing
    from dashboard.cockpit.router import _skills

    older = load(_copy(pack_file, tmp_path, "older", {}))
    newer = load(_copy(pack_file, tmp_path, "newer", OTHER))
    assert set(OTHER.values()) <= set(
        yaml.safe_load(open(os.path.join(newer["_dir"], "skills.yaml"), encoding="utf-8"))["intent"]
    )
    for kind in OTHER:
        intent = {
            "id": f"TASK-100/001-{kind}",
            "ticket": "TASK-100",
            "type": kind,
            "created_by": "tester-1",
            "card_id": "c",
        }
        assert older["skills"]["intent"][kind] and newer["skills"]["intent"][kind] == older["skills"]["intent"][kind]
        assert _required_skills(newer, kind) == _required_skills(older, kind) != []
        assert (
            missing(newer, intent) == missing(older, intent) != []
        )  # the gate is shut the same: a lane that loaded nothing is short
        assert _skills(newer, intent) == _skills(older, intent) and _skills(newer, intent)["ok"] is False
    assert not set(OTHER.values()) & set(newer["skills"]["intent"])


def test_a_type_listed_under_both_names_in_skills_yaml_requires_what_both_lists_say(tmp_path):
    path = _copy(PACKS[0], tmp_path, "both", {})
    skills_file = os.path.join(os.path.dirname(path), "skills.yaml")
    skills = yaml.safe_load(open(skills_file, encoding="utf-8"))
    skills["intent"] = {
        "tracker-create": ["analyze-ticket"],
        **skills["intent"],
        "tracker-transition": ["analyze-ticket"],
    }
    open(skills_file, "w", encoding="utf-8").write(yaml.safe_dump(skills, sort_keys=False))
    found = load(path)["skills"]["intent"]
    assert found["jira-create"] == ["analyze-ticket", "jira-tickets"] and found["jira-transition"] == [
        "jira-tickets",
        "analyze-ticket",
    ]


@pytest.mark.parametrize(
    "key,value,message",
    (
        ("grooming", [{"name": "move", "intent": "tracker-moved"}], "grooming lists act names"),
        ("grooming", [{"name": "move", "intent": ["tracker-create"]}], "grooming lists act names"),
        ("bump_sequence", {"stages": [{"name": "move", "intent": "tracker-moved"}]}, "bump_sequence stage"),
        (
            "outbox",
            {"auto": [{"scope": "release", "types": ["tracker-moved"]}]},
            "outbox.auto types are intent types that publish",
        ),
    ),
)
def test_a_name_that_is_no_type_is_still_refused_in_a_pack(tmp_path, key, value, message):
    path = _copy(PACKS[0], tmp_path, "bad", {})
    raw = yaml.safe_load(open(path, encoding="utf-8"))
    raw[key] = value
    open(path, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(PackError, match=message):
        load(path)


@pytest.mark.parametrize("pack_file", PACKS)
def test_a_plugin_and_the_pages_take_either_name_and_an_unknown_one_is_refused(env, pack_file, monkeypatch, jira):
    monkeypatch.setenv("COCKPIT_PACK", pack_file)
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    from cockpitlib import plugin_api
    from cockpitlib.describe import describe
    from cockpitlib.intents import check_payload

    made = plugin_api.outbox_create(
        "TASK-100", "tracker-create", "c", "ticket", {"summary": "Bump the parser"}, pack=load(pack_file)
    )
    assert made["type"] == "jira-create" and made["id"] == "TASK-100/001-jira-create"
    assert check_payload("tracker-transition", {"to": "Done", "issue": "TASK-1"}) == check_payload(
        "jira-transition", {"to": "Done", "issue": "TASK-1"}
    )
    with pytest.raises(CockpitError, match="unknown type tracker-moved"):
        plugin_api.outbox_create("TASK-100", "tracker-moved", "c", "ticket", {}, pack=load(pack_file))
    with pytest.raises(CockpitError, match="unknown type tracker-moved"):
        check_payload("tracker-moved", {})
    answer = _client().get("/intent-types").json()
    assert answer == {"types": list(intents.TYPES), "aliases": dict(intents.ALIASES)}
    found = describe()
    assert found["intent_types"] == intents.TYPES and found["intent_type_aliases"] == intents.ALIASES


def test_the_outbox_skill_names_both_spellings_of_each_tracker_type():
    from cockpitlib.pack import plugin_root

    text = open(os.path.join(plugin_root(), "skills", "outbox", "SKILL.md"), encoding="utf-8").read()
    for kind, other in OTHER.items():
        assert f"| `{kind}` (also accepted as `{other}`) |" in text
