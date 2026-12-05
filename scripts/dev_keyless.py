#!/usr/bin/env python3
"""Engine-level certification of the KEYLESS research path.

Runs the real pipeline (``source_plan`` -> ``collect_evidence`` ->
``_persist_discovered``) against a database with NO YouTube key configured, and
prints what was planned, what came back, and the brief that was written. It
proves the YouTube Data API key is not a mandatory onboarding requirement: the
SearXNG / feed / news lanes still produce evidence and a brief, and the video
lane is reported as the reason it was skipped rather than silently omitted.

    DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_keyless \
    YOUTUBE_API_KEY= .venv/bin/python scripts/dev_keyless.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, os.environ.get("DEV_DIR", str(ROOT / ".dev-clipdesk_keyless"))
               + "/shim")

# Both locks go on BEFORE the app is imported, because Pydantic reads the dotenv
# source and the credentials at import time:
#   * CLIPDESK_ENV_FILE points at a profile with no credentials, so they are
#     never loaded from the owner's .env;
#   * KEYLESS_MODE makes keys.resolve() return nothing, so a key inherited
#     from the process environment or already stored cannot be used either.
os.environ["CLIPDESK_ENV_FILE"] = os.environ.get(
    "CLIPDESK_ENV_FILE", str(ROOT / "deploy" / "keyless" / "clipdesk.env"))
os.environ["KEYLESS_MODE"] = "1"

from app import connectors, db, intelligence, keys, searxng, video_discovery  # noqa: E402
from app.config import settings  # noqa: E402


RESEARCH_KEYS = ("youtube", "tavily", "exa", "firecrawl", "socialcrawl",
                 "brave", "reddit_client", "reddit_secret", "quora", "rawg")


def main() -> int:
    # Credentials are read from the environment at import time, so they must be
    # absent before this process starts. What matters is what actually resolves.
    print("dotenv source:", os.environ.get("CLIPDESK_ENV_FILE"))
    print("strict keyless mode:", bool(settings.keyless_mode))
    print("commercial credentials resolving:",
          [n for n in keys.INTEGRATIONS if keys.resolve(n)] or "none")
    print("youtube skip reason:", connectors.youtube_skip_reason())
    live = [n for n in RESEARCH_KEYS if keys.resolve(n)]
    print("research keys still resolving:", live or "none")
    if live:
        print("\nNOT credential-free. The strict lock is on, so this should be "
              "impossible; investigate before trusting the run.")
        return 2
    print("credential-free: yes")
    print("searxng configured:", searxng.configured(), searxng.allowlist()[:4])

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT t.id, t.name, t.keywords, t.channel_id, c.id "
                "FROM topics t JOIN creator_channels c ON c.id = t.channel_id "
                "ORDER BY t.created_at DESC LIMIT 1")
            row = cur.fetchone()
    if not row:
        raise SystemExit("no topic in this database; run scripts/dev_batch.py first")
    topic_id, name, keywords, channel_id, _ = row
    topic = {"id": str(topic_id), "name": name, "keywords": keywords or [],
             "channel_id": str(channel_id), "categories": [], "region": None,
             "language": None}
    print("topic:", topic["name"], "keywords:", topic["keywords"])

    plan = intelligence.source_plan(topic)
    print("planned:", [s["source"] for s in plan["sources"]])
    print("skipped:", [(s["source"], s["reason"][:60]) for s in plan["skipped"]])

    records, counters = intelligence.collect_evidence(topic, plan)
    print("evidence:", len(records), "providers:", counters["providers"])
    print("coverage:", counters["coverage"])
    print("units spent (video lane):", (counters.get("video_counts") or {}).get("units"))
    print("skipped for sufficiency:", counters.get("skipped_for_sufficiency"))

    with db.session() as conn:
        with conn.cursor() as cur:
            stored = intelligence.store_evidence(cur, topic_id, records)
            _ = intelligence._persist_discovered(cur, topic_id, records, str(channel_id),
                                                counters, topic)
            conn.commit()
    print("stored evidence rows:", stored)
    print("videos discovered:", counters.get("videos_discovered"))
    print("brief written:", bool(counters.get("brief")))

    with db.session() as conn:
        with conn.cursor() as cur:
            brief = video_discovery.load_brief(cur, topic_id)
    if brief:
        payload = brief["brief"]
        print("video landscape:", payload.get("video_landscape"))
        print("limitations:")
        for line in payload.get("evidence_limitations") or []:
            print("  -", line)
        print("audience problems:", len(payload.get("audience_problems") or []))
    print(json.dumps({"planned": [s["source"] for s in plan["sources"]],
                      "providers": counters["providers"],
                      "evidence": len(records),
                      "videos": counters.get("videos_discovered") or 0,
                      "brief": bool(counters.get("brief"))}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
