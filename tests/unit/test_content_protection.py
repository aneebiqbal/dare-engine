"""Creator content protection: archive is owner-only, audited, and lossless.

The 2026-12-07 incident archived 18 completed scripts with direct SQL and no
audit row. The product path already goes through `patch_idea`; these tests pin
that it stays authorised, audited and version-preserving.
"""
from __future__ import annotations

import json
import pathlib
import sys
import uuid

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import db, ideas  # noqa: E402

SCRIPT = {
    "title": "T",
    "why_now": "why",
    "audience": "developers",
    "angle": "a",
    "hook": "A hook",
    "alternative_hooks": ["A hook"],
    "narrative": [
        {"beat": f"beat {i}", "visual": "v", "duration_seconds": 30,
         "narration": "\n".join([" ".join(["word"] * 20)] * 2)}
        for i in range(4)
    ],
    "payoff": "p",
    "shot_list": ["a", "b"],
    "thumbnail_concept": "t",
    "alternative_titles": ["a", "b"],
    "estimated_minutes": 2,
    "production_effort": "medium",
    "used_fact_ids": [],
}


def _setup():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (role) VALUES ('creator') RETURNING id")
            owner_id = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO video_ideas (fingerprint, title, angle, audience, "
                "why_now, hook, promise, status, current_version, script, "
                "owner_id, qualification) VALUES "
                "(%s,'T','a','developers','why','h','p','approved',1,%s::jsonb,"
                "%s,%s::jsonb) RETURNING id",
                (f"test-archive-{uuid.uuid4().hex[:8]}", json.dumps(SCRIPT),
                 owner_id, json.dumps({"origin": "test"})),
            )
            idea_id = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO video_idea_versions (idea_id, version, script, claims, "
                "edit_note, edited_by) VALUES (%s, 1, %s, '[]'::jsonb, 'seed', %s)",
                (idea_id, json.dumps(SCRIPT), owner_id),
            )
    return owner_id, idea_id


def _teardown(owner_id, idea_id):
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM audit_log WHERE target_id = %s", (idea_id,))
            cur.execute("DELETE FROM video_idea_versions WHERE idea_id = %s",
                        (idea_id,))
            cur.execute("DELETE FROM video_ideas WHERE id = %s", (idea_id,))
            cur.execute("DELETE FROM users WHERE id = %s", (owner_id,))


def test_archive_requires_the_owner_and_is_audited(monkeypatch):
    monkeypatch.setattr(ideas, "_invalidate_dashboard", lambda *a, **k: None)
    owner_id, idea_id = _setup()
    try:
        monkeypatch.setattr(ideas, "current_user",
                            lambda req: {"id": owner_id, "role": "creator"})
        out = ideas.patch_idea(idea_id, None, {"status": "archived"})
        assert out["status"] == "archived"
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT action, meta FROM audit_log WHERE target_id = %s "
                    "ORDER BY created_at DESC LIMIT 1", (idea_id,))
                action, meta = cur.fetchone()
                assert action == "idea.update"
                assert "status" in meta["fields"]
                # The script and its version are preserved, not deleted.
                cur.execute("SELECT script FROM video_ideas WHERE id = %s",
                            (idea_id,))
                assert cur.fetchone()[0]["hook"] == "A hook"
                cur.execute("SELECT count(*) FROM video_idea_versions "
                            "WHERE idea_id = %s", (idea_id,))
                assert cur.fetchone()[0] >= 1
        # A stranger cannot archive someone else's script.
        monkeypatch.setattr(ideas, "current_user",
                            lambda req: {"id": str(uuid.uuid4()),
                                         "role": "creator"})
        with pytest.raises(HTTPException) as exc:
            ideas.patch_idea(idea_id, None, {"status": "idea"})
        assert exc.value.status_code == 404
    finally:
        _teardown(owner_id, idea_id)


def test_a_regeneration_invalidates_the_prior_approval(monkeypatch):
    """A new script version clears the old approval binding."""
    monkeypatch.setattr(ideas, "_invalidate_dashboard", lambda *a, **k: None)
    owner_id, idea_id = _setup()
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas SET approved_version = 1, "
                    "approval_fingerprint = %s WHERE id = %s",
                    (ideas.script_fingerprint(SCRIPT), idea_id))
        monkeypatch.setattr(ideas, "current_user",
                            lambda req: {"id": owner_id, "role": "creator"})
        out = ideas.patch_idea(idea_id, None, {"script": {**SCRIPT, "hook": "New"}})
        assert out["approval_fingerprint"] is None
        assert out["approved_version"] is None
        assert out["script"]["hook"] == "New"
    finally:
        _teardown(owner_id, idea_id)
