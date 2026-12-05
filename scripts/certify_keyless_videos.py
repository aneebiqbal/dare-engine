#!/usr/bin/env python3
"""Keyless video-first certification.

Runs the real retrieval + persistence pipeline against a channel that has a
reference added *keylessly* (a channel id or URL, no YouTube Data API key), and
prints whether real videos were discovered and a brief was written.

    DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_discover \
    DEV_DIR=.dev-main8012 \
      .venv/bin/python scripts/certify_keyless_videos.py <channel_id>

The script forces the strict keyless profile: `KEYLESS_MODE=1` plus a dotenv
source with no credentials, so a key inherited from the process environment or
silently restored from `api/app/.env` cannot be used.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, os.environ.get("DEV_DIR", str(ROOT / ".dev-clipdesk_keyless")) + "/shim")

os.environ["CLIPDESK_ENV_FILE"] = os.environ.get(
    "CLIPDESK_ENV_FILE", str(ROOT / "deploy" / "keyless" / "clipdesk.env"))
os.environ["KEYLESS_MODE"] = "1"

from app import connectors, db, intelligence, video_discovery  # noqa: E402
from app.config import settings  # noqa: E402

RESEARCH_KEYS = ("youtube", "tavily", "exa", "firecrawl", "socialcrawl",
                 "brave", "reddit_client", "rawg")


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: certify_keyless_videos.py <channel_id>")
    channel_id = sys.argv[1]
    live = [n for n in RESEARCH_KEYS if connectors.resolve(n)]
    print("strict keyless:", settings.keyless_mode)
    print("credentials resolving:", live or "none")
    if live or not settings.keyless_mode:
        print("NOT credential-free; refusing to certify")
        return 2

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT t.id, t.name, t.keywords FROM topics t "
                "WHERE t.channel_id = %s ORDER BY t.created_at LIMIT 1", (channel_id,))
            topic_row = cur.fetchone()
            cur.execute(
                "SELECT ref, resolved_id, display_name FROM reference_channels "
                "WHERE channel_id = %s", (channel_id,))
            refs = cur.fetchall()
    if not topic_row:
        raise SystemExit("no topic on that channel")
    topic = {"id": str(topic_row[0]), "name": topic_row[1],
             "keywords": topic_row[2] or [], "channel_id": channel_id,
             "categories": [], "region": None, "language": None}
    refdicts = [{"name": r[2], "resolved_id": r[1], "ref": r[0]} for r in refs]
    print(f"topic: {topic['name']} | references: "
          f"{[(r['name'], r['resolved_id']) for r in refdicts]}")

    plan = intelligence.source_plan(topic, references=refdicts)
    print("planned:", [s["source"] for s in plan["sources"]])
    records, counters = intelligence.collect_evidence(topic, plan)
    print("evidence:", len(records), "videos discovered:", counters.get("videos_discovered"))

    with db.session() as conn:
        with conn.cursor() as cur:
            stored = intelligence.store_evidence(cur, topic["id"], records)
            intelligence._persist_discovered(cur, topic["id"], records, channel_id,
                                            counters, topic)
            conn.commit()
            brief = video_discovery.load_brief(cur, topic["id"])
    landscape = (brief or {}).get("brief", {}).get("video_landscape") or {}
    print("stored evidence:", stored, "| brief written:", bool(brief))
    print("video landscape:", json.dumps({
        "videos": landscape.get("videos"),
        "channels": landscape.get("channels"),
        "formats": landscape.get("formats"),
        "limitations": len((brief or {}).get("brief", {}).get("evidence_limitations") or []),
    }, ensure_ascii=False))
    return 0 if brief and landscape.get("videos") else 1


if __name__ == "__main__":
    sys.exit(main())
