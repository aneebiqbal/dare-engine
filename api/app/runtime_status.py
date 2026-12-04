"""Honest local runtime status for the dashboard.

Everything here is derived from two things only: the runtime report a paired
device sends with its heartbeat (see ``worker_protocol.sanitize_runtime``) and
the canonical ``jobs`` / ``ai_usage`` tables. The request never calls a device,
Ollama or a bridge, and never reports a value nobody measured: unknown is
``null`` / ``UNKNOWN``.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db
from .config import settings
from .users import audit, current_user
from .worker_protocol import HEARTBEAT_SECONDS, ONLINE_WINDOW_SECONDS

router = APIRouter()
_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)

DEFAULT_WORKER_MODEL = "qwen2.5-coder:14b"   # local/worker_client.py --model default
MEDIA_CAPABILITIES = ("VIDEO_RENDER", "MEDIA_ANALYSIS")
ERROR_LIMIT = 240
PAIR_HREF = "/settings/devices"       # any signed-in user can connect a computer
TEST_PROMPT = "Reply with exactly one word: ready"
TEST_MAX_QUEUED = 3
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/\-]{0,119}$")

_DEVICES_SQL = (
    "SELECT id, user_id, name, status, last_seen_at, capabilities, {runtime} "
    "FROM worker_devices WHERE status <> 'revoked' {scope} "
    "ORDER BY (status = 'paired') DESC, last_seen_at DESC NULLS LAST, created_at DESC "
    "LIMIT 50"
)

# One statement: per (owner, model, capability) the last success, the latest
# outcome and the job currently leased to a device; plus ai_usage successes.
_JOBS_SQL = """
WITH typed AS (
    SELECT user_id,
           COALESCE(NULLIF(result->>'model', ''), NULLIF(payload->>'model', ''), '') AS model,
           capability, id, kind, state, stage, error, updated_at, worker_device_id,
           (state = 'running' AND lease_expires_at > now()
            AND worker_device_id IS NOT NULL) AS live
      FROM jobs
     WHERE capability IS NOT NULL AND user_id = ANY(%s::uuid[])
       AND updated_at > now() - interval '30 days'
)
SELECT user_id::text, model, capability,
       max(updated_at) FILTER (WHERE state = 'done'),
       (array_agg(state ORDER BY updated_at DESC))[1],
       (array_agg(left(COALESCE(error, ''), 400) ORDER BY updated_at DESC))[1],
       max(updated_at),
       (array_agg(id::text ORDER BY updated_at DESC) FILTER (WHERE live))[1],
       (array_agg(worker_device_id::text ORDER BY updated_at DESC) FILTER (WHERE live))[1],
       (array_agg(COALESCE(stage, '') ORDER BY updated_at DESC) FILTER (WHERE live))[1]
  FROM typed GROUP BY 1, 2, 3
UNION ALL
SELECT user_id::text, model, NULL, max(created_at), NULL, NULL, NULL, NULL, NULL, NULL
  FROM ai_usage
 WHERE user_id = ANY(%s::uuid[]) AND fallback = false AND model <> ''
   AND created_at > now() - interval '30 days'
 GROUP BY 1, 2
"""


def _text_model() -> str:
    """The local text model the product expects on a device.

    Never the cloud provider's model id: a device cannot run that.
    """
    from .remote_inference import worker_model

    return (settings.worker_text_model or worker_model("text")
            or DEFAULT_WORKER_MODEL)


def required_models() -> list[dict]:
    """The models the product is configured to use, with their purpose."""
    wanted = [
        (_text_model(), "text reasoning"),
        (settings.creative_model, "creative writing"),
        (settings.script_model, "creative writing"),
        (settings.angle_model, "text reasoning"),
        (settings.verify_model, "text reasoning"),
        (settings.vision_model, "vision"),
    ]
    out: list[dict] = []
    seen: set[str] = set()
    for name, purpose in wanted:
        name = (name or "").strip()
        if name and _canon(name) not in seen:
            seen.add(_canon(name))
            out.append({"name": name, "purpose": purpose})
    return out


def _canon(name: str) -> str:
    """Ollama treats an untagged name as `:latest`."""
    name = (name or "").strip().lower()
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def _gb(value) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None
    return round(value / 1e9, 1)


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime.datetime) else None


def _job_stats(rows) -> dict:
    """Index the aggregate rows by owner."""
    stats: dict = {}
    for row in rows:
        owner, model, capability = row[0], row[1] or "", row[2]
        entry = stats.setdefault(owner, {"models": {}, "capabilities": {}, "running": []})
        if capability is None:      # an ai_usage success
            slot = entry["models"].setdefault(_canon(model), _blank())
            slot["last_success_at"] = _latest(slot["last_success_at"], row[3])
            continue
        targets = [entry["capabilities"].setdefault(capability, _blank())]
        if model:
            targets.append(entry["models"].setdefault(_canon(model), _blank()))
        for slot in targets:
            slot["last_success_at"] = _latest(slot["last_success_at"], row[3])
            if row[6] is not None and (slot["last_at"] is None or row[6] > slot["last_at"]):
                slot["last_at"], slot["last_state"] = row[6], row[4]
                slot["last_error"] = row[5] or None
        if row[7]:
            entry["running"].append({
                "id": row[7], "device_id": row[8], "kind": capability,
                "model": model or None, "stage": row[9] or "",
            })
    return stats


def _blank() -> dict:
    return {"last_success_at": None, "last_at": None, "last_state": None, "last_error": None}


def _latest(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


def _failure(slot: dict | None) -> str | None:
    """The truncated error when the most recent job for this model failed."""
    if not slot:
        return None
    state, error = slot.get("last_state"), slot.get("last_error")
    if state == "failed" or (error and state in ("queued", "running")):
        return (error or "the last job failed")[:ERROR_LIMIT]
    return None


def _task(job: dict) -> str:
    """What a model is doing: the job kind, what it is for, and its stage."""
    parts = [job["kind"]]
    task = job.get("task")
    if task and task.lower() != str(job["kind"]).lower():
        parts.append(task)
    if job.get("stage"):
        parts.append(job["stage"])
    return " · ".join(p for p in parts if p)


def build_runtime(device_rows, job_rows, now: datetime.datetime, mode: str,
                  required: list[dict] | None = None, api_url: str | None = None) -> dict:
    """Pure derivation of the contract payload from the two query results."""
    required = required_models() if required is None else required
    stats = _job_stats(job_rows)
    devices: list[dict] = []
    models: list[dict] = []

    def _online(row) -> bool:
        return (row[3] == "paired" and row[4] is not None
                and (now - row[4]).total_seconds() <= ONLINE_WINDOW_SECONDS)

    # Model rows are listed for every online device. With none online, only the
    # most recently seen paired device is listed (as OFFLINE), so stale devices
    # do not multiply the list.
    detailed = {str(r[0]) for r in device_rows if _online(r)}
    if not detailed:
        paired = [r for r in device_rows if r[3] == "paired"]
        paired.sort(key=lambda r: r[4] or _EPOCH, reverse=True)
        detailed = {str(paired[0][0])} if paired else set()

    for row in device_rows:
        device_id, owner, name, status = str(row[0]), str(row[1]), row[2], row[3]
        last_seen, capabilities = row[4], row[5] or []
        runtime = row[6] if isinstance(row[6], dict) else None
        runtime_at = row[7]
        if isinstance(row[6], str):
            try:
                runtime = json.loads(row[6])
            except ValueError:
                runtime = None
        online = _online(row)
        # A report is only trusted while the device keeps refreshing it.
        fresh = bool(
            online and runtime and runtime_at is not None
            and (now - runtime_at).total_seconds() <= ONLINE_WINDOW_SECONDS
        )
        live = runtime if fresh else {}
        owner_stats = stats.get(owner, {"models": {}, "capabilities": {}, "running": []})
        running = [j for j in owner_stats["running"] if j["device_id"] == device_id]
        reported_job = live.get("job") or {}
        for job in running:
            job.setdefault("task", None)
            if reported_job.get("id") != job["id"]:
                continue
            # The device knows which model it actually resolved (the payload
            # model may be absent or not installed there), what the job is for
            # and the research stage, when the payload carried one.
            job["model"] = reported_job.get("model") or job["model"]
            job["task"] = reported_job.get("task")
            job["stage"] = reported_job.get("stage") or job["stage"]
        ollama = live.get("ollama") or {}
        mlx = live.get("mlx") or {}
        ffmpeg = live.get("ffmpeg") or {}
        whisper = live.get("whisper") or {}
        memory = live.get("memory")
        devices.append({
            "id": device_id, "name": name,
            "status": "online" if online else ("pending" if status == "pending" else "offline"),
            "last_seen_at": _iso(last_seen),
            "capabilities": list(capabilities),
            "memory": {
                "used_gb": _gb(memory.get("used_bytes")),
                "total_gb": _gb(memory.get("total_bytes")),
            } if memory else None,
            "running_job": {
                "id": running[0]["id"], "kind": running[0]["kind"],
                "model": running[0]["model"],
                "stage": running[0]["stage"] or None,
            } if running and online else None,
            "tools": {
                "ollama": ollama.get("reachable") if fresh else None,
                "mlx": mlx.get("reachable") if fresh else None,
                "ffmpeg": ffmpeg.get("present") if fresh else None,
            },
            "runtime_at": _iso(runtime_at),
        })
        if device_id not in detailed:
            continue

        def row_for(model_name, purpose, kind, state, *, loaded=None, task=None,
                    slot=None, size=None, detail=None, error=None):
            models.append({
                "name": model_name, "purpose": purpose, "runtime": kind,
                "device_id": device_id, "device_name": name, "state": state,
                "loaded": loaded, "running_task": task,
                "last_success_at": _iso((slot or {}).get("last_success_at")),
                "last_error": error, "size_gb": size, "detail": detail,
            })

        installed = {_canon(m["name"]): m for m in ollama.get("models") or []}
        loaded_names = {_canon(m["name"]) for m in ollama.get("loaded") or []}
        purposes = {_canon(m["name"]): m["purpose"] for m in required}
        ordered = [m["name"] for m in required] + [
            m["name"] for m in ollama.get("models") or [] if _canon(m["name"]) not in purposes
        ]
        inference_running = [j for j in running if j["kind"] not in MEDIA_CAPABILITIES
                             and j["kind"] != "TRANSCRIPTION"] if online else []
        for model_name in ordered:
            key = _canon(model_name)
            slot = owner_stats["models"].get(key)
            purpose = purposes.get(key)
            size = _gb((installed.get(key) or {}).get("size_bytes"))
            base = dict(slot=slot, size=size)
            if not online:
                row_for(model_name, purpose, "ollama", "OFFLINE", **base,
                        error=_failure(slot))
                continue
            if not fresh or ollama.get("reachable") is not True:
                detail = None if not fresh else "Ollama is not reachable on the device"
                row_for(model_name, purpose, "ollama", "UNKNOWN", **base, detail=detail)
                continue
            if key not in installed:
                row_for(model_name, purpose, "ollama", "NOT_INSTALLED", loaded=False,
                        **base, error=_failure(slot))
                continue
            is_loaded = key in loaded_names
            job = next((j for j in inference_running
                        if j["model"] and _canon(j["model"]) == key), None)
            if job is None and is_loaded and inference_running:
                unnamed = [j for j in inference_running if not j["model"]]
                job = unnamed[0] if unnamed else None
            failure = _failure(slot)
            if job is not None:
                state = "RUNNING" if is_loaded else "LOADING"
                row_for(model_name, purpose, "ollama", state, loaded=is_loaded,
                        task=_task(job), **base)
            elif failure:
                row_for(model_name, purpose, "ollama", "FAILED", loaded=is_loaded,
                        **base, error=failure)
            elif is_loaded:
                # Resident in memory but not inferencing — not the same as RUNNING.
                row_for(model_name, purpose, "ollama", "LOADED_IDLE", loaded=True, **base)
            else:
                # In inventory, not in memory: AVAILABLE when the product routes
                # work to it, INSTALLED when it is merely present on the device.
                row_for(model_name, purpose, "ollama",
                        "AVAILABLE" if purpose else "INSTALLED", loaded=False, **base)

        # Whisper (transcription) runs through the MLX bridge or faster-whisper.
        slot = owner_stats["capabilities"].get("TRANSCRIPTION")
        whisper_name = whisper.get("model") or settings.mlx_whisper_model
        transcribing = next((j for j in running if j["kind"] == "TRANSCRIPTION"), None)
        if not online:
            state, detail = "OFFLINE", None
        elif not fresh or not whisper:
            state, detail = "UNKNOWN", None
        elif transcribing:
            state, detail = "RUNNING", whisper.get("engine")
        elif _failure(slot):
            state, detail = "FAILED", whisper.get("engine")
        elif whisper.get("available"):
            state, detail = "AVAILABLE", whisper.get("engine")
        elif whisper.get("downloaded"):
            state, detail = "INSTALLED", "model downloaded; MLX bridge is not running"
        else:
            state, detail = "NOT_INSTALLED", "no MLX bridge and no faster-whisper on the device"
        row_for(whisper_name, "transcription", "mlx", state, slot=slot, detail=detail,
                task=f"TRANSCRIPTION · {transcribing['stage']}".rstrip(" ·") if transcribing and online else None,
                error=_failure(slot) if state in ("FAILED", "OFFLINE") else None)

        # FFmpeg (render / media analysis).
        media_slots = [owner_stats["capabilities"].get(c) for c in MEDIA_CAPABILITIES]
        media_slots = [s for s in media_slots if s]
        slot = max(media_slots, key=lambda s: s["last_at"] or _EPOCH, default=None)
        if slot is not None:
            slot = dict(slot)
            for other in media_slots:
                slot["last_success_at"] = _latest(slot["last_success_at"], other["last_success_at"])
        rendering = next((j for j in running if j["kind"] in MEDIA_CAPABILITIES), None)
        version = ffmpeg.get("version")
        if not online:
            state = "OFFLINE"
        elif not fresh or ffmpeg.get("present") is None:
            state = "UNKNOWN"
        elif not ffmpeg.get("present"):
            state = "NOT_INSTALLED"
        elif rendering:
            state = "RUNNING"
        elif _failure(slot):
            state = "FAILED"
        else:
            state = "AVAILABLE"
        row_for("ffmpeg", "media", "ffmpeg", state, slot=slot,
                detail=f"version {version}" if version and fresh else None,
                task=f"{rendering['kind']} · {rendering['stage']}".rstrip(" ·") if rendering and online else None,
                error=_failure(slot) if state in ("FAILED", "OFFLINE") else None)

    return {
        "generated_at": now.isoformat(),
        "mode": mode,
        "heartbeat_seconds": HEARTBEAT_SECONDS,
        "online_window_seconds": ONLINE_WINDOW_SECONDS,
        "devices": devices,
        "models": models,
        "routing": _routing(),
        "setup": {
            "connected": any(d["status"] == "online" for d in devices),
            "steps": setup_steps(api_url),
            "pair_href": PAIR_HREF,
        },
    }


def _routing() -> dict:
    """The adaptive router's current registry and profile (never a secret)."""
    try:
        from . import model_router

        return {
            "profile": settings.model_profile,
            "available_gb": settings.model_available_gb,
            "measured_available_gb": model_router.measure_available_gb(),
            "registry": model_router.summary(),
            "selected": {
                kind: model_router.select_for_kind(kind)
                for kind in ("ideate", "claim_verify", "clip_review", "editor")
            },
        }
    except Exception:  # noqa: BLE001 - a status page never breaks on this
        return {"profile": settings.model_profile, "registry": None, "selected": {}}


def worker_api_url() -> str:
    """Where a worker on the operator's computer reaches this API."""
    return (os.environ.get("WORKER_API_URL") or "http://localhost:8000").rstrip("/")


def setup_steps(api_url: str | None = None) -> list[str]:
    """What the user does, in order. The connect command itself carries a
    one-time code, so it is issued on the Devices page, not printed here."""
    model = _text_model()
    if not _MODEL_NAME.match(model) or model.endswith(":cloud"):
        model = DEFAULT_WORKER_MODEL
    return [
        "ollama serve   # skip if Ollama is already running",
        f"ollama pull {model}   # skip if a local text model is already installed",
        "Open Settings → Devices, choose \"Connect this computer\" and run the one "
        "command it shows in the Clipdesk folder",
    ]


def _load(user: dict):
    admin = user.get("role") == "admin"
    scope, params = ("", ()) if admin else ("AND user_id = %s", (user["id"],))
    with db.session() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    _DEVICES_SQL.format(runtime="runtime, runtime_at", scope=scope), params)
                device_rows = cur.fetchall()
        except Exception as exc:  # noqa: BLE001
            # Migration 0057 not applied yet: report devices without a runtime.
            if "runtime" not in str(exc):
                raise
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute(
                    _DEVICES_SQL.format(runtime="NULL, NULL", scope=scope), params)
                device_rows = cur.fetchall()
        owners = sorted({str(r[1]) for r in device_rows} | {str(user["id"])})
        with conn.cursor() as cur:
            cur.execute(_JOBS_SQL, (owners, owners))
            job_rows = cur.fetchall()
    return device_rows, job_rows


@router.get("/dashboard/runtime")
def runtime(request: Request):
    user = current_user(request)
    device_rows, job_rows = _load(user)
    return build_runtime(
        device_rows, job_rows, datetime.datetime.now(datetime.timezone.utc),
        (settings.execution_mode or "").upper() or None,
    )


@router.post("/dashboard/runtime/test")
def test_model(request: Request, payload: dict):
    """Queue one tiny real inference for the signed-in user's own worker."""
    from .remote_inference import _enqueue

    user = current_user(request)
    model = payload.get("model")
    if not isinstance(model, str) or not _MODEL_NAME.match(model.strip()):
        raise HTTPException(422, "a model name is required")
    model = model.strip()
    body = {
        "system": "You are a connectivity check.", "prompt": TEST_PROMPT,
        "schema": None, "kind": "runtime_test", "model": model,
    }
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM jobs WHERE user_id = %s AND state IN ('queued', 'running') "
                "AND payload->>'kind' = 'runtime_test'",
                (user["id"],),
            )
            if cur.fetchone()[0] >= TEST_MAX_QUEUED:
                raise HTTPException(429, "a model test is already waiting for the worker")
            job_id = _enqueue(cur, user["id"], "TEXT_INFERENCE",
                              "runtime-test:" + secrets.token_hex(8), body)
    audit(user["id"], "worker.runtime.test", "job", job_id, {"model": model})
    return {"job_id": job_id}


@router.get("/dashboard/runtime/test/{job_id}")
def test_result(job_id: str, request: Request):
    user = current_user(request)
    try:
        job_id = str(uuid.UUID(job_id))
    except ValueError:
        raise HTTPException(404, "test not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT state, result, error, stage, payload->>'model', updated_at "
                "FROM jobs WHERE id = %s AND user_id = %s "
                "AND payload->>'kind' = 'runtime_test'",
                (job_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "test not found")
    state, result, error, stage, model, updated = row
    result = result if isinstance(result, dict) else {}
    status = {"queued": "waiting_for_worker"}.get(state, state)
    if state == "queued" and error:
        status = "failed"
    return {
        "job_id": job_id, "status": status, "model": result.get("model") or model,
        "output": (result.get("output") or "")[:400] if state == "done" else None,
        "error": (error or "")[:ERROR_LIMIT] or None, "stage": stage,
        "updated_at": _iso(updated),
    }
