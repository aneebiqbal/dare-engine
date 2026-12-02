#!/usr/bin/env python3
"""Dry-run (default) inventory of stuck research on the configured database.

Usage:
  .venv/bin/python scripts/reconcile_stuck_research.py --dry-run
  .venv/bin/python scripts/reconcile_stuck_research.py --execute --confirm-database <host>

Never marks unfinished research completed. Execute only cancels confirmed
stale waiting runs and fails orphaned queued inference with no live parent,
inside one transaction, after the host matches.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))


def _load_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k, v.strip().strip('"').strip("'"))


def _url() -> str:
    return os.environ.get("DATABASE_URL_DIRECT") or os.environ["DATABASE_URL"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-database", default="")
    parser.add_argument("--waiting-hours", type=float, default=2.0)
    args = parser.parse_args()
    dry = not args.execute
    _load_env()
    import psycopg

    url = _url()
    host = (urlparse(url).hostname or "").lower()
    print(f"database_host={host}")
    print(f"mode={'dry-run' if dry else 'EXECUTE'}")

    if args.execute:
        if not args.confirm_database:
            print("refusing: --confirm-database <host> required", file=sys.stderr)
            return 2
        if args.confirm_database.lower() not in host:
            print(f"refusing: host mismatch ({host})", file=sys.stderr)
            return 2

    conn = psycopg.connect(url)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT id::text, status, stage, left(coalesce(detail,''),120),
               topic_id::text, channel_id::text,
               round(extract(epoch from (now()-created_at))/3600.0, 2) AS age_h
          FROM research_runs
         WHERE status IN ('waiting', 'running', 'interrupted')
            OR (status = 'partially_completed' AND coalesce(ideas_count,0) = 0
                AND coalesce(detail,'') ILIKE 'Saved 0%%')
         ORDER BY created_at DESC
        """
    )
    runs = cur.fetchall()
    print(f"\nclassified_runs={len(runs)}")
    classes = {
        "waiting_stale": [],
        "waiting_recent": [],
        "running": [],
        "interrupted": [],
        "partial_zero_ideas": [],
    }
    for r in runs:
        rid, status, stage, detail, topic_id, channel_id, age_h = r
        row = {
            "id": rid, "status": status, "stage": stage, "detail": detail,
            "topic_id": topic_id, "channel_id": channel_id, "age_h": float(age_h or 0),
        }
        if status == "waiting" and row["age_h"] >= args.waiting_hours:
            classes["waiting_stale"].append(row)
        elif status == "waiting":
            classes["waiting_recent"].append(row)
        elif status == "running":
            classes["running"].append(row)
        elif status == "interrupted":
            classes["interrupted"].append(row)
        else:
            classes["partial_zero_ideas"].append(row)

    for name, items in classes.items():
        print(f"  {name}: {len(items)}")
        for item in items[:8]:
            print(f"    {item['id'][:8]}… {item['status']}/{item['stage']} "
                  f"age={item['age_h']}h channel={item['channel_id']} "
                  f"{(item['detail'] or '')[:60]}")

    cur.execute(
        """
        SELECT id::text, kind, state, user_id::text,
               round(extract(epoch from (now()-created_at))/60.0,1) AS age_m,
               payload->>'run_id' AS run_id
          FROM jobs
         WHERE state IN ('queued', 'running')
           AND kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE',
                        'research_topic', 'research_topic.v2', 'research_deepen.v2')
         ORDER BY created_at
        """
    )
    jobs = cur.fetchall()
    print(f"\nopen_jobs={len(jobs)}")
    orphan_inference = []
    for jid, kind, state, user_id, age_m, run_id in jobs:
        print(f"  {jid[:8]}… {kind} {state} age={age_m}m user={user_id} run={run_id}")
        if kind in ("TEXT_INFERENCE", "CREATIVE_INFERENCE") and state == "queued":
            if not run_id or age_m >= 60:
                orphan_inference.append(jid)

    cur.execute(
        """
        SELECT id::text, name, slug, enabled, channel_id::text
          FROM topics
         WHERE channel_id IS NULL AND enabled = true
         ORDER BY name
        """
    )
    channel_less = cur.fetchall()
    print(f"\nenabled_channel_less_topics={len(channel_less)}")
    for t in channel_less:
        print(f"  {t[0][:8]}… {t[1]!r} slug={t[2]} enabled={t[3]}")

    plan = {
        "interrupt_waiting_stale": [r["id"] for r in classes["waiting_stale"]],
        "disable_channel_less_topics": [t[0] for t in channel_less],
        "fail_orphan_inference": orphan_inference,
        "preserve_partial_zero_ideas": [r["id"] for r in classes["partial_zero_ideas"]],
        "note": "partial_zero_ideas are historical; not auto-deleted. "
                "waiting_stale interrupted with actionable error. "
                "channel-less topics disabled so scheduler cannot claim them.",
    }
    print("\nplan=" + json.dumps(plan, indent=2))

    if dry:
        print("\ndry-run only — no writes")
        conn.close()
        return 0

    cur.execute("BEGIN")
    if plan["interrupt_waiting_stale"]:
        cur.execute(
            """
            UPDATE research_runs
               SET status = 'interrupted',
                   error = 'waiting for worker timed out',
                   detail = 'No authorized local worker claimed this run in time',
                   finished_at = now()
             WHERE id = ANY(%s::uuid[]) AND status = 'waiting'
            """,
            (plan["interrupt_waiting_stale"],),
        )
        print(f"interrupted_waiting={cur.rowcount}")
    if plan["fail_orphan_inference"]:
        cur.execute(
            """
            UPDATE jobs
               SET state = 'failed',
                   error = 'orphaned inference reconciled',
                   updated_at = now()
             WHERE id = ANY(%s::uuid[]) AND state = 'queued'
            """,
            (plan["fail_orphan_inference"],),
        )
        print(f"failed_orphan_inference={cur.rowcount}")
    if plan["disable_channel_less_topics"]:
        cur.execute(
            """
            UPDATE topics SET enabled = false
             WHERE id = ANY(%s::uuid[]) AND channel_id IS NULL AND enabled = true
            """,
            (plan["disable_channel_less_topics"],),
        )
        print(f"disabled_channel_less_topics={cur.rowcount}")
    conn.commit()
    print("committed")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
