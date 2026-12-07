"""Append the cross-channel GitHub drafts to the first flagship's notes."""
from __future__ import annotations

import json

from app import db

IDEA = "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4"
SECTION = """

CROSS-CHANNEL OPEN-SOURCE DRAFTS (store with Video 1; apply on owner approval)

## README demo section (draft)

## Try the flagship experiments

Three prepared experiments show the current capabilities end to end. Each one
has a complete script, production directions, a teleprompter and a PDF
production book inside the app.

1. **I Let an AI Decide My Next Video** - a brand-new channel is handed to the
   Brain: research, private candidates, rejection of weak ideas, selection and
   a complete script.
2. **I Made an AI Watch My Most Boring Gameplay Ever** - hours of unedited
   gameplay in, AI-selected Shorts out, compared against manual picks.
3. **I Replaced My Entire Creator Tool Stack With One Open-Source AI** - the
   same creator tasks twice, paid stack versus local-only, failures included.

Open an idea, approve the script and download the production PDF or open the
teleprompter. Everything is labelled honestly: research, ideas and scripts are
available today; Shorts cutting is a preview; Windows is not built.

## GitHub release announcement (draft)

### Clipdesk campaign release notes

Prepared alongside the flagship videos. Nothing here is published.

- Three flagship experiments prepared end to end in the app: autonomous
  channel decision, boring-footage Shorts rescue, and the open-source
  tool-stack replacement test.
- Every video ships with a complete scene-by-scene script, claim review,
  production PDF, shot list, teleprompter and Shorts briefs.
- Honest status: early beta; Shorts preview; no Windows build; no view,
  CTR or revenue predictions.

Links: repository, landing page, and the three video pages.
"""

row = db.read("SELECT production_notes FROM video_ideas WHERE id = %s", (IDEA,))
notes = (row[0][0] if row and row[0][0] else "") + SECTION
with db.session() as conn:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE video_ideas SET production_notes = %s, updated_at=now() "
            "WHERE id = %s", (notes, IDEA))
print(json.dumps({"idea": IDEA, "notes_chars": len(notes)}))
