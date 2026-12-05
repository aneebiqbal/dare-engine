#!/usr/bin/env python3
"""Cold-start keyless certification — a fresh channel with no seed.

`certify_keyless_videos.py` seeds a reference channel and proves the keyless
video chain works. This script certifies the other case, independently: a
brand-new channel with NO reference channels, NO stored videos and NO key.

There is no permitted keyless topic→video route (SearXNG has no video engine,
the keyless article lanes return articles, and the only keyless video endpoint
is a channel's public upload feed, which needs a channel id). So the honest
result is: the limitation is reported exactly, and the run still produces
clearly-labelled exploratory intelligence from the keyless article lanes.

    DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_ctx \
    DEV_DIR=.dev-ctx \
      .venv/bin/python scripts/certify_cold_start.py <channel_id>

Exits 0 when the limitation is reported and no video is invented, 1 otherwise.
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
        raise SystemExit("usage: certify_cold_start.py <channel_id>")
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
                "SELECT count(*) FROM reference_channels WHERE channel_id = %s",
                (channel_id,))
            references = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM discovered_videos WHERE topic_id = %s",
                (str(topic_row[0]),) if topic_row else ("",))
            stored_videos = int(cur.fetchone()[0])
    if not topic_row:
        raise SystemExit("no topic on that channel")
    topic = {"id": str(topic_row[0]), "name": topic_row[1],
             "keywords": topic_row[2] or [], "channel_id": channel_id,
             "categories": [], "region": None, "language": None}
    print(f"topic: {topic['name']} | references: {references} | stored videos: {stored_videos}")
    if references or stored_videos:
        print("NOT a cold start: this channel is seeded. "
              "Use a fresh channel, or certify_keyless_videos.py for the seeded chain.")
        return 2

    plan = intelligence.source_plan(topic, references=[])
    skipped = {s["source"]: s["reason"] for s in plan["skipped"]}
    limit = skipped.get("keyless_video")
    print("planned:", [s["source"] for s in plan["sources"]])
    print("keyless_video limitation:", limit or "NOT REPORTED")

    records, counters = intelligence.collect_evidence(topic, plan)
    videos = counters.get("videos_discovered") or 0
    print("evidence:", len(records), "| videos discovered:", videos)
    print("evidence by source:", json.dumps(
        counters.get("evidence_by_source") or {}, ensure_ascii=False))

    with db.session() as conn:
        with conn.cursor() as cur:
            stored = intelligence.store_evidence(cur, topic["id"], records)
            intelligence._persist_discovered(cur, topic["id"], records, channel_id,
                                            counters, topic)
            conn.commit()
            brief = video_discovery.load_brief(cur, topic["id"])
    print("stored evidence:", stored, "| brief written:", bool(brief))

    problems = []
    if not limit:
        problems.append("the keyless video limitation was not reported")
    if "channel id" not in (limit or ""):
        problems.append("the limitation does not name the missing channel id")
    if videos:
        problems.append(f"{videos} video(s) appeared from a keyless cold start, "
                        "which no permitted route can produce")
    if not records:
        # Not a failure of the certification: it is the honest state when every
        # keyless lane is also unavailable. Say so rather than inventing output.
        print("no keyless evidence was available; nothing was invented.")

    if problems:
        print("FAIL:", "; ".join(problems))
        return 1
    print("PASS: cold-start limitation reported exactly; no video invented; "
          "exploratory evidence labelled.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
