"""Store three human title alternatives beside the generated ones."""
from __future__ import annotations

import json

from app import db

TITLES = {
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4": [
        "I Let an AI Decide My Next Video",
        "I Gave an AI Control of a Brand-New Channel",
        "An AI Chose My Next Video. Here's What It Picked.",
    ],
    "c8b65bce-2bed-4d89-add2-a40c9e159725": [
        "I Made an AI Watch My Most Boring Gameplay Ever",
        "I Asked an AI to Find the Funny Moment in Hours of Gameplay",
        "AI vs Me: Who Picks the Better Gaming Moments?",
    ],
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3": [
        "I Replaced My Entire Creator Tool Stack With One Open-Source AI",
        "Five Paid Tools vs One Open-Source AI: Which Makes the Better Video?",
        "I Tried Making a Video With Zero Paid Software",
    ],
}

out = []
for idea_id, titles in TITLES.items():
    row = db.read("SELECT production_notes FROM video_ideas WHERE id = %s",
                  (idea_id,))
    if not row:
        out.append({"id": idea_id, "error": "missing"})
        continue
    notes = row[0][0] or ""
    marker = "HUMAN TITLE ALTERNATIVES (3)"
    if marker in notes:
        notes = notes.split("\n\n" + marker)[0].rstrip()
    block = "\n\n".join([
        marker,
        "The writer also proposes alternatives inside the production package; "
        "these are the campaign's human alternatives:",
        *[f"{i}. {t}" for i, t in enumerate(titles, start=1)],
    ])
    notes = notes.rstrip() + "\n" + block + "\n"
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET production_notes = %s, updated_at=now() "
                "WHERE id = %s", (notes, idea_id))
    out.append({"id": idea_id, "titles": titles})
print(json.dumps(out, indent=2))
