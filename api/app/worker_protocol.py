"""Authenticated local AI worker protocol.

A local device initiates pairing with the cloud control plane, receives a
short-lived bearer token (stored only as a hash) and claims typed jobs from the
canonical queue. The cloud never accepts shell commands and never grants raw
filesystem access; a job carries a typed contract the worker executes locally.

Token auth is independent of the browser session, so `/worker/*` is exempt from
double-submit CSRF (see users.csrf_protect).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import secrets
import threading
import time
import uuid

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request

from . import db, user_limits
from .config import settings
from .ratelimit import SlidingWindow, client_ip
from .scheduler import priority_sql as _priority_sql
from .users import audit, current_user, require_admin

def _research_kinds() -> tuple:
    # Imported lazily: the research runner imports modules that import this one.
    from .research_worker import KINDS

    return KINDS


router = APIRouter()

CAPABILITIES = (
    "TEXT_INFERENCE", "CREATIVE_INFERENCE", "VISION_INFERENCE",
    "TRANSCRIPTION", "MEDIA_ANALYSIS", "VIDEO_RENDER",
)
# What a device paired by an ordinary signed-in user may ever claim. Media
# rendering and analysis stay with administrator-issued devices.
SELF_SERVICE_CAPABILITIES = (
    "TEXT_INFERENCE", "CREATIVE_INFERENCE", "TRANSCRIPTION", "VISION_INFERENCE",
)
CONNECT_CODE_BYTES = 24            # 192 bits: the code is a lookup key
CONNECT_RATE_PER_MINUTE = 10       # redemption attempts per IP
MAX_PENDING_PER_USER = 5
# Renewed by every sign of life (live output every 1.5 s while generating,
# progress, the client's 60 s renewer); see the D14 note above REAP_SQL.
LEASE_SECONDS = 90
TOKEN_DAYS = max(1, min(90, settings.worker_token_days))
PAIRING_MINUTES = 10
PAIR_MAX_ATTEMPTS = 5
PAIR_LOCK_MINUTES = 15
# The device heartbeats on this interval even when idle; a device that has not
# been seen for ONLINE_WINDOW_SECONDS (~3 intervals plus grace) is offline.
HEARTBEAT_SECONDS = 10
ONLINE_WINDOW_SECONDS = HEARTBEAT_SECONDS * 3 + 15  # 45s
# Every capability this protocol claims is a heavy Mac workload. One at a time
# per device; hierarchical parent research jobs run on the API and do not hold
# this lease, so child inference can still claim.
HEAVY_CAPABILITIES = CAPABILITIES
DEVICE_HEAVY_LIMIT = 1
RUNTIME_MAX_BYTES = 64 * 1024
RUNTIME_MAX_MODELS = 200
FAIL_MAX_BACKOFF_SECONDS = 300


# --- device-reported runtime (data only, never executed) --------------------

def _text(value, limit: int = 120) -> str | None:
    if not isinstance(value, str):
        return None
    value = "".join(ch for ch in value if ch.isprintable()).strip()
    return value[:limit] or None


def _flag(value) -> bool | None:
    return value if isinstance(value, bool) else None


def _object(payload) -> dict:
    """A JSON object body, or a 422. FastAPI binds a JSON array to a list, and
    ``payload.get`` on it is a 500 a valid-token device could trigger."""
    if not isinstance(payload, dict):
        raise HTTPException(422, "a JSON object body is required")
    return payload


def _count(value, ceiling: int = 1 << 50) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value < 0 or value > ceiling:
        return None
    return int(value)


def _model_list(value) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    if not isinstance(value, list):
        return out
    for item in value[:RUNTIME_MAX_MODELS]:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"), 160)
        if not name or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "size_bytes": _count(item.get("size_bytes"))})
    return out


def sanitize_runtime(raw) -> dict | None:
    """Reduce a device-supplied runtime report to the known, bounded shape.

    Unknown keys are dropped, strings truncated, numbers range-checked and the
    whole report size-capped. The result is stored and displayed; no part of it
    is ever interpreted as a command, path or URL to call.
    """
    if not isinstance(raw, dict):
        return None
    try:
        if len(json.dumps(raw)) > RUNTIME_MAX_BYTES:
            return None
    except (TypeError, ValueError):
        return None
    out: dict = {}
    ollama = raw.get("ollama")
    if isinstance(ollama, dict):
        out["ollama"] = {
            "reachable": _flag(ollama.get("reachable")),
            "models": _model_list(ollama.get("models")),
            "loaded": _model_list(ollama.get("loaded")),
        }
    mlx = raw.get("mlx")
    if isinstance(mlx, dict):
        out["mlx"] = {
            "reachable": _flag(mlx.get("reachable")),
            "model": _text(mlx.get("model"), 160),
        }
    whisper = raw.get("whisper")
    if isinstance(whisper, dict):
        engine = _text(whisper.get("engine"), 40)
        out["whisper"] = {
            "available": _flag(whisper.get("available")),
            "engine": engine if engine in ("mlx", "faster_whisper") else None,
            "model": _text(whisper.get("model"), 160),
            "downloaded": _flag(whisper.get("downloaded")),
        }
    ffmpeg = raw.get("ffmpeg")
    if isinstance(ffmpeg, dict):
        out["ffmpeg"] = {
            "present": _flag(ffmpeg.get("present")),
            "version": _text(ffmpeg.get("version"), 60),
        }
    memory = raw.get("memory")
    if isinstance(memory, dict):
        total = _count(memory.get("total_bytes"))
        used = _count(memory.get("used_bytes"))
        if total and used is not None and used <= total:
            out["memory"] = {"total_bytes": total, "used_bytes": used}
    job = raw.get("job")
    if isinstance(job, dict):
        job_id = _text(job.get("id"), 64)
        if job_id:
            out["job"] = {
                "id": job_id,
                "kind": _text(job.get("kind"), 60),
                "model": _text(job.get("model"), 160),
                "task": _text(job.get("task"), 60),
                "stage": _text(job.get("stage"), 80),
            }
    client = raw.get("client")
    if isinstance(client, dict):
        out["client"] = {
            "version": _text(client.get("version"), 40),
            "platform": _text(client.get("platform"), 60),
            "default_model": _text(client.get("default_model"), 160),
            "heartbeat_seconds": _count(client.get("heartbeat_seconds"), 3600),
        }
    maintenance = raw.get("maintenance")
    if isinstance(maintenance, dict):
        out["maintenance"] = {
            "mode": _text(maintenance.get("mode"), 16),
            "ran_at": _text(maintenance.get("ran_at"), 40),
            "reclaimed_bytes": _count(maintenance.get("reclaimed_bytes"), 1e12),
            "removed": _count(len(maintenance.get("removed") or []), 100000),
        }
    return out or None


def _store_runtime(device_id: str, raw) -> bool:
    runtime = sanitize_runtime(raw)
    if runtime is None:
        return False
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE worker_devices SET runtime = %s, runtime_at = now() "
                    "WHERE id = %s",
                    (json.dumps(runtime), device_id),
                )
    except Exception:  # noqa: BLE001 - a report must never break the heartbeat
        return False
    return True


def _was_offline(device: dict) -> bool:
    seen = device.get("last_seen_at")
    if seen is None:
        return True
    age = datetime.datetime.now(datetime.timezone.utc) - seen
    return age.total_seconds() > ONLINE_WINDOW_SECONDS


def _wake_waiting_runs(device: dict) -> int:
    """A device came back: make research runs parked for it resume now.

    A run parked as `waiting` re-queues itself every 20 seconds; this only
    removes that delay. Retry backoff of genuinely failed jobs is untouched
    because only runs whose status is `waiting` are selected.
    """
    org = share_scope(device["id"])["organization_id"]
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE jobs j SET available_at = now(), updated_at = now() "
                    "FROM research_runs r WHERE r.job_id = j.id "
                    "AND r.status = 'waiting' AND j.state = 'queued' "
                    "AND j.available_at > now() "
                    "AND j.kind = ANY(%s) "
                    "AND (j.payload->>'user_id' = %s OR (%s::uuid IS NOT NULL AND "
                    "j.payload->>'user_id' IN (SELECT m.user_id::text FROM "
                    "organization_members m WHERE m.organization_id = %s::uuid)))",
                    (list(_research_kinds()), device["user_id"], org, org),
                )
                return cur.rowcount
    except Exception:  # noqa: BLE001 - a nudge is best effort
        return 0


def share_scope(device_id: str) -> dict:
    """Which accounts' jobs this device may claim besides its owner's.

    ``organization_id``: the one organization the device is shared with, or
    None (private). A share counts only while the device's owner is still a
    member of that organization. ``platform``: the owner is the platform admin
    and the device is shared, so it may also run jobs that belong to no
    account (``jobs.user_id IS NULL``).

    Read per call so a toggle takes effect on the next claim. Private when the
    columns do not exist yet or the read fails: unknown means private.
    """
    private = {"organization_id": None, "platform": False}
    try:
        # One autocommit read (was a pooled session on every claim).
        rows = _one_trip(
            "SELECT d.shared, d.organization_id, u.role, EXISTS ("
            "SELECT 1 FROM organization_members m WHERE m.organization_id = "
            "d.organization_id AND m.user_id = d.user_id) "
            "FROM worker_devices d JOIN users u ON u.id = d.user_id WHERE d.id = %s",
            (device_id,),
        )
        row = rows[0] if rows else None
    except Exception:  # noqa: BLE001 - unknown means private
        return private
    if not row or not row[0]:
        return private
    org = str(row[1]) if row[1] and row[3] else None
    return {"organization_id": org, "platform": bool(org) and row[2] == "admin"}


def _device_shared(device_id: str) -> bool:
    """Whether the device currently serves anyone besides its owner."""
    return share_scope(device_id)["organization_id"] is not None


# --- tokens ----------------------------------------------------------------

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _issue_token(cur, device_id: str, days: int = TOKEN_DAYS) -> tuple[str, datetime.datetime]:
    token = secrets.token_urlsafe(32)
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)
    cur.execute(
        "INSERT INTO worker_tokens (device_id, token_hash, expires_at) VALUES (%s, %s, %s)",
        (device_id, _hash(token), expires),
    )
    return token, expires


def _one_trip(sql: str, params=()) -> list:
    """Run ONE statement in autocommit and return its rows (one round trip).

    A pooled session is BEGIN + statement(s) + COMMIT: ~0.89 s against the
    managed database where one autocommit statement is ~0.30 s (measured
    2026-12-03). Every statement passed here is atomic on its own."""
    with db.session() as conn:
        try:
            conn.autocommit = True
        except Exception:  # noqa: BLE001 - a test stand-in may not support it
            pass
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                if getattr(cur, "description", "unknown") is None:
                    return []
                return cur.fetchall()
        finally:
            if not getattr(conn, "closed", False):
                try:
                    conn.autocommit = False
                except Exception:  # noqa: BLE001
                    pass


# The token lookup and both "seen" touches in ONE statement (Agent A,
# scheduling): every device request (claim, stream, progress, renew,
# completion, heartbeat) paid a pooled session for the lookup plus an
# autocommit statement for the touch (~1.2 s per request against the managed
# database); now one round trip. All CTEs share one snapshot, so the row
# returned carries the PREVIOUS last_seen_at (_was_offline needs it), and an
# invalid, expired or revoked token touches nothing.
DEVICE_AUTH_SQL = """
    WITH found AS (
      SELECT d.id, d.user_id, d.name, d.fingerprint, d.capabilities, d.status,
             d.last_seen_at, t.id AS token_id, t.expires_at, t.revoked_at,
             d.runtime->'client'->>'version' AS client_version
        FROM worker_tokens t JOIN worker_devices d ON d.id = t.device_id
       WHERE t.token_hash = %s
    ),
    ok AS (
      SELECT id, token_id FROM found
       WHERE revoked_at IS NULL AND expires_at >= now() AND status = 'paired'
    ),
    seen AS (
      UPDATE worker_devices SET last_seen_at = now()
       WHERE id IN (SELECT id FROM ok) RETURNING 1
    ),
    used AS (
      UPDATE worker_tokens SET last_used_at = now()
       WHERE id IN (SELECT token_id FROM ok) RETURNING 1
    )
    SELECT id, user_id, name, fingerprint, capabilities, status, last_seen_at,
           token_id, expires_at, revoked_at,
           (SELECT count(*) FROM seen) + (SELECT count(*) FROM used),
           client_version
      FROM found
"""


def _device_from_token(token: str) -> dict | None:
    if not token:
        return None
    try:
        rows = _one_trip(DEVICE_AUTH_SQL, (_hash(token),))
    except psycopg.OperationalError:
        # A stale pooled connection after a database/API restart fails the
        # first touch; one retry on a fresh connection keeps a healthy device
        # online instead of marking it offline. Any other failure is real.
        rows = _one_trip(DEVICE_AUTH_SQL, (_hash(token),))
    row = rows[0] if rows else None
    if row is None:
        return None
    if row[9] is not None or row[8] < datetime.datetime.now(datetime.timezone.utc):
        return None
    if row[5] != "paired":
        return None
    return {
        "id": str(row[0]), "user_id": str(row[1]), "name": row[2],
        "fingerprint": row[3], "capabilities": row[4] or [],
        "status": row[5], "last_seen_at": row[6], "token_id": str(row[7]),
        "client_version": row[11] if len(row) > 11 else None,
    }


def current_device(request: Request) -> dict:
    token = worker_bearer_token(request)
    # Lookup and touches are one statement (DEVICE_AUTH_SQL).
    device = _device_from_token(token)
    if device is None:
        raise HTTPException(401, "a valid worker token is required")
    return device


# --- pairing (admin issues a code; the device redeems it) ------------------

@router.post("/admin/worker-devices")
def create_device(request: Request, payload: dict):
    payload = _object(payload)
    admin = require_admin(request)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "a device name is required")
    capabilities = payload.get("capabilities") or list(CAPABILITIES)
    unknown = [c for c in capabilities if c not in CAPABILITIES]
    if unknown:
        raise HTTPException(422, f"unknown capabilities: {', '.join(unknown)}")
    # 192 bits, stored only as a hash — the same contract as the self-service
    # connect code. The old 32-bit plaintext code was a database-dump exposure.
    code = secrets.token_urlsafe(CONNECT_CODE_BYTES)
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        minutes=PAIRING_MINUTES
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO worker_devices (user_id, name, capabilities, status, "
                "pairing_code, pairing_expires_at) VALUES (%s, %s, %s, 'pending', %s, %s) "
                "RETURNING id",
                (admin["id"], name, json.dumps(capabilities), _hash(code), expires),
            )
            device_id = str(cur.fetchone()[0])
    audit(admin["id"], "worker.device.pair", "worker_device", device_id, {"name": name})
    return {
        "device_id": device_id, "pairing_code": code,
        "expires_at": expires.isoformat(), "capabilities": capabilities,
    }


@router.get("/admin/worker-devices")
def list_devices(request: Request):
    admin = require_admin(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, fingerprint, capabilities, status, paired_at, "
                "last_seen_at, created_at FROM worker_devices WHERE user_id = %s "
                "ORDER BY created_at DESC",
                (admin["id"],),
            )
            rows = cur.fetchall()
    return {"items": [
        {
            "id": str(r[0]), "name": r[1], "fingerprint": r[2],
            "capabilities": r[3] or [], "status": r[4], "paired_at": r[5],
            "last_seen_at": r[6], "created_at": r[7],
        }
        for r in rows
    ]}


@router.post("/admin/worker-devices/{device_id}/revoke")
def admin_revoke_device(device_id: str, request: Request):
    require_admin(request)
    return revoke_device(device_id, request)


def revoke_device(device_id: str, request: Request):
    """Revoke one of the caller's own devices (owner-scoped)."""
    admin = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE worker_devices SET status = 'revoked', revoked_at = now() "
                "WHERE id = %s AND user_id = %s RETURNING id",
                (_uuid_or_404(device_id), admin["id"]),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "device not found")
            cur.execute(
                "UPDATE worker_tokens SET revoked_at = now() "
                "WHERE device_id = %s AND revoked_at IS NULL",
                (device_id,),
            )
    audit(admin["id"], "worker.device.revoke", "worker_device", device_id, {})
    return {"revoked": True}


# --- self-service pairing (any signed-in user, strictly owner-scoped) --------

_connect_rate = SlidingWindow(CONNECT_RATE_PER_MINUTE, 60)
_connect_failures: dict[str, list[float]] = {}
_connect_lock = threading.Lock()


def _connect_locked(ip: str, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    window = PAIR_LOCK_MINUTES * 60
    with _connect_lock:
        hits = [t for t in _connect_failures.get(ip, []) if now - t < window]
        _connect_failures[ip] = hits
        return len(hits) >= PAIR_MAX_ATTEMPTS


def _connect_failed(ip: str, now: float | None = None) -> None:
    with _connect_lock:
        _connect_failures.setdefault(ip, []).append(time.time() if now is None else now)


# Cloudflare (and some CDNs) strip or refuse ``Authorization`` on browser-like
# clients. Workers always send this header too; ``current_device`` accepts either.
WORKER_TOKEN_HEADER = "X-Clipdesk-Worker-Token"


def worker_api_origin(request: Request | None = None) -> str:
    """Where a worker on the user's computer reaches this API.

    Prefer an explicit public URL so Devices never tells creators to redeem
    against ``localhost`` when they are using the hosted product. When unset,
    derive from the incoming request (including Cloudflare forwarded host and
    an ``/api`` prefix when the edge mounts the API there).
    """
    for key in ("WORKER_API_URL", "PUBLIC_API_URL", "CLIPDESK_PUBLIC_API_URL"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value.rstrip("/")
    configured = (getattr(settings, "worker_api_url", None) or "").strip()
    if configured:
        return configured.rstrip("/")
    if request is not None:
        headers = getattr(request, "headers", None) or {}
        proto = (headers.get("x-forwarded-proto") or getattr(
            getattr(request, "url", None), "scheme", None) or "https")
        host = headers.get("x-forwarded-host") or headers.get("host")
        prefix = (os.environ.get("PUBLIC_API_PREFIX")
                  or headers.get("x-forwarded-prefix") or "").rstrip("/")
        # Hosted Clipdesk serves the API under ``/api`` on the product domain.
        if host and not prefix and "localhost" not in host and "127.0.0.1" not in host:
            prefix = "/api"
        if host:
            return f"{proto}://{host}{prefix}".rstrip("/")
    return "http://localhost:8000"


def connect_command(code: str, api: str | None = None,
                    request: Request | None = None) -> str:
    """One shell-safe command. Codes are quoted so leading ``-`` is fine."""
    origin = api or worker_api_origin(request)
    safe = code.replace("'", "'\"'\"'")
    return (f"python3 local/worker_client.py connect --api {origin} "
            f"--code '{safe}'")


def worker_bearer_token(request: Request) -> str:
    """Token from Authorization Bearer or the Cloudflare-safe worker header."""
    headers = getattr(request, "headers", None) or {}
    header = headers.get("authorization") or headers.get("Authorization") or ""
    if isinstance(header, str) and header.lower().startswith("bearer "):
        token = header[7:].strip()
        if token:
            return token
    alt = headers.get(WORKER_TOKEN_HEADER) or headers.get(WORKER_TOKEN_HEADER.lower())
    if isinstance(alt, str) and alt.strip():
        return alt.strip()
    return ""


def _models_of(runtime, fresh: bool) -> list[str]:
    if not fresh or not isinstance(runtime, dict):
        return []
    ollama = runtime.get("ollama") or {}
    return [m["name"] for m in ollama.get("models") or []
            if isinstance(m, dict) and m.get("name") and not str(m["name"]).endswith(":cloud")]


def device_view(row, now: datetime.datetime) -> dict:
    """One of the caller's own devices, in user terms (no secrets, no hashes)."""
    device_id, name, status, paired_at, last_seen, capabilities, runtime, runtime_at, shared = row[:9]
    organization_id = row[9] if len(row) > 9 else None
    if isinstance(runtime, str):
        try:
            runtime = json.loads(runtime)
        except ValueError:
            runtime = None
    online = (status == "paired" and last_seen is not None
              and (now - last_seen).total_seconds() <= ONLINE_WINDOW_SECONDS)
    fresh = bool(online and runtime_at is not None
                 and (now - runtime_at).total_seconds() <= ONLINE_WINDOW_SECONDS)
    models = _models_of(runtime, fresh)
    job = (runtime or {}).get("job") if fresh and isinstance(runtime, dict) else None
    return {
        "id": str(device_id), "name": name,
        "status": "online" if online else ("pending" if status == "pending" else "offline"),
        "online": online,
        "paired_at": paired_at.isoformat() if paired_at else None,
        "last_seen_at": last_seen.isoformat() if last_seen else None,
        "capabilities": list(capabilities or []),
        "models": models, "models_available": len(models),
        "busy": bool(job),
        "shared": bool(shared),
        "organization_id": str(organization_id) if shared and organization_id else None,
    }


@router.post("/me/worker-devices")
def create_my_device(request: Request, payload: dict | None = None):
    """Start connecting the signed-in user's own computer.

    Returns a one-time connect code and the single command that redeems it.
    The code is shown once; only its hash is stored.
    """
    payload = _object(payload or {})
    user = current_user(request)
    user_limits.enforce_devices(user["id"])
    name = _text((payload or {}).get("name"), 60) or "My computer"
    code = secrets.token_urlsafe(CONNECT_CODE_BYTES)
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        minutes=PAIRING_MINUTES
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            # Unredeemed codes are not kept around: expired ones are dropped and
            # one user cannot pile up live ones.
            cur.execute(
                "DELETE FROM worker_devices WHERE user_id = %s AND status = 'pending' "
                "AND connect_code_hash IS NOT NULL AND pairing_expires_at < now()",
                (user["id"],),
            )
            cur.execute(
                "SELECT count(*) FROM worker_devices WHERE user_id = %s "
                "AND status = 'pending' AND connect_code_hash IS NOT NULL",
                (user["id"],),
            )
            if cur.fetchone()[0] >= MAX_PENDING_PER_USER:
                raise HTTPException(429, "too many unused connect codes; wait a few minutes")
            cur.execute(
                "INSERT INTO worker_devices (user_id, name, capabilities, status, "
                "connect_code_hash, pairing_expires_at) "
                "VALUES (%s, %s, %s, 'pending', %s, %s) RETURNING id",
                (user["id"], name, json.dumps(list(SELF_SERVICE_CAPABILITIES)),
                 _hash(code), expires),
            )
            device_id = str(cur.fetchone()[0])
    audit(user["id"], "worker.device.pair", "worker_device", device_id,
          {"name": name, "self_service": True})
    return {
        "device_id": device_id, "pairing_code": code,
        "expires_at": expires.isoformat(),
        "command": connect_command(code, request=request),
        "api": worker_api_origin(request),
    }


@router.get("/me/worker-devices")
def list_my_devices(request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, status, paired_at, last_seen_at, capabilities, "
                "runtime, runtime_at, shared, organization_id FROM worker_devices "
                "WHERE user_id = %s AND status <> 'revoked' "
                "AND (status = 'paired' OR pairing_expires_at > now()) "
                "ORDER BY (status = 'paired') DESC, last_seen_at DESC NULLS LAST, "
                "created_at DESC LIMIT 50",
                (user["id"],),
            )
            rows = cur.fetchall()
    now = datetime.datetime.now(datetime.timezone.utc)
    return {"items": [device_view(r, now) for r in rows]}


@router.post("/me/worker-devices/{device_id}/revoke")
def revoke_my_device(device_id: str, request: Request):
    return revoke_device(device_id, request)


@router.post("/me/worker-devices/{device_id}/share")
def share_my_device(device_id: str, request: Request, payload: dict):
    """Owner-only switch: let this device run jobs for ONE organization's
    members, or stop.

    Turning sharing ON requires the device owner to be an owner or admin of
    the target organization (default: the owner's active organization). A
    shared device claims only jobs whose owner is a member of that
    organization; it never serves other tenants. Turning it OFF is always
    allowed for the owner. Every change is audit-logged."""
    payload = _object(payload)
    from . import orgs

    user = current_user(request)
    shared = payload.get("shared")
    if not isinstance(shared, bool):
        raise HTTPException(422, "shared must be true or false")
    org_id = None
    if shared:
        wanted = payload.get("organization_id")
        if wanted is None:
            active = orgs.active_org(user)
            wanted = active["id"] if active else None
        if not wanted:
            raise HTTPException(409, "you are not a member of any organization")
        try:
            org_id = str(uuid.UUID(str(wanted)))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(404, "organization not found")
        role = orgs.role_in(user["id"], org_id)
        if role is None:
            raise HTTPException(404, "organization not found")
        if role not in orgs.MANAGER_ROLES:
            raise HTTPException(
                403, "only an owner or admin of the organization can share a device with it")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE worker_devices SET shared = %s, organization_id = %s "
                "WHERE id = %s AND user_id = %s AND status = 'paired' RETURNING id",
                (shared, org_id, _uuid_or_404(device_id), user["id"]),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "device not found")
    audit(user["id"], "worker.device.share", "worker_device", device_id,
          {"shared": shared, "organization_id": org_id})
    return {"id": device_id, "shared": shared, "organization_id": org_id}


def _uuid_or_404(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "device not found")


@router.post("/worker/connect")
def connect(request: Request, payload: dict):
    """Redeem a one-time connect code. The code alone identifies the pending
    device, so every failure looks the same and attempts are limited per IP."""
    payload = _object(payload)
    ip = client_ip(request)
    if _connect_locked(ip) or not _connect_rate.allow(ip):
        raise HTTPException(429, "too many pairing attempts; try later")
    code = payload.get("code")
    fingerprint = _text(payload.get("fingerprint"), 120)
    if not isinstance(code, str) or not code.strip() or not fingerprint:
        raise HTTPException(422, "code and fingerprint are required")
    offered = payload.get("capabilities")
    if not isinstance(offered, list) or any(c not in CAPABILITIES for c in offered):
        raise HTTPException(422, "capabilities must be a list of known capabilities")
    now = datetime.datetime.now(datetime.timezone.utc)
    refused = HTTPException(403, "invalid, expired or already-used connect code")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status, pairing_expires_at, capabilities, user_id "
                "FROM worker_devices WHERE connect_code_hash = %s FOR UPDATE",
                (_hash(code.strip()),),
            )
            row = cur.fetchone()
            if (row is None or row[1] != "pending" or row[2] is None or row[2] < now):
                _connect_failed(ip)
                raise refused
            device_id, user_id = str(row[0]), str(row[4])
            # The plan's device cap, checked again at redemption: several codes
            # issued under the cap must not all become paired devices.
            user_limits.enforce_devices(user_id)
            allowed = set(row[3] or []) & set(SELF_SERVICE_CAPABILITIES)
            capabilities = [c for c in CAPABILITIES if c in offered and c in allowed]
            if not capabilities:
                # Nothing is consumed: the user can start Ollama and retry.
                raise HTTPException(
                    422, "no local AI runtime was found on this computer; start Ollama "
                         "and pull a model, then run the command again")
            cur.execute(
                "SELECT 1 FROM worker_devices WHERE fingerprint = %s AND id <> %s",
                (fingerprint, device_id),
            )
            if cur.fetchone() is not None:
                raise HTTPException(409, "this device identity is already registered")
            cur.execute(
                "UPDATE worker_devices SET status = 'paired', fingerprint = %s, "
                "paired_at = now(), connect_code_hash = NULL, pairing_code = NULL, "
                "pairing_expires_at = NULL, capabilities = %s, pair_attempts = 0, "
                "pair_locked_until = NULL, last_seen_at = NULL WHERE id = %s",
                (fingerprint, json.dumps(capabilities), device_id),
            )
            token, expires = _issue_token(cur, device_id)
            cur.execute("SELECT name FROM worker_devices WHERE id = %s", (device_id,))
            name = cur.fetchone()[0]
    audit(user_id, "worker.device.paired", "worker_device", device_id, {"self_service": True})
    return {
        "token": token, "expires_at": expires.isoformat(), "device_id": device_id,
        "name": name, "capabilities": capabilities,
        "heartbeat_seconds": HEARTBEAT_SECONDS,
    }


@router.post("/worker/pair")
def pair(payload: dict):
    payload = _object(payload)
    device_id = payload.get("device_id")
    code = (payload.get("pairing_code") or "").strip()
    fingerprint = (payload.get("fingerprint") or "").strip()
    if not device_id or not code or not fingerprint:
        raise HTTPException(422, "device_id, pairing_code and fingerprint are required")
    offered = payload.get("capabilities") or []
    unknown = [c for c in offered if c not in CAPABILITIES]
    if unknown:
        raise HTTPException(422, f"unknown capabilities: {', '.join(unknown)}")
    now = datetime.datetime.now(datetime.timezone.utc)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status, pairing_code, pairing_expires_at, capabilities, "
                "user_id, pair_attempts, pair_locked_until "
                "FROM worker_devices WHERE id = %s FOR UPDATE",
                (device_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "device not found")
            if row[7] is not None and row[7] > now:
                raise HTTPException(429, "too many pairing attempts; try later")
            if row[1] != "pending" or row[2] != _hash(code):
                _record_pair_failure(cur, device_id, row[6] or 0, now)
                raise HTTPException(403, "invalid or already-used pairing code")
            if row[3] < now:
                raise HTTPException(403, "pairing code expired")
            # The device reports the runtimes it actually has; the intersection
            # with the administrator's set is what it may claim. A device without
            # Whisper therefore cannot advertise TRANSCRIPTION.
            allowed = set(row[4] or [])
            capabilities = [c for c in offered if c in allowed]
            if not capabilities:
                # Nothing is consumed: the client can install the runtime and
                # retry. An empty intersection used to grant the full admin set.
                raise HTTPException(
                    422, "no requested capability is allowed for this device")
            cur.execute(
                "UPDATE worker_devices SET status = 'paired', fingerprint = %s, "
                "paired_at = now(), pairing_code = NULL, pairing_expires_at = NULL, "
                "capabilities = %s, pair_attempts = 0, pair_locked_until = NULL "
                "WHERE id = %s",
                (fingerprint, json.dumps(capabilities), device_id),
            )
            token, expires = _issue_token(cur, device_id)
            user_id = str(row[5])
    audit(user_id, "worker.device.paired", "worker_device", device_id, {})
    return {
        "token": token, "expires_at": expires.isoformat(),
        "device_id": device_id, "capabilities": capabilities,
    }


def _record_pair_failure(cur, device_id: str, attempts: int, now: datetime.datetime) -> None:
    attempts += 1
    locked = None
    if attempts >= PAIR_MAX_ATTEMPTS:
        locked = now + datetime.timedelta(minutes=PAIR_LOCK_MINUTES)
        attempts = 0
    cur.execute(
        "UPDATE worker_devices SET pair_attempts = %s, pair_locked_until = %s "
        "WHERE id = %s",
        (attempts, locked, device_id),
    )


@router.post("/worker/rotate")
def rotate(device: dict = Depends(current_device)):
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE worker_tokens SET revoked_at = now() WHERE device_id = %s",
                (device["id"],),
            )
            token, expires = _issue_token(cur, device["id"])
    return {"token": token, "expires_at": expires.isoformat()}


@router.get("/worker/me")
def me(device: dict = Depends(current_device)):
    return {
        "device_id": device["id"], "name": device["name"],
        "capabilities": device["capabilities"], "last_seen_at": device["last_seen_at"],
    }


# --- job claiming ---------------------------------------------------------

@router.post("/admin/local-jobs")
def enqueue_local_job(request: Request, payload: dict):
    """Queue a typed job for a local worker. Honest state: WAITING_FOR_WORKER.

    Admin-only: it accepts an arbitrary typed payload and, for an admin, a
    target `user_id`. Open to every creator it let anyone run a prompt on a
    victim's own computer and flood their queue."""
    payload = _object(payload)
    admin = require_admin(request)
    capability = payload.get("capability")
    if capability not in CAPABILITIES:
        raise HTTPException(422, f"capability must be one of: {', '.join(CAPABILITIES)}")
    body = payload.get("payload")
    if not isinstance(body, dict):
        raise HTTPException(422, "a typed payload object is required")
    user_id = payload.get("user_id") or admin["id"]
    idempotency = payload.get("idempotency_key") or secrets.token_hex(8)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO jobs (kind, capability, payload, user_id, state, available_at, "
                "idempotency_key) VALUES (%s, %s, %s, %s, 'queued', now(), %s) RETURNING id",
                (capability, capability, json.dumps(body), user_id, idempotency),
            )
            job_id = str(cur.fetchone()[0])
    audit(admin["id"], "worker.job.enqueue", "job", job_id, {"capability": capability})
    return {"job_id": job_id, "state": "WAITING_FOR_WORKER", "capability": capability}


# D14 (Agent A): a device that stopped mid-job held its job, and through the
# machine-wide heavy lease every later job, for the whole 300 s lease. Now:
#  * the lease is LEASE_SECONDS (90 s) and every sign of life renews it: live
#    output (every 1.5 s while generating), progress, renew (every 60 s from
#    the client's renewer); a silent device loses the job within 90 s;
#  * when a device claims, it is idle by construction (its loop claims only
#    between jobs, under its local heavy lock), so its OWN running jobs that
#    have shown no sign of life for STALE_ATTEMPT_SECONDS are leftovers of a
#    crashed process: they are released at once, and the restarted worker
#    takes them back on the same claim instead of answering device_heavy_busy;
#  * a released job counts its attempt; after MAX_DEVICE_ATTEMPTS it fails
#    with a truthful error instead of bouncing between devices forever.
# The model call itself has stopped in every released case: a crashed client
# closed its socket (Ollama stops on close) and a live client gets 409 on its
# next post and aborts the stream.
STALE_ATTEMPT_SECONDS = 20
REAP_SQL = """
    UPDATE jobs SET
        state = CASE WHEN attempts >= %s THEN 'failed' ELSE 'queued' END,
        error = CASE WHEN attempts >= %s
                     THEN 'the device stopped responding during this job ' || attempts || ' times'
                     ELSE error END,
        locked_by = NULL, worker_device_id = NULL, lease_expires_at = NULL,
        updated_at = now()
     WHERE state = 'running' AND worker_device_id IS NOT NULL
       AND (lease_expires_at < now()
            OR (worker_device_id = %s::uuid
                AND coalesce(heartbeat_at, updated_at)
                    < now() - make_interval(secs => %s)))
    RETURNING id
"""


def _reap_expired_leases(device_id: str | None = None) -> int:
    """Release expired leases, and the claiming device's stale attempts."""
    try:
        rows = _one_trip(REAP_SQL, (MAX_DEVICE_ATTEMPTS, MAX_DEVICE_ATTEMPTS,
                                    device_id, STALE_ATTEMPT_SECONDS))
    except Exception:  # noqa: BLE001 - a sweep never blocks a claim
        return 0
    return len(rows)


def _wake_runs_of(rows) -> None:
    """A device took (or finished) a research run's model call: if that run
    parked to free its slot, make its research job claimable now. Off the
    request path, on the ordered background writer."""
    run_ids = {str((payload or {}).get("run_id")) for payload in rows
               if isinstance(payload, dict) and (payload or {}).get("run_id")}
    if not run_ids:
        return
    from .remote_inference import later
    from .scheduler import wake_run

    for run_id in run_ids:
        later(wake_run, run_id)


# The oldest local worker client this server hands work to. A client below it
# speaks an older job contract: it gets HTTP 426 with an actionable message
# instead of jobs it would run wrongly. Default = today's client (3).
MIN_CLIENT_VERSION = int(os.environ.get("WORKER_MIN_CLIENT_VERSION", "3") or 3)


def client_version_refusal(device: dict, payload: dict | None) -> str | None:
    """Why this device's client is too old to claim, or None.

    The version comes from the claim itself (current clients) or from the last
    runtime report. An unknown version is allowed: a client that has not
    reported yet is not proven old, and refusing it would strand every device
    right after pairing."""
    raw = (payload or {}).get("client_version") or device.get("client_version")
    try:
        version = int(str(raw).strip().split(".")[0]) if raw not in (None, "") else None
    except ValueError:
        version = None
    if version is None or version >= MIN_CLIENT_VERSION:
        return None
    return (f"This computer runs Clipdesk worker version {version}; this server needs "
            f"version {MIN_CLIENT_VERSION} or newer. Update the Clipdesk app or worker "
            "on this computer, then it will pick up work again.")


@router.post("/worker/jobs/claim")
def claim_jobs(device: dict = Depends(current_device), payload: dict | None = None):
    payload = _object(payload or {})
    refusal = client_version_refusal(device, payload)
    if refusal:
        raise HTTPException(426, refusal)
    try:
        # Clients may ask for more; the device heavy lease still caps at one.
        limit = max(1, min(DEVICE_HEAVY_LIMIT, int((payload or {}).get("limit", 1))))
    except (TypeError, ValueError):
        limit = DEVICE_HEAVY_LIMIT
    # The model this device ran last, so a claim prefers that model and keeps it
    # resident instead of reloading between compatible jobs.
    preferred = str((payload or {}).get("preferred_model") or "").strip()
    deployment = settings.resolved_deployment_id
    from .telemetry import MEM_PRESSURE_DEFER_REASON, device_defers_heavy_admission

    # Memory-pressure scheduling (Phase 6): idle devices defer claiming heavy
    # work while macOS reports warning/critical VM pressure (or heavy swap when
    # pressure is unknown). Missing/stale telemetry does not block.
    if device_defers_heavy_admission(device["id"]):
        return {"items": [], "deferred": True, "reason": MEM_PRESSURE_DEFER_REASON}
    if _was_offline(device):
        _wake_waiting_runs(device)
    caps = device["capabilities"] or list(CAPABILITIES)
    heavy_caps = [c for c in caps if c in HEAVY_CAPABILITIES] or list(HEAVY_CAPABILITIES)
    # Private by default: a device claims only its owner's jobs. A device its
    # owner shared with an organization (migration 0072) may also claim jobs
    # of that organization's members, never another tenant's; a platform
    # admin's shared device also runs account-less jobs. The owner's own jobs
    # always go first. The job's user_id is never changed.
    scope = share_scope(device["id"])
    share_org, platform = scope["organization_id"], scope["platform"]
    fingerprint = device.get("fingerprint")
    # Each statement below is atomic on its own and runs in autocommit: one
    # round trip each (the claim used to be a pooled session of BEGIN, reap,
    # claim, COMMIT plus a separate share-scope session: ~3.3 s per claim
    # against the managed database; now ~4 trips, ~1.2 s).
    _reap_expired_leases(device["id"])
    # Atomic machine-wide heavy lease: one UPDATE that refuses to pick
    # a row when this device OR any other device with the same
    # fingerprint already holds a running heavy job. Two concurrent
    # claims cannot both pass a separate busy SELECT.
    lease = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=LEASE_SECONDS
    )
    attempt_id = str(uuid.uuid4())
    # Claim order: interactive model calls first (scheduler.priority_sql:
    # a hook rewrite never waits behind queued bulk research), then the
    # device owner's own work, then the oldest run's calls (order_epoch) so
    # one run finishes instead of every run advancing one slow step.
    rows = _one_trip(
        f"""
        WITH busy AS (
          SELECT 1
            FROM jobs j
            JOIN worker_devices d ON d.id = j.worker_device_id
           WHERE j.state = 'running'
             AND j.capability = ANY(%s)
             -- A device only claims its own deployment's jobs: two stacks
             -- sharing one database must not let a device run another
             -- deployment's prompts.
             AND (j.payload->>'deployment_id' = %s
                  OR j.payload->>'deployment_id' IS NULL)
             AND (j.lease_expires_at IS NULL OR j.lease_expires_at > now())
             AND (
               j.worker_device_id = %s::uuid
               OR (%s::text IS NOT NULL AND d.fingerprint IS NOT NULL
                   AND d.fingerprint = %s::text)
             )
           LIMIT 1
        ),
        pick AS (
          SELECT j.id
            FROM jobs j
           WHERE j.state = 'queued' AND j.available_at <= now()
             AND (j.payload->>'deadline_epoch' IS NULL
                  OR (j.payload->>'deadline_epoch')::float8
                     > extract(epoch from now()) + 15)
             AND (j.user_id = %s::uuid
                  OR (%s::uuid IS NOT NULL AND j.user_id IN (
                        SELECT m.user_id FROM organization_members m
                         WHERE m.organization_id = %s::uuid))
                  OR (%s AND j.user_id IS NULL))
             AND j.capability = ANY(%s)
             AND (j.payload->>'deployment_id' = %s
                  OR j.payload->>'deployment_id' IS NULL)
             AND NOT EXISTS (SELECT 1 FROM busy)
           ORDER BY {_priority_sql('j')},
                    (j.user_id = %s::uuid) DESC,
                    -- Model affinity: keep the model this device just ran
                    -- resident, so two creative calls in a row do not pay a
                    -- 75 s reload between them. Priority and ownership still
                    -- come first and age below is the tie-break, so no job
                    -- starves.
                    (%s::text IS NOT NULL AND j.payload->>'model' = %s) DESC,
                    COALESCE((j.payload->>'order_epoch')::float8,
                             extract(epoch from j.created_at)),
                    j.available_at, j.id
           LIMIT %s
           FOR UPDATE SKIP LOCKED
        )
        UPDATE jobs j SET
            state = 'running',
            locked_by = %s::uuid,
            worker_device_id = %s::uuid,
            lease_expires_at = %s,
            heartbeat_at = now(),
            attempts = attempts + 1,
            attempt = attempt + 1,
            attempt_id = %s::uuid,
            payload = jsonb_set(j.payload, '{{deadline_epoch}}', to_jsonb(
                round((extract(epoch from now())
                       + GREATEST(30, LEAST(%s, COALESCE(
                            (j.payload->>'budget_seconds')::numeric,
                            %s))))::numeric, 3))),
            updated_at = now()
        FROM pick
        WHERE j.id = pick.id
        RETURNING j.id, j.kind, j.capability, j.payload, j.attempts, j.attempt_id
        """,
        (
            heavy_caps, deployment, device["id"], fingerprint, fingerprint,
            device["user_id"], share_org, share_org, platform,
            heavy_caps, deployment, device["user_id"], preferred, preferred, limit,
            device["id"], device["id"], lease, attempt_id,
            CLAIM_GENERATION_CAP, DEFAULT_GENERATION_SECONDS,
        ),
    )
    if not rows:
        # Distinguish empty queue from busy machine for the client.
        busy = _one_trip(
            """
            SELECT 1 FROM jobs j
            JOIN worker_devices d ON d.id = j.worker_device_id
            WHERE j.state = 'running' AND j.capability = ANY(%s)
              AND (j.payload->>'deployment_id' = %s
                   OR j.payload->>'deployment_id' IS NULL)
              AND (j.lease_expires_at IS NULL OR j.lease_expires_at > now())
              AND (j.worker_device_id = %s::uuid
                   OR (%s::text IS NOT NULL AND d.fingerprint IS NOT NULL
                       AND d.fingerprint = %s::text))
            LIMIT 1
            """,
            (heavy_caps, deployment, device["id"], fingerprint, fingerprint),
        )
        if busy:
            return {
                "items": [],
                "deferred": True,
                "reason": "device_heavy_busy",
            }
        return {"items": []}
    jobs = [{
        "id": str(row[0]), "kind": row[1], "capability": row[2],
        "payload": row[3], "attempts": row[4],
        "attempt_id": str(row[5]), "lease_seconds": LEASE_SECONDS,
    } for row in rows]
    _wake_runs_of([row[3] for row in rows])
    return {"items": jobs}


def _renew(job_id: str, device_id: str, attempt_id: str, stage: str | None) -> None:
    """Lease, heartbeat and (optionally) stage in ONE autocommit statement."""
    lease = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=LEASE_SECONDS
    )
    rows = _one_trip(
        "UPDATE jobs SET heartbeat_at = now(), lease_expires_at = %s, "
        "updated_at = now(), stage = COALESCE(%s, stage) WHERE id = %s "
        "AND worker_device_id = %s AND attempt_id = %s AND state = 'running' "
        "RETURNING id",
        (lease, (stage or None) and stage[:80], job_id, device_id, attempt_id),
    )
    if not rows:
        raise HTTPException(409, "the lease is no longer held by this attempt")


@router.post("/worker/jobs/{job_id}/progress")
def job_progress(job_id: str, payload: dict, device: dict = Depends(current_device)):
    payload = _object(payload)
    # `jobs` has no free-text detail column; stage carries the human-readable
    # progress and the payload stays the typed contract.
    stage = _text(payload.get("stage") or payload.get("detail"), 80) or ""
    attempt_id = (payload.get("attempt_id") or "").strip()
    if not attempt_id:
        raise HTTPException(422, "attempt_id is required")
    _renew(job_id, device["id"], attempt_id, stage)
    return {"ok": True}


# Live output: the device posts what the model has written so far, every
# second or two, while it generates. Stored on the job's `result` (unused until
# the job completes, when the final result replaces it), so no schema change.
LIVE_MAX_CHARS = 6000


@router.post("/worker/jobs/{job_id}/stream")
def job_stream(job_id: str, payload: dict, device: dict = Depends(current_device)):
    """Renew the lease and record the partial output.

    A 409 tells the device its attempt no longer owns the job — the owner
    cancelled the run, or the lease moved — and it must stop generating now.
    """
    payload = _object(payload)
    attempt_id = (payload.get("attempt_id") or "").strip()
    if not attempt_id:
        raise HTTPException(422, "attempt_id is required")
    text = str(payload.get("text") or "")[-LIVE_MAX_CHARS:]

    def num(key):
        value = payload.get(key)
        return value if isinstance(value, (int, float)) else None

    live = {
        "text": text,
        "chars": num("chars") or len(text),
        "tokens": num("tokens"),
        "elapsed_ms": num("elapsed_ms"),
        "first_token_ms": num("first_token_ms"),
        "tokens_per_second": num("tokens_per_second"),
        "model": str(payload.get("model") or "")[:80] or None,
        "phase": str(payload.get("phase") or "generating")[:20],
        "at": time.time(),
    }
    lease = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=LEASE_SECONDS
    )
    # One autocommit statement: lease, heartbeat, stage and text together.
    # Measured against the managed database, the three-statement transaction
    # took ~3.5 s per post, so text reached the page every ~5 s, not 1.5 s.
    with db.session() as conn:
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE jobs SET heartbeat_at = now(), lease_expires_at = %s, "
                    "updated_at = now(), stage = %s, result = %s "
                    "WHERE id = %s AND worker_device_id = %s AND attempt_id = %s "
                    "AND state = 'running' RETURNING id",
                    (lease, "writing" if text else "waiting for the model",
                     json.dumps({"live": live}), job_id, device["id"], attempt_id),
                )
                owned = cur.fetchone() is not None
        finally:
            conn.autocommit = False
    if not owned:
        raise HTTPException(409, "the lease is no longer held by this attempt")
    return {"ok": True}


@router.get("/me/jobs/{job_id}/live")
def job_live(job_id: str, request: Request):
    """What the model is writing for one of the caller's jobs, right now."""
    user = current_user(request)
    try:
        job_id = str(uuid.UUID(job_id))
    except ValueError:
        raise HTTPException(404, "job not found")
    rows = db.read(
        "SELECT state, stage, result, error, "
        "coalesce(payload->>'kind', "
        "  CASE WHEN kind LIKE 'script_write%%' THEN 'script_write' END) AS task, "
        "payload->>'model', "
        "(capability IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
        " OR kind LIKE 'script_write%%') AS inference, "
        "extract(epoch from now() - created_at), "
        "extract(epoch from now() - coalesce(heartbeat_at, updated_at)), "
        "(SELECT count(*) FROM jobs q WHERE q.state = 'queued' "
        "  AND q.capability = j.capability "
        "  AND coalesce(q.user_id::text, q.payload->>'user_id') "
        "      = coalesce(j.user_id::text, j.payload->>'user_id') "
        "  AND q.created_at < j.created_at) "
        # A device job owns its `user_id` column; a durable research job (the
        # script writer) carries the owner in its payload. Both are the caller's.
        "FROM jobs j WHERE id = %s "
        "  AND (j.user_id::text = %s OR j.payload->>'user_id' = %s)",
        (job_id, user["id"], user["id"]),
    )
    if not rows:
        raise HTTPException(404, "job not found")
    state, stage, result, error, task, model, inference, age, quiet, ahead = rows[0]
    result = result if isinstance(result, dict) else {}
    live = result.get("live") if isinstance(result.get("live"), dict) else None
    text = None
    if state == "done":
        output = result.get("output")
        text = output[-LIVE_MAX_CHARS:] if isinstance(output, str) else None
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        live = {
            "text": text, "tokens": usage.get("completion_tokens"),
            "elapsed_ms": usage.get("wall_ms") or usage.get("latency_ms"),
            "first_token_ms": usage.get("first_token_ms"),
            "tokens_per_second": usage.get("tokens_per_second"),
            "model": result.get("model"), "phase": "done",
        }
    return {
        "id": job_id, "state": state, "stage": stage, "task": task,
        "inference": bool(inference),
        "model": (live or {}).get("model") or model,
        "error": error if state == "failed" else None,
        "age_seconds": round(float(age or 0), 1),
        "quiet_seconds": round(float(quiet or 0), 1),
        "queue_ahead": int(ahead or 0) if state == "queued" else None,
        "live": live,
    }


@router.post("/worker/jobs/{job_id}/renew")
def job_renew(job_id: str, payload: dict, device: dict = Depends(current_device)):
    """Lease renewal, plus a bounded deadline extension for a call that is
    actively writing. Safe to call from a heartbeat thread mid-inference."""
    payload = _object(payload)
    attempt_id = (payload.get("attempt_id") or "").strip()
    if not attempt_id:
        raise HTTPException(422, "attempt_id is required")
    _renew(job_id, device["id"], attempt_id, None)
    extend = (payload or {}).get("extend_seconds")
    if isinstance(extend, (int, float)) and not isinstance(extend, bool) and extend > 0:
        extended = _extend_running_deadline(
            job_id, device["id"], attempt_id, min(float(extend),
                                                  MAX_DEADLINE_EXTENSION_PER_CALL))
        if extended:
            return {"ok": True, "lease_seconds": LEASE_SECONDS,
                    "extended_seconds": extended}
    return {"ok": True, "lease_seconds": LEASE_SECONDS}


def _extend_running_deadline(job_id: str, device_id: str, attempt_id: str,
                             seconds: float) -> float | None:
    """Push a running call's generation window forward, once, within a total cap.

    A long-but-progressing generation must not be killed for outliving the
    window it was handed at claim time. Only the device holding the current
    attempt may ask, and only up to ``MAX_DEADLINE_EXTENSION`` in total, so a
    genuinely stuck call still ends."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE jobs
                       SET payload = jsonb_set(
                              jsonb_set(payload, '{deadline_epoch}', to_jsonb(
                                round((COALESCE((payload->>'deadline_epoch')::numeric,
                                                extract(epoch from now()))
                                       + %s)::numeric, 3))),
                              '{extended_seconds}', to_jsonb(
                                COALESCE((payload->>'extended_seconds')::numeric, 0) + %s)),
                           updated_at = now()
                     WHERE id = %s AND worker_device_id = %s AND attempt_id = %s
                       AND state = 'running'
                       AND COALESCE((payload->>'extended_seconds')::numeric, 0) + %s
                           <= %s
                    RETURNING round((payload->>'extended_seconds')::numeric, 3)
                    """,
                    (seconds, seconds, job_id, device_id, attempt_id,
                     seconds, MAX_DEADLINE_EXTENSION),
                )
                row = cur.fetchone()
        return seconds if row else None
    except Exception:  # noqa: BLE001 - an extension is best effort
        return None


def _apply_transcription_result(payload, result: dict) -> None:
    """A finished TRANSCRIPTION job writes the transcript and moments.

    The device reports what it measured; the server owns the write, so a paired
    computer never touches the database directly.
    """
    if not isinstance(result, dict) or not isinstance(result.get("transcript"), list):
        raise HTTPException(422, "the transcription result has no transcript")
    recording_id = (payload or {}).get("recording_id")
    if not recording_id:
        return
    moments = result.get("moments")
    db.write_one(
        "UPDATE studio_recordings SET transcript = %s, moments = %s WHERE id = %s",
        (json.dumps(result["transcript"]), json.dumps(moments or []), recording_id))


@router.post("/worker/jobs/{job_id}/complete")
def job_complete(job_id: str, payload: dict, device: dict = Depends(current_device)):
    payload = _object(payload)
    key = (payload.get("idempotency_key") or "").strip()
    attempt_id = (payload.get("attempt_id") or "").strip()
    result = payload.get("result")
    if not key or not attempt_id or not isinstance(result, dict):
        raise HTTPException(422, "idempotency_key, attempt_id and a result object are required")
    # The common case is ONE autocommit statement (Agent A): the winning
    # attempt completes its running job. Only when that does not match (a
    # replay, a stale attempt, a foreign job) does the slower checked path
    # below decide between the idempotent answer, 409 and 404.
    try:
        uuid.UUID(attempt_id)
        done = _one_trip(
            "UPDATE jobs SET state = 'done', result = %s, idempotency_key = %s, "
            "completed_attempt = %s, lease_expires_at = NULL, locked_by = NULL, "
            "error = NULL, heartbeat_at = now(), updated_at = now() "
            "WHERE id = %s AND (user_id = %s OR worker_device_id = %s) "
            "AND state = 'running' AND attempt_id = %s::uuid RETURNING payload, capability",
            (json.dumps(result), key, attempt_id, job_id, device["user_id"],
             device["id"], attempt_id),
        )
    except ValueError:
        done = []
    if done:
        if done[0][1] == "TRANSCRIPTION":
            _apply_transcription_result(done[0][0], result)
        _wake_runs_of([done[0][0]])
        return {"id": job_id, "status": "done", "result": result, "duplicate": False}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT state, result, idempotency_key, attempt_id, completed_attempt, "
                "payload, capability "
                "FROM jobs WHERE id = %s AND (user_id = %s OR worker_device_id = %s)",
                (job_id, device["user_id"], device["id"]),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "job not found")
            state, stored, stored_key, current_attempt, completed_attempt, job_payload, capability = row
            if state == "done":
                # Idempotent replay of the exact winning attempt.
                if stored_key == key and completed_attempt and str(completed_attempt) == attempt_id:
                    return {
                        "id": job_id, "status": "done", "result": stored,
                        "duplicate": True,
                    }
                # A newer attempt already produced the result: reject the stale one.
                raise HTTPException(409, "job already completed by a different attempt")
            if state != "running" or str(current_attempt) != attempt_id:
                raise HTTPException(409, "this attempt no longer owns the job")
            cur.execute(
                "UPDATE jobs SET state = 'done', result = %s, idempotency_key = %s, "
                "completed_attempt = %s, lease_expires_at = NULL, locked_by = NULL, "
                "error = NULL, heartbeat_at = now(), updated_at = now() "
                "WHERE id = %s AND state = 'running' AND attempt_id = %s::uuid "
                "AND (user_id = %s OR worker_device_id = %s)",
                (json.dumps(result), key, attempt_id, job_id, attempt_id,
                 device["user_id"], device["id"]),
            )
    if capability == "TRANSCRIPTION":
        _apply_transcription_result(job_payload, result)
    return {"id": job_id, "status": "done", "result": result, "duplicate": False}


@router.post("/worker/jobs/{job_id}/fail")
def job_fail(job_id: str, payload: dict, device: dict = Depends(current_device)):
    """The device could not execute this attempt. Fenced like completion.

    The error text is recorded and the job returns to the queue with backoff,
    so the failure is visible (model state FAILED) instead of surfacing only as
    a silently expired lease five minutes later.
    """
    payload = _object(payload)
    attempt_id = (payload.get("attempt_id") or "").strip()
    if not attempt_id:
        raise HTTPException(422, "attempt_id is required")
    error = _text(payload.get("error"), 500) or "the device reported a failure"
    with db.session() as conn:
        with conn.cursor() as cur:
            # A job whose deadline has passed (or that failed repeatedly) is
            # finished, not re-queued: re-queuing an expired job made the device
            # claim, refuse and re-queue it forever, and because the oldest
            # run's jobs are claimed first it starved every other job.
            cur.execute(
                "UPDATE jobs SET state = CASE WHEN "
                "  (payload->>'deadline_epoch') IS NOT NULL "
                "  AND (payload->>'deadline_epoch')::float8 <= extract(epoch from now()) + %s "
                "  OR attempts >= %s THEN 'failed' ELSE 'queued' END, "
                "error = %s, locked_by = NULL, "
                "worker_device_id = NULL, lease_expires_at = NULL, "
                "available_at = now() + make_interval(secs => "
                "LEAST(%s, 15 * power(2, LEAST(attempts, 8)))), updated_at = now() "
                "WHERE id = %s AND worker_device_id = %s "
                "AND attempt_id = %s AND state = 'running' RETURNING state",
                (EXPIRY_MARGIN_SECONDS, MAX_DEVICE_ATTEMPTS, error,
                 FAIL_MAX_BACKOFF_SECONDS, job_id, device["id"], attempt_id),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(409, "this attempt no longer owns the job")
    return {"id": job_id, "status": row[0], "error": error}


# A queued job with less than this left cannot be started usefully (the device
# refuses below 15 s). Such jobs are neither claimed nor re-queued.
EXPIRY_MARGIN_SECONDS = 15
MAX_DEVICE_ATTEMPTS = 3

# A device gets a fresh generation window every time it starts a call. The
# window is the caller's budget (``budget_seconds``, stamped at enqueue),
# bounded so one call cannot hold the single heavy slot for hours.
DEFAULT_GENERATION_SECONDS = 300.0
CLAIM_GENERATION_CAP = 1800.0
# A queued call may wait this long in total before it is failed as abandoned.
# Waiting is cheap and normal (one Mac, many runs); only a call nobody ever
# starts is worthless.
QUEUE_HARD_CEILING_SECONDS = 24 * 60 * 60
# Total mid-generation extension a single call may ask for across its life.
MAX_DEADLINE_EXTENSION = 3600.0
MAX_DEADLINE_EXTENSION_PER_CALL = 600.0


def expire_overdue_jobs() -> int:
    """Renew queued calls that are still inside their waiting ceiling; fail only
    the ones nobody ever started.

    The deadline is a *generation* window, restarted when a device claims the
    call. A call queued behind other work therefore never dies while it waits —
    the failure that used to read "its deadline passed before a device could
    start it" was queue time being charged to the model. Only a call that has
    been sitting unclaimed for ``QUEUE_HARD_CEILING_SECONDS`` is abandoned.
    """
    renewed = 0
    failed = 0
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE jobs
                       SET payload = jsonb_set(payload, '{deadline_epoch}',
                            to_jsonb(round((extract(epoch from now())
                                + GREATEST(30, LEAST(%s, COALESCE(
                                    (payload->>'budget_seconds')::numeric,
                                    %s))))::numeric, 3))),
                           available_at = now(),
                           updated_at = now()
                     WHERE state = 'queued' AND capability = ANY(%s)
                       AND (payload->>'deadline_epoch') IS NOT NULL
                       AND (payload->>'deadline_epoch')::float8
                           < extract(epoch from now())
                       AND ((payload->>'enqueued_epoch') IS NULL
                            OR (payload->>'enqueued_epoch')::float8
                               > extract(epoch from now()) - %s)
                    """,
                    (CLAIM_GENERATION_CAP, DEFAULT_GENERATION_SECONDS,
                     list(HEAVY_CAPABILITIES), QUEUE_HARD_CEILING_SECONDS),
                )
                renewed = cur.rowcount
                cur.execute(
                    """
                    UPDATE jobs SET state = 'failed', updated_at = now(),
                           error = 'no device started this call within 24 hours'
                     WHERE state = 'queued' AND capability = ANY(%s)
                       AND (payload->>'deadline_epoch') IS NOT NULL
                       AND (payload->>'deadline_epoch')::float8
                           < extract(epoch from now())
                       AND (payload->>'enqueued_epoch') IS NOT NULL
                       AND (payload->>'enqueued_epoch')::float8
                           <= extract(epoch from now()) - %s
                    """,
                    (list(HEAVY_CAPABILITIES), QUEUE_HARD_CEILING_SECONDS),
                )
                failed = cur.rowcount
    except Exception:  # noqa: BLE001 - a sweep is best effort
        return 0
    if renewed or failed:
        print(f"overdue sweep: renewed {renewed}, abandoned {failed}", flush=True)
    return failed


@router.post("/worker/heartbeat")
def heartbeat(device: dict = Depends(current_device), payload: dict | None = None):
    """Liveness plus an optional runtime report.

    Older clients send an empty body and keep working. `runtime`, when present,
    is validated, bounded and stored as data.
    """
    payload = _object(payload or {})
    out = {
        "ok": True, "device_id": device["id"],
        "heartbeat_seconds": HEARTBEAT_SECONDS,
    }
    if isinstance(payload, dict) and "runtime" in payload:
        out["runtime_accepted"] = _store_runtime(device["id"], payload.get("runtime"))
    if _was_offline(device):
        out["resumed_runs"] = _wake_waiting_runs(device)
    return out


# --- Agent B: live hardware telemetry and the Execution Center --------------
# Their routes live in their own modules and are mounted on this router, so
# main.py needs no change. Imported last: telemetry resolves current_device
# from this module lazily.
from .execution_center import router as _execution_router  # noqa: E402
from .telemetry import router as _telemetry_router  # noqa: E402

router.include_router(_telemetry_router)
router.include_router(_execution_router)
