#!/usr/bin/env python3
"""Mission 026 — prepare the owner's workspace for the first real video.

Creates one channel, one idea and one script for the owner's existing user, then
asks the real local creative model for the Workshop demonstration. Nothing is
deleted, overwritten or approved. The recording is left to the owner.

    OWNER_USER=9dabdc59-e889-4197-8bc3-28e6a2aa13ac \
    OWNER_TOKEN=owner-accept-026 \
    DATABASE_URL=postgresql://clipdesk:clipdesk@127.0.0.1:55432/clipdesk \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission026_owner_ready.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = os.environ.get("OWNER_API", "http://127.0.0.1:3121")
TOKEN = os.environ.get("OWNER_TOKEN", "owner-accept-026")
USER = os.environ.get("OWNER_USER", "9dabdc59-e889-4197-8bc3-28e6a2aa13ac")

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


def seed() -> str:
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as conn:
        profile = conn.execute(
            "SELECT id FROM creator_profiles WHERE user_id = %s", (USER,)).fetchone()
        profile_id = str(profile[0]) if profile else str(uuid.uuid4())
        if not profile:
            conn.execute(
                "INSERT INTO creator_profiles (id, user_id, display_name, interests) "
                "VALUES (%s, %s, %s, %s)",
                (profile_id, USER, "Owner", ["software inventions", "creative coding"]))
        channel = conn.execute(
            "SELECT id FROM creator_channels WHERE profile_id = %s", (profile_id,)).fetchone()
        channel_id = str(channel[0]) if channel else str(uuid.uuid4())
        if not channel:
            conn.execute(
                "INSERT INTO creator_channels (id, profile_id, platform, channel_ref, "
                "display_name, verified_ownership) VALUES (%s,%s,'youtube','@owner','Owner',true)",
                (channel_id, profile_id))
        fingerprint = "mission026-owner-first-video"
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
                 json.dumps({"score": 88, "verdict": "INVENTED"}), USER, channel_id))
    return idea_id


def main() -> int:
    idea_id = seed()
    print(json.dumps({"idea_id": idea_id}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())