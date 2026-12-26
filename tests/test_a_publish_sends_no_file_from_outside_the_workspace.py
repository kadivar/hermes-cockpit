# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An intent's record is a file a lane can write: what it names is looked at again before anything of it leaves."""

import os

import pytest

from cockpitlib import outbox, paths, publish
from cockpitlib.errors import CockpitError


@pytest.mark.parametrize("field, value", [("body_file", "../elsewhere/secret"), ("body_file", "link")])
def test_a_file_outside_the_workspace_is_not_published(two_packs, tmp_path, field, value):
    secret = tmp_path / "elsewhere" / "secret"
    secret.parent.mkdir()
    secret.write_text("theirs\n")
    with paths.use_pack("acme"):
        work = paths.workspace()
        os.symlink(secret, os.path.join(work, "link"))
        value = value if value == "link" else os.path.relpath(secret, work)
        intent = {"id": "i1", "ticket": "ABC-1", "type": "open-pr", "payload": {field: value}}
        assert outbox.strayed_files(intent) == [value]
        with pytest.raises(CockpitError, match="nothing outside it is published"):
            publish._refuse(intent, None, False)


def test_a_file_in_the_workspace_is_not_strayed(two_packs):
    with paths.use_pack("acme"):
        with open(os.path.join(paths.workspace(), "body.md"), "w", encoding="utf-8") as handle:
            handle.write("x\n")
        intent = {"id": "i1", "ticket": "ABC-1", "payload": {"body_file": "body.md", "body": "text"}}
        assert outbox.strayed_files(intent) == []


def test_a_draft_swapped_for_a_link_after_the_check_is_not_read(two_packs, tmp_path):
    with paths.use_pack("acme"):
        outside = tmp_path / "theirs.txt"
        outside.write_text("of-another-pack\n")
        os.makedirs(os.path.join(paths.workspace(), "drafts"))
        os.symlink(outside, os.path.join(paths.workspace(), "drafts", "body.md"))
        with pytest.raises(CockpitError, match="leads outside the workspace"):
            publish._text({"body_file": "drafts/body.md"})
