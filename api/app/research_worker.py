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

import contextlib
import json
import os
import random
import threading
import time
import traceback

from . import db
from . import golden_time
from . import scheduler as _scheduler

# Single source of truth for the queue contract. Every producer and matcher
# of a research kind must import these; never spell the string again.
JOB_CONTRACT_VERSION = 2
KIND_TOPIC = f"research_topic.v{JOB_CONTRACT_VERSION}"
KIND_DEEPEN = f"research_deepen.v{JOB_CONTRACT_VERSION}"
# Durable script writing: the same queue, lease and checkpoint machinery as a
# research run, so a script survives an API restart, a worker disconnect or an
# agent terminating. It used to run on a thread inside the API process.
KIND_SCRIPT = f"script_write.v{JOB_CONTRACT_VERSION}"
# The packaging half of a saved script (thumbnail, titles, description, effort).
# Its own kind so a busy device queues it instead of the inline call being
# swallowed: it resumes when a heavy slot frees, and it is idempotent per
# script version.
KIND_PACKAGE = f"script_package.v{JOB_CONTRACT_VERSION}"
# Channel intelligence (channel_context.py, daily_pipeline.py). Same queue,
# same fences and the same concurrency cap: an audit holds a slot only for its
# bounded reads and its one model call, and the daily pipeline holds one only
# for a short step, then parks while its topic runs use the slots.
KIND_AUDIT = f"channel_audit.v{JOB_CONTRACT_VERSION}"
KIND_DAILY = f"channel_daily.v{JOB_CONTRACT_VERSION}"
# Mission 023: one durable action the production Brain asked for. Same runner,
# same contract, same fencing; a separate pool so a long analysis never blocks
# a script the creator is waiting for.
KIND_PRODUCTION = f"production_action.v{JOB_CONTRACT_VERSION}"
CHANNEL_KINDS = (KIND_AUDIT, KIND_DAILY)
KINDS = (KIND_TOPIC, KIND_DEEPEN, KIND_SCRIPT, KIND_PACKAGE) + CHANNEL_KINDS + (KIND_PRODUCTION,)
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
# A job claimed this many times without ever finishing is a poison job: it
# crashes or hangs its process, so every requeue path (the reaper, reconcile,
# boot recovery) would hand it out forever. The claim refuses it and the
# reaper fails it, visibly. Above MAX_RETRIES so ordinary failures, which
# fail() closes at MAX_RETRIES, never reach it.
POISON_ATTEMPTS = 6
# Errors that are a property of the job or the code, not of the moment: a
# retry four times with backoff cannot help, it only delays the honest answer.
PERMANENT_ERRORS = (KeyError, TypeError, AttributeError, NotImplementedError)
# How many times a run may park waiting for a device before it is failed as
# unstartable. Each park frees the slot and resumes from the last checkpoint;
# the cap only stops a run nobody can ever execute.
MAX_PARKS = 24
# A channel daily parent parks while its own topic runs work. Its wait is bound
# by the report deadline (6-60 min) and `enforce_deadlines` wakes it there, so
# the device cap above (24 parks at 20 s = 8 min) would fail a 15-minute
# edition before its own deadline. 200 parks at 20 s covers the 60-minute max.
DAILY_PARK_LIMIT = 200
# A topic run parked because the machine cannot carry a model call is in the
# same position: it is executable when resources return, so its resource parks
# must not count against the device cap (24 parks at 20 s failed a run after 8
# minutes on battery). Its own deadline and mission lifetime bound it.
RESOURCE_PARK_LIMIT = 200
# Slot pools (see scheduler.py and docs/execution-scheduling-2026-12-03.md).
# D1: one slot per deployment let a run waiting 13+ minutes for an absent
# device block every other account's research, and 150 queued channel audits
# sat ahead of a research run. Research (topic, deepen, daily steps) now has
# `research_concurrency` slots (default 4) and channel audits their own pool;
# a run whose model call no device picks up parks and frees its slot. The
# device itself still runs one model call at a time (one heavy slot per
# device), so concurrent runs share it in claim order without ever stacking
# requests inside Ollama. Each pool's cap is exact (claim under a lock).
RESEARCH_POOL_KINDS = (KIND_TOPIC, KIND_DEEPEN, KIND_DAILY)
# Kinds whose own execution is retrieval, context preparation or a short
# database step. The expensive model calls inside them are gated at their own
# stage boundary (intelligence._check_resources), so a loaded or battery-powered
# machine still gathers and keeps evidence instead of deferring the whole run.
# A channel_daily parent is database-only; a topic run defers only its model
# stages. This is the producer/consumer contract: the scheduler already starts
# daily editions with the lightweight class, so the worker must not re-defer the
# job it just created (Mission 030.1: the parent sat at await_context while the
# machine was loaded and the edition expired with zero ideas).
LIGHTWEIGHT_KINDS = (KIND_DAILY, KIND_TOPIC)
# A script is a sequence of model calls on one paired computer, which runs one
# heavy call at a time. Letting eight scripts run at once made every one of them
# park on the device, hit MAX_PARKS and fail (measured 2026-12-06: 41 failed
# script jobs, zero completed). One script at a time finishes; the queue drains.
SCRIPT_POOL_KINDS = (KIND_SCRIPT, KIND_PACKAGE)
AUDIT_POOL_KINDS = (KIND_AUDIT,)
PRODUCTION_POOL_KINDS = (KIND_PRODUCTION,)
CONCURRENCY = _scheduler.research_concurrency()
AUDIT_CONCURRENCY = _scheduler.audit_concurrency()
SCRIPT_CONCURRENCY = _scheduler.script_concurrency()
PRODUCTION_CONCURRENCY = 2
# Serialises claims across threads and replicas so the live-lease count below
# is read after the previous claim committed: the cap is exact, not racy.
CLAIM_LOCK_KEY = 0x52455345  # "RESE"
AUDIT_CLAIM_LOCK_KEY = 0x52455341  # "RESA"
SCRIPT_CLAIM_LOCK_KEY = 0x52455343  # "RESC"
PRODUCTION_CLAIM_LOCK_KEY = 0x50524F44  # "PROD"
POLL_SECONDS = max(0.05, float(os.environ.get("RESEARCH_POLL_SECONDS", "1")))
# A lease is considered stale after WORKER_STALE_SECONDS, so the beat must be
# clearly faster than that or a healthy long job looks dead.
HEARTBEAT_SECONDS = max(5.0, float(os.environ.get("RESEARCH_HEARTBEAT_SECONDS", "20")))
POOLS = {
    "research": (RESEARCH_POOL_KINDS, CONCURRENCY, CLAIM_LOCK_KEY),
    "audit": (AUDIT_POOL_KINDS, AUDIT_CONCURRENCY, AUDIT_CLAIM_LOCK_KEY),
    "script": (SCRIPT_POOL_KINDS, SCRIPT_CONCURRENCY, SCRIPT_CLAIM_LOCK_KEY),
    "production": (PRODUCTION_POOL_KINDS, PRODUCTION_CONCURRENCY,
                   PRODUCTION_CLAIM_LOCK_KEY),
}
_started = False
# One direct connection per runner thread, reused: a fresh TLS connection to
# the managed database measured 2.34 s (2026-12-03), and every claim poll,
# finish, fail and park used to open one.
_local = threading.local()


def _connect():
    # Row locks do not survive PgBouncer transaction pooling; go direct.
    import psycopg

    from .config import settings

    from .db import KEEPALIVE

    return psycopg.connect(settings.direct_url, application_name="api-research",
                           **KEEPALIVE)


class _Reused:
    """``with _session() as conn`` hands out the thread's connection without
    closing it; a broken connection is dropped so the next call reconnects."""

    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self._conn

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            try:
                self._conn.rollback()
            except Exception:  # noqa: BLE001
                pass
            if getattr(self._conn, "closed", True) or exc_type.__module__.startswith("psycopg"):
                try:
                    self._conn.close()
                except Exception:  # noqa: BLE001
                    pass
                _local.conn = None
        return False


def _session():
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(conn, "closed", True):
        conn = _connect()
        _local.conn = conn
    return _Reused(conn)


def _retrying(fn):
    """Run ``fn()`` once more on a fresh connection when the reused one turns
    out dead (the managed database or a NAT closed it while a long run held
    the thread). A failed statement on a dead connection never committed, so
    the retry cannot apply anything twice."""
    import psycopg

    try:
        return fn()
    except psycopg.OperationalError:
        return fn()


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
    """True only for a job this deployment enqueued under this contract.

    Also refuses a job in a production namespace from a non-production runtime,
    even if startup was bypassed (a script, a test harness, an imported worker):
    the namespace check is the fence at the ownership boundary.
    """
    from .config import settings

    body = payload or {}
    return (
        settings.namespace_is_safe
        and body.get("deployment_id") == deployment_id()
        and str(body.get("contract")) == str(JOB_CONTRACT_VERSION)
    )


# Claim priority of research jobs (lower first; scheduler.priority_sql reads
# payload.priority). Work a creator is waiting for goes ahead of work the
# scheduler started on its own, so a background sweep never starves a click.
PRIORITY_INTERACTIVE = _scheduler.PRIORITY_INTERACTIVE
PRIORITY_BACKGROUND = 2
_origin = threading.local()


@contextlib.contextmanager
def background():
    """Research enqueued inside this block is background work (scheduler
    ticks, and the topic runs a background pipeline starts)."""
    previous = getattr(_origin, "background", False)
    _origin.background = True
    try:
        yield
    finally:
        _origin.background = previous


def current_priority() -> int:
    return PRIORITY_BACKGROUND if getattr(_origin, "background", False) \
        else PRIORITY_INTERACTIVE


def in_background() -> bool:
    """True while this thread executes scheduler-started (autonomous) work."""
    return bool(getattr(_origin, "background", False))


def enqueue(cur, kind: str, payload: dict, idempotency_key: str) -> str:
    """Insert one research job under the current contract; returns its id.

    The only supported way to create a research job. It refuses a legacy kind
    so a caller cannot put current work where an old runner would take it.
    The job carries its claim priority (see ``background``).
    """
    if kind not in KINDS:
        raise ValueError(f"not a current research job kind: {kind!r}")
    payload = {**(payload or {})}
    payload.setdefault("priority", current_priority())
    body = json.dumps(stamp(payload))
    # Stable execution identity: the same idempotency key is the same logical
    # execution, so a repeated dispatch (a retry, a second replica, a double
    # click) returns the existing job instead of stacking a duplicate.
    cur.execute(
        "INSERT INTO jobs (kind, capability, payload, idempotency_key) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING "
        "RETURNING id",
        (kind, CAPABILITY, body, idempotency_key),
    )
    row = cur.fetchone()
    if row:
        return str(row[0])
    cur.execute("SELECT id FROM jobs WHERE idempotency_key = %s",
                (idempotency_key,))
    return str(cur.fetchone()[0])


# Claim while fewer than CONCURRENCY live research jobs exist per deployment.
# Live = still heartbeating, so an API recreate cannot stack leases on top of
# orphans that have not been reaped yet: they count until they go quiet.
CLAIM_SQL = """
    UPDATE jobs
       SET state = 'running', locked_by = %s, attempts = attempts + 1,
           attempt_id = gen_random_uuid(),
           heartbeat_at = now(), updated_at = now()
     WHERE id = (
         SELECT j.id FROM jobs j
          WHERE j.kind = ANY(%s) AND j.state = 'queued'
             AND j.available_at <= now()
             AND j.attempts < %s
             AND j.payload->>'deployment_id' = %s
             AND j.payload->>'contract' = %s
             -- Completion first: a creator with an active production action
             -- does not get new autonomous discovery queued ahead of it. A
             -- user-triggered script or audit is not in this kind set.
             AND NOT (
                 j.kind = ANY(%s)
                 AND EXISTS (
                     SELECT 1 FROM production_actions pa
                      WHERE pa.user_id = NULLIF(j.payload->>'user_id','')::uuid
                        AND pa.state IN ('queued','running')
                 )
             )
             AND (
                 SELECT count(*) FROM jobs live
                  WHERE live.kind = ANY(%s)
                    AND live.state = 'running'
                    AND live.payload->>'deployment_id' = %s
                    AND live.payload->>'contract' = %s
                    AND coalesce(live.heartbeat_at, live.updated_at)
                        > now() - make_interval(secs => %s)
             ) < %s
          ORDER BY __PRIORITY__,
                   -- fairness: an account with fewer research jobs running goes first
                   (SELECT count(*) FROM jobs mine
                     WHERE mine.state = 'running' AND mine.capability = j.capability
                       AND mine.payload->>'user_id' = j.payload->>'user_id'),
                   j.available_at, j.id
          FOR UPDATE OF j SKIP LOCKED LIMIT 1
     )
    RETURNING id, kind, payload, attempt_id
""".replace("__PRIORITY__", _scheduler.priority_sql("j"))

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
 RETURNING id, payload->>'run_id' AS run_id, heartbeat_at
"""


def _read(sql: str, params: tuple):
    def attempt():
        with _session() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()
    return _retrying(attempt)


def _credit_reclaimed(rows) -> None:
    """Give a reclaimed run back the time it spent orphaned.

    A job whose worker died mid-run is not doing model work, but its run's
    stored deadline keeps ticking; the run then resumes with the budget already
    spent and dies at the next checkpoint (Mission 028: a 900 s budget, 640 s
    orphaned by an app restart, zero concepts generated). Only the orphaned
    interval is credited, never more than one run budget.
    """
    from datetime import datetime, timezone

    by_run: dict = {}
    for row in rows or []:
        run_id, heartbeat = row[1], row[2]
        if not run_id or heartbeat is None:
            continue
        stale = (datetime.now(timezone.utc) - heartbeat).total_seconds()
        if stale > 0:
            by_run[run_id] = max(by_run.get(run_id, 0.0), stale)
    for run_id, seconds in by_run.items():
        _write(
            "UPDATE research_runs SET counters = counters || jsonb_build_object("
            "'queue_credit_seconds', LEAST("
            "  COALESCE((counters->>'queue_credit_seconds')::numeric, 0) + %s,"
            "  3600)) "
            "WHERE id = %s AND counters ? 'deadline_base_epoch'",
            (round(seconds, 1), str(run_id)),
        )


# Poison jobs the claim now refuses are failed where an operator sees them.
QUARANTINE_SQL = """
    UPDATE jobs SET state = 'failed', locked_by = NULL, updated_at = now(),
           error = 'quarantined: claimed ' || attempts || ' times without finishing '
                   '(the job crashes or hangs its worker); resume the run to retry'
     WHERE kind = ANY(%s) AND state = 'queued' AND attempts >= %s
       AND payload->>'deployment_id' = %s
       AND payload->>'contract' = %s
"""


def _scope() -> tuple:
    return (list(KINDS), deployment_id(), str(JOB_CONTRACT_VERSION))


# Autonomous missions are serialized per deployment: a second topic/deepen run
# waits durably queued instead of sharing the one device, where six concurrent
# runs each burned their 600 s budget queued and produced zero ideas
# (measured 2026-12-06). Interactive and creator-requested script work stays
# eligible, so a person clicking "write script" is never blocked by a mission.
AUTONOMOUS_KINDS = (KIND_TOPIC, KIND_DEEPEN)


def _without_active_autonomous(deployment: str, contract: str,
                               kinds: list) -> list:
    if not any(k in AUTONOMOUS_KINDS for k in kinds):
        return kinds
    try:
        from . import db as _db

        row = _db.read(
            "SELECT 1 FROM jobs WHERE kind = ANY(%s) AND state = 'running' "
            "AND payload->>'deployment_id' = %s "
            "AND payload->>'contract' = %s "
            "AND (payload->>'priority')::int >= %s LIMIT 1",
            (list(AUTONOMOUS_KINDS), deployment, contract, PRIORITY_BACKGROUND),
        )
    except Exception:  # noqa: BLE001 - serialization is an optimisation
        return kinds
    if row:
        return [k for k in kinds if k not in AUTONOMOUS_KINDS]
    return kinds


def claim(worker_id: str, pool: str | None = None):
    """Claim one job of ``pool`` ("research" or "audit") under its exact cap.

    Without ``pool`` every current kind is claimable under the research cap
    (the contract before pools existed; kept for callers and tests)."""
    _, deployment, contract = _scope()
    if pool is None:
        kinds, cap, lock = list(KINDS), CONCURRENCY, CLAIM_LOCK_KEY
    else:
        pool_kinds, cap, lock = POOLS[pool]
        kinds = list(pool_kinds)
    kinds = _without_active_autonomous(deployment, contract, kinds)

    def attempt():
        with _session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (lock,))
                cur.execute(
                    CLAIM_SQL,
                    (worker_id, kinds, POISON_ATTEMPTS, deployment, contract,
                     list(AUTONOMOUS_KINDS), kinds, deployment, contract,
                     LIVE_SECONDS, cap),
                )
                row = cur.fetchone()
                conn.commit()
                return row
    return _retrying(attempt)


# The attempt this thread holds for each job it is executing (its fencing
# token). A thread whose lease was reaped and re-claimed by another worker
# still runs; without the token its finish()/fail() would overwrite the new
# holder's state. Thread-local, so the finish/fail signatures do not change.
_fence = threading.local()


def _hold(job_id: str, attempt_id) -> None:
    held = getattr(_fence, "held", None)
    if held is None:
        held = _fence.held = {}
    if attempt_id:
        held[job_id] = str(attempt_id)
    else:
        held.pop(job_id, None)


def _held(job_id: str) -> str | None:
    return (getattr(_fence, "held", None) or {}).get(job_id)


_FENCE = " AND (%s::uuid IS NULL OR attempt_id = %s::uuid)"


def _lease_lost(job_id: str, action: str) -> None:
    print(f"[research-worker] lease lost on job {job_id}: {action} skipped "
          "(another worker holds it now)", flush=True)


def _write(sql: str, params: tuple) -> None:
    def attempt():
        with _session() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
            conn.commit()
    _retrying(attempt)


def release(job_id: str) -> None:
    """Hand back a job that is not ours, exactly as it was found."""
    _write(
        "UPDATE jobs SET state = 'queued', locked_by = NULL, "
        "attempts = GREATEST(attempts - 1, 0) WHERE id = %s",
        (job_id,),
    )


def _fenced(sql: str, params: tuple, job_id: str, action: str) -> bool:
    """Run an UPDATE ... RETURNING id only while this thread holds the job.
    Returns False (and writes nothing) when the lease was lost."""
    aid = _held(job_id)

    def attempt():
        with _session() as conn:
            with conn.cursor() as cur:
                cur.execute(sql + _FENCE + " RETURNING id", (*params, aid, aid))
                row = cur.fetchone()
            conn.commit()
            return row
    if _retrying(attempt) is None:
        _lease_lost(job_id, action)
        return False
    return True


def finish(job_id: str) -> None:
    _fenced(
        "UPDATE jobs SET state = 'done', locked_by = NULL, "
        "heartbeat_at = now(), updated_at = now() WHERE id = %s",
        (job_id,), job_id, "finish",
    )


def retry_delay(retry_count: int) -> float:
    """Exponential backoff with jitter: 5·2^n seconds (capped at 300) scaled by
    0.75-1.25, so runs that failed together do not retry together."""
    return round(min(300, 5 * (2 ** retry_count)) * random.uniform(0.75, 1.25), 1)


def fail(job_id: str, error: str) -> None:
    """Retry with backoff; after the budget the job fails and the run is resumed
    deliberately from its checkpoints rather than silently redone."""
    def attempt():
        with _session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT retry_count FROM jobs WHERE id = %s", (job_id,))
                row = cur.fetchone()
                retry_count = int(row[0]) if row and row[0] else 0
                delay = retry_delay(retry_count)
                state = "queued" if retry_count < MAX_RETRIES - 1 else "failed"
                aid = _held(job_id)
                cur.execute(
                    "UPDATE jobs SET state = %s, error = %s, retry_count = %s, "
                    "available_at = now() + make_interval(secs => %s), "
                    "locked_by = NULL, updated_at = now() WHERE id = %s"
                    + _FENCE + " RETURNING id",
                    (state, error[-2000:], retry_count + 1, delay, job_id, aid, aid),
                )
                written = cur.fetchone()
            conn.commit()
            return written
    if _retrying(attempt) is None:
        _lease_lost(job_id, "fail")


def fail_now(job_id: str, error: str) -> None:
    """Fail without a retry: the job's run will never execute again."""
    _fenced(
        "UPDATE jobs SET state = 'failed', error = %s, locked_by = NULL, "
        "updated_at = now() WHERE id = %s",
        (error[-2000:], job_id), job_id, "fail_now",
    )


def park(job_id: str, delay_seconds: int | None = None,
         extra: dict | None = None, max_parks: int = MAX_PARKS) -> bool:
    """Re-queue a run that is waiting for a local worker.

    Counts the park on the job. Returns False once ``max_parks`` is reached so
    the caller fails honestly instead of waiting forever; until then a wait is
    never treated as a failure. The slot is free as soon as this commits.
    ``delay_seconds`` is only the fallback: a device claiming or finishing the
    run's model call wakes the job at once (scheduler.wake_run), as does the
    device coming back online.

    ``extra`` merges into the payload, which is how a parked script job carries
    the inference job it was waiting on: without it every requeue asked the
    model again and the answer that eventually arrived was orphaned.

    ``max_parks`` is lowered for a run that nobody can ever execute. A channel
    daily parent is not such a run: it parks while its own topic runs work, and
    ``enforce_deadlines`` wakes it at its report deadline, so its wait is bound
    by that deadline rather than by ``MAX_PARKS`` (24 parks at 20 s is 8 min,
    which failed a 15-minute edition before its own deadline).
    """
    delay = _scheduler.LEGACY_PARK_DELAY_SECONDS if delay_seconds is None \
        else max(1, int(delay_seconds))
    merge = json.dumps(extra or {}, default=str)

    def attempt():
        with _session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE jobs SET state = 'queued', locked_by = NULL, "
                    "available_at = now() + make_interval(secs => %s), "
                    "payload = jsonb_set(payload, '{parks}', "
                    "  to_jsonb(COALESCE((payload->>'parks')::int, 0) + 1)) "
                    "|| %s::jsonb, "
                    # A park is a wait, not a failed attempt: claim() added one
                    # attempt, so put it back. Otherwise a run that parks 24 times
                    # reports 25 "attempts" and looks like retry amplification.
                    "attempts = GREATEST(attempts - 1, 0), "
                    "updated_at = now() "
                    "WHERE id = %s AND COALESCE((payload->>'parks')::int, 0) < %s"
                    + _FENCE + " RETURNING id",
                    (delay, merge, job_id, max_parks, _held(job_id), _held(job_id)),
                )
                row = cur.fetchone()
            conn.commit()
            return row

    try:
        return _retrying(attempt) is not None
    except Exception:  # noqa: BLE001 - the run is still resumable
        return False


def _heartbeat_loop(job_id: str, stop: threading.Event, interval: float) -> None:
    """Keep a long job's lease fresh from its own thread.

    The claim stamped `heartbeat_at` once; a job that spends ten minutes in a
    model call therefore looked stale to any peer (and to the reaper) while it
    was still working. The beat is best-effort: a missed one is not the job's
    failure, and a job whose lease was genuinely lost will fail its own fenced
    writes anyway.
    """
    while not stop.wait(interval):
        try:
            with _session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE jobs SET heartbeat_at = now(), updated_at = now() "
                        "WHERE id = %s AND locked_by IS NOT NULL", (job_id,))
                conn.commit()
        except Exception:  # noqa: BLE001 - the job's own fence reports a lost lease
            return


def run_once(worker_id: str, pool: str | None = None) -> bool:
    row = claim(worker_id) if pool is None else claim(worker_id, pool)
    if row is None:
        return False
    job_id, kind, payload = str(row[0]), row[1], row[2]
    _hold(job_id, row[3] if len(row) > 3 else None)
    # Golden Time admission: a claimed job that the operating mode or the
    # machine's resources cannot take right now goes back to the queue
    # unattempted, instead of running a model call the computer cannot afford.
    allowed, reason = golden_time.admit(
        kind, payload, lightweight=kind in LIGHTWEIGHT_KINDS)
    if not allowed:
        golden_time.defer(job_id)
        golden_time.note_defer(reason or "not admitted")
        _hold(job_id, None)
        return False
    stop = threading.Event()
    beat = threading.Thread(
        target=_heartbeat_loop, args=(job_id, stop, HEARTBEAT_SECONDS),
        name=f"job-heartbeat-{job_id[:8]}", daemon=True)
    beat.start()
    try:
        return _execute_claimed(job_id, kind, payload)
    finally:
        stop.set()
        beat.join(timeout=5)
        _hold(job_id, None)


def _execute_claimed(job_id: str, kind: str, payload: dict) -> bool:
    from . import intelligence

    if kind not in KINDS or not owns(payload):
        # The claim predicate already excludes these; this is the second lock.
        # Another deployment's job is never executed, failed or finished here.
        release(job_id)
        return False
    user_id = (payload or {}).get("user_id")
    if not user_id:
        fail(job_id, "ResearchCancelled: no user on the job")
        return True
    if kind == KIND_PRODUCTION:
        from . import production_actions

        # The early return below skips the generic finish(), so a production
        # job stayed 'running' forever and the reaper re-claimed it in a loop.
        if production_actions.execute(job_id, payload):
            finish(job_id)
        return True
    if kind in CHANNEL_KINDS:
        return _run_channel_job(job_id, kind, payload)
    # A topic run may park cooperatively when its model call is not picked up
    # (no device online, or another run is waiting for this slot): see
    # scheduler.ParkPolicy. Deepen jobs keep the plain wait.
    policy_token = None
    if kind == KIND_TOPIC and _scheduler.park_after_seconds() > 0:
        _, deployment, contract = _scope()
        policy_token = _scheduler.set_park_policy(_scheduler.ParkPolicy(
            job_id=job_id, kinds=RESEARCH_POOL_KINDS + SCRIPT_POOL_KINDS,
            deployment_id=deployment,
            contract=contract, after_seconds=_scheduler.park_after_seconds(),
        ))
    try:
        # The deadline is fixed at admission and persisted on the run; a park or
        # a requeue must never restart it. Queue waiting is credited back by
        # ai.add_queue_credit during the model-call wait, capped, so a parked run
        # resumes with the time it had left.
        if kind == KIND_SCRIPT:
            from . import ideas as _ideas

            _ideas.execute_script_job(job_id, payload)
        elif kind == KIND_PACKAGE:
            from . import ideas as _ideas

            _ideas.execute_package_job(job_id, payload)
        elif kind == KIND_DEEPEN:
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
    except (intelligence.RemotePending, intelligence.RunBudgetSpent) as exc:
        # The run is parked at a checkpoint waiting for a local worker (or its
        # call's wait expired while queued). Re-queue the research job without
        # counting it as a failure; it resumes the same inference job when a
        # device is available (woken at once when a device claims or finishes
        # that job, see scheduler.wake_run).
        reason = getattr(exc, "reason", None)
        # A script job must remember which inference call it parked on: the
        # resume path otherwise asks the model again and the earlier answer,
        # when it arrives, has no caller.
        extra = None
        if kind == KIND_SCRIPT and getattr(exc, "job_id", None):
            extra = {"resume_inference_job": str(exc.job_id)}
        limit = RESOURCE_PARK_LIMIT if reason == "resources" else MAX_PARKS
        if not park(job_id, _scheduler.park_delay(reason), extra=extra,
                    max_parks=limit):
            fail_now(job_id, f"parked {limit} times waiting for a device: {exc}")
    except PERMANENT_ERRORS as exc:
        traceback.print_exc()
        fail_now(job_id, f"permanent: {type(exc).__name__}: {exc}")
    except Exception as exc:
        traceback.print_exc()
        fail(job_id, f"{type(exc).__name__}: {exc}")
    finally:
        if policy_token is not None:
            _scheduler.reset_park_policy(policy_token)
    return True


def _run_channel_job(job_id: str, kind: str, payload: dict) -> bool:
    """One step of a channel audit or daily pipeline.

    The executor returns ``"park"`` while it waits (for a device, or for the
    topic runs it started) and ``"done"`` when the job is over. It persists
    its own checkpoint before it returns or raises, so a retry, a reaped lease
    or an API restart resumes from the last completed stage.
    """
    # A background pipeline's own topic runs stay background work.
    origin = background() if (payload or {}).get("priority") == PRIORITY_BACKGROUND \
        else contextlib.nullcontext()
    try:
        with origin:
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
        limit = DAILY_PARK_LIMIT if kind == KIND_DAILY else MAX_PARKS
        if not park(job_id, max_parks=limit):
            fail_now(job_id, f"parked {limit} times waiting for a device")
    else:
        finish(job_id)
    return True


def reap() -> None:
    """Return a dead worker's lease to the queue so the run can resume."""
    try:
        kinds, deployment, contract = _scope()
        _credit_reclaimed(
            _read(REAP_SQL, (kinds, deployment, contract, STALE_SECONDS)))
        _write(QUARANTINE_SQL, (kinds, POISON_ATTEMPTS, deployment, contract))
    except Exception:
        traceback.print_exc()


def _loop(worker_id: str, pool: str | None = None) -> None:
    while True:
        ran = False
        try:
            ran = run_once(worker_id, pool) if pool else run_once(worker_id)
        except Exception:
            traceback.print_exc()
        if not ran:
            # Idle: poll. After a job, claim again at once so a queue drains
            # without a poll interval between runs.
            time.sleep(POLL_SECONDS)


def start(autonomous: bool = True) -> None:
    """Start the durable runner once per process: one thread per slot.

    ``autonomous`` gates new research/audit missions only. The script pool
    always claims: a queued ``script_write`` / ``script_package`` is a
    creator deliverable, and ``RESEARCH_ENABLED=false`` must not strand it
    (measured 2026-12-06: 7 script jobs sat queued for hours while ideas
    stayed ``generating`` with empty bodies). The reaper always runs too.
    """
    global _started
    if _started:
        return
    _started = True
    pools = (list(POOLS.items()) if autonomous
             else [("script", POOLS["script"]), ("production", POOLS["production"])])
    for pool, (_, size, _) in pools:
        for i in range(size):
            name = f"api-research-{i}" if pool == "research" else f"api-{pool}-{i}"
            threading.Thread(
                target=_loop, args=(name, pool), name=f"research-worker-{pool}-{i}",
                daemon=True,
            ).start()
    threading.Thread(target=_reaper_loop, name="research-reaper", daemon=True).start()


def _reaper_loop() -> None:
    while True:
        time.sleep(30)
        reap()
        try:
            # Read back late model replies and stored concepts. No model call.
            from . import autonomous_recovery

            autonomous_recovery.tick()
        except Exception:
            traceback.print_exc()
