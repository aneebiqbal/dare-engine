#!/usr/bin/env python3
"""Mission 027 — curate the owner's Discover feed from existing creative work.

The daily research pipeline produced ten generic candidates, all gated for
fabricated evidence. Filling the feed with them would be exactly the quota
filling the owner complained about. Instead this surfaces four *existing*
creative experiments (already built and certified in Mission 023) as original
creative experiments, clearly labelled, next to the evidence-backed meeting
idea. No new concepts are invented.

    DATABASE_URL=postgresql://clipdesk:clipdesk@127.0.0.1:55432/clipdesk \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission027_curate_discover.py
"""
from __future__ import annotations

import json
import os
import pathlib
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEMOS = ROOT / "docs/mission-023/demos"

CONCEPTS = [
    {
        "key": "colour-outlier",
        "file": "colour_outlier.html",
        "title": "The Colour That Should Not Exist",
        "angle": "A visual challenge where one tile is a slightly different shade.",
        "premise": "Sixty-four tiles. One is a slightly different shade. Find it before the bar empties.",
        "demonstration": "Press START; click the odd tile; the difference shrinks each round.",
        "visible_result": "Five rounds cleared with the real time for each round.",
        "why": "A pure visual challenge with a genuine, measured payoff and no explanation needed.",
        "format": "visual challenge",
    },
    {
        "key": "polite-search",
        "file": "search_bar.html",
        "title": "The Polite Search Bar",
        "angle": "A search bar that refuses rude requests and answers polite ones.",
        "premise": "A search bar with standards: it refuses a rude query and answers a polite one.",
        "demonstration": "Type a rude query, then a polite one; the judgment log fills and an invite appears.",
        "visible_result": "A judgment log of four exchanges and a meeting invite.",
        "why": "Relatable interface comedy with an escalating, visible payoff.",
        "format": "interactive comedy",
    },
    {
        "key": "run-on-surgeon",
        "file": "surgeon.html",
        "title": "The Run-On Sentence Surgeon",
        "angle": "A scanner that cuts one run-on sentence into readable sentences.",
        "premise": "One 63-word run-on sentence with no punctuation.",
        "demonstration": "Press OPERATE; the scanner finds the clause boundaries and splits it.",
        "visible_result": "Ten readable sentences with the real word counts.",
        "why": "A satisfying transformation that is visibly computed, not asserted.",
        "format": "satisfying transformation",
    },
    {
        "key": "tab-hunt",
        "file": "tabs.html",
        "title": "How Many Tabs Can You Search?",
        "angle": "A reaction challenge across a growing number of tabs.",
        "premise": "One tab is starred. Find it as the number of tabs grows from four to twelve.",
        "demonstration": "Press START SEARCH; click the starred tab; the time is measured each round.",
        "visible_result": "Five rounds with the real reaction time for each.",
        "why": "A real, personal measurement that gets harder in front of the viewer.",
        "format": "visual challenge",
    },
]


def main() -> int:
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as conn:
        user = conn.execute("SELECT id FROM users ORDER BY created_at LIMIT 1").fetchone()[0]
        channel = conn.execute(
            "SELECT id FROM creator_channels WHERE profile_id IN "
            "(SELECT id FROM creator_profiles WHERE user_id=%s) LIMIT 1", (user,)).fetchone()[0]
        made = []
        for c in CONCEPTS:
            existing = conn.execute(
                "SELECT id FROM video_ideas WHERE fingerprint=%s", (f"m027-{c['key']}",)).fetchone()
            idea_id = str(existing[0]) if existing else str(uuid.uuid4())
            concept = {
                "premise": c["premise"],
                "demonstration": c["demonstration"],
                "visible_result": c["visible_result"],
                "experiment_status": "CREATIVE_EXPERIMENT",
            }
            script = {
                "estimated_minutes": 1,
                "production_effort": "low",
                "recording_prep": ["Open the demonstration full screen."],
                "demo_requirements": ["One browser window. No camera needed."],
                "broll_requirements": [],
                "narrative": [{
                    "beat": "The demonstration",
                    "role": "payoff",
                    "duration_seconds": 20,
                    "narration": c["why"],
                    "visual": c["visible_result"],
                }],
            }
            if not existing:
                conn.execute(
                    "INSERT INTO video_ideas (id, fingerprint, title, angle, audience, "
                    "why_now, hook, promise, platform, duration_seconds, language, "
                    "production_effort, thumbnail_concept, concept, script, editorial, "
                    "status, script_state, opportunity_type, owner_id, channel_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'youtube_long',45,'en','low',%s,"
                    "%s,%s,%s,'approved','ready','creative_experiment',%s,%s)",
                    (idea_id, f"m027-{c['key']}", c["title"], c["angle"],
                     "Anyone who has used a web app.",
                     c["why"], c["premise"], c["visible_result"],
                     "A clear screen demonstration with a visible result.",
                     json.dumps(concept), json.dumps(script),
                     json.dumps({"score": 80, "verdict": "INVENTED"}), user, channel))
            html = (DEMOS / c["file"]).read_text(encoding="utf-8")
            has = conn.execute(
                "SELECT 1 FROM workshop_versions WHERE idea_id=%s", (idea_id,)).fetchone()
            if not has:
                conn.execute(
                    "INSERT INTO workshop_versions (id, idea_id, user_id, html, instruction, "
                    "kind, preview_token, approved) VALUES (%s,%s,%s,%s,NULL,'generate',%s,false)",
                    (str(uuid.uuid4()), idea_id, user, html, uuid.uuid4().hex))
            made.append({"key": c["key"], "idea_id": idea_id})
        print(json.dumps({"made": made}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())