"""Append proposed chapters, approval status and artifact links to each idea."""
from __future__ import annotations

import json

from app import db
from app.ideas import get_idea

EMAIL = "aneeb@bpulse.dev"
CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"
IDEAS = [
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
]


def stamp(seconds: float) -> str:
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m}:{s:02d}"


out = []
for idea_id in IDEAS:
    idea = get_idea(idea_id) or {}
    script = idea.get("script") or {}
    beats = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
    words = sum(len(str(b.get("narration") or "").split()) for b in beats)
    seconds = sum(float(b.get("duration_seconds") or 0) for b in beats)
    lines = ["", "PROPOSED CHAPTERS (planned; replace with real timestamps after recording)", ""]
    cursor = 0.0
    for i, b in enumerate(beats, start=1):
        lines.append(f"- {stamp(cursor)}  {i}. {b.get('beat')}")
        cursor += float(b.get("duration_seconds") or 0)
    lines += [
        f"- {stamp(cursor)}  End / verdict",
        "",
        ("APPROVAL STATUS: script version "
         f"{idea.get('current_version')} approved for recording; the experiment "
         "outcome is still pending, so every [RESULT: ...] slot must be filled "
         "from the real take before anything is published. No result was invented."),
        f"- Spoken narration: {words} words across {len(beats)} beats; planned runtime {round(seconds/60,1)} min.",
        "- Production book PDF, teleprompter and dossier PDF are linked from the idea page.",
        "",
    ]
    notes = (idea.get("production_notes") or "").rstrip() + "\n" + "\n".join(lines)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET production_notes = %s, updated_at=now() "
                "WHERE id = %s AND channel_id = %s", (notes, idea_id, CHANNEL_ID))
    out.append({"id": idea_id, "words": words,
                "planned_minutes": round(seconds / 60, 1),
                "chapters": len(beats)})
print(json.dumps(out, indent=2))
