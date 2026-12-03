"""Read-only aggregates the product UI needs and no other route returns.

- ``GET /me/ui/pipelines``: the signed-in owner's daily pipelines (active and
  from the last 36 h) with each child topic run's live state, the channel
  audits in flight (with the model job to watch), and the state of research
  runs the browser asks about (the children of a "Research selected / all /
  again" batch it started). One request for the context rail.
- ``GET /admin/ui/pipelines``: for the operations page, every daily pipeline
  and batch research request of the last 48 h, and the channel audits in
  flight. Channel names only: no user identity leaves this route.

Nothing here writes. Every value is read from the rows the pipelines own;
nothing is estimated.
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Request

from . import db
from .users import current_user, require_admin

router = APIRouter()

MAX_RUN_IDS = 30
DAILY_ACTIVE = ("queued", "running", "waiting")
AUDIT_ACTIVE = ("queued", "running", "waiting")
_RUN_COUNTERS = ("queries", "retrieved", "evidence", "clusters", "candidates", "qualified",
                 "angles", "scripts", "stored", "budget_seconds", "budget_remaining_seconds",
                 "active_seconds", "deadline_epoch")

_OWNED = ("SELECT c.id FROM creator_channels c JOIN creator_profiles p "
          "ON p.id = c.profile_id WHERE p.user_id = %s")


def _uuids(raw: str | None) -> list[str]:
    out: list[str] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(str(uuid.UUID(part)))
        except ValueError:
            continue
        if len(out) >= MAX_RUN_IDS:
            break
    return list(dict.fromkeys(out))


def _json(value, default):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return value if value is not None else default


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _run_states(run_ids: list[str], user_id: str) -> dict:
    """Live state of the given runs, only those on the user's own channels."""
    if not run_ids:
        return {}
    rows = db.read(
        "SELECT r.id::text, r.channel_id::text, r.status, r.stage, left(r.detail, 240), "
        "r.counters, r.mode, r.created_at, r.finished_at, left(r.error, 300), t.name, "
        "to_jsonb(r)->>'interest_id', "
        "(SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id), "
        "cc.display_name "
        "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
        "LEFT JOIN creator_channels cc ON cc.id = r.channel_id "
        f"WHERE r.id::text = ANY(%s) AND r.channel_id IN ({_OWNED})",
        (run_ids, user_id))
    out = {}
    for (rid, channel_id, status, stage, detail, counters, mode, created, finished,
         error, topic, interest_id, ideas, channel_name) in rows:
        counters = _json(counters, {}) or {}
        out[rid] = {
            "id": rid, "channel_id": channel_id, "channel_name": channel_name,
            "status": status, "stage": stage, "detail": detail, "mode": mode,
            "created_at": _iso(created), "finished_at": _iso(finished), "error": error,
            "topic_name": topic, "interest_id": interest_id, "ideas": int(ideas or 0),
            "counters": {k: counters[k] for k in _RUN_COUNTERS
                         if isinstance(counters.get(k), (int, float))},
        }
    return out


def _daily_for_user(user_id: str) -> list[dict]:
    from . import daily_pipeline

    try:
        rows = db.read(
            f"SELECT {', '.join('d.' + c for c in daily_pipeline._REPORT_COLS)}, cc.display_name "
            "FROM channel_daily_reports d JOIN creator_channels cc ON cc.id = d.channel_id "
            f"WHERE d.channel_id IN ({_OWNED}) "
            "AND (d.state = ANY(%s) OR d.created_at > now() - interval '36 hours') "
            "ORDER BY d.created_at DESC LIMIT 8",
            (user_id, list(DAILY_ACTIVE)))
    except Exception:  # noqa: BLE001 - before migration 0070 there is no pipeline
        return []
    out = []
    for row in rows:
        rep = daily_pipeline.public_report(daily_pipeline._row(row[:-1]))
        if rep:
            rep["channel_name"] = row[-1]
            out.append(rep)
    return out


def _audits_for_user(user_id: str) -> list[dict]:
    from . import channel_context

    try:
        rows = db.read(
            "SELECT c.id::text, c.display_name, c.context_audit FROM creator_channels c "
            "JOIN creator_profiles p ON p.id = c.profile_id WHERE p.user_id = %s "
            "AND c.context_audit->>'state' = ANY(%s)",
            (user_id, list(AUDIT_ACTIVE)))
    except Exception:  # noqa: BLE001 - before migration 0069
        return []
    out = []
    for channel_id, name, audit in rows:
        try:
            state = channel_context.audit_state(channel_id, {"context_audit": audit})
        except Exception:  # noqa: BLE001
            state = channel_context.public_audit(_json(audit, {}))
        out.append({"channel_id": channel_id, "channel_name": name, "audit": state})
    return out


@router.get("/me/ui/pipelines")
def my_pipelines(request: Request, runs: str | None = None):
    user = current_user(request)
    daily = _daily_for_user(user["id"])
    child_ids = [r.get("run_id") for d in daily for r in (d.get("progress") or {}).get("runs") or []
                 if r.get("run_id")]
    wanted = list(dict.fromkeys(_uuids(runs) + [str(i) for i in child_ids]))[:MAX_RUN_IDS * 2]
    return {"daily": daily, "audits": _audits_for_user(user["id"]),
            "runs": _run_states(wanted, user["id"])}


@router.get("/admin/ui/pipelines", dependencies=[Depends(require_admin)])
def admin_pipelines(request: Request):
    daily: list[dict] = []
    counts: dict[str, int] = {}
    try:
        rows = db.read(
            "SELECT d.id::text, d.channel_id::text, cc.display_name, d.trigger, d.state, d.stage, "
            "left(d.detail, 240), left(d.error, 300), d.created_at, d.finished_at, d.deadline_at, "
            "CASE WHEN jsonb_typeof(d.checkpoint->'runs') = 'array' "
            " THEN jsonb_array_length(d.checkpoint->'runs') ELSE 0 END, "
            "CASE WHEN jsonb_typeof(d.report->'ideas') = 'array' "
            " THEN jsonb_array_length(d.report->'ideas') END, "
            "COALESCE((SELECT count(*) FROM jsonb_array_elements("
            " CASE WHEN jsonb_typeof(d.checkpoint->'runs') = 'array' THEN d.checkpoint->'runs' "
            " ELSE '[]'::jsonb END) e WHERE e->>'status' IN ('running', 'waiting')), 0), "
            "d.cancel_requested "
            "FROM channel_daily_reports d LEFT JOIN creator_channels cc ON cc.id = d.channel_id "
            "WHERE d.state = ANY(%s) OR d.created_at > now() - interval '48 hours' "
            "ORDER BY d.created_at DESC LIMIT 40",
            (list(DAILY_ACTIVE),))
        for (rid, channel_id, name, trigger, state, stage, detail, error, created, finished,
             deadline, runs_n, ideas_n, live_n, cancel) in rows:
            counts[state] = counts.get(state, 0) + 1
            daily.append({
                "id": rid, "channel_id": channel_id, "channel_name": name, "trigger": trigger,
                "state": state, "stage": stage, "detail": detail, "error": error,
                "created_at": _iso(created), "finished_at": _iso(finished),
                "deadline_at": _iso(deadline), "runs": int(runs_n or 0),
                "live_runs": int(live_n or 0),
                "ideas": None if ideas_n is None else int(ideas_n),
                "cancel_requested": bool(cancel),
            })
        migrated = True
    except Exception:  # noqa: BLE001 - before migration 0070
        migrated = False

    batches = []
    for created, channel_id, name, meta in db.read(
            "SELECT a.created_at, a.target_id, cc.display_name, a.meta FROM audit_log a "
            "LEFT JOIN creator_channels cc ON cc.id::text = a.target_id "
            "WHERE a.action = 'channel.research.batch' "
            "AND a.created_at > now() - interval '48 hours' "
            "ORDER BY a.created_at DESC LIMIT 30"):
        meta = _json(meta, {}) or {}
        batches.append({
            "at": _iso(created), "channel_id": channel_id, "channel_name": name,
            "requested": meta.get("requested"), "started": meta.get("started"),
            "again": bool(meta.get("again")), "all": bool(meta.get("all")),
            "mode": meta.get("mode"),
        })

    audits = []
    try:
        for channel_id, name, audit in db.read(
                "SELECT c.id::text, c.display_name, c.context_audit FROM creator_channels c "
                "WHERE c.context_audit->>'state' = ANY(%s) LIMIT 30", (list(AUDIT_ACTIVE),)):
            audit = _json(audit, {}) or {}
            audits.append({"channel_id": channel_id, "channel_name": name,
                           "state": audit.get("state"), "stage": audit.get("stage"),
                           "trigger": audit.get("trigger"),
                           "started_at": audit.get("started_at")})
    except Exception:  # noqa: BLE001 - before migration 0069
        pass
    return {"migrated": migrated, "daily": daily, "daily_counts": counts,
            "batches": batches, "audits": audits}


@router.get("/me/ui/projects/{project_id}/clips")
def project_clips(project_id: str, request: Request):
    """The clips of ONE production project: those rendered from the project's
    recording (the link `projects.project_state` counts them by). `/clips`
    lists every clip of the user, so the project page used to show them all."""
    user = current_user(request)
    try:
        pid = str(uuid.UUID(project_id))
    except ValueError:
        return {"items": [], "recording_id": None}
    rows = db.read("SELECT recording_id::text FROM projects WHERE id = %s AND user_id = %s",
                   (pid, user["id"]))
    if not rows:
        from fastapi import HTTPException

        raise HTTPException(404, "project not found")
    recording_id = rows[0][0]
    if not recording_id:
        return {"items": [], "recording_id": None}
    items = [
        {"id": str(cid), "title": title, "state": state,
         "duration_seconds": float(dur) if dur is not None else None,
         "export_title": export_title, "created_at": _iso(created)}
        for cid, title, state, dur, export_title, created in db.read(
            "SELECT c.id, c.title, c.state, c.duration_seconds, c.export_title, c.created_at "
            "FROM clips c JOIN studio_recordings r ON r.storage_key = c.recording_key "
            "WHERE r.id = %s ORDER BY c.created_at DESC LIMIT 100", (recording_id,))
    ]
    return {"items": items, "recording_id": recording_id}


@router.get("/me/ui/recordings")
def my_recordings(request: Request):
    """The signed-in user's own studio recordings, for "Attach" on a production
    project (`POST /projects/{id}/attach` accepts only the owner's recordings;
    `/studio/recordings` is the admin studio's list)."""
    user = current_user(request)
    rows = db.read(
        "SELECT id::text, filename, duration_seconds, created_at FROM studio_recordings "
        "WHERE user_id = %s ORDER BY created_at DESC LIMIT 50", (user["id"],))
    return {"items": [{"id": rid, "filename": name,
                       "duration_seconds": float(dur) if dur is not None else 0.0,
                       "created_at": _iso(created)} for rid, name, dur, created in rows]}
