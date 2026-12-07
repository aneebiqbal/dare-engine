"""Clean two placeholder lines and make Video 1's third thumbnail specific."""
from __future__ import annotations

import json

from app import db

IDEAS = [
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
]
OLD_SHORTS = (
    "SHORT-FORM BRIEFS (filled from the saved Shorts when scripts land)\n"
    "- See the \"Shorts\" section of this script version; caption groups, emphasis "
    "words, pattern interrupts and CTAs are derived from those spoken lines, not invented."
)
NEW_SHORTS = (
    "SHORT-FORM BRIEFS\n"
    "- Three saved Shorts per flagship; the full caption groups, emphasis words, "
    "edit rhythm and CTA notes are in the \"SHORT-FORM GROWTH CAMPAIGN\" section below."
)
OLD_CHAPTERS = (
    "CHAPTERS\n"
    "- Filled from the final beat timestamps after recording; the production book "
    "PDF carries the same structure."
)
NEW_CHAPTERS = (
    "CHAPTERS\n"
    "- Proposed chapter structure (with planned start times) is listed at the end "
    "of these notes; final timestamps come from the real take."
)

out = []
for idea_id in IDEAS:
    row = db.read("SELECT production_notes FROM video_ideas WHERE id = %s",
                  (idea_id,))
    notes = row[0][0] or ""
    before = len(notes)
    notes = notes.replace(OLD_SHORTS, NEW_SHORTS).replace(OLD_CHAPTERS, NEW_CHAPTERS)
    if idea_id == IDEAS[0]:
        notes = notes.replace(
            "3. Split frame: paid stack on the left, open-source stack on the right, one lime highlighter marking the difference.",
            "3. Decision frame: the AI's chosen script card beside a big 'worth filming?' stamp, creator caught mid-decision.")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET production_notes = %s, updated_at=now() "
                "WHERE id = %s", (notes, idea_id))
    out.append({"id": idea_id, "chars_before": before, "chars_after": len(notes)})
print(json.dumps(out, indent=2))
