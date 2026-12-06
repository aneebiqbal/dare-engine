#!/usr/bin/env python3
"""Resume `attention_required` research runs that are safe to continue.

A run becomes `attention_required` after `AUTO_RESUME_MAX` automatic resumes
with no new checkpoint or idea. On 2026-12-07, 74 runs were in that state, and
the cause was mechanical, not creative: eight research runs shared one Mac, so
each burned its 600 s budget waiting and never reached the model. That is fixed
(research concurrency is now 1, and queue credit survives a park), so these runs
are worth continuing rather than discarding — their checkpoints, stored concepts
and ideas are all still on the row.

Not every run is eligible. Resuming is skipped when:

  * the topic already has a finished run with ideas (the work is done; a second
    run would repeat it), or
  * the topic has a run still running or queued (it is already in hand), or
  * a newer `attention_required` run exists for the same topic (continue the
    most advanced attempt, not all of them).

Runs the owner cancelled or paused are never touched at all: resuming one would
queue work they explicitly stopped (measured: two of the first 23 had a stale
`cancel_requested`).

Eligible runs have their retry counters cleared — otherwise the sweeper reads
`auto_resumes >= AUTO_RESUME_MAX` and immediately returns them to
`attention_required` — and are then resumed from their last checkpoint.

Dry run by default. `--apply` requires `--expect-database`.

    .venv/bin/python scripts/recover_attention_runs.py
    .venv/bin/python scripts/recover_attention_runs.py --expect-database clipdesk@clipdesk:5432 --apply
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name in sys.modules:
        continue
    _spec = _ilu.spec_from_file_location(_name, _src)
    _mod = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    sys.modules[_name] = _mod

_SELECT = """
SELECT r.id::text, r.topic_id::text, r.ideas_count,
       jsonb_array_length(coalesce(r.checkpoints, '[]'::jsonb)) AS checkpoints,
       r.counters, r.created_at,
       (SELECT j.payload->>'user_id' FROM jobs j
         WHERE j.payload->>'run_id' = r.id::text
           AND j.kind = ANY(%(kinds)s)
         ORDER BY j.created_at DESC LIMIT 1) AS user_id,
       EXISTS (SELECT 1 FROM research_runs o
                WHERE o.topic_id = r.topic_id AND o.id <> r.id
                  AND o.status IN ('running', 'queued')) AS topic_active,
       COALESCE((SELECT sum(o.ideas_count) FROM research_runs o
                  WHERE o.topic_id = r.topic_id AND o.id <> r.id
                    AND o.status IN ('done', 'partially_completed')), 0) AS topic_ideas
FROM research_runs r
WHERE r.status = 'attention_required'
  AND r.cancel_requested = false AND r.pause_requested = false
ORDER BY r.topic_id, checkpoints DESC, r.created_at DESC
"""

_COUNTER_RESET = """
UPDATE research_runs SET counters = counters || %(patch)s::jsonb WHERE id = %(id)s
"""


def _database_fingerprint(cur) -> str:
    cur.execute("SELECT current_user || '@' || current_database() || ':' "
                "|| setting FROM pg_settings WHERE name = 'port'")
    return cur.fetchone()[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="resume the eligible runs (default: dry run)")
    ap.add_argument("--expect-database", metavar="USER@DATABASE:PORT",
                    help="fingerprint required by --apply")
    ap.add_argument("--limit", type=int, default=0,
                    help="resume at most N runs (0 = no limit)")
    args = ap.parse_args()

    from app import db, intelligence, research_worker

    with db.session() as conn:
        with conn.cursor() as cur:
            fingerprint = _database_fingerprint(cur)
            cur.execute(_SELECT, {"kinds": list(research_worker.KINDS)})
            rows = [dict(zip([d.name for d in cur.description], r))
                    for r in cur.fetchall()]

    if args.apply and args.expect_database != fingerprint:
        ap.error(f"refusing to apply: database is {fingerprint}, "
                 f"expected {args.expect_database}")

    # One run per topic: the first row seen is the most advanced (ORDER BY).
    chosen: dict[str, dict] = {}
    skipped = {"topic_done": 0, "topic_active": 0, "later_attempt": 0, "no_user": 0}
    for row in rows:
        if row["topic_id"] in chosen:
            skipped["later_attempt"] += 1
        elif row["topic_active"]:
            skipped["topic_active"] += 1
        elif int(row["topic_ideas"] or 0) > 0:
            skipped["topic_done"] += 1
        elif not row["user_id"]:
            skipped["no_user"] += 1
        else:
            chosen[row["topic_id"]] = row

    print(f"database: {fingerprint}")
    print(f"attention_required runs: {len(rows)}")
    print(f"  already have ideas on the topic : {skipped['topic_done']}")
    print(f"  topic already running/queued     : {skipped['topic_active']}")
    print(f"  a later attempt is preferred     : {skipped['later_attempt']}")
    print(f"  no owner to resume as            : {skipped['no_user']}")
    print(f"eligible to resume: {len(chosen)}")

    backup_path = ROOT / "backups" / (
        f"attention-runs-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path.write_text(json.dumps(
        [{k: v for k, v in row.items() if k != "counters"} | {"counters": row["counters"]}
         for row in chosen.values()], indent=2, default=str))

    resumed = 0
    for row in chosen.values():
        print(f"  {row['id']}  topic={row['topic_id']}  "
              f"checkpoints={row['checkpoints']}  ideas={row['ideas_count']}")
        if not args.apply:
            continue
        if args.limit and resumed >= args.limit:
            break
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(_COUNTER_RESET, {
                        "id": row["id"],
                        "patch": json.dumps({
                            "auto_resumes": 0, "stalled_resumes": 0,
                            "progress_at_resume": None,
                            "resume_after_epoch": 0.0,
                            "recovered_from_attention": True,
                        }),
                    })
            intelligence.resume_topic_run(row["id"], {"id": row["user_id"]})
        except ValueError as exc:
            print(f"    skipped: {exc}")
            continue
        resumed += 1

    print(f"{'resumed' if args.apply else 'would resume'}: {resumed}")
    print(f"backup: {backup_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
