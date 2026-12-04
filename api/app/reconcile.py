"""Independent execution reconciliation.

Read-only ``inventory()`` first: it counts the conditions that make the dashboard
lie (orphaned children, stale leases, duplicate pending inference, amplified
attempts, expired workflows, stale model loads). ``reconcile()`` then applies the
safe fixes.

Rules kept here:
- Never delete research, scripts or evidence. Only job/run *state* changes.
- A terminal parent cannot leave queued children behind.
- A stale lease returns to the queue; it is never silently dropped.
- A queue entry past its own deadline fails honestly, except a renewable
  inference call: the worker protocol renews a queued call until its admission
  ceiling, so reconcile leaves those to ``worker_protocol.expire_overdue_jobs``
  and only abandons one that has been waiting longer than that ceiling.
- Historical rows stay for History/Operations; nothing is erased to make the
  dashboard look cleaner.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import db
from .users import audit, require_admin

router = APIRouter()

# A parent in one of these states will never execute again.
TERMINAL = ("done", "failed", "cancelled", "interrupted",
            "budget_exhausted", "partially_completed")
# research_runs statuses that can still move. A run past its deadline in one of
# these is expired work, not work in progress.
LIVE_WORKFLOW = ("running", "waiting")
# A running job whose lease/heartbeat is older than this is abandoned.
STALE_RUNNING_SECONDS = 15 * 60
# Mirror worker_protocol.QUEUE_HARD_CEILING_SECONDS. A queued inference call is
# renewed until this admission age; killing it at its generation deadline would
# discard a call a device may still pick up.
QUEUE_ADMISSION_CEILING_SECONDS = 24 * 60 * 60
# Typed model-call rows (TEXT_INFERENCE / CREATIVE_INFERENCE). Research jobs
# carry API_RESEARCH; media jobs carry a media capability or NULL.
INFERENCE_CAPABILITY_SQL = "capability LIKE '%%INFERENCE%%'"


def inventory(cur) -> dict:
    """Counts only. Changes nothing."""
    cur.execute(
        """SELECT count(*) FROM jobs j JOIN research_runs r
             ON r.id::text = j.payload->>'run_id'
           WHERE r.status = ANY(%s) AND j.state IN ('queued','running')""",
        (list(TERMINAL),),
    )
    orphaned = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM jobs WHERE state='running' AND "
        "coalesce(lease_expires_at, heartbeat_at) "
        "< now() - make_interval(secs => %s)",
        (STALE_RUNNING_SECONDS,),
    )
    stale = int(cur.fetchone()[0])
    cur.execute(
        """SELECT count(*) FROM (
             SELECT idempotency_key FROM jobs
             WHERE state IN ('queued','running') AND idempotency_key IS NOT NULL
             GROUP BY idempotency_key HAVING count(*) > 1) d""",
    )
    duplicates = int(cur.fetchone()[0])
    cur.execute("SELECT count(*) FROM jobs WHERE attempts > 8")
    amplified = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM jobs WHERE state='queued' AND kind LIKE '%INFERENCE%'")
    queued_inference = int(cur.fetchone()[0])
    # A non-inference queue entry past its deadline can never be finished in
    # time. Inference calls are excluded on purpose: their deadline is a
    # generation window the worker protocol renews while they wait.
    cur.execute(
        "SELECT count(*) FROM jobs WHERE state='queued' "
        "AND capability NOT LIKE '%INFERENCE%' "
        "AND (payload->>'deadline_epoch') IS NOT NULL "
        "AND (payload->>'deadline_epoch')::float8 < extract(epoch from now())"
    )
    expired_queued = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM jobs WHERE state='queued' "
        "AND " + INFERENCE_CAPABILITY_SQL + " "
        "AND (payload->>'deadline_epoch')::float8 < extract(epoch from now()) "
        "AND (payload->>'enqueued_epoch')::float8 "
        "    <= extract(epoch from now()) - %s",
        (QUEUE_ADMISSION_CEILING_SECONDS,),
    )
    abandoned_inference = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM jobs WHERE state IN ('queued','running') "
        "AND payload->>'warm' = 'true' "
        "AND (payload->>'deadline_epoch')::float8 < extract(epoch from now())"
    )
    stale_warmups = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM research_runs r WHERE r.status = ANY(%s) "
        "AND (r.counters->>'deadline_epoch') IS NOT NULL "
        "AND (r.counters->>'deadline_epoch')::float8 < extract(epoch from now()) "
        "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = r.job_id "
        "  AND j.state = 'running' "
        "  AND j.heartbeat_at > now() - interval '15 minutes')",
        (list(LIVE_WORKFLOW),),
    )
    expired_workflows = int(cur.fetchone()[0])
    # A proxy for "completed output no live consumer can still fetch": the
    # call finished with text and its run already ended over an hour ago.
    # It is a storage/retention signal, not proof a result was never read.
    cur.execute(
        "SELECT count(*) FROM jobs j WHERE j.state = 'done' "
        "AND " + INFERENCE_CAPABILITY_SQL + " AND j.result ? 'output' "
        "AND j.updated_at < now() - interval '1 hour' "
        "AND (j.payload->>'run_id' IS NULL OR EXISTS ("
        "  SELECT 1 FROM research_runs r WHERE r.id::text = j.payload->>'run_id' "
        "  AND r.status = ANY(%s)))",
        (list(TERMINAL),),
    )
    unconsumed = int(cur.fetchone()[0])
    return {
        "orphaned_children": orphaned,
        "stale_running": stale,
        "duplicate_pending_inference": duplicates,
        "amplified_attempts": amplified,
        "queued_inference": queued_inference,
        "expired_queued": expired_queued,
        "abandoned_inference": abandoned_inference,
        "stale_warmups": stale_warmups,
        "expired_workflows": expired_workflows,
        "unconsumed_results": unconsumed,
        "stale_running_seconds": STALE_RUNNING_SECONDS,
        "queue_admission_ceiling_seconds": QUEUE_ADMISSION_CEILING_SECONDS,
    }


def reconcile(cur, *, dry_run: bool = True) -> dict:
    """Safe fixes. With dry_run, report what would change and change nothing.

    The caller owns the transaction; this function only issues statements.
    """
    inv = inventory(cur)
    result = {"dry_run": dry_run, "before": inv, "actions": {}}

    # 0. A live run whose deadline already passed is expired work. Mark it first
    #    so its queued children are caught by the terminal-parent rule below.
    cur.execute(
        "UPDATE research_runs r SET status = 'budget_exhausted', "
        "error = 'expired: the run deadline passed before it could finish', "
        "finished_at = now() "
        "WHERE r.status = ANY(%s) "
        "AND (r.counters->>'deadline_epoch') IS NOT NULL "
        "AND (r.counters->>'deadline_epoch')::float8 < extract(epoch from now()) "
        "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = r.job_id "
        "  AND j.state = 'running' "
        "  AND j.heartbeat_at > now() - interval '15 minutes') "
        "RETURNING r.id",
        (list(LIVE_WORKFLOW),),
    )
    result["actions"]["expired_workflows"] = len(cur.fetchall())

    # 1. Queued children of a terminal parent: cancel the queue entry only.
    cur.execute(
        """UPDATE jobs j SET state='cancelled',
             error='parent reached a terminal state; queued work cancelled',
             locked_by=NULL, updated_at=now()
           WHERE j.state='queued'
             AND EXISTS (SELECT 1 FROM research_runs r
                         WHERE r.id::text = j.payload->>'run_id'
                           AND r.status = ANY(%s))
           RETURNING j.id""",
        (list(TERMINAL),),
    )
    result["actions"]["cancelled_orphaned_children"] = len(cur.fetchall())

    # 2. A running job with an expired lease returns to the queue, honestly.
    # API_RESEARCH / lab / intel jobs have their own reapers and attempt_id
    # fencing; bumping attempts here would double-count parks and fight those
    # paths. Only device/media work (capability NULL or *INFERENCE*) is
    # requeued globally.
    cur.execute(
        """UPDATE jobs SET state='queued', locked_by=NULL, attempts=attempts + 1,
             available_at=now(), updated_at=now()
           WHERE state='running'
             AND coalesce(capability, '') <> 'API_RESEARCH'
             AND coalesce(lease_expires_at, heartbeat_at)
                 < now() - make_interval(secs => %s)
           RETURNING id""",
        (STALE_RUNNING_SECONDS,),
    )
    result["actions"]["requeued_stale_running"] = len(cur.fetchall())

    # 3. A non-inference queued job whose own deadline already passed can never
    #    be finished in time; fail it honestly instead of letting it sit forever.
    cur.execute(
        """UPDATE jobs SET state='failed', locked_by=NULL,
             error='expired: the deadline passed while this job was queued',
             updated_at=now()
           WHERE state='queued' AND capability NOT LIKE '%INFERENCE%'
             AND (payload->>'deadline_epoch') IS NOT NULL
             AND (payload->>'deadline_epoch')::float8 < extract(epoch from now())
           RETURNING id"""
    )
    result["actions"]["expired_queued"] = len(cur.fetchall())

    # 4. An inference call nobody started within the admission ceiling is
    #    abandoned, matching worker_protocol.expire_overdue_jobs.
    cur.execute(
        """UPDATE jobs SET state='failed', locked_by=NULL,
             error='no device started this call within 24 hours',
             updated_at=now()
           WHERE state='queued' AND """ + INFERENCE_CAPABILITY_SQL + """
             AND (payload->>'deadline_epoch')::float8 < extract(epoch from now())
             AND (payload->>'enqueued_epoch')::float8
                 <= extract(epoch from now()) - %s
           RETURNING id""",
        (QUEUE_ADMISSION_CEILING_SECONDS,),
    )
    result["actions"]["abandoned_inference"] = len(cur.fetchall())

    # 5. Duplicate pending inference: the identical request (same idempotency
    #    key) is already queued or running. Keep the most useful one — a running
    #    call first, then the oldest queued — and cancel the rest.
    cur.execute(
        """UPDATE jobs j SET state='cancelled', locked_by=NULL,
             error='duplicate inference request; the identical job is already queued',
             updated_at=now()
           WHERE j.state IN ('queued','running') AND j.idempotency_key IS NOT NULL
             AND j.id NOT IN (
               SELECT id FROM (
                 SELECT DISTINCT ON (idempotency_key) id FROM jobs
                 WHERE state IN ('queued','running') AND idempotency_key IS NOT NULL
                 ORDER BY idempotency_key, (state='running') DESC, available_at, id
               ) keep)
           RETURNING j.id"""
    )
    result["actions"]["cancelled_duplicate_inference"] = len(cur.fetchall())

    # 6. A model warm-up whose load window passed is stale: the model may have
    #    been evicted since, and the device should not spend a slot on it.
    cur.execute(
        """UPDATE jobs SET state='cancelled', locked_by=NULL,
             error='stale model warm-up; its load window passed',
             updated_at=now()
           WHERE state IN ('queued','running') AND payload->>'warm' = 'true'
             AND (payload->>'deadline_epoch')::float8 < extract(epoch from now())
           RETURNING id"""
    )
    result["actions"]["cancelled_stale_warmups"] = len(cur.fetchall())
    return result


@router.get("/admin/reconcile")
def reconcile_inventory(request: Request):
    """Dry-run inventory. Changes nothing."""
    require_admin(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            return {"dry_run": True, "inventory": inventory(cur)}


@router.post("/admin/reconcile")
def reconcile_apply(request: Request, dry_run: bool = True):
    """Apply the safe fixes. dry_run defaults to true; pass false to commit."""
    admin = require_admin(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT reconcile_apply")
            try:
                out = reconcile(cur, dry_run=dry_run)
            except Exception:
                cur.execute("ROLLBACK TO SAVEPOINT reconcile_apply")
                raise
            if dry_run:
                cur.execute("ROLLBACK TO SAVEPOINT reconcile_apply")
            else:
                cur.execute("RELEASE SAVEPOINT reconcile_apply")
    audit(admin["id"], "admin.reconcile", "job", "",
           {"dry_run": dry_run, "actions": out["actions"]})
    return out
