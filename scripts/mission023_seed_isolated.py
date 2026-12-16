#!/usr/bin/env python3
"""Mission 023 — seed the isolated acceptance creator with one real project.

Only the isolated database is touched. The creator signs in through the
development provider first (the audit script does that); this seeds the channel,
the selected idea, its approved Workshop demonstration and nothing else. The
recording is uploaded through the real API afterwards, so the audit exercises
the real upload path rather than a fixture.

    DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:22379/clipdesk_iso_m023 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission023_seed_isolated.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs/mission-023/demos/meeting_multiplier.html"

CONCEPT = {
    "premise": "A send button that schedules a meeting instead of sending email, "
               "and every meeting schedules another.",
    "demonstration": "Press SEND EMAIL on screen; the calendar fills with meetings "
                     "about meetings until it is a wall.",
    "visible_result": "A calendar grid full of meeting cards and a counter of how "
                      "many meetings one email created.",
}

SCRIPT = {
    "estimated_minutes": 1,
    "production_effort": "low",
    "recording_prep": ["Open the demonstration full screen.",
                       "Press SEND EMAIL six times, slowly, and let each wave land."],
    "demo_requirements": ["One browser window. No camera, no face, no gear."],
    "broll_requirements": [],
    "narrative": [
        {"beat": "The send", "role": "hook", "duration_seconds": 6,
         "narration": "I wrote a button that sends email.",
         "visual": "The email card and the empty calendar."},
        {"beat": "The first reply", "role": "development", "duration_seconds": 8,
         "narration": "It does not send email. It schedules a meeting.",
         "visual": "One meeting card lands on Tuesday."},
        {"beat": "The multiplication", "role": "development", "duration_seconds": 10,
         "narration": "Then every meeting schedules another.",
         "visual": "The calendar fills with meeting cards."},
        {"beat": "The reveal", "role": "payoff", "duration_seconds": 6,
         "narration": "One email. Fifty-eight meetings. None of them needed.",
         "visual": "The full calendar and the counter."},
    ],
}


def main() -> int:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required (the isolated database)")
    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(
            "SELECT id FROM users WHERE role = 'creator' ORDER BY created_at LIMIT 1"
        ).fetchone()
        if not row:
            raise SystemExit("no creator user; sign in through the dev provider first")
        user_id = str(row[0])

        profile = conn.execute(
            "SELECT id FROM creator_profiles WHERE user_id = %s", (user_id,)).fetchone()
        profile_id = str(profile[0]) if profile else str(uuid.uuid4())
        if not profile:
            conn.execute(
                "INSERT INTO creator_profiles (id, user_id, display_name, interests) "
                "VALUES (%s, %s, %s, %s)",
                (profile_id, user_id, "Alice", ["software inventions", "creative coding"]))
        channel = conn.execute(
            "SELECT id FROM creator_channels WHERE profile_id = %s", (profile_id,)).fetchone()
        channel_id = str(channel[0]) if channel else str(uuid.uuid4())
        if not channel:
            conn.execute(
                "INSERT INTO creator_channels (id, profile_id, platform, channel_ref, "
                "display_name, verified_ownership) VALUES (%s,%s,'youtube','@alice','Alice',true)",
                (channel_id, profile_id))

        fingerprint = "mission023-meeting-multiplier"
        idea = conn.execute(
            "SELECT id FROM video_ideas WHERE fingerprint = %s", (fingerprint,)).fetchone()
        idea_id = str(idea[0]) if idea else str(uuid.uuid4())
        if not idea:
            conn.execute(
                "INSERT INTO video_ideas (id, fingerprint, title, angle, audience, "
                "why_now, hook, promise, platform, duration_seconds, language, "
                "production_effort, thumbnail_concept, concept, script, editorial, "
                "status, script_state, opportunity_type, owner_id, channel_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'approved',"
                "'ready','build_ridiculous',%s,%s)",
                (idea_id, fingerprint, "The Email That Became a Meeting",
                 "A button that turns one email into a calendar of meetings.",
                 "Anyone who has ever been trapped in a meeting about a meeting.",
                 "Meetings about meetings are a universal joke, and the multiplication "
                 "is visible on screen.",
                 "I wrote a button that sends email. It does not send email.",
                 "One email becomes a calendar full of meetings about meetings.",
                 "youtube_long", 45, "en", "low",
                 "A lime SEND button above a calendar filling with meeting cards.",
                 json.dumps(CONCEPT), json.dumps(SCRIPT),
                 json.dumps({"score": 88, "verdict": "INVENTED"}),
                 user_id, channel_id))

        html = DEMO.read_text(encoding="utf-8")
        sys.path.insert(0, str(ROOT / "api"))
        from app import workshop as workshop_module
        contract = json.dumps(workshop_module.outcome_contract(CONCEPT))
        existing = conn.execute(
            "SELECT id FROM workshop_versions WHERE idea_id = %s AND approved = true",
            (idea_id,)).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO workshop_versions (id, idea_id, user_id, html, instruction, "
                "kind, preview_token, approved, outcome_contract) "
                "VALUES (%s,%s,%s,%s,NULL,'generate',%s,true,%s)",
                (str(uuid.uuid4()), idea_id, user_id, html, uuid.uuid4().hex, contract))
        else:
            conn.execute(
                "UPDATE workshop_versions SET outcome_contract = %s WHERE id = %s",
                (contract, str(existing[0])))
    print(json.dumps({"user_id": user_id, "channel_id": channel_id,
                      "idea_id": idea_id, "demo": str(DEMO.relative_to(ROOT))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())