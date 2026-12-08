#!/usr/bin/env python3
"""Debug one concept's script generation and print the offending narration.

    DATABASE_URL_DIRECT=postgresql://mac@127.0.0.1:5432/clipdesk_m3 \
      .venv/bin/python scripts/mission003_debug_script.py --idea-id <uuid>
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

for line in (ROOT / ".env").read_text().splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea-id", required=True)
    args = ap.parse_args()
    from app import db, intelligence, scripts

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT owner_id::text, channel_id::text, topic_id::text, title, "
                "angle, audience, why_now, hook, promise, platform, concept "
                "FROM video_ideas WHERE id = %s", (args.idea_id,))
            row = cur.fetchone()
    if not row:
        raise SystemExit("idea not found")
    (owner, channel, topic_id, title, angle, audience, why_now, hook,
     promise, platform, concept) = row
    user = {"id": owner}
    topic = intelligence.get_topic(topic_id) or {"id": topic_id, "name": title}
    candidate = {
        "title": title, "angle": angle, "audience": audience, "why_now": why_now,
        "hook": hook, "promise": promise, "platform": platform,
        "concept": concept or {},
    }
    creator = intelligence._creator_context(user, channel)
    records = intelligence._stored_records(topic_id) or []
    plan = {"facts": []}

    original = scripts.completeness

    def debug(script):
        for beat in (script or {}).get("narrative") or []:
            for line in str(beat.get("narration") or "").splitlines():
                n = len(line.split())
                if n > scripts.MAX_LINE_WORDS:
                    print(f"LONG LINE beat={beat.get('beat')!r} words={n}",
                          flush=True)
                    print("  " + line[:200], flush=True)
        return original(script)

    scripts.completeness = debug
    try:
        script, error = scripts.generate_full_script(
            user, topic, candidate, records, creator, plan)
    finally:
        scripts.completeness = original
    print("ERROR:", error, flush=True)
    if script:
        print("WORDS:", scripts.word_count(script), "BEATS:",
              len(script.get("narrative") or []), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
