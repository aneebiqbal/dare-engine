"""Independent execution reconciliation.

Read-only `inventory()` first: it counts the conditions that make the dashboard
lie (orphaned children, stale leases, duplicate pending inference, amplified
attempts). `reconcile()` then applies the safe fixes.

Rules kept here:
- Never delete research, scripts or evidence. Only job *state* changes.
- A terminal parent cannot leave queued children behind.
- A stale lease returns to the queue; it is never silently dropped.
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
# A running job whose lease/heartbeat is older than this is abandoned.
STALE_RUNNING_SECONDS = 15 * 60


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
    cur.execute(
        "SELECT count(*) FROM jobs WHERE state='queued' "
        "AND (payload->>'deadline_epoch') IS NOT NULL "
        "AND (payload->>'deadline_epoch')::float < extract(epoch from now())")
    expired_queued = int(cur.fetchone()[0])
    return {
        "orphaned_children": orphaned,
        "stale_running": stale,
        "duplicate_pending_inference": duplicates,
        "amplified_attempts": amplified,
        "queued_inference": queued_inference,
        "expired_queued": expired_queued,
        "stale_running_seconds": STALE_RUNNING_SECONDS,
    }


def reconcile(cur, *, dry_run: bool = True) -> dict:
    """Safe fixes. With dry_run, report what would change and change nothing.

    The caller owns the transaction; this function only issues statements.
    """
    inv = inventory(cur)
    result = {"dry_run": dry_run, "before": inv, "actions": {}}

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
    cur.execute(
        """UPDATE jobs SET state='queued', locked_by=NULL, attempts=attempts + 1,
             available_at=now(), updated_at=now()
           WHERE state='running'
             AND coalesce(lease_expires_at, heartbeat_at)
                 < now() - make_interval(secs => %s)
           RETURNING id""",
        (STALE_RUNNING_SECONDS,),
    )
    result["actions"]["requeued_stale_running"] = len(cur.fetchall())

    # 3. A queued job whose own deadline already passed can never be finished in
    #    time; fail it honestly instead of letting it sit in the queue forever.
    cur.execute(
        """UPDATE jobs SET state='failed', locked_by=NULL,
             error='expired: the deadline passed while this job was queued',
             updated_at=now()
           WHERE state='queued' AND (payload->>'deadline_epoch') IS NOT NULL
             AND (payload->>'deadline_epoch')::float < extract(epoch from now())
           RETURNING id"""
    )
    result["actions"]["expired_queued"] = len(cur.fetchall())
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
