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
    return [
        {
            "id": r[0],
            "stage": r[1],
            "event_type": r[2],
            "severity": r[3],
            "message": r[4],
            "counters": r[5],
            "model": r[6],
            "worker_id": r[7],
            "duration_ms": r[8],
            "created_at": r[9].isoformat() if r[9] else None,
        }
        for r in rows
    ]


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
