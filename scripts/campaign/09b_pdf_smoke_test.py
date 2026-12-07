"""Render the production book and dossier PDFs for the three flagships."""
from __future__ import annotations

import json

from app import db
from app import production_book, pdf as pdf_store
from app.ideas import get_idea, _production_context

IDEAS = [
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
]

owner = db.read("SELECT id::text FROM users WHERE email = 'aneeb@bpulse.dev'")[0]
user = {"id": owner[0]}
out = []
for idea_id in IDEAS:
    idea = get_idea(idea_id) or {}
    item = {"id": idea_id, "title": idea.get("title"), "version": idea.get("current_version")}
    try:
        channel, creator, records = _production_context(user, idea)
        row = __import__("app.storytelling", fromlist=["storytelling"]).treatment_version(idea_id)
        book = production_book.build_book(idea, row, channel=channel,
                                          creator=creator, records=records)
        data = production_book.render_book(book, "book")
        item["book_pdf_bytes"] = len(data)
    except Exception as exc:  # noqa: BLE001
        item["book_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    try:
        channel, creator, records = _production_context(user, idea)
        dossier = __import__("app.dossier", fromlist=["dossier"]).build(
            idea, channel=channel, creator=creator, records=records)
        data = pdf_store.render(dossier, records=records, claims=idea.get("claims"))
        item["dossier_pdf_bytes"] = len(data)
    except Exception as exc:  # noqa: BLE001
        item["dossier_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    out.append(item)
print(json.dumps(out, indent=2))
