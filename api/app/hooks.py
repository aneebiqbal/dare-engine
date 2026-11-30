"""MediaMTX hooks: stream-key auth, segment registration, connection status."""
from __future__ import annotations

import hashlib
import secrets
import urllib.request

from fastapi import APIRouter, HTTPException, Request

from . import db

router = APIRouter()


def _secret_ok(request: Request) -> bool:
    from .config import settings

    sent = request.headers.get("x-relay-secret", "")
    if not settings.relay_hook_secret:
        # Fail closed in production; development may opt into an open local hook.
        if settings.app_env == "production":
            return False
        return True
    return bool(sent) and secrets.compare_digest(
        sent.encode(), settings.relay_hook_secret.encode()
    )


def _creds(payload: dict) -> tuple[str | None, str | None]:
    user = payload.get("user")
    password = payload.get("pass")
    query = payload.get("query") or ""
    if query:
        from urllib.parse import parse_qs

        params = parse_qs(query)
        user = user or (params.get("user") or [None])[0]
        password = password or (params.get("pass") or [None])[0]
    return user, password


@router.post("/hooks/relay/auth")
def auth(request: Request, payload: dict):
    """Allow a publish only when the stream key matches a real stream."""
    if not _secret_ok(request):
        return {"ok": False}
    action = payload.get("action")
    if action not in (None, "publish", "read"):
        return {"ok": False}
    _user, password = _creds(payload)
    path = payload.get("path") or ""
    key = (password or path.rstrip("/").split("/")[-1] or "").strip()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM streams WHERE stream_key_hash = %s",
                (hashlib.sha256(key.encode()).hexdigest(),),
            )
            row = cur.fetchone()
    if row is None:
        return {"ok": False}
    return {"ok": True}


@router.post("/hooks/relay/segment")
def segment(request: Request, payload: dict):
    if not _secret_ok(request):
        return {"ok": False}
    path = payload.get("path") or ""
    key = path.rstrip("/").split("/")[-1]
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM streams WHERE stream_key_hash = %s",
                (hashlib.sha256(key.encode()).hexdigest(),),
            )
            row = cur.fetchone()
            if row is None:
                return {"ok": False}
            cur.execute(
                "INSERT INTO stream_segments (stream_id, path, duration) VALUES (%s, %s, %s)",
                (row[0], payload.get("segment"), float(payload.get("duration") or 0)),
            )
    return {"ok": True}


@router.get("/streams/{stream_id}/status")
def stream_status(request: Request, stream_id: str):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT storage_prefix FROM streams WHERE id = %s AND user_id = %s",
                (stream_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "stream not found")
    from .config import settings

    # Fail closed: without a control credential the app never talks to the
    # relay control API, and reports an honest unavailable state.
    if not settings.relay_control_token:
        return {"connected": False, "paths": [],
                "detail": "relay control unavailable (no credential configured)"}
    try:
        request = urllib.request.Request(
            settings.relay_control_url.rstrip("/") + "/v3/paths/list",
            headers={"X-Relay-Control-Token": settings.relay_control_token},
        )
        with urllib.request.urlopen(request, timeout=5) as resp:
            paths = __import__("json").load(resp)
    except Exception as exc:
        return {"connected": False, "paths": [], "detail": f"relay control error: {type(exc).__name__}"}
    active = [p.get("name") for p in paths.get("items", [])]
    # Only this stream's path counts: another user's live stream must not make
    # this one look connected.
    connected = row[0] in active
    return {"connected": connected, "paths": active}


from .users import current_user  # noqa: E402
