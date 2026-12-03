"""Reconcile stale queue state and list test data. DRY RUN by default.

Run inside an API container (it uses the app's database settings):

    docker cp scripts/ops_reconcile.py clipdesk-api-1:/tmp/ops_reconcile.py
    docker exec -w /app -e PYTHONPATH=/app clipdesk-api-1 python /tmp/ops_reconcile.py
    # apply the safe repairs (never deletes anything):
    docker exec -w /app -e PYTHONPATH=/app clipdesk-api-1 python /tmp/ops_reconcile.py --apply

What it finds:
1. Inference jobs still `queued` past their own deadline (the device would
   refuse them; an older API re-queued them forever).
2. Inference or research jobs `running` whose lease/heartbeat is dead.
3. Research runs `running`/`waiting` with no live job behind them.
4. Test channels (display name starting with "E2E test" or "QA ·") with their
   runs, ideas and jobs — LISTED ONLY. Deleting owner data is never done here.

`--apply` fails the expired/dead jobs and cancels orphaned runs through the
same code path the Cancel button uses. Legitimate work is never touched: a job
with a live lease, a queued job with time left, and every finished run stay as
they are. Historical research is never deleted.
"""
from __future__ import annotations

import argparse
import json

from app import db

INFERENCE = ("TEXT_INFERENCE", "CREATIVE_INFERENCE")


def findings() -> dict:
    out: dict = {}
    out["expired_queued_inference"] = db.read(
        "SELECT id::text, payload->>'kind', left(payload->>'deployment_id', 24), "
        "round(extract(epoch from now()) - (payload->>'deadline_epoch')::float8) "
        "FROM jobs WHERE state = 'queued' AND capability = ANY(%s) "
        "AND (payload->>'deadline_epoch') IS NOT NULL "
        "AND (payload->>'deadline_epoch')::float8 < extract(epoch from now())",
        (list(INFERENCE),),
    )
    out["dead_running_jobs"] = db.read(
        "SELECT id::text, kind, left(coalesce(payload->>'deployment_id', ''), 24), "
        "round(extract(epoch from now() - coalesce(heartbeat_at, updated_at))) "
        "FROM jobs WHERE state = 'running' AND ("
        "  (capability = ANY(%s) AND lease_expires_at IS NOT NULL AND lease_expires_at < now()) "
        "  OR (kind LIKE 'research_%%' AND coalesce(heartbeat_at, updated_at) "
        "      < now() - interval '15 minutes'))",
        (list(INFERENCE),),
    )
    out["orphaned_runs"] = db.read(
        "SELECT r.id::text, r.status, r.stage, "
        "round(extract(epoch from now() - r.created_at) / 60) "
        "FROM research_runs r WHERE r.status IN ('running', 'waiting') "
        "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.payload->>'run_id' = r.id::text "
        "  AND j.state IN ('queued', 'running') "
        "  AND coalesce(j.heartbeat_at, j.updated_at) > now() - interval '15 minutes')",
    )
    out["test_channels"] = db.read(
        "SELECT c.id::text, c.display_name, "
        "(SELECT count(*) FROM research_runs r WHERE r.channel_id = c.id), "
        "(SELECT count(*) FROM video_ideas i WHERE i.channel_id = c.id), "
        "(SELECT count(*) FROM channel_interests x WHERE x.channel_id = c.id), "
        "c.created_at::date FROM creator_channels c "
        "WHERE c.display_name LIKE 'E2E test%%' OR c.display_name LIKE 'QA ·%%' "
        "ORDER BY c.created_at",
    )
    return out


def apply(found: dict) -> dict:
    from app import intelligence

    done = {"jobs_failed": 0, "runs_cancelled": 0}
    with db.session() as conn:
        with conn.cursor() as cur:
            ids = [r[0] for r in found["expired_queued_inference"]] + \
                  [r[0] for r in found["dead_running_jobs"]]
            if ids:
                cur.execute(
                    "UPDATE jobs SET state = 'failed', locked_by = NULL, "
                    "lease_expires_at = NULL, updated_at = now(), "
                    "error = COALESCE(error, 'reconciled: expired or dead lease') "
                    "WHERE id = ANY(%s::uuid[]) AND state IN ('queued', 'running')",
                    (ids,),
                )
                done["jobs_failed"] = cur.rowcount
    for run_id, *_ in found["orphaned_runs"]:
        owner = db.read(
            "SELECT COALESCE(p.user_id::text, j.user_id::text) FROM research_runs r "
            "LEFT JOIN creator_channels c ON c.id = r.channel_id "
            "LEFT JOIN creator_profiles p ON p.id = c.profile_id "
            "LEFT JOIN jobs j ON j.id = r.job_id WHERE r.id = %s", (run_id,))
        user = {"id": owner[0][0] if owner and owner[0][0] else None}
        try:
            intelligence.cancel_topic_run(run_id, user)
            done["runs_cancelled"] += 1
        except ValueError:
            pass
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="repair (never deletes)")
    args = ap.parse_args()
    found = findings()
    report = {k: [list(map(str, r)) for r in v] for k, v in found.items()}
    report["mode"] = "apply" if args.apply else "dry-run"
    if args.apply:
        report["applied"] = apply(found)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
