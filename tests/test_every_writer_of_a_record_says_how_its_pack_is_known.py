# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A new kind of record says whether it is stamped with its pack or gets it from where it is: every function of the
kernel and the dashboard that writes a JSON record has a row in record_table.WRITERS, and every row has its writer."""

import ast
import pathlib

import pytest

from cockpitlib import record_table

pytestmark = pytest.mark.structure

ROOT = pathlib.Path(__file__).resolve().parent.parent
WRITES = {"dump_json", "write_json", "_write_json"}


def _writers() -> set:
    found = set()
    for path in [*(ROOT / "kernel" / "cockpitlib").rglob("*.py"), *(ROOT / "dashboard" / "cockpit").rglob("*.py")]:
        if path.name == "store.py":
            continue
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            names = {
                node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                for node in ast.walk(function)
                if isinstance(node, ast.Call)
            }
            if names & WRITES:
                found.add(f"{path.stem}.{function.name}")
    return found


def test_every_writer_has_a_row_and_every_row_a_writer():
    writers, rows = _writers(), set(record_table.WRITERS)
    assert sorted(writers - rows) == [], "name each in record_table.WRITERS"
    assert sorted(rows - writers) == [], "rows of record_table.WRITERS that write nothing now"


def test_a_row_names_a_stamped_type_or_how_the_pack_is_known():
    ways = {record_table.FOLDER, record_table.BOARD, record_table.INSTALL}
    assert {row for row in record_table.WRITERS.values() if row not in ways} <= set(record_table.STAMPED)
