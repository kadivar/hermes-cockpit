# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""scripts/sbom: the release's Python SBOM, written from requirements.lock alone. Every pinned package is one component
named by its Package URL, the document is CycloneDX JSON, the same input writes the same bytes, and a lock that pins
nothing is refused instead of described as a release without dependencies."""

import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "sbom")
LOCK = os.path.join(ROOT, "requirements.lock")


def _load():
    loader = importlib.machinery.SourceFileLoader("cockpit_sbom", SCRIPT)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


sbom = _load()


def _run(*argv, epoch="1796000000"):
    env = {**os.environ, "SOURCE_DATE_EPOCH": epoch}
    return subprocess.run([sys.executable, SCRIPT, *argv], capture_output=True, text=True, check=False, env=env)


def _pinned_in_the_lock() -> list:
    text = open(LOCK, encoding="utf-8").read()
    return re.findall(r"(?m)^([a-z0-9][a-z0-9._-]*)==([^\s;\\]+)", text)


def test_every_package_the_run_time_lock_pins_is_one_component_named_by_its_package_url(tmp_path):
    done = _run(LOCK, str(tmp_path / "sbom.json"))
    assert done.returncode == 0, done.stderr
    data = json.loads((tmp_path / "sbom.json").read_text(encoding="utf-8"))
    pinned = _pinned_in_the_lock()
    assert pinned and [(item["name"], item["version"]) for item in data["components"]] == pinned
    for item in data["components"]:
        assert (
            item["type"] == "library"
            and item["purl"] == item["bom-ref"] == f"pkg:pypi/{item['name']}@{item['version']}"
        )


def test_the_document_is_cyclonedx_and_names_the_project_and_its_version(tmp_path):
    _run(LOCK, str(tmp_path / "sbom.json"))
    data = json.loads((tmp_path / "sbom.json").read_text(encoding="utf-8"))
    name, version = sbom.project()
    assert data["bomFormat"] == "CycloneDX" and data["specVersion"] == "1.5" and data["version"] == 1
    assert re.fullmatch(r"urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", data["serialNumber"])
    assert data["metadata"]["component"] == {
        "type": "application",
        "bom-ref": f"{name}@{version}",
        "name": name,
        "version": version,
    }
    assert data["metadata"]["timestamp"] == "2026-11-30T00:53:20Z"


def test_the_same_lock_and_the_same_build_time_write_the_same_bytes(tmp_path):
    _run(LOCK, str(tmp_path / "a.json"))
    _run(LOCK, str(tmp_path / "b.json"))
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
    _run(LOCK, str(tmp_path / "later.json"), epoch="1796000001")
    later = json.loads((tmp_path / "later.json").read_text(encoding="utf-8"))
    first = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    # the time is when it was written; the serial number is what it describes, so it does not move with the time
    assert later["metadata"]["timestamp"] != first["metadata"]["timestamp"]
    assert later["serialNumber"] == first["serialNumber"]


def test_a_marker_a_name_in_any_case_and_a_repeated_pin_are_read_as_the_index_names_them():
    text = (
        "# a comment==1.0 is no pin\n"
        'Foo_Bar==1.2.3 ; python_version < "3.12" \\\n'
        "    --hash=sha256:00\n"
        "foo_bar==1.2.3\n"
        "zed==2.0\n"
    )
    assert sbom.pins(text) == [("Foo_Bar", "1.2.3"), ("zed", "2.0")]
    assert sbom.purl("Foo_Bar", "1.2.3") == "pkg:pypi/foo-bar@1.2.3"


def test_a_lock_that_pins_nothing_is_refused_and_no_file_is_written(tmp_path):
    empty = tmp_path / "empty.lock"
    empty.write_text("# nothing pinned\n", encoding="utf-8")
    done = _run(str(empty), str(tmp_path / "out" / "sbom.json"))
    assert done.returncode == 1 and "pins no package" in done.stderr
    assert not (tmp_path / "out").exists()


def test_a_missing_lock_and_a_wrong_call_are_refused_with_their_reason(tmp_path):
    missing = _run(str(tmp_path / "absent.lock"), str(tmp_path / "sbom.json"))
    assert missing.returncode == 2 and "absent.lock" in missing.stderr and not (tmp_path / "sbom.json").exists()
    wrong = _run(LOCK)
    assert wrong.returncode == 2 and "scripts/sbom <lock> <output>" in wrong.stderr


def test_the_build_time_is_now_when_the_build_does_not_set_it(tmp_path):
    _run(LOCK, str(tmp_path / "sbom.json"), epoch="")
    data = json.loads((tmp_path / "sbom.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", data["metadata"]["timestamp"])
