#!/usr/bin/env python3
"""Seed one authorized test creator's isolated database for the UX audit.

Mission 022.1. The isolated acceptance stack (``scripts/accept_isolated.sh``)
runs with DEV_AUTH_ENABLED, so the sign-in page offers test creators. This seeds
one of them with the selected Mission 022.1 concept — a real channel, a real
idea, a real script and an approved Workshop demonstration — so the Today, Brain
and Workshop surfaces can be inspected in a populated state.

    DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:21379/clipdesk_iso_m0221 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_1_seed_isolated.py

Nothing here touches the owner's database; it only writes to the isolated one.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs/mission-022/evidence/packages/meeting_multiplier.html"

CONCEPT = {
    "premise": "A fake “Send email” button that schedules a meeting, and every "
               "meeting schedules another meeting.",
    "demonstration": "Press SEND EMAIL; a calendar invite appears, then each "
                     "attendee spawns a follow-up meeting until the calendar is full.",
    "visible_result": "A calendar grid full of nested meeting cards and a counter "
                      "of how many meetings one email created.",
}

SCRIPT = {
    "estimated_minutes": 1,
    "production_effort": "low",
    "recording_prep": ["Open the demonstration full screen.",
                       "Press SEND three times to confirm the counter climbs."],
    "demo_requirements": ["One browser window, no other gear."],
    "broll_requirements": [],
    "narrative": [{
        "beat": "The multiplication",
        "role": "payoff",
        "duration_seconds": 20,
        "narration": "One email. That is all it took.",
        "visual": "The calendar fills with meetings about meetings.",
    }],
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
            raise SystemExit("no creator user; sign in once through the dev sign-in first")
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

        fingerprint = "mission022-1-meeting-multiplier"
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
                 "youtube_long", 60, "en", "low",
                 "A lime SEND button above a counter and a grid of meeting cards.",
                 json.dumps(CONCEPT), json.dumps(SCRIPT),
                 json.dumps({"score": 82, "verdict": "INVENTED"}),
                 user_id, channel_id))
        html = DEMO.read_text(encoding="utf-8")
        token = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO workshop_versions (id, idea_id, user_id, html, instruction, "
            "kind, preview_token, approved) VALUES (%s,%s,%s,%s,NULL,'generate',%s,true) "
            "ON CONFLICT DO NOTHING",
            (str(uuid.uuid4()), idea_id, user_id, html, token))
    print(json.dumps({"user_id": user_id, "channel_id": channel_id,
                      "idea_id": idea_id, "demo": str(DEMO.relative_to(ROOT))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
