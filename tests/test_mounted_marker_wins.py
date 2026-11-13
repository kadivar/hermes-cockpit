import os

import pytest

from cockpitlib import worktree
from cockpitlib.errors import CockpitError


@pytest.fixture
def wt_root(tmp_path, monkeypatch):
    root = tmp_path / "wt"
    root.mkdir()
    monkeypatch.setattr(worktree, "wt", lambda: str(root))
    return root


def test_a_mounted_ticket_uses_the_shared_checkout_even_beside_a_side_folder(wt_root, tmp_path):
    shared = tmp_path / "shared-repo"
    shared.mkdir()
    (shared / ".git").mkdir()   # with no pack at hand a marker counts only when it names a checkout
    (wt_root / "T-1").mkdir()
    (wt_root / "T-1" / "repo").mkdir()
    (wt_root / "T-1" / "repo.mounted").write_text(str(shared) + "\n", encoding="utf-8")
    assert worktree._checkout("T-1", "repo") == str(shared)


def test_a_ticket_without_a_marker_keeps_its_own_worktree(wt_root):
    (wt_root / "T-2" / "repo").mkdir(parents=True)
    assert worktree._checkout("T-2", "repo") == str(wt_root / "T-2" / "repo")


def test_a_marker_whose_checkout_is_gone_falls_back_to_the_side_folder(wt_root, tmp_path):
    (wt_root / "T-3" / "repo").mkdir(parents=True)
    (wt_root / "T-3" / "repo.mounted").write_text(str(tmp_path / "missing") + "\n", encoding="utf-8")
    assert worktree._checkout("T-3", "repo") == str(wt_root / "T-3" / "repo")


def test_no_checkout_at_all_is_an_error(wt_root):
    with pytest.raises(CockpitError):
        worktree._checkout("T-4", "repo")
