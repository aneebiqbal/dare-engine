#!/usr/bin/env python3
"""Audit the owner's real idea shelf with Clipdesk's own engine.

Reads the ten real ideas captured from the owner's production channel
(docs/mission-014/evidence/owner-ideas.json, seeded into a local certification
database) and runs `creator_execution.audit_shelf` and `pick_of_the_day` with
the owner's real recording preferences. Nothing is deleted or rewritten: the
audit is read-only by contract.

    DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_m021cert \
    PYTHONPATH=api:shared .venv/bin/python scripts/mission021_shelf_audit.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

# The API imports the shared crypto/LLM helpers under their image names.
import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import creator_execution as ce  # noqa: E402

CHANNEL_ID = "00000000-0000-4000-8000-000000000003"
OUT = ROOT / "docs" / "mission-021" / "evidence" / "shelf-audit.json"

# The owner's real recording preferences (docs/mission-014/evidence).
PERSONA = {
    "channel_name": "Breakthrough Pulse",
    "niche": "Entertaining technology experiments",
    "recording": {
        "mode": "standard",
        "comfortable_speaking_seconds": 20,
        "camera_confidence": "medium",
        "face_camera": "optional",
        "voiceover_comfort": "medium",
        "screen_record_comfort": "high",
        "improvisation_comfort": "low",
        "available_recording_minutes": 30,
        "equipment": [],
        "editing_experience": "some",
        "language": "en",
        "speaking_style": "conversational",
        "preferred_video_length": "30-60s",
        "max_preparation_minutes": 20,
    },
}

COLUMNS = ("id, title, angle, promise, production_effort, concept, script, "
           "script_state, approved_version, editorial, qualification, claims, channel_id")


def _row_to_idea(row: dict) -> dict:
    return {
        "id": str(row["id"]), "title": row["title"], "angle": row["angle"],
        "promise": row["promise"], "production_effort": row["production_effort"],
        "concept": row["concept"] if isinstance(row["concept"], dict) else {},
        "script": row["script"] if isinstance(row["script"], dict) else {},
        "script_state": row["script_state"],
        "approved": bool(row["approved_version"]),
        "editorial": row["editorial"] if isinstance(row["editorial"], dict) else {},
        "qualification": row["qualification"] if isinstance(row["qualification"], dict) else {},
        "claims": row["claims"] if isinstance(row["claims"], list) else [],
        "channel_id": str(row["channel_id"]) if row["channel_id"] else None,
        "_editorial_score": (row["editorial"] or {}).get("score"),
    }


def main() -> int:
    dsn = os.environ.get("DATABASE_URL", "postgresql://mac@127.0.0.1:5432/clipdesk_m021cert")
    with psycopg.connect(dsn) as conn:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute(
                f"SELECT {COLUMNS} FROM video_ideas WHERE channel_id = %s "
                "AND status NOT IN ('archived','rejected') ORDER BY created_at",
                (CHANNEL_ID,))
            ideas = [_row_to_idea(r) for r in cur.fetchall()]
    if not ideas:
        print("no ideas on the shelf", file=sys.stderr)
        return 2
    creator = {"persona": PERSONA}
    shelf = ce.audit_shelf(ideas, creator)
    pick = ce.pick_of_the_day(ideas, creator)
    report = {
        "source": "the owner's real production shelf (docs/mission-014/evidence/owner-ideas.json)",
        "channel_id": CHANNEL_ID,
        "idea_count": len(ideas),
        "preferences": PERSONA["recording"],
        "shelf": shelf,
        "pick": pick,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, default=str))
    print(f"ideas: {len(ideas)}")
    print(f"duplicates: {shelf['duplicates']} in {len(shelf['duplicate_groups'])} groups")
    print(f"film-today shortlist: {len(shelf['shortlist'])}")
    print(f"simplifiable: {len(shelf['simplifiable'])}  future: {len(shelf['future_projects'])}")
    if pick.get("pick"):
        p = pick["pick"]
        print(f"pick: {p['title']} (score {p['score']}, ~{p['total_minutes']} min, "
              f"prep_ready={p.get('prep_ready')})")
        print(f"  why: {p.get('why_interesting')}")
        print(f"  shows: {p.get('viewer_sees')}")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
