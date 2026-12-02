"""Durable research runner, backed by the existing Postgres job queue.

Claims are atomic (``FOR UPDATE SKIP LOCKED``), every checkpoint refreshes the
lease heartbeat, and a crashed lease returns to the queue. Running in the API
process keeps retrieval, the shared AI client and the evidence store together;
several API replicas may run this loop without claiming the same job twice.
"""
from __future__ import annotations

import os
import threading
import time
import traceback
from contextlib import closing

from . import db

KINDS = ("research_topic", "research_deepen")
STALE_SECONDS = int(os.environ.get("RESEARCH_STALE_SECONDS", "600"))
MAX_RETRIES = 4
CONCURRENCY = max(1, int(os.environ.get("RESEARCH_CONCURRENCY", "1")))
POLL_SECONDS = max(0.05, float(os.environ.get("RESEARCH_POLL_SECONDS", "1")))
_started = False


def _connect():
    # Row locks do not survive PgBouncer transaction pooling; go direct.
    import psycopg

    from .config import settings

    return psycopg.connect(settings.direct_url, application_name="api-research")


def claim(worker_id: str):
    with closing(_connect()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE jobs
                   SET state = 'running', locked_by = %s, attempts = attempts + 1,
                       heartbeat_at = now(), updated_at = now()
                 WHERE id = (
                     SELECT id FROM jobs
                      WHERE kind = ANY(%s) AND state = 'queued'
                         AND available_at <= now()
                      ORDER BY available_at, id
                      FOR UPDATE SKIP LOCKED LIMIT 1
                 )
                RETURNING id, kind, payload
                """,
                (worker_id, list(KINDS)),
            )
            row = cur.fetchone()
            conn.commit()
            return row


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
    user_id = (payload or {}).get("user_id")
    if not user_id:
        fail(job_id, "ResearchCancelled: no user on the job")
        return True
    try:
        if kind == "research_deepen":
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
    except intelligence.RemotePending:
        # The run is parked at a checkpoint waiting for a local worker. Re-queue
        # the research job without counting it as a failure; it resumes the same
        # inference job when a device is available.
        park(job_id)
    except Exception as exc:
        traceback.print_exc()
        fail(job_id, f"{type(exc).__name__}: {exc}")
    return True


def reap() -> None:
    """Return a dead worker's lease to the queue so the run can resume."""
    try:
        with closing(_connect()) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE jobs SET state = 'queued', locked_by = NULL
                     WHERE kind = ANY(%s) AND state = 'running'
                       AND (
                         (heartbeat_at IS NOT NULL
                          AND heartbeat_at < now() - make_interval(secs => %s))
                         OR (heartbeat_at IS NULL
                             AND updated_at < now() - interval '15 minutes')
                       )
                    """,
                    (list(KINDS), STALE_SECONDS),
                )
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
