"""Verify the three flagship ideas are recordable and report what is missing."""
from __future__ import annotations

import json

from app import db
from app.ideas import get_idea, readiness, blocking_claims, approval_is_current

CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"
IDEAS = [
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
]

out = []
for idea_id in IDEAS:
    idea = get_idea(idea_id) or {}
    script = idea.get("script") or {}
    narrative = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
    shorts = [s for s in script.get("shorts") or [] if isinstance(s, dict)]
    item = {
        "id": idea_id,
        "title": idea.get("title"),
        "status": idea.get("status"),
        "script_state": idea.get("script_state"),
        "production_status": idea.get("production_status"),
        "version": idea.get("current_version"),
        "beats": len(narrative),
        "words": sum(len(str(b.get("narration") or "").split()) for b in narrative),
        "estimated_minutes": script.get("estimated_minutes"),
        "shorts": len(shorts),
        "alternative_titles": script.get("alternative_titles") or [],
        "thumbnail_concept": script.get("thumbnail_concept"),
        "package_pending": script.get("package_pending") or [],
        "package_missing": script.get("package_missing") or [],
        "blocking_claims": [c.get("text") for c in blocking_claims(idea)],
        "readiness": readiness(idea),
        "approval_current": approval_is_current(idea),
        "platform_drafts": sorted((idea.get("platform_drafts") or {}).keys()),
        "notes_chars": len(idea.get("production_notes") or ""),
    }
    out.append(item)
print(json.dumps(out, indent=2))
