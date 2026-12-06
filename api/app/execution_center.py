"""Execution Center: one persistent view of what ClipDesk is doing.

Parent workflow (a research run) -> child tasks (its research job on the
server and every model call it sent to a device), each with the logical
agent, skill, actual model, device, stage, elapsed time, remaining budget,
queue position, provider calls, artifacts and the real error text.

Why this exists (root causes, measured 2026-12-03 on the shared database):

1. A run's "child" in /dashboard/activity is only its *currently* queued or
   running inference job. Consecutive model calls of one run are 7-8 s apart
   (docs/model-benchmark-2026-12-03.md), so every few 4 s polls the child is
   null: the child row and its "Watch the AI write" panel unmount, and the
   next call starts from an empty text. That is "live output disappears" and
   "indicators appear and vanish".
2. Jobs created by the production deployment for script stages carry no
   ``run_id`` (64 of 138 inference jobs in two days; 29 created while a
   research run was active). The dashboard then guesses the parent ("the
   owner's newest inference after the run"), so with several runs active the
   same job is shown under every run and moves between them.
3. Every queued model call is recorded as ``model_loading``; most were not
   loads (load_ms under 20 ms). See research_events.relabel.

Here nothing is guessed and nothing vanishes: children are matched by exact
``payload.run_id`` only (unlinked model calls are listed apart), finished and
failed children stay in the list, finished parents stay for
``HISTORY_MINUTES``, and the generated text of each child is read back from
the server (``jobs.result``: live text while running, final output after),
so a reconnect or page refresh replays it. Internal model reasoning
(``<think>`` blocks) is removed, and obvious credentials are redacted.

Transport: ``GET /me/execution`` (poll) and ``GET /me/execution/stream``
(SSE, ``Last-Event-ID`` replay). Both read the same snapshot function.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from . import db, research_events
from .users import audit, current_user

router = APIRouter()

HISTORY_MINUTES = 180
MAX_HISTORY_MINUTES = 24 * 60
MAX_PARENTS = 30
CHILD_LIMIT = 40
NARRATION_MAX = 6000
SNAPSHOT_TTL = 1.5
STREAM_TICK = 2.0
LIVE_STATUSES = ("running", "waiting", "paused")
RETRYABLE = ("failed", "interrupted", "cancelled", "budget_exhausted",
             "attention_required")
INFERENCE_KINDS = ("TEXT_INFERENCE", "CREATIVE_INFERENCE")

# Logical agent and skill per model task. Unknown tasks are shown by name.
TASKS: dict[str, tuple[str, str]] = {
    "topic_candidates": ("Ideation agent", "Original video angles"),
    "topic_candidates_legacy": ("Ideation agent", "Video angles (retry)"),
    "original_angles": ("Ideation agent", "Competing angles"),
    "evidence_plan": ("Fact checker", "Evidence plan"),
    "claim_review": ("Fact checker", "Claim review"),
    "claim_verify": ("Fact checker", "Claim verification"),
    "video_script": ("Script writer", "Script outline"),
    "video_script_part": ("Script writer", "Spoken script"),
    "production_package": ("Producer", "Titles, shots and B-roll"),
    "production_package_fill": ("Producer", "Production package"),
    "studio_hooks": ("Script editor", "Hook options"),
    "studio_beat": ("Script editor", "Beat rewrite"),
    "channel_context": ("Channel analyst", "Channel audit"),
    "warmup": ("Model loader", "Load the model before it is needed"),
}
STAGES = {
    "queued": "Queued", "plan": "Planning the research",
    "retrieve": "Retrieving sources", "demand": "Measuring demand",
    "cluster": "Clustering evidence", "gap": "Looking for gaps",
    "qualify": "Qualifying opportunities", "ideate": "Generating ideas",
    "angle": "Finding angles", "gate": "Applying editorial gates",
    "script": "Writing scripts", "validate": "Checking claims",
    "save": "Saving ideas", "inference": "Waiting on a model call",
}

_THINK = re.compile(r"<think>.*?(</think>|$)", re.S | re.I)
_SECRETS = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|xox[abprs]-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{30,}"
    r"|(?i:bearer)\s+[A-Za-z0-9._\-]{20,}"
    r"|(?i:(?:api[_-]?key|secret|password|token)\s*[=:]\s*)[^\s\"',]{8,})"
)


def clean_text(text) -> str:
    """Generated content only: reasoning blocks removed, credentials masked."""
    if not isinstance(text, str) or not text:
        return ""
    text = _THINK.sub("", text)
    text = _SECRETS.sub("[redacted]", text)
    return text[-NARRATION_MAX:]


def task_meta(task: str | None, capability: str | None = None) -> dict:
    agent, skill = TASKS.get(task or "", (None, None))
    if agent is None:
        if (task or "").startswith("onboarding_"):
            agent, skill = "Onboarding assistant", task[11:].replace("_", " ").capitalize()
        else:
            agent = "AI task"
            skill = (task or (capability or "model call")).replace("_", " ").capitalize()
    return {"agent": agent, "skill": skill}


def _iso(value) -> str | None:
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else value


def _secs(a, b) -> float | None:
    if a is None or b is None:
        return None
    return round(max(0.0, (b - a).total_seconds()), 1)


# ----------------------------------------------------------- run controls

def controls_for(status: str, pause_requested: bool = False) -> dict:
    """Which controls a parent offers. Pure; the routes re-check."""
    live = status in ("running", "waiting")
    return {
        "pause": live and not pause_requested,
        "resume": status in ("paused", "attention_required"),
        # D5: a paused run is cancellable (it used to be refused).
        "cancel": status in LIVE_STATUSES,
        "retry": status in RETRYABLE,
        # D10: guidance only where it can still be applied.
        "guide": status in LIVE_STATUSES,
    }


def _research_kinds() -> list[str]:
    try:
        from .research_worker import KINDS

        return [k for k in KINDS if k.startswith("research_topic")] or ["research_topic.v2"]
    except Exception:  # noqa: BLE001
        return ["research_topic.v2", "research_topic"]


def pause_parked(run_ids: list[str]) -> list[str]:
    """Land a pause on runs parked as ``waiting`` (D4). Returns paused ids.

    A run waiting for a device never reaches a checkpoint: its research job
    re-queues itself every 20 s, the model call it needs is still queued, and
    the pause flag was only read after a completed stage. Here, for runs that
    are ``waiting`` with no executor currently holding their research job:
    1. their queued research job is failed ("paused by owner"), so nothing
       restarts the run behind the owner's back;
    2. the run becomes ``paused`` (pause_requested stays set as a guard).
    The queued model call is kept: Resume re-queues research, which reuses
    that same call instead of paying for it twice. A run whose research job
    is running right now is left alone; its pause lands at the checkpoint or
    on the next call of this function. One transaction.
    """
    if not run_ids:
        return []
    kinds = _research_kinds()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id::text FROM research_runs r WHERE r.id = ANY(%s::uuid[]) "
                "AND r.status = 'waiting' AND NOT EXISTS (SELECT 1 FROM jobs j "
                "  WHERE j.payload->>'run_id' = r.id::text AND j.kind = ANY(%s) "
                "  AND j.state = 'running' "
                "  AND coalesce(j.heartbeat_at, j.updated_at) > now() - interval '90 seconds') "
                "FOR UPDATE OF r",
                (run_ids, kinds),
            )
            ids = [r[0] for r in cur.fetchall()]
            if not ids:
                return []
            cur.execute(
                "UPDATE jobs SET state = 'failed', error = 'paused by owner', "
                "updated_at = now() WHERE state = 'queued' AND kind = ANY(%s) "
                "AND payload->>'run_id' = ANY(%s)",
                (kinds, ids),
            )
            cur.execute(
                "UPDATE research_runs SET status = 'paused', pause_requested = true, "
                "detail = 'Paused while waiting for your computer. Resume continues "
                "from the last checkpoint.' "
                "WHERE id = ANY(%s::uuid[]) AND status = 'waiting' RETURNING id::text",
                (ids,),
            )
            done = [r[0] for r in cur.fetchall()]
    for run_id in done:
        research_events.emit(run_id, "pipeline_waiting",
                             "Paused while waiting for your computer", stage="queued")
    return done


def land_pending_pauses(user: dict) -> list[str]:
    """Runs whose pause was requested and that then parked: pause them now."""
    try:
        rows = db.read(
            "SELECT r.id::text FROM research_runs r "
            "JOIN creator_channels c ON c.id = r.channel_id "
            "JOIN creator_profiles p ON p.id = c.profile_id "
            "WHERE r.status = 'waiting' AND r.pause_requested AND p.user_id = %s",
            (user["id"],),
        )
    except Exception:  # noqa: BLE001 - best effort, the next read retries
        return []
    ids = [r[0] for r in rows]
    if not ids:
        return []
    try:
        return pause_parked(ids)
    except Exception:  # noqa: BLE001
        return []


def cancel_paused(run_id: str, user: dict) -> bool:
    """D5: cancel a paused run. Nothing is executing it, so it is final now;
    the same path as a cancelled queued run (pending scripts are failed)."""
    from . import intelligence

    finalized = intelligence._stop_now(run_id)
    audit(user["id"], "research.cancel", "research_run", run_id,
          {"finalized": finalized, "from": "paused"})
    return finalized


# --------------------------------------------------------------- snapshot

_SNAPSHOT_SQL = """
WITH mych AS MATERIALIZED (
  SELECT c.id, c.display_name FROM creator_channels c
  JOIN creator_profiles p ON p.id = c.profile_id WHERE p.user_id = %(uid)s::uuid),
runs AS MATERIALIZED (
  SELECT r.* FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id
  WHERE r.topic_id IS NOT NULL
  AND (r.channel_id IN (SELECT id FROM mych)
       OR COALESCE(rj.user_id::text, rj.payload->>'user_id') = %(uid)s::text)
  AND (r.status IN ('running', 'waiting', 'paused')
       OR COALESCE(r.finished_at, r.created_at) > now() - make_interval(mins => %(hist)s))
  ORDER BY (r.status IN ('running', 'waiting', 'paused')) DESC, r.created_at DESC
  LIMIT %(parents)s)
SELECT r.id::text, r.status, r.stage, left(r.detail, 400), left(r.error, 400),
  r.created_at, r.finished_at, r.mode, r.channel_id::text, ch.display_name, t.name,
  COALESCE(r.pause_requested, false), COALESCE(r.cancel_requested, false),
  CASE WHEN jsonb_typeof(r.counters) = 'object' THEN jsonb_build_object(
    'budget_seconds', r.counters->'budget_seconds',
    'deadline_epoch', r.counters->'deadline_epoch',
    'active_seconds', r.counters->'active_seconds',
    'park_reason', r.counters->'park_reason',
    'queue_credit_seconds', r.counters->'queue_credit_seconds',
    'requests', r.counters->'requests',
    'successful_requests', r.counters->'successful_requests',
    'requests_by_provider', r.counters->'requests_by_provider',
    'evidence', r.counters->'evidence', 'candidates', r.counters->'candidates',
    'qualified', r.counters->'qualified', 'scripts', r.counters->'scripts',
    'scripts_failed', r.counters->'scripts_failed') END,
  rj.id::text, rj.state, rj.kind, rj.attempts, rj.payload->>'deployment_id',
  rj.created_at, rj.updated_at, rj.heartbeat_at, left(rj.error, 400),
  CASE WHEN rj.state = 'queued' THEN (SELECT count(*) FROM jobs q
    WHERE q.kind = rj.kind AND q.state IN ('queued', 'running')
    AND q.created_at < rj.created_at) END,
  (SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id),
  (SELECT COALESCE(json_agg(c ORDER BY c.created_at), '[]'::json) FROM (
    SELECT j.id::text AS id, j.state, j.stage, j.capability, j.attempts,
      j.payload->>'kind' AS task, j.payload->>'model' AS requested_model,
      COALESCE(j.result->>'model', j.result->'live'->>'model') AS model,
      wd.name AS device, j.created_at, j.updated_at, j.heartbeat_at,
      left(j.error, 400) AS error,
      j.result->'usage'->>'load_ms' AS load_ms,
      j.result->'usage'->>'wall_ms' AS wall_ms,
      COALESCE(j.result->'usage'->>'tokens_per_second',
               j.result->'live'->>'tokens_per_second') AS tokens_per_second,
      COALESCE(j.result->'usage'->>'completion_tokens',
               j.result->'live'->>'tokens') AS tokens,
      COALESCE(length(j.result->>'output'), length(j.result->'live'->>'text'), 0) AS chars,
      j.result->'live'->>'phase' AS phase,
      j.payload->>'deadline_epoch' AS deadline_epoch,
      CASE WHEN j.state = 'queued' THEN (SELECT count(*) FROM jobs q
        WHERE q.state IN ('queued', 'running') AND q.capability = ANY(%(inf)s)
        AND q.created_at < j.created_at) END AS queue_ahead
    FROM jobs j LEFT JOIN worker_devices wd ON wd.id = j.worker_device_id
    WHERE j.payload->>'run_id' = r.id::text AND j.kind = ANY(%(inf)s)
    ORDER BY j.created_at DESC LIMIT %(children)s) c)
FROM runs r
LEFT JOIN jobs rj ON rj.id = r.job_id
LEFT JOIN topics t ON t.id = r.topic_id
LEFT JOIN mych ch ON ch.id = r.channel_id
ORDER BY (r.status IN ('running', 'waiting', 'paused')) DESC, r.created_at DESC
"""

# Model calls of the caller that belong to no run (Script Studio, onboarding,
# and production-deployment script jobs that were sent without a run id).
_UNLINKED_SQL = """
SELECT j.id::text, j.state, j.stage, j.capability, j.attempts, j.payload->>'kind',
  j.payload->>'model', COALESCE(j.result->>'model', j.result->'live'->>'model'),
  wd.name, j.created_at, j.updated_at, j.heartbeat_at, left(j.error, 400),
  j.result->'usage'->>'load_ms', j.result->'usage'->>'wall_ms',
  COALESCE(j.result->'usage'->>'tokens_per_second', j.result->'live'->>'tokens_per_second'),
  COALESCE(j.result->'usage'->>'completion_tokens', j.result->'live'->>'tokens'),
  COALESCE(length(j.result->>'output'), length(j.result->'live'->>'text'), 0),
  j.result->'live'->>'phase', j.payload->>'deadline_epoch',
  CASE WHEN j.state = 'queued' THEN (SELECT count(*) FROM jobs q
    WHERE q.state IN ('queued', 'running') AND q.capability = ANY(%(inf)s)
    AND q.created_at < j.created_at) END
FROM jobs j LEFT JOIN worker_devices wd ON wd.id = j.worker_device_id
WHERE j.user_id = %(uid)s::uuid AND j.kind = ANY(%(inf)s)
AND NOT (j.payload ? 'run_id')
AND (j.state IN ('queued', 'running')
     OR j.updated_at > now() - make_interval(mins => %(hist)s))
ORDER BY j.created_at DESC LIMIT 20
"""

_CHILD_KEYS = (
    "id", "state", "stage", "capability", "attempts", "task", "requested_model",
    "model", "device", "created_at", "updated_at", "heartbeat_at", "error",
    "load_ms", "wall_ms", "tokens_per_second", "tokens", "chars", "phase",
    "deadline_epoch", "queue_ahead",
)


def _float(v) -> float | None:
    try:
        return round(float(v), 1) if v is not None else None
    except (TypeError, ValueError):
        return None


def _when(v):
    """json_agg gives ISO strings; psycopg gives datetimes."""
    import datetime as _dt

    if isinstance(v, str):
        try:
            return _dt.datetime.fromisoformat(v)
        except ValueError:
            return None
    return v


def shape_child(c: dict, now_dt, now_epoch: float, parent_id: str | None) -> dict:
    created, updated = _when(c.get("created_at")), _when(c.get("updated_at"))
    state = c.get("state") or "queued"
    finished = state in ("done", "failed")
    deadline = _float(c.get("deadline_epoch"))
    meta = task_meta(c.get("task"), c.get("capability"))
    phase = c.get("phase")
    if state == "running":
        stage = "Writing" if phase == "writing" else (
            "Waiting for the model to start" if phase == "waiting" else (c.get("stage") or "Running"))
    elif state == "queued":
        stage = "Queued for your computer"
    else:
        stage = "Finished" if state == "done" else "Failed"
    return {
        "id": c["id"], "parent_id": parent_id, "type": "model_call",
        "agent": meta["agent"], "skill": meta["skill"], "task": c.get("task"),
        "model": c.get("model") or c.get("requested_model"),
        "model_confirmed": bool(c.get("model")),
        "device": c.get("device"),
        "state": state, "stage": stage,
        "created_at": _iso(created), "finished_at": _iso(updated) if finished else None,
        "elapsed_seconds": _secs(created, updated if finished else now_dt),
        "remaining_seconds": (round(max(0.0, deadline - now_epoch), 1)
                              if deadline and not finished else None),
        "queue_ahead": int(c["queue_ahead"]) if c.get("queue_ahead") is not None else None,
        "attempts": int(c.get("attempts") or 0),
        "load_ms": _float(c.get("load_ms")), "wall_ms": _float(c.get("wall_ms")),
        "tokens": int(float(c["tokens"])) if _float(c.get("tokens")) is not None else None,
        "tokens_per_second": _float(c.get("tokens_per_second")),
        "chars": int(c.get("chars") or 0),
        "error": c.get("error") if state == "failed" else None,
        "controls": {"cancel": state in ("queued", "running")},
    }


def shape_parent(row: tuple, now_dt, now_epoch: float) -> dict:
    (rid, status, stage, detail, error, created, finished, mode, channel_id,
     channel_name, topic, pause_req, cancel_req, counters, rj_id, rj_state,
     rj_kind, rj_attempts, rj_deploy, rj_created, rj_updated, rj_heartbeat,
     rj_error, rj_queue, ideas, children) = row
    counters = counters if isinstance(counters, dict) else {}
    live = status in LIVE_STATUSES
    budget = _float(counters.get("budget_seconds"))
    deadline = _float(counters.get("deadline_epoch"))
    active = _float(counters.get("active_seconds")) or 0.0
    remaining = None
    if live:
        # One canonical deadline. `deadline_epoch` is already the run's base
        # deadline plus every second of queue credit it accrued (written by
        # intelligence._persist_credit and progress()), so it is the only
        # wall-clock value needed here. Adding queue_credit_seconds on top
        # counted the credit twice and overstated the budget.
        #
        # A paused run is different: it is not spending anything, so its
        # remaining budget is the generation time it has actually used. Using
        # the wall clock there would let a long pause drain the countdown. A
        # parked run is the same: it is waiting for an unavailable computer and
        # its generation budget is not being spent.
        if pause_req or counters.get("park_reason"):
            remaining = budget - active if budget else None
        elif deadline:
            remaining = deadline - now_epoch
        elif budget:
            # Legacy record from before the deadline was persisted: the
            # active-time ledger is the only budget truth available.
            remaining = budget - active
        if remaining is not None:
            remaining = round(max(0.0, remaining), 1)
            if budget:
                # The budget is the generation ceiling; credit may extend the
                # wall-clock deadline but must never make it look bigger.
                remaining = min(remaining, float(budget))
    kids = [shape_child(dict(zip(_CHILD_KEYS, (c.get(k) for k in _CHILD_KEYS))), now_dt, now_epoch, rid)
            for c in (children or [])]
    server_child = None
    if rj_id:
        rj_finished = rj_state in ("done", "failed")
        server_child = {
            "id": rj_id, "parent_id": rid, "type": "research_job",
            "agent": "Research coordinator", "skill": STAGES.get(stage or "", stage or "Research"),
            "model": None, "model_confirmed": False,
            "device": f"ClipDesk server ({rj_deploy})" if rj_deploy else "ClipDesk server",
            "state": rj_state, "stage": STAGES.get(stage or "", stage) if live else rj_state,
            "created_at": _iso(rj_created),
            "finished_at": _iso(rj_updated) if rj_finished else None,
            "elapsed_seconds": _secs(rj_created, rj_updated if rj_finished else now_dt),
            "remaining_seconds": remaining,
            "queue_ahead": int(rj_queue) if rj_queue is not None else None,
            "attempts": int(rj_attempts or 0), "load_ms": None, "wall_ms": None,
            "tokens": None, "tokens_per_second": None, "chars": 0,
            "error": rj_error if rj_error and rj_state == "failed" else None,
            "controls": {"cancel": False},
        }
    running_child = next((k for k in reversed(kids) if k["state"] == "running"), None)
    queued_child = next((k for k in kids if k["state"] == "queued"), None)
    if status == "paused":
        display = "paused"
    elif status == "waiting":
        display = "waiting_for_device"
    elif status == "running":
        display = "running" if running_child or not queued_child else "waiting_for_device"
    else:
        display = status
    label = ("Deep research" if mode == "deep" else "Research") + (f": {topic}" if topic else "")
    return {
        "id": rid, "type": "research_run", "label": label, "topic": topic,
        "mode": mode, "channel_id": channel_id, "channel_name": channel_name,
        "status": status, "display_status": display,
        "stage": stage, "stage_label": STAGES.get(stage or "", stage),
        "detail": detail,
        "error": error if status in ("failed", "interrupted", "cancelled", "budget_exhausted") else None,
        "created_at": _iso(created), "finished_at": _iso(finished),
        "elapsed_seconds": _secs(created, finished or now_dt),
        "budget_seconds": budget, "remaining_seconds": remaining,
        "queue_ahead": int(rj_queue) if rj_queue is not None else None,
        "provider_calls": int(counters["requests"]) if isinstance(counters.get("requests"), (int, float)) else None,
        "provider_calls_ok": int(counters["successful_requests"]) if isinstance(counters.get("successful_requests"), (int, float)) else None,
        "artifacts": {
            "ideas": int(ideas or 0),
            "scripts": int(counters["scripts"]) if isinstance(counters.get("scripts"), (int, float)) else None,
            "evidence": int(counters["evidence"]) if isinstance(counters.get("evidence"), (int, float)) else None,
            "model_calls_done": sum(1 for k in kids if k["state"] == "done"),
            "model_calls_failed": sum(1 for k in kids if k["state"] == "failed"),
        },
        "pause_requested": bool(pause_req) and status in ("running", "waiting"),
        "cancel_requested": bool(cancel_req) and live,
        "controls": controls_for(status, bool(pause_req)),
        "current_child_id": (running_child or queued_child or {}).get("id"),
        "children": ([server_child] if server_child else []) + kids,
    }


_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()


def build_snapshot(user: dict, history_minutes: int = HISTORY_MINUTES) -> dict:
    import datetime as _dt

    hist = max(5, min(int(history_minutes), MAX_HISTORY_MINUTES))
    params = {"uid": user["id"], "hist": hist, "parents": MAX_PARENTS,
              "children": CHILD_LIMIT, "inf": list(INFERENCE_KINDS)}
    rows = db.read(_SNAPSHOT_SQL, params)
    now_dt = _dt.datetime.now(_dt.timezone.utc)
    now_epoch = time.time()
    parents = [shape_parent(r, now_dt, now_epoch) for r in rows]
    other = []
    try:
        for r in db.read(_UNLINKED_SQL, params):
            other.append(shape_child(dict(zip(_CHILD_KEYS, r)), now_dt, now_epoch, None))
    except Exception:  # noqa: BLE001 - the parents are the essential part
        pass
    active = [p for p in parents if p["status"] in LIVE_STATUSES]
    return {
        "now": now_dt.isoformat(), "history_minutes": hist,
        "workflows": parents, "unlinked": other,
        "summary": {
            "active": len(active),
            "running": sum(1 for p in active if p["display_status"] == "running"),
            "waiting_for_device": sum(1 for p in active if p["display_status"] == "waiting_for_device"),
            "paused": sum(1 for p in active if p["status"] == "paused"),
            "model_calls_running": sum(
                1 for p in parents for c in p["children"]
                if c["type"] == "model_call" and c["state"] == "running"
            ) + sum(1 for c in other if c["state"] == "running"),
        },
    }


def snapshot(user: dict, history_minutes: int = HISTORY_MINUTES, fresh: bool = False) -> dict:
    key = f"{user['id']}:{history_minutes}"
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < SNAPSHOT_TTL:
        return hit[1]
    land_pending_pauses(user)
    data = build_snapshot(user, history_minutes)
    with _CACHE_LOCK:
        if len(_CACHE) > 256:
            _CACHE.clear()
        _CACHE[key] = (time.monotonic(), data)
    return data


def invalidate(user_id: str) -> None:
    with _CACHE_LOCK:
        for k in [k for k in _CACHE if k.startswith(f"{user_id}:")]:
            _CACHE.pop(k, None)


def narration(user: dict, job_ids: list[str]) -> list[dict]:
    """Server-side text of the caller's model calls (live or final)."""
    ids = []
    for j in job_ids[:20]:
        try:
            ids.append(str(uuid.UUID(str(j))))
        except ValueError:
            continue
    if not ids:
        return []
    rows = db.read(
        "SELECT j.id::text, j.state, j.payload->>'run_id', "
        "CASE WHEN j.state = 'done' THEN j.result->>'output' "
        "ELSE j.result->'live'->>'text' END, "
        "j.result->'live'->>'phase', "
        "COALESCE(j.result->'usage'->>'tokens_per_second', j.result->'live'->>'tokens_per_second') "
        "FROM jobs j WHERE j.id = ANY(%s::uuid[]) AND j.user_id = %s::uuid "
        "AND j.kind = ANY(%s)",
        (ids, user["id"], list(INFERENCE_KINDS)),
    )
    out = []
    for jid, state, run_id, text, phase, tps in rows:
        clean = clean_text(text)
        out.append({
            "job_id": jid, "run_id": run_id, "state": state,
            "phase": "done" if state == "done" else (phase or ("failed" if state == "failed" else "waiting")),
            "text": clean, "chars": len(clean), "tokens_per_second": _float(tps),
            "digest": hashlib.sha1(f"{state}:{clean}".encode()).hexdigest()[:12],
        })
    return out


def narration_targets(snap: dict, limit: int = 12) -> list[str]:
    """Children whose text the stream keeps current: every running call,
    then the most recent finished ones of live parents."""
    running, recent = [], []
    for p in snap.get("workflows", []):
        for c in p["children"]:
            if c["type"] != "model_call":
                continue
            if c["state"] == "running":
                running.append(c["id"])
            elif p["status"] in LIVE_STATUSES and c["chars"]:
                recent.append(c["id"])
    for c in snap.get("unlinked", []):
        if c["state"] == "running":
            running.append(c["id"])
    return (running + recent[-(limit - len(running)):] if len(running) < limit else running)[:limit]


def _digest(data: dict) -> str:
    def strip(d):  # elapsed times change every tick; they are computed client side too
        return {k: v for k, v in d.items() if k not in ("elapsed_seconds", "remaining_seconds", "now")}

    body = {
        "w": [{**strip(p), "children": [strip(c) for c in p["children"]]} for p in data["workflows"]],
        "u": [strip(c) for c in data["unlinked"]],
    }
    return hashlib.sha1(json.dumps(body, default=str, sort_keys=True).encode()).hexdigest()


def _event_ids(snap: dict) -> list[str]:
    return [p["id"] for p in snap.get("workflows", [])]


# ----------------------------------------------------------------- routes

@router.get("/me/execution")
def execution(request: Request, history: int = HISTORY_MINUTES, after: str | None = None,
              narration_for: str | None = None):
    """Polling fallback: snapshot, timeline events after ``after`` (an SSE
    id), and the stored text of the listed jobs (comma separated)."""
    user = current_user(request)
    snap = snapshot(user, history)
    events = research_events.list_events_for_runs(_event_ids(snap), after=after)
    cursor = (research_events.encode_cursor(events[-1]["created_at"], events[-1]["id"])
              if events else after)
    texts = narration(user, [j for j in (narration_for or "").split(",") if j]) if narration_for else []
    return {**snap, "events": events, "cursor": cursor, "narration": texts}


@router.get("/me/execution/jobs/{job_id}/narration")
def job_narration(job_id: str, request: Request):
    user = current_user(request)
    items = narration(user, [job_id])
    if not items:
        raise HTTPException(404, "job not found")
    return items[0]


@router.get("/me/execution/stream")
async def execution_stream(request: Request, history: int = HISTORY_MINUTES):
    """SSE. Events: ``snapshot`` (whole state, when it changes), ``execution``
    (timeline rows; their id is the replay cursor), ``narration`` (a model
    call's stored text, when it changes). On connect it replays every
    timeline row after ``Last-Event-ID`` (or the recent tail) and the current
    text of every running call, so a refresh loses nothing."""
    user = current_user(request)
    after = request.headers.get("last-event-id") or request.query_params.get("after")

    async def gen():
        nonlocal after
        last_digest = None
        texts: dict[str, str] = {}
        last_ping = time.monotonic()
        yield "retry: 3000\n\n"
        while True:
            if await request.is_disconnected():
                break
            try:
                snap = await asyncio.to_thread(snapshot, user, history)
            except Exception:  # noqa: BLE001 - keep the stream; the next tick retries
                snap = None
            if snap is not None:
                digest = _digest(snap)
                if digest != last_digest:
                    last_digest = digest
                    yield f"event: snapshot\ndata: {json.dumps(snap, default=str)}\n\n"
                try:
                    events = await asyncio.to_thread(
                        research_events.list_events_for_runs, _event_ids(snap), after=after,
                    )
                except Exception:  # noqa: BLE001
                    events = []
                for e in events:
                    cursor = research_events.encode_cursor(e["created_at"], e["id"])
                    after = cursor
                    yield f"id: {cursor}\nevent: execution\ndata: {json.dumps(e, default=str)}\n\n"
                targets = narration_targets(snap)
                if targets:
                    try:
                        items = await asyncio.to_thread(narration, user, targets)
                    except Exception:  # noqa: BLE001
                        items = []
                    for item in items:
                        if texts.get(item["job_id"]) != item["digest"]:
                            texts[item["job_id"]] = item["digest"]
                            yield f"event: narration\ndata: {json.dumps(item)}\n\n"
            if time.monotonic() - last_ping > 15:
                last_ping = time.monotonic()
                yield ": ping\n\n"
            await asyncio.sleep(STREAM_TICK)

    return StreamingResponse(
        gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"},
    )
