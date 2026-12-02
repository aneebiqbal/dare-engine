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


class _ProjectCur:
    def __init__(self, existing=None, idea=None, inserted=None):
        self.existing = existing
        self.idea = idea
        self.inserted = inserted
        self.sql = ""

    def execute(self, sql, params=()):
        self.sql = sql

    def fetchone(self):
        if "FROM projects WHERE idea_id" in self.sql:
            return self.existing
        if "FROM video_ideas" in self.sql:
            return self.idea
        if "INSERT INTO projects" in self.sql:
            return self.inserted
        return None


def test_create_from_idea_is_idempotent_and_records_the_approved_version():
    from app import projects

    idea = ("My title", "chan", "youtube_long", 3, 4, "u1", "approved")
    cur = _ProjectCur(idea=idea, inserted=("proj-1",))
    pid, duplicate = projects.create_from_idea(
        cur, {"id": "u1", "role": "creator"}, "idea-1"
    )
    assert (pid, duplicate) == ("proj-1", False)
    assert "INSERT INTO projects" in cur.sql

    again = _ProjectCur(existing=("proj-0",))
    pid2, duplicate2 = projects.create_from_idea(
        again, {"id": "u1", "role": "creator"}, "idea-1"
    )
    assert (pid2, duplicate2) == ("proj-0", True), "a repeated click opens the same project"


def test_create_from_idea_refuses_unapproved_or_other_peoples_ideas():
    from app import projects

    other_owner = _ProjectCur(idea=("T", "c", "youtube_long", 1, 1, "u2", "approved"))
    with pytest.raises(ValueError):
        projects.create_from_idea(other_owner, {"id": "u1", "role": "creator"}, "i")
    unapproved = _ProjectCur(idea=("T", "c", "youtube_long", 1, 1, "u1", "candidate"))
    with pytest.raises(ValueError):
        projects.create_from_idea(unapproved, {"id": "u1", "role": "creator"}, "i")


class _RowSession:
    def __init__(self, row):
        self.row = row

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    def execute(self, sql, params):
        pass

    def fetchone(self):
        return self.row


def test_ready_to_publish_requires_a_real_owned_recording(monkeypatch):
    uuid = "00000000-0000-0000-0000-000000000000"
    monkeypatch.setattr(ideas.db, "session", lambda: _RowSession(("u1",)))
    assert ideas._recording_owned("u1", uuid) is True
    assert ideas._recording_owned("u2", uuid) is False, "another user's recording"
    assert ideas._recording_owned("u1", "not-a-uuid") is False
    assert ideas._recording_owned("u1", None) is False
    monkeypatch.setattr(ideas.db, "session", lambda: _RowSession(None))
    assert ideas._recording_owned("u1", uuid) is False, "missing recording"
