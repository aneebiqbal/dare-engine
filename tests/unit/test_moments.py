"""Mission 023 — moments and openings are real source ranges, not cards."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import moments  # noqa: E402

needs_db = pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                              reason="needs the isolated database")


class _Req:
    def __init__(self, user):
        self.user_id = user["id"]


@pytest.fixture(autouse=True)
def _auth(monkeypatch):
    monkeypatch.setattr(moments, "current_user", lambda request: {"id": request.user_id})


def _seed():
    from app import db

    user_id, idea_id, recording_id = (str(uuid.uuid4()) for _ in range(3))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user_id,))
            cur.execute(
                "INSERT INTO video_ideas (id,fingerprint,title,angle,audience,why_now,"
                "hook,promise,status,current_version,owner_id) "
                "VALUES (%s,%s,'T','a','dev','why','h','p','approved',1,%s)",
                (idea_id, "fp-" + idea_id[:8], user_id))
            cur.execute(
                "INSERT INTO studio_recordings (id, user_id, filename, storage_key, "
                "duration_seconds, width, height) VALUES (%s,%s,'take.mp4','recordings/x.mp4',20,1280,720)",
                (recording_id, user_id))
            cur.execute("INSERT INTO idea_recordings (idea_id, recording_id, user_id, kind) "
                        "VALUES (%s,%s,%s,'capture')", (idea_id, recording_id, user_id))
            for start, end, score in ((2.0, 5.0, 0.9), (8.0, 11.0, 0.7), (14.0, 18.0, 0.5)):
                cur.execute(
                    "INSERT INTO studio_candidates (recording_id, start_seconds, end_seconds, "
                    "score, reasons) VALUES (%s,%s,%s,%s,%s)",
                    (recording_id, start, end, score, json.dumps(["a real reason"])))
            conn.commit()
    return user_id, idea_id, recording_id


def _cleanup(user_id, idea_id, recording_id):
    from app import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM idea_openings WHERE idea_id = %s", (idea_id,))
            cur.execute("DELETE FROM studio_candidates WHERE recording_id = %s", (recording_id,))
            cur.execute("DELETE FROM idea_recordings WHERE idea_id = %s", (idea_id,))
            cur.execute("DELETE FROM studio_recordings WHERE id = %s", (recording_id,))
            cur.execute("DELETE FROM video_ideas WHERE id = %s", (idea_id,))
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()


@needs_db
def test_moments_are_the_detectors_real_windows():
    user_id, idea_id, recording_id = _seed()
    try:
        out = moments.moments(recording_id, _Req({"id": user_id}))
        assert len(out["moments"]) == 3
        assert [m["start"] for m in out["moments"]] == [2.0, 8.0, 14.0]
        assert out["moments"][0]["reasons"] == ["a real reason"]
        assert out["moments"][0]["frame_url"].endswith("/frame")
    finally:
        _cleanup(user_id, idea_id, recording_id)


@needs_db
def test_a_decision_is_persisted_and_reported():
    user_id, idea_id, recording_id = _seed()
    try:
        candidate = moments.moments(recording_id, _Req({"id": user_id}))["moments"][0]["id"]
        out = moments.decide(candidate, _Req({"id": user_id}),
                             {"decision": "important", "note": "the payoff"})
        assert out["decision"] == "important"
        again = moments.moments(recording_id, _Req({"id": user_id}))["moments"][0]
        assert again["decision"] == "important" and again["note"] == "the payoff"
        with pytest.raises(Exception):
            moments.decide(candidate, _Req({"id": user_id}), {"decision": "maybe"})
    finally:
        _cleanup(user_id, idea_id, recording_id)


@needs_db
def test_openings_are_real_ranges_and_choosing_is_exclusive():
    user_id, idea_id, recording_id = _seed()
    try:
        req = _Req({"id": user_id})
        out = moments.propose_openings(idea_id, req)
        assert 1 <= len(out["items"]) <= 3
        for item in out["items"]:
            assert 0 <= item["start"] < item["end"] <= 20
        first, second = out["items"][0]["id"], out["items"][-1]["id"]
        moments.choose_opening(first, req)
        moments.choose_opening(second, req)
        chosen = [o for o in moments.list_openings(idea_id, req)["items"] if o["chosen"]]
        assert len(chosen) == 1 and chosen[0]["id"] == second
    finally:
        _cleanup(user_id, idea_id, recording_id)


@needs_db
def test_another_creators_recording_is_not_visible():
    user_id, idea_id, recording_id = _seed()
    try:
        with pytest.raises(Exception):
            moments.moments(recording_id, _Req({"id": str(uuid.uuid4())}))
    finally:
        _cleanup(user_id, idea_id, recording_id)