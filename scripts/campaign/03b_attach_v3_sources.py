"""Attach the stored open-source evidence to the third flagship idea."""
from __future__ import annotations

import json

from app import db

IDEA = "c11ea35b-e59c-4800-87b7-17ad8a655bf3"
URLS = [
    "https://www.youtube.com/watch?v=SrJOE2pEp7A",
    "https://stackoverflow.blog/2026/10/23/rumors-of-the-saas-demise-are-greatly-exaggerated/",
    "https://blog.github.com/open-source/maintainers/the-best-things-in-open-source-are-built-together/",
]
with db.session() as conn:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE video_ideas SET sources = %s::jsonb, updated_at=now() "
            "WHERE id = %s",
            (json.dumps(URLS), IDEA),
        )
print(json.dumps({"idea": IDEA, "sources": len(URLS)}))
