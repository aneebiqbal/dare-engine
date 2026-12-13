#!/usr/bin/env python3
"""Mission 015: render the three workshop videos through the real draft pipeline.

The captured footage is attached to a real idea as its recording; the persisted
editing plan is built from the idea's real scene timings; ``draft.assemble``
renders it with the narration burned as captions. The result is a real, playable
file — engineering demonstration footage, never owner footage.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission015_render_videos.py --base http://127.0.0.1:3110
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import sys
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)
sys.path.insert(0, str(ROOT / "shared"))
import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _s = _ilu.spec_from_file_location(_name, _src)
        _m = _ilu.module_from_spec(_s)
        _s.loader.exec_module(_m)
        sys.modules[_name] = _m

from app import db, draft, storage  # noqa: E402

USER_ID = "00000000-0000-4000-8000-000000000001"
CHANNEL_ID = "00000000-0000-4000-8000-000000000003"

IDEAS = {
    "slot": {
        "title": "The Slot Machine That Refuses to Pay Out (Legally)",
        "mechanism": "build_ridiculous",
        "beats": [
            "I built a slot machine that always wins.",
            "Watch it land three 7s.",
            "It refuses to pay. Legally.",
            "The terms and conditions are the boss.",
            "One tick, and the machine pays.",
        ],
    },
    "chaos": {
        "title": "The 5-Minute Mouse Chaos Challenge",
        "mechanism": "five_minute_challenge",
        "beats": [
            "I wrote a script that controls my mouse.",
            "The challenge is one small task.",
            "Watch the cursor fight back.",
            "It is harder than it looks.",
            "That is the whole video.",
        ],
    },
    "sorting": {
        "title": "The Messy Desktop That Sorts Itself",
        "mechanism": "visually_satisfying",
        "beats": [
            "This is my desktop after a long week.",
            "Everything is out of order.",
            "I will let an algorithm fix it.",
            "Watch each step.",
            "Order from chaos.",
        ],
    },
}


def insert_idea(cur, key: str, spec: dict, source: pathlib.Path) -> str:
    idea_id = str(uuid.uuid4())
    recording_id = str(uuid.uuid4())
    suffix = source.suffix
    storage_key = f"recordings/{USER_ID}/mission015-{key}{suffix}"
    storage.put_file(storage_key, str(source))
    beats = [{"beat": f"Part {i + 1}", "role": "curiosity" if i == 0 else (
        "payoff" if i == len(spec["beats"]) - 1 else "setup"),
        "duration_seconds": 2, "narration": line, "visual": line}
        for i, line in enumerate(spec["beats"])]
    script = {"hook": spec["beats"][0], "payoff": spec["beats"][-1],
              "experiment_status": "PROPOSED_EXPERIMENT", "estimated_minutes": 1,
              "production_effort": "low", "narrative": beats,
              "thumbnail_concept": ""}
    concept = {"premise": spec["title"], "demonstration": spec["title"],
               "visible_result": spec["beats"][-1], "mechanism": spec["mechanism"],
               "experiment_status": "PROPOSED_EXPERIMENT"}
    fingerprint = hashlib.sha256(f"{key}:{spec['title']}".encode()).hexdigest()
    cur.execute(
        "INSERT INTO video_ideas (id, fingerprint, title, angle, audience, why_now, hook, "
        "promise, platform, duration_seconds, language, production_effort, thumbnail_concept, "
        "alternative_titles, sources, editorial, rules_applied, claims, script, status, "
        "current_version, owner_id, channel_id, concept, checklist, recording_id, "
        "script_state, production_status) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'youtube_long',13,'en','low','','[]','[]','{}','[]',"
        "'[]',%s,'candidate',1,%s,%s,%s,'{}',NULL,'ready','idea')",
        (idea_id, fingerprint, spec["title"], spec["beats"][0], "curious viewers",
         spec["beats"][0], spec["beats"][0], spec["beats"][-1],
         json.dumps(script), USER_ID, CHANNEL_ID, json.dumps(concept)))
    cur.execute(
        "INSERT INTO studio_recordings (id, user_id, filename, storage_key, "
        "duration_seconds, width, height) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (recording_id, USER_ID, f"mission015-{key}{suffix}", storage_key,
         draft._duration(str(source)), 1080, 1920))
    cur.execute(
        "INSERT INTO idea_recordings (idea_id, recording_id, user_id, kind) "
        "VALUES (%s,%s,%s,'capture')", (idea_id, recording_id, USER_ID))
    cur.execute("UPDATE video_ideas SET recording_id = %s WHERE id = %s",
                (recording_id, idea_id))
    return idea_id


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--footage", default="docs/mission-015/evidence/footage")
    ap.add_argument("--out", default="docs/mission-015/evidence/videos")
    args = ap.parse_args()
    import os
    dsn = os.environ.get("DATABASE_URL", "postgresql://mac@127.0.0.1:5432/clipdesk_m014")
    footage = pathlib.Path(args.footage)
    out = pathlib.Path(args.out)

    rendered = {}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for key, spec in IDEAS.items():
                source = footage / f"source-{key}.mp4"
                idea_id = insert_idea(cur, key, spec, source)
                cur.execute(
                    "SELECT id, title, concept, script, recording_id FROM video_ideas WHERE id = %s",
                    (idea_id,))
                row = cur.fetchone()
                idea = {"id": str(row[0]), "title": row[1], "concept": row[2],
                        "script": row[3], "recording_id": row[4]}
                cur.execute(
                    "SELECT storage_key, duration_seconds FROM studio_recordings WHERE id = %s",
                    (idea["recording_id"],))
                rec_row = cur.fetchone()
                src = {"recording_id": str(idea["recording_id"]),
                       "filename": f"source-{key}.mp4",
                       "duration_seconds": float(rec_row[1] or 0)}
                plan = draft.plan_from_idea(idea, source=src)
                plan["idea_id"] = idea_id
                plan["title"] = spec["title"]
                plan["source"] = src
                with __import__("tempfile").TemporaryDirectory(prefix="m015r-") as tmp:
                    tmp = pathlib.Path(tmp)
                    local = tmp / "source.mp4"
                    storage.get_file(rec_row[0], str(local))
                    meta = draft.assemble(plan, str(local), str(tmp / "out"))
                    folder = out / key
                    folder.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(tmp / "out" / "draft.mp4", folder / "draft.mp4")
                    shutil.copyfile(tmp / "out" / "captions.srt", folder / "captions.srt")
                    (folder / "metadata.json").write_text(
                        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
                rendered[key] = {"idea_id": idea_id, "folder": str(folder),
                                 "duration": meta["duration_seconds"],
                                 "clips": len(plan["items"]),
                                 "captions": meta.get("caption_count"),
                                 "title": spec["title"]}
                print(f"[{key}] idea={idea_id} {meta['duration_seconds']}s "
                      f"clips={len(plan['items'])} captions={meta.get('caption_count')}", flush=True)
        conn.commit()
    (out / "summary.json").write_text(json.dumps(rendered, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
