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
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request

from . import db
from .users import audit, current_user, require_admin

router = APIRouter()

CAPABILITIES = (
    "TEXT_INFERENCE", "CREATIVE_INFERENCE", "VISION_INFERENCE",
    "TRANSCRIPTION", "MEDIA_ANALYSIS", "VIDEO_RENDER",
)
LEASE_SECONDS = 300
TOKEN_DAYS = 30
PAIRING_MINUTES = 10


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


def _device_from_token(token: str) -> dict | None:
    if not token:
        return None
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.id, d.user_id, d.name, d.fingerprint, d.capabilities, "
                "d.status, d.last_seen_at, t.id, t.expires_at, t.revoked_at "
                "FROM worker_tokens t JOIN worker_devices d ON d.id = t.device_id "
                "WHERE t.token_hash = %s",
                (_hash(token),),
            )
            row = cur.fetchone()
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
    }


def current_device(request: Request) -> dict:
    header = request.headers.get("authorization") or ""
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    device = _device_from_token(token)
    if device is None:
        raise HTTPException(401, "a valid worker token is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE worker_devices SET last_seen_at = now() WHERE id = %s",
                (device["id"],),
            )
            cur.execute(
                "UPDATE worker_tokens SET last_used_at = now() WHERE id = %s",
                (device["token_id"],),
            )
    return device


# --- pairing (admin issues a code; the device redeems it) ------------------

@router.post("/admin/worker-devices")
def create_device(request: Request, payload: dict):
    admin = current_user(request)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "a device name is required")
    capabilities = payload.get("capabilities") or list(CAPABILITIES)
    unknown = [c for c in capabilities if c not in CAPABILITIES]
    if unknown:
        raise HTTPException(422, f"unknown capabilities: {', '.join(unknown)}")
    code = secrets.token_hex(4)
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        minutes=PAIRING_MINUTES
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO worker_devices (user_id, name, capabilities, status, "
                "pairing_code, pairing_expires_at) VALUES (%s, %s, %s, 'pending', %s, %s) "
                "RETURNING id",
                (admin["id"], name, json.dumps(capabilities), code, expires),
            )
            device_id = str(cur.fetchone()[0])
    audit(admin["id"], "worker.device.pair", "worker_device", device_id, {"name": name})
    return {
        "device_id": device_id, "pairing_code": code,
        "expires_at": expires.isoformat(), "capabilities": capabilities,
    }


@router.get("/admin/worker-devices")
def list_devices(request: Request):
    admin = current_user(request)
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
def revoke_device(device_id: str, request: Request):
    admin = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE worker_devices SET status = 'revoked', revoked_at = now() "
                "WHERE id = %s AND user_id = %s RETURNING id",
                (device_id, admin["id"]),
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


@router.post("/worker/pair")
def pair(payload: dict):
    device_id = payload.get("device_id")
    code = (payload.get("pairing_code") or "").strip()
    fingerprint = (payload.get("fingerprint") or "").strip()
    if not device_id or not code or not fingerprint:
        raise HTTPException(422, "device_id, pairing_code and fingerprint are required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status, pairing_code, pairing_expires_at, capabilities, user_id "
                "FROM worker_devices WHERE id = %s",
                (device_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "device not found")
            if row[1] != "pending" or row[2] != code:
                raise HTTPException(403, "invalid or already-used pairing code")
            if row[3] < datetime.datetime.now(datetime.timezone.utc):
                raise HTTPException(403, "pairing code expired")
            cur.execute(
                "UPDATE worker_devices SET status = 'paired', fingerprint = %s, "
                "paired_at = now(), pairing_code = NULL, pairing_expires_at = NULL "
                "WHERE id = %s",
                (fingerprint, device_id),
            )
            token, expires = _issue_token(cur, device_id)
            user_id = str(row[5])
    audit(user_id, "worker.device.paired", "worker_device", device_id, {})
    return {
        "token": token, "expires_at": expires.isoformat(),
        "device_id": device_id, "capabilities": row[4] or [],
    }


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
    """Queue a typed job for a local worker. Honest state: WAITING_FOR_WORKER."""
    admin = current_user(request)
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


def _reap_expired_leases(cur) -> None:
    cur.execute(
        "UPDATE jobs SET state = 'queued', locked_by = NULL, worker_device_id = NULL, "
        "lease_expires_at = NULL WHERE state = 'running' AND lease_expires_at < now() "
        "AND worker_device_id IS NOT NULL"
    )


@router.post("/worker/jobs/claim")
def claim_jobs(device: dict = Depends(current_device), payload: dict | None = None):
    limit = min(5, int((payload or {}).get("limit", 1)))
    caps = device["capabilities"] or list(CAPABILITIES)
    with db.session() as conn:
        with conn.cursor() as cur:
            _reap_expired_leases(cur)
            cur.execute(
                "SELECT id, kind, capability, payload, attempts FROM jobs "
                "WHERE state = 'queued' AND available_at <= now() AND user_id = %s "
                "AND capability = ANY(%s) "
                "ORDER BY available_at, id LIMIT %s FOR UPDATE SKIP LOCKED",
                (device["user_id"], caps, limit),
            )
            rows = cur.fetchall()
            lease = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
                seconds=LEASE_SECONDS
            )
            jobs = []
            for row in rows:
                cur.execute(
                    "UPDATE jobs SET state = 'running', locked_by = %s, "
                    "worker_device_id = %s, lease_expires_at = %s, heartbeat_at = now(), "
                    "attempts = attempts + 1, updated_at = now() WHERE id = %s",
                    (device["id"], device["id"], lease, row[0]),
                )
                jobs.append({
                    "id": str(row[0]), "kind": row[1], "capability": row[2],
                    "payload": row[3], "attempts": row[4] + 1,
                    "lease_seconds": LEASE_SECONDS,
                })
    return {"items": jobs}


@router.post("/worker/jobs/{job_id}/progress")
def job_progress(job_id: str, payload: dict, device: dict = Depends(current_device)):
    # `jobs` has no free-text detail column; stage carries the human-readable
    # progress and the payload stays the typed contract.
    stage = (payload.get("stage") or payload.get("detail") or "")[:80]
    lease = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=LEASE_SECONDS
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET stage = %s, heartbeat_at = now(), "
                "lease_expires_at = %s, updated_at = now() WHERE id = %s "
                "AND worker_device_id = %s AND state = 'running'",
                (stage, lease, job_id, device["id"]),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, "no running job for this device")
    return {"ok": True}


@router.post("/worker/jobs/{job_id}/complete")
def job_complete(job_id: str, payload: dict, device: dict = Depends(current_device)):
    key = (payload.get("idempotency_key") or "").strip()
    result = payload.get("result")
    if not key or not isinstance(result, dict):
        raise HTTPException(422, "idempotency_key and a result object are required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT state, result, idempotency_key FROM jobs "
                "WHERE id = %s AND user_id = %s",
                (job_id, device["user_id"]),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "job not found")
            if row[0] == "done" and row[2] == key:
                return {
                    "id": job_id, "status": "done", "result": row[1],
                    "duplicate": True,
                }
            cur.execute(
                "UPDATE jobs SET state = 'done', result = %s, idempotency_key = %s, "
                "lease_expires_at = NULL, locked_by = NULL, heartbeat_at = now(), "
                "updated_at = now() WHERE id = %s",
                (json.dumps(result), key, job_id),
            )
    return {"id": job_id, "status": "done", "result": result, "duplicate": False}


@router.post("/worker/heartbeat")
def heartbeat(device: dict = Depends(current_device)):
    return {"ok": True, "device_id": device["id"]}
