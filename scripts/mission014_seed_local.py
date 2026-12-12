#!/usr/bin/env python3
"""Seed a local Mission 014 certification database with the owner's real ideas.

Reads the compact production export captured by the authorized browser session
(`docs/mission-014/evidence/owner-ideas.json`) and inserts the ideas into a local
development database. Nothing here touches production; the export is read-only
and the target database is local.

    DATABASE_URL='postgresql://mac@127.0.0.1:5432/clipdesk_m014' \
    /Users/mac/Desktop/products/clipdesk/.venv/bin/python scripts/mission014_seed_local.py
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXPORT = ROOT / "docs" / "mission-014" / "evidence" / "owner-ideas.json"

USER_ID = "00000000-0000-4000-8000-000000000001"
PROFILE_ID = "00000000-0000-4000-8000-000000000002"
CHANNEL_ID = "00000000-0000-4000-8000-000000000003"

# The owner's real recording preferences, read from production.
PERSONA = {
    "channel_name": "Breakthrough Pulse",
    "niche": "Entertaining technology experiments",
    "language": "English",
    "recording": {
        "mode": "standard",
        "comfortable_speaking_seconds": 20,
        "camera_confidence": "medium",
        "face_camera": "optional",
        "voiceover_comfort": "medium",
        "screen_record_comfort": "high",
        "improvisation_comfort": "low",
        "available_recording_minutes": 30,
        "equipment": [],
        "editing_experience": "some",
        "language": "en",
        "speaking_style": "conversational",
        "preferred_video_length": "30-60s",
        "max_preparation_minutes": 20,
    },
}


def main() -> int:
    import os
    dsn = os.environ.get("DATABASE_URL", "postgresql://mac@127.0.0.1:5432/clipdesk_m014")
    ideas = json.loads(EXPORT.read_text(encoding="utf-8"))
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (id, google_subject, email, display_name, role) "
                "VALUES (%s,%s,%s,%s,'admin') ON CONFLICT (id) DO NOTHING",
                (USER_ID, "dev:owner", "owner@example.com", "Aneeb"))
            cur.execute(
                "INSERT INTO creator_profiles (id, user_id, display_name, language) "
                "VALUES (%s,%s,%s,'en') ON CONFLICT (id) DO NOTHING",
                (PROFILE_ID, USER_ID, "Aneeb"))
            cur.execute(
                "INSERT INTO creator_channels (id, profile_id, platform, channel_ref, "
                "display_name, persona) VALUES (%s,%s,'youtube','@bPulseNetworks',%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                (CHANNEL_ID, PROFILE_ID, "Breakthrough Pulse", json.dumps(PERSONA)))
            for idea in ideas:
                narrative = idea.get("narrative") or []
                concept = idea.get("concept") or {}
                script = {
                    "hook": idea.get("hook") or "",
                    "payoff": idea.get("promise") or "",
                    "experiment_status": concept.get("experiment_status") or "PROPOSED_EXPERIMENT",
                    "narrative": narrative,
                    "shot_list": idea.get("shot_list") or [],
                    "demo_requirements": idea.get("demo_requirements") or [],
                    "recording_prep": idea.get("recording_prep") or [],
                    "thumbnail_concept": idea.get("thumbnail_concept") or "",
                    "estimated_minutes": idea.get("estimated_minutes"),
                    "production_effort": idea.get("production_effort") or "medium",
                }
                editorial = idea.get("editorial") or {}
                fingerprint = hashlib.sha256(
                    f"{idea['id']}:{idea['title']}".encode()).hexdigest()
                cur.execute(
                    "INSERT INTO video_ideas (id, fingerprint, title, angle, audience, why_now, "
                    "hook, promise, platform, duration_seconds, language, production_effort, "
                    "thumbnail_concept, alternative_titles, sources, editorial, rules_applied, "
                    "claims, script, status, current_version, owner_id, channel_id, concept, "
                    "checklist, script_state, production_status, approved_version) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'[]'::jsonb,%s,%s,'[]'::jsonb,"
                    "'[]'::jsonb,%s,'candidate',1,%s,%s,%s,%s,"
                    "CASE WHEN %s THEN 'ready' ELSE 'none' END,'idea',"
                    "CASE WHEN %s THEN 1 ELSE NULL END) "
                    "ON CONFLICT (id) DO UPDATE SET title = EXCLUDED.title, "
                    "concept = EXCLUDED.concept, script = EXCLUDED.script, "
                    "script_state = EXCLUDED.script_state, editorial = EXCLUDED.editorial",
                    (idea["id"], fingerprint, idea["title"], idea.get("angle") or "",
                     idea.get("audience") or "", idea.get("why_now") or "",
                     idea.get("hook") or "", idea.get("promise") or "", "youtube_long",
                     idea.get("duration_seconds"), idea.get("language") or "en",
                     idea.get("production_effort") or "medium",
                     idea.get("thumbnail_concept") or "", json.dumps(idea.get("sources") or []),
                     json.dumps(editorial), json.dumps(script), USER_ID, CHANNEL_ID,
                     json.dumps(concept), json.dumps(idea.get("checklist") or {}),
                     bool(narrative), bool(idea.get("approved"))))
        conn.commit()
    print(f"seeded {len(ideas)} real owner ideas into {dsn.split('/')[-1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
