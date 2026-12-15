"""Mission 023 — creator learning is reviewable, correctable and resettable."""
from __future__ import annotations

import os
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import learning  # noqa: E402

needs_db = pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                              reason="needs the isolated database")


class _Req:
    def __init__(self, user_id):
        self.user_id = user_id


@pytest.fixture(autouse=True)
def _auth(monkeypatch):
    monkeypatch.setattr(learning, "current_user", lambda request: {"id": request.user_id})


def _seed():
    from app import db

    user_id, channel_id, idea_id = (str(uuid.uuid4()) for _ in range(3))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user_id,))
            cur.execute("INSERT INTO creator_profiles (user_id, display_name) "
                        "VALUES (%s,'Alice')", (user_id,))
            cur.execute(
                "INSERT INTO creator_channels (id, profile_id, platform, channel_ref, "
                "display_name, verified_ownership) "
                "SELECT %s, id, 'youtube', '@a', 'Alice', true FROM creator_profiles "
                "WHERE user_id = %s", (channel_id, user_id))
            cur.execute(
                "INSERT INTO video_ideas (id,fingerprint,title,angle,audience,why_now,"
                "hook,promise,status,current_version,owner_id,channel_id) "
                "VALUES (%s,%s,'T','a','dev','why','h','p','approved',1,%s,%s)",
                (idea_id, "fp-" + idea_id[:8], user_id, channel_id))
            conn.commit()
    return user_id, channel_id, idea_id


def _cleanup(user_id, channel_id, idea_id):
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM creative_signals WHERE user_id = %s", (user_id,))
            cur.execute("DELETE FROM video_ideas WHERE id = %s", (idea_id,))
            cur.execute("DELETE FROM creator_channels WHERE id = %s", (channel_id,))
            cur.execute("DELETE FROM creator_profiles WHERE user_id = %s", (user_id,))
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()


@needs_db
def test_a_production_choice_is_recorded_and_reviewable():
    user_id, channel_id, idea_id = _seed()
    try:
        learning.learn(_Req(user_id), {"idea_id": idea_id, "signal": "opening_chosen"})
        out = learning.review(_Req(user_id), channel_id)
        assert out["counts"].get("opening_chosen") == 1
        assert out["signals"][0]["signal"] == "opening_chosen"
    finally:
        _cleanup(user_id, channel_id, idea_id)


@needs_db
def test_learning_can_be_corrected_and_reset():
    user_id, channel_id, idea_id = _seed()
    try:
        learning.learn(_Req(user_id), {"idea_id": idea_id, "signal": "moment_useful"})
        review = learning.review(_Req(user_id), channel_id)
        signal_id = review["signals"][0]["id"]
        learning.forget(_Req(user_id), signal_id)
        assert learning.review(_Req(user_id), channel_id)["signals"] == []
        out = learning.reset(_Req(user_id))
        assert out["preferences"]["history"] == []
    finally:
        _cleanup(user_id, channel_id, idea_id)


@needs_db
def test_an_unknown_production_signal_is_refused():
    user_id, channel_id, idea_id = _seed()
    try:
        from fastapi import HTTPException

        with pytest.raises(HTTPException):
            learning.learn(_Req(user_id), {"idea_id": idea_id, "signal": "vibes"})
    finally:
        _cleanup(user_id, channel_id, idea_id)