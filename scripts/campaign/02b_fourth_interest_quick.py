"""Start a bounded (ideas-only) research run for the fourth Clipdesk interest."""
from __future__ import annotations

import json

from app import db, intelligence
from app.channel_research import ensure_topic

EMAIL = "aneeb@bpulse.dev"
CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"
LABEL = "Building an ambitious AI creative operating system in public"

rows = db.read("SELECT id::text FROM users WHERE email = %s", (EMAIL,))
owner = {"id": rows[0][0]}
row = db.read(
    "SELECT id::text, label, question, research_questions FROM channel_interests "
    "WHERE channel_id = %s AND label = %s", (CHANNEL_ID, LABEL))
if not row:
    raise SystemExit("interest not found")
interest_id, label, question, questions = row[0]
topic_id = ensure_topic({"id": interest_id, "label": label, "question": question,
                         "research_questions": questions}, CHANNEL_ID, owner["id"])
started = intelligence.start_topic_run(
    topic_id, owner, CHANNEL_ID, mode="quick", force=False,
    interest_id=interest_id, feedback=None, queue=True)
print(json.dumps({"interest": label, "topic_id": topic_id, **started}, indent=2))
