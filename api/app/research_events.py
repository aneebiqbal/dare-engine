"""Authoritative persisted execution timeline for a research pipeline.

Every event is written by the runner from a real action. The browser reads the
same rows via poll or SSE — nothing is synthesised from timers.
"""
from __future__ import annotations

import json
from typing import Any

from . import db

# Stable event types used by the live console (keep messages human, short).
EVENT_TYPES = (
    "pipeline_created",
    "worker_assigned",
    "device_lease_acquired",
    "search_plan_created",
    "provider_request_started",
    "provider_request_completed",
    "provider_rate_limited",
    "evidence_collected",
    "evidence_verified",
    "idea_generation_started",
    "idea_generated",
    "script_generation_started",
    "script_completed",
    "claim_validation_started",
    "claim_validation_completed",
    "idea_saved",
    "pipeline_completed",
    "pipeline_failed",
    "pipeline_waiting",
    "pipeline_budget_exhausted",
    "model_loading",
    "model_loaded",
    "model_running",
    "model_idle",
    "model_unloaded",
    "lease_released",
    "stage_changed",
)


def emit(
    run_id: str,
    event_type: str,
    message: str,
    *,
    stage: str | None = None,
    severity: str = "info",
    counters: dict | None = None,
    model: str | None = None,
    worker_id: str | None = None,
    duration_ms: int | None = None,
) -> None:
    """Append one event. Never raises into the pipeline."""
    if not run_id or not message:
        return
    event_type = (event_type or "stage_changed")[:80]
    severity = severity if severity in ("info", "warn", "error") else "info"
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO research_execution_events "
                    "(run_id, stage, event_type, severity, message, counters, "
                    " model, worker_id, duration_ms) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        run_id,
                        (stage or None) and str(stage)[:80],
                        event_type,
                        severity,
                        str(message)[:500],
                        json.dumps(counters) if counters is not None else None,
                        (model or None) and str(model)[:160],
                        worker_id,
                        duration_ms,
                    ),
                )
    except Exception:
        pass


def list_events(
    run_id: str,
    *,
    after_id: str | None = None,
    after_at: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 500))
    with db.session() as conn:
        with conn.cursor() as cur:
            if after_id:
                cur.execute(
                    "SELECT id::text, stage, event_type, severity, message, "
                    "counters, model, worker_id::text, duration_ms, created_at "
                    "FROM research_execution_events "
                    "WHERE run_id = %s AND (created_at, id) > ("
                    "  SELECT created_at, id FROM research_execution_events "
                    "  WHERE id = %s::uuid AND run_id = %s"
                    ") "
                    "ORDER BY created_at, id LIMIT %s",
                    (run_id, after_id, run_id, limit),
                )
            elif after_at:
                cur.execute(
                    "SELECT id::text, stage, event_type, severity, message, "
                    "counters, model, worker_id::text, duration_ms, created_at "
                    "FROM research_execution_events "
                    "WHERE run_id = %s AND created_at > %s::timestamptz "
                    "ORDER BY created_at, id LIMIT %s",
                    (run_id, after_at, limit),
                )
            else:
                cur.execute(
                    "SELECT id::text, stage, event_type, severity, message, "
                    "counters, model, worker_id::text, duration_ms, created_at "
                    "FROM research_execution_events "
                    "WHERE run_id = %s "
                    "ORDER BY created_at, id LIMIT %s",
                    (run_id, limit),
                )
            rows = cur.fetchall()
    return [_shape(r) for r in rows]


def relabel(event_type: str | None, message: str | None) -> tuple[str, str]:
    """Correct a misleading stored label at read time.

    remote_inference (current and older deployments) records every *queued*
    model call as ``model_loading`` ("Queued TEXT_INFERENCE for local
    worker"). Measured on 2026-12-03, 9 of 12 such calls in one run loaded in
    under 20 ms: the model was already resident. Showing "loading" for each
    call made the computer look like it reloaded the model every step. The
    real load time comes from the device (usage.load_ms), not from this row.
    """
    event_type = event_type or "stage_changed"
    message = message or ""
    if event_type == "model_loading" and message.startswith("Queued "):
        return "model_queued", "Queued for your computer"
    if event_type == "model_idle" and message.startswith("Inference finished"):
        return "model_idle", "Model call finished"
    return event_type, message


def _shape(r) -> dict[str, Any]:
    event_type, message = relabel(r[2], r[4])
    return {
        "id": r[0],
        "stage": r[1],
        "event_type": event_type,
        "severity": r[3],
        "message": message,
        "counters": r[5],
        "model": r[6],
        "worker_id": r[7],
        "duration_ms": r[8],
        "created_at": r[9].isoformat() if r[9] else None,
        **({"run_id": r[10]} if len(r) > 10 else {}),
    }


def encode_cursor(created_at: str | None, event_id: str | None) -> str | None:
    """A cross-run SSE id: ``<iso time>|<event uuid>`` (orders globally)."""
    if not created_at or not event_id:
        return None
    return f"{created_at}|{event_id}"


def decode_cursor(raw: str | None) -> tuple[str, str] | None:
    if not raw or "|" not in raw:
        return None
    at, _, event_id = raw.rpartition("|")
    try:
        import datetime as _dt
        import uuid as _uuid

        _dt.datetime.fromisoformat(at)
        _uuid.UUID(event_id)
    except ValueError:
        return None
    return at, event_id


def list_events_for_runs(
    run_ids: list[str], *, after: str | None = None, limit: int = 200,
    tail: int = 60,
) -> list[dict[str, Any]]:
    """Events of several runs in one global order, for the Execution Center.

    With a cursor (``encode_cursor``) every later event is returned, oldest
    first, so a reconnecting stream replays exactly what it missed. Without
    one, the newest ``tail`` events are returned (oldest first)."""
    if not run_ids:
        return []
    limit = max(1, min(int(limit), 500))
    cursor = decode_cursor(after)
    cols = ("SELECT id::text, stage, event_type, severity, message, counters, "
            "model, worker_id::text, duration_ms, created_at, run_id::text "
            "FROM research_execution_events ")
    if cursor:
        rows = db.read(
            cols + "WHERE run_id = ANY(%s::uuid[]) "
            "AND (created_at, id) > (%s::timestamptz, %s::uuid) "
            "ORDER BY created_at, id LIMIT %s",
            (run_ids, cursor[0], cursor[1], limit),
        )
    else:
        rows = db.read(
            "SELECT * FROM (" + cols + "WHERE run_id = ANY(%s::uuid[]) "
            "ORDER BY created_at DESC, id DESC LIMIT %s) x ORDER BY created_at, id",
            (run_ids, max(1, min(int(tail), 200))),
        )
    return [_shape(r) for r in rows]


def stage_event_type(stage: str | None) -> str:
    mapping = {
        "plan": "search_plan_created",
        "retrieve": "provider_request_started",
        "demand": "evidence_collected",
        "cluster": "evidence_verified",
        "gap": "evidence_verified",
        "qualify": "idea_generation_started",
        "ideate": "idea_generation_started",
        "angle": "idea_generated",
        "gate": "idea_generated",
        "script": "script_generation_started",
        "validate": "claim_validation_started",
        "save": "idea_saved",
        "inference": "model_running",
        "queued": "pipeline_created",
    }
    return mapping.get(stage or "", "stage_changed")
