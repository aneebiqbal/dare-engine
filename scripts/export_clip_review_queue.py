"""Export real pipeline candidates into a human clip-review queue.

No labels are invented: every exported candidate starts unlabeled. The queue is
the input to `record_clip_review.py`, which writes the owner's actual verdicts.

    DATABASE_URL=... .venv/bin/python scripts/export_clip_review_queue.py
    DATABASE_URL=... .venv/bin/python scripts/export_clip_review_queue.py --run-id <uuid>
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import sys
import urllib.parse

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "clip_eval" / "review_queue_v1.json"

LABELS = ("publish", "publish_after_edit", "do_not_publish")


def _dsn() -> str:
    url = os.environ.get("DATABASE_URL", "")
    parsed = urllib.parse.urlparse(url)
    return (
        f"host={parsed.hostname} port={parsed.port or 5432} "
        f"dbname={parsed.path.lstrip('/')} user={parsed.username} "
        f"password={parsed.password}"
    )


def export(run_id: str | None = None) -> dict:
    with psycopg.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            if run_id is None:
                cur.execute(
                    "SELECT id FROM pipeline_runs WHERE state = 'done' "
                    "ORDER BY created_at DESC LIMIT 1"
                )
                row = cur.fetchone()
                run_id = str(row[0]) if row else None
            if run_id is None:
                raise SystemExit("no finished pipeline run to export")
            cur.execute(
                "SELECT id, start_seconds, end_seconds, final_score, reasons "
                "FROM pipeline_candidates WHERE run_id = %s ORDER BY final_score DESC",
                (run_id,),
            )
            candidates = [
                {
                    "id": str(r[0]),
                    "start": float(r[1]),
                    "end": float(r[2]),
                    "score": float(r[3] or 0),
                    "reasons": r[4] or [],
                    "label": None,
                    "flags": [],
                    "review_note": "",
                }
                for r in cur.fetchall()
            ]
    return {
        "version": 1,
        "exported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_id": run_id,
        "labels": list(LABELS),
        "flags": [
            "missing_context", "weak_opening", "weak_payoff",
            "incorrect_boundaries", "poor_relevance", "duplicate",
            "caption_problem",
        ],
        "items": candidates,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()
    data = export(args.run_id)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=2) + "\n")
    print(f"wrote {OUT} ({len(data['items'])} unlabelled candidates)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
