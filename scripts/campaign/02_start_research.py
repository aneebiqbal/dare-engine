"""Start the Clipdesk channel's flagship research runs through the app.

Each interest maps to a topic and gets its own durable run on the existing
queue; the research pool bounds concurrency. Defaults to dry-run.
"""
from __future__ import annotations

import argparse
import json

from app import db, intelligence
from app.channel_research import ensure_topic

EMAIL = "aneeb@bpulse.dev"
CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"
MODE = "standard"
WANTED = [
    "Unexpected AI experiments that change how people make videos",
    "Turning long ordinary footage into Shorts and viral moments",
    "Open-source tools versus expensive creator software and AI subscriptions",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--mode", default=MODE)
    args = ap.parse_args()

    rows = db.read("SELECT id::text, role FROM users WHERE email = %s", (EMAIL,))
    owner = {"id": rows[0][0], "role": rows[0][1]}
    labels = {r[0]: r[1] for r in db.read(
        "SELECT label, id::text FROM channel_interests WHERE channel_id = %s",
        (CHANNEL_ID,))}
    out = []
    for label in WANTED:
        interest_id = labels.get(label)
        if not interest_id:
            out.append({"interest": label, "error": "interest missing"})
            continue
        interest = db.read(
            "SELECT label, question, research_questions FROM channel_interests "
            "WHERE id = %s", (interest_id,))[0]
        item = {"interest": label, "interest_id": interest_id,
                "question": interest[1]}
        if args.apply:
            topic_id = ensure_topic(
                {"id": interest_id, "label": interest[0], "question": interest[1],
                 "research_questions": interest[2]},
                CHANNEL_ID, owner["id"])
            started = intelligence.start_topic_run(
                topic_id, owner, CHANNEL_ID, mode=args.mode, force=False,
                interest_id=interest_id, feedback=None, queue=True)
            item.update(started)
        out.append(item)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
