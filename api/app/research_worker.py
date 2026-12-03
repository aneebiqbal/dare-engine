"""Durable research runner, backed by the existing Postgres job queue.

Claims are atomic (``FOR UPDATE SKIP LOCKED``), every checkpoint refreshes the
lease heartbeat, and a crashed lease returns to the queue. Running in the API
process keeps retrieval, the shared AI client and the evidence store together;
several API replicas may run this loop without claiming the same job twice.

Runtime isolation
-----------------
More than one application version can be attached to the same database. Every
runner released before this contract claims ``kind IN ('research_topic',
'research_deepen')`` and its reaper resets ``running`` rows of those kinds, so a
filter added only here would not stop an old process from taking current work.
Three independent fences keep the runtimes apart:

1. **Versioned kinds.** Current jobs are ``research_topic.v2`` and
   ``research_deepen.v2``. No released predicate matches them, so an old
   runner can neither claim nor reap them.
2. **Capability.** Current research jobs carry ``capability = 'API_RESEARCH'``.
   The media worker (since the worker protocol) claims and boot-resets only
   ``capability IS NULL`` rows, and a paired device claims only a capability it
   advertises for its own ``user_id``; neither can take a research job.
3. **Deployment namespace.** The payload carries ``deployment_id`` and
   ``contract``. This runner claims and reaps only rows stamped with its own
   values, so two current deployments on one database stay separate too.

The legacy kinds are never claimed here: an old deployment keeps creating them
(its scheduler and its users) and they remain that deployment's work.
"""
from __future__ import annotations

import json
import os
import threading
import time
import traceback
from contextlib import closing

from . import db

# Single source of truth for the queue contract. Every producer and matcher
# of a research kind must import these; never spell the string again.
JOB_CONTRACT_VERSION = 2
KIND_TOPIC = f"research_topic.v{JOB_CONTRACT_VERSION}"
KIND_DEEPEN = f"research_deepen.v{JOB_CONTRACT_VERSION}"
# Channel intelligence (channel_context.py, daily_pipeline.py). Same queue,
# same fences and the same concurrency cap: an audit holds a slot only for its
# bounded reads and its one model call, and the daily pipeline holds one only
# for a short step, then parks while its topic runs use the slots.
KIND_AUDIT = f"channel_audit.v{JOB_CONTRACT_VERSION}"
KIND_DAILY = f"channel_daily.v{JOB_CONTRACT_VERSION}"
CHANNEL_KINDS = (KIND_AUDIT, KIND_DAILY)
KINDS = (KIND_TOPIC, KIND_DEEPEN) + CHANNEL_KINDS
# What every runner before this contract claims and reaps. Kept only so the
# UI can still label historical rows and tests can prove the fence.
LEGACY_KINDS = ("research_topic", "research_deepen")
TOPIC_KINDS = (KIND_TOPIC, "research_topic")        # current first, then legacy
DEEPEN_KINDS = (KIND_DEEPEN, "research_deepen")
ALL_KINDS = KINDS + LEGACY_KINDS
# Not a device capability: it only makes the row invisible to claimers that
# take `capability IS NULL` work.
CAPABILITY = "API_RESEARCH"
STALE_SECONDS = int(os.environ.get("RESEARCH_STALE_SECONDS", "600"))
# Heartbeats refresh every stage; a recreate leaves the prior lease "running".
# Claim refuses only while a peer heartbeat is fresher than this window, so the
# queue is not blocked for the full STALE_SECONDS after an API restart.
LIVE_SECONDS = max(30, int(os.environ.get("RESEARCH_LIVE_SECONDS", "90")))
MAX_RETRIES = 4
# Research runs that may execute at once per deployment. One by default:
# measured on the owner's Mac (2026-12-03), every model call runs on the one
# device, one at a time; a second concurrent run only interleaves its calls
# with the first, so both finish later and each burns its own deadline while
# queued behind the other. Raise it when more than one device serves the
# queue: the cap below is exact either way.
CONCURRENCY = max(1, int(os.environ.get("RESEARCH_CONCURRENCY", "1")))
# Serialises claims across threads and replicas so the live-lease count below
# is read after the previous claim committed: the cap is exact, not racy.
CLAIM_LOCK_KEY = 0x52455345  # "RESE"
POLL_SECONDS = max(0.05, float(os.environ.get("RESEARCH_POLL_SECONDS", "1")))
_started = False


def _connect():
    # Row locks do not survive PgBouncer transaction pooling; go direct.
    import psycopg

    from .config import settings

    from .db import KEEPALIVE

    return psycopg.connect(settings.direct_url, application_name="api-research",
                           **KEEPALIVE)


def deployment_id() -> str:
    from .config import settings

    return settings.resolved_deployment_id


def stamp(payload: dict) -> dict:
    """Mark a payload as belonging to this deployment and this contract."""
    return {
        **(payload or {}),
        "deployment_id": deployment_id(),
        "contract": JOB_CONTRACT_VERSION,
    }


def owns(payload: dict | None) -> bool:
    """True only for a job this deployment enqueued under this contract."""
    body = payload or {}
    return (
        body.get("deployment_id") == deployment_id()
        and str(body.get("contract")) == str(JOB_CONTRACT_VERSION)
    )


def enqueue(cur, kind: str, payload: dict, idempotency_key: str) -> str:
    """Insert one research job under the current contract; returns its id.

    The only supported way to create a research job. It refuses a legacy kind
    so a caller cannot put current work where an old runner would take it.
    """
    if kind not in KINDS:
        raise ValueError(f"not a current research job kind: {kind!r}")
    cur.execute(
        "INSERT INTO jobs (kind, capability, payload, idempotency_key) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (kind, CAPABILITY, json.dumps(stamp(payload)), idempotency_key),
    )
    return str(cur.fetchone()[0])


# Claim while fewer than CONCURRENCY live research jobs exist per deployment.
# Live = still heartbeating, so an API recreate cannot stack leases on top of
# orphans that have not been reaped yet: they count until they go quiet.
CLAIM_SQL = """
    UPDATE jobs
       SET state = 'running', locked_by = %s, attempts = attempts + 1,
           heartbeat_at = now(), updated_at = now()
     WHERE id = (
         SELECT j.id FROM jobs j
          WHERE j.kind = ANY(%s) AND j.state = 'queued'
             AND j.available_at <= now()
             AND j.payload->>'deployment_id' = %s
             AND j.payload->>'contract' = %s
             AND (
                 SELECT count(*) FROM jobs live
                  WHERE live.kind = ANY(%s)
                    AND live.state = 'running'
                    AND live.payload->>'deployment_id' = %s
                    AND live.payload->>'contract' = %s
                    AND coalesce(live.heartbeat_at, live.updated_at)
                        > now() - make_interval(secs => %s)
             ) < %s
          ORDER BY j.available_at, j.id
          FOR UPDATE OF j SKIP LOCKED LIMIT 1
     )
    RETURNING id, kind, payload
"""

REAP_SQL = """
    UPDATE jobs SET state = 'queued', locked_by = NULL
     WHERE kind = ANY(%s) AND state = 'running'
       AND payload->>'deployment_id' = %s
       AND payload->>'contract' = %s
       AND (
         (heartbeat_at IS NOT NULL
          AND heartbeat_at < now() - make_interval(secs => %s))
         OR (heartbeat_at IS NULL
             AND updated_at < now() - interval '15 minutes')
       )
"""


def _scope() -> tuple:
    return (list(KINDS), deployment_id(), str(JOB_CONTRACT_VERSION))


def claim(worker_id: str):
    kinds, deployment, contract = _scope()
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (CLAIM_LOCK_KEY,))
            cur.execute(
                CLAIM_SQL,
                (worker_id, kinds, deployment, contract,
                 kinds, deployment, contract, LIVE_SECONDS, CONCURRENCY),
            )
            row = cur.fetchone()
            conn.commit()
            return row


def release(job_id: str) -> None:
    """Hand back a job that is not ours, exactly as it was found."""
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'queued', locked_by = NULL, "
                "attempts = GREATEST(attempts - 1, 0) WHERE id = %s",
                (job_id,),
            )
        conn.commit()


def finish(job_id: str) -> None:
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'done', locked_by = NULL, "
                "heartbeat_at = now(), updated_at = now() WHERE id = %s",
                (job_id,),
            )
        conn.commit()


def fail(job_id: str, error: str) -> None:
    """Retry with backoff; after the budget the job fails and the run is resumed
    deliberately from its checkpoints rather than silently redone."""
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT retry_count FROM jobs WHERE id = %s", (job_id,))
            row = cur.fetchone()
            retry_count = int(row[0]) if row and row[0] else 0
            delay = min(300, 5 * (2 ** retry_count))
            state = "queued" if retry_count < MAX_RETRIES - 1 else "failed"
            cur.execute(
                "UPDATE jobs SET state = %s, error = %s, retry_count = %s, "
                "available_at = now() + make_interval(secs => %s), "
                "locked_by = NULL, updated_at = now() WHERE id = %s",
                (state, error[-2000:], retry_count + 1, delay, job_id),
            )
        conn.commit()


def fail_now(job_id: str, error: str) -> None:
    """Fail without a retry: the job's run will never execute again."""
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'failed', error = %s, locked_by = NULL, "
                "updated_at = now() WHERE id = %s",
                (error[-2000:], job_id),
            )
        conn.commit()


def park(job_id: str) -> None:
    """Re-queue a run that is waiting for a local worker, without a retry count."""
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'queued', locked_by = NULL, "
                "available_at = now() + interval '20 seconds', updated_at = now() "
                "WHERE id = %s",
                (job_id,),
            )
        conn.commit()


def run_once(worker_id: str) -> bool:
    from . import intelligence

    row = claim(worker_id)
    if row is None:
        return False
    job_id, kind, payload = str(row[0]), row[1], row[2]
    if kind not in KINDS or not owns(payload):
        # The claim predicate already excludes these; this is the second lock.
        # Another deployment's job is never executed, failed or finished here.
        release(job_id)
        return False
    user_id = (payload or {}).get("user_id")
    if not user_id:
        fail(job_id, "ResearchCancelled: no user on the job")
        return True
    if kind in CHANNEL_KINDS:
        return _run_channel_job(job_id, kind, payload)
    try:
        if kind == KIND_DEEPEN:
            intelligence.deepen_idea_job(
                payload["run_id"], payload["idea_id"], {"id": user_id}, job_id=job_id
            )
        else:
            intelligence.execute_topic_run(
                payload["run_id"], payload["topic_id"],
                {"id": user_id}, resume=bool(payload.get("resume")), job_id=job_id,
                mode=(payload or {}).get("mode"),
            )
        finish(job_id)
    except ValueError as exc:
        if "will not run again" in str(exc) or "not found" in str(exc):
            # A cancelled/interrupted (or deleted) run: retrying cannot help and
            # only repeats the refusal four times. Close the job.
            fail_now(job_id, f"ValueError: {exc}")
        else:
            traceback.print_exc()
            fail(job_id, f"ValueError: {exc}")
    except intelligence.RemotePending:
        # The run is parked at a checkpoint waiting for a local worker. Re-queue
        # the research job without counting it as a failure; it resumes the same
        # inference job when a device is available.
        park(job_id)
    except Exception as exc:
        traceback.print_exc()
        fail(job_id, f"{type(exc).__name__}: {exc}")
    return True


def _run_channel_job(job_id: str, kind: str, payload: dict) -> bool:
    """One step of a channel audit or daily pipeline.

    The executor returns ``"park"`` while it waits (for a device, or for the
    topic runs it started) and ``"done"`` when the job is over. It persists
    its own checkpoint before it returns or raises, so a retry, a reaped lease
    or an API restart resumes from the last completed stage.
    """
    try:
        if kind == KIND_AUDIT:
            from . import channel_context

            outcome = channel_context.execute_audit_job(job_id, payload)
        else:
            from . import daily_pipeline

            outcome = daily_pipeline.execute_job(job_id, payload)
    except Exception as exc:
        traceback.print_exc()
        fail(job_id, f"{type(exc).__name__}: {exc}")
        return True
    if outcome == "park":
        park(job_id)
    else:
        finish(job_id)
    return True


def reap() -> None:
    """Return a dead worker's lease to the queue so the run can resume."""
    try:
        with closing(_connect()) as conn:
            with conn.cursor() as cur:
                kinds, deployment, contract = _scope()
                cur.execute(REAP_SQL, (kinds, deployment, contract, STALE_SECONDS))
            conn.commit()
    except Exception:
        traceback.print_exc()


def _loop(worker_id: str) -> None:
    while True:
        try:
            run_once(worker_id)
        except Exception:
            traceback.print_exc()
        time.sleep(POLL_SECONDS)


def start() -> None:
    """Start the durable runner once per process."""
    global _started
    if _started:
        return
    _started = True
    for i in range(CONCURRENCY):
        threading.Thread(
            target=_loop, args=(f"api-research-{i}",), name=f"research-worker-{i}",
            daemon=True,
        ).start()
    threading.Thread(target=_reaper_loop, name="research-reaper", daemon=True).start()


def _reaper_loop() -> None:
    while True:
        time.sleep(30)
        reap()
