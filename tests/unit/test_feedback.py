"""Mission 024 — feedback is a report, not a preference.

A report carries the project, the stage and the exact build. It is visible to
its owner, refuses an unknown code, and never changes the learning model.
"""
from __future__ import annotations

import asyncio
import io
import os
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import feedback  # noqa: E402

needs_db = pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                              reason="needs the isolated database")


class _Req:
    def __init__(self, user_id):
        self.user_id = user_id


@pytest.fixture(autouse=True)
def _auth(monkeypatch, tmp_path):
    monkeypatch.setattr(feedback, "current_user", lambda request: {"id": request.user_id})
    # The API container mounts /data; a unit test must not write there.
    from app import storage
    monkeypatch.setattr(storage.settings, "storage_local_dir", str(tmp_path))


def _seed():
    from app import db

    user_id, idea_id = str(uuid.uuid4()), str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user_id,))
            cur.execute("INSERT INTO creator_profiles (user_id, display_name) "
                        "VALUES (%s,'Alice')", (user_id,))
            cur.execute(
                "INSERT INTO video_ideas (id,fingerprint,title,angle,audience,why_now,"
                "hook,promise,status,current_version,owner_id) "
                "VALUES (%s,%s,'T','a','dev','why','h','p','approved',1,%s)",
                (idea_id, "fp-" + idea_id[:8], user_id))
            conn.commit()
    return user_id, idea_id


def _cleanup(user_id, idea_id):
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM creator_feedback WHERE user_id = %s", (user_id,))
            cur.execute("DELETE FROM video_ideas WHERE id = %s", (idea_id,))
            cur.execute("DELETE FROM creator_profiles WHERE user_id = %s", (user_id,))
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()


@needs_db
def test_a_report_is_stored_with_its_stage_and_build():
    user_id, idea_id = _seed()
    try:
        out = asyncio.run(feedback.create_feedback(
            _Req(user_id), code="boring", stage="today", idea_id=idea_id,
            note="the pick repeats", screenshot=None))
        assert out["code"] == "boring" and out["stage"] == "today"
        assert out["source_digest"]
        listed = feedback.list_feedback(_Req(user_id), idea_id)
        assert listed["items"][0]["label"] == "This idea is boring."
        assert listed["counts"]["boring"] == 1
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_an_unknown_code_is_refused():
    user_id, _ = _seed()
    try:
        from fastapi import HTTPException

        with pytest.raises(HTTPException):
            asyncio.run(feedback.create_feedback(
                _Req(user_id), code="vibes", stage="today", screenshot=None))
    finally:
        _cleanup(user_id, str(uuid.uuid4()))


@needs_db
def test_another_creators_idea_is_not_attachable():
    user_id, idea_id = _seed()
    try:
        from fastapi import HTTPException

        with pytest.raises(HTTPException):
            asyncio.run(feedback.create_feedback(
                _Req(str(uuid.uuid4())), code="broken", stage="editor",
                idea_id=idea_id, screenshot=None))
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_a_report_never_changes_the_learning_preferences():
    user_id, idea_id = _seed()
    try:
        from app import db

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT preferences FROM creator_profiles WHERE user_id = %s",
                            (user_id,))
                before = cur.fetchone()[0]
        asyncio.run(feedback.create_feedback(
            _Req(user_id), code="demo", stage="workshop", idea_id=idea_id,
            note="not interesting", screenshot=None))
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT preferences FROM creator_profiles WHERE user_id = %s",
                            (user_id,))
                after = cur.fetchone()[0]
        assert before == after
    finally:
        _cleanup(user_id, idea_id)


@needs_db
def test_an_authorised_screenshot_is_stored_and_served():
    from starlette.datastructures import UploadFile

    user_id, idea_id = _seed()
    try:
        png = (b"\x89PNG\r\n\x1a\n" + b"0" * 64)
        shot = UploadFile(filename="screen.png", file=io.BytesIO(png),
                          headers={"content-type": "image/png"})
        out = asyncio.run(feedback.create_feedback(
            _Req(user_id), code="confusing", stage="editor", idea_id=idea_id,
            note=None, screenshot=shot))
        assert out["screenshot"] is True
        response = feedback.feedback_screenshot(out["id"], _Req(user_id))
        assert response.media_type == "image/png"
    finally:
        _cleanup(user_id, idea_id)