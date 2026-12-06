"""Packaging a saved script is idempotent across a restart or a busy device.

The fill is a durable job: a retry after an API restart must return the job
already queued (never stack a second model call), and a script whose fields are
already filled must be a no-op.
"""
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

from app import ideas  # noqa: E402


@pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                    reason="needs the isolated database")
def test_packaging_is_idempotent_across_a_restart():
    from app import db, intelligence

    idea_id, topic_id, user_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user_id,))
            cur.execute("INSERT INTO topics (id,slug,name,channel_id) "
                        "VALUES (%s,%s,'T',NULL)", (topic_id, "t-" + topic_id[:8]))
            cur.execute(
                "INSERT INTO video_ideas (id,fingerprint,title,angle,audience,why_now,"
                "hook,promise,status,current_version,script,topic_id,owner_id) "
                "VALUES (%s,'fp','T','a','dev','why','h','p','candidate',2,%s,%s,%s)",
                (idea_id, json.dumps({"hook": "h", "narrative": [],
                                      "package_pending": ["thumbnail_concept"]}),
                 topic_id, user_id))
            conn.commit()
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                first = ideas.enqueue_package_job(cur, idea_id, user_id)
                second = ideas.enqueue_package_job(cur, idea_id, user_id)
                conn.commit()
        assert first == second, "a restart returns the job already queued"

        # Already packaged: the job is a no-op and never calls the model.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE video_ideas SET script = script || "
                            "'{\"package_pending\": []}'::jsonb WHERE id = %s", (idea_id,))
                conn.commit()
        called = []
        original = intelligence._apply_package_fill
        intelligence._apply_package_fill = (
            lambda *a, **k: called.append(1) or {"state": "ready", "error": None})
        try:
            out = ideas.execute_package_job(
                "job-1", {"idea_id": idea_id, "user_id": user_id})
        finally:
            intelligence._apply_package_fill = original
        assert out == {"state": "ready", "error": None} and called == []
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM jobs WHERE payload->>'idea_id' = %s", (idea_id,))
                cur.execute("DELETE FROM video_ideas WHERE id = %s", (idea_id,))
                cur.execute("DELETE FROM topics WHERE id = %s", (topic_id,))
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
                conn.commit()
