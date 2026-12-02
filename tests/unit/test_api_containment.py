"""API-side containment for chunked uploads and idea visibility."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from fastapi import HTTPException  # noqa: E402

from app import clips, ideas  # noqa: E402


def test_upload_dir_refuses_a_traversal_or_non_token_id(tmp_path, monkeypatch):
    monkeypatch.setattr(clips.settings, "upload_tmp_dir", str(tmp_path))
    for bad in ("../../etc", "abc", "0" * 31, "g" * 32):
        with pytest.raises(HTTPException) as exc:
            clips._upload_dir(bad)
        assert exc.value.status_code == 404
    ok = clips._upload_dir("a" * 32)
    assert ok == (tmp_path / ("a" * 32)).resolve()
    assert ok.is_relative_to(tmp_path.resolve())


def test_ownerless_ideas_are_admin_only_and_assignees_can_open_their_work():
    ownerless = {"owner_id": None, "assignee_id": None}
    assert ideas._can_view({"id": "u1", "role": "creator"}, ownerless) is False
    assert ideas._can_view({"id": "staff", "role": "admin"}, ownerless) is True

    assigned = {"owner_id": "u2", "assignee_id": "u1"}
    assert ideas._can_view({"id": "u1", "role": "creator"}, assigned) is True
    assert ideas._can_view({"id": "u3", "role": "creator"}, assigned) is False
