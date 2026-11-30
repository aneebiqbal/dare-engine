"""Creator profiles and channel connections.

Two connection methods, deliberately separate:

* PUBLIC REFERENCE resolves a handle/link through the permitted YouTube Data
  API and stores only what is publicly visible. It never claims ownership.
* VERIFIED CONNECTION is a real OAuth 2.0 authorization-code + PKCE flow with
  read-only scope. Tokens are encrypted at rest; without client credentials the
  endpoint returns an explicit not-configured state instead of pretending.

Personalised research works from the creator-supplied profile alone; a channel
connection is optional.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, HTTPException, Request

from key_crypto import decrypt, encrypt

from . import db
from .config import settings
from .keys import resolve
from .users import audit, current_user

router = APIRouter()

YOUTUBE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
PROFILE_FIELDS = (
    "display_name", "expertise", "interests", "audience", "language", "region",
    "goals", "preferred_formats", "production_resources",
    "weekly_recording_minutes", "avoid_topics", "research_timezone",
    "research_hour", "daily_research_enabled",
)


# --- profile ---------------------------------------------------------------

def get_profile(user_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, display_name, expertise, interests, audience, language, "
                "region, goals, preferred_formats, production_resources, "
                "weekly_recording_minutes, avoid_topics, research_timezone, "
                "research_hour, daily_research_enabled "
                "FROM creator_profiles WHERE user_id = %s",
                (user_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return {
        "id": str(row[0]), "display_name": row[1], "expertise": row[2] or [],
        "interests": row[3] or [], "audience": row[4], "language": row[5],
        "region": row[6], "goals": row[7] or [], "preferred_formats": row[8] or [],
        "production_resources": row[9] or {},
        "weekly_recording_minutes": row[10], "avoid_topics": row[11] or [],
        "research_timezone": row[12], "research_hour": row[13],
        "daily_research_enabled": bool(row[14]),
    }


def save_profile(user_id: str, payload: dict) -> dict:
    sets = {k: v for k, v in payload.items() if k in PROFILE_FIELDS}
    if not sets:
        raise HTTPException(422, "no supported profile field supplied")
    if "research_hour" in sets:
        try:
            hour = int(sets["research_hour"])
        except (TypeError, ValueError):
            raise HTTPException(422, "research_hour must be 0-23")
        if not 0 <= hour <= 23:
            raise HTTPException(422, "research_hour must be 0-23")
        sets["research_hour"] = hour
    columns = ", ".join(sets)
    placeholders = ", ".join(["%s"] * len(sets))
    values = list(sets.values())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO creator_profiles (user_id, {columns}) VALUES (%s, {placeholders}) "
                f"ON CONFLICT (user_id) DO UPDATE SET "
                + ", ".join(f"{k} = EXCLUDED.{k}" for k in sets)
                + ", updated_at = now() RETURNING id",
                [user_id, *values],
            )
            cur.fetchone()
    return get_profile(user_id)


# --- public channel reference ---------------------------------------------

def _youtube_public(ref: str) -> dict | None:
    """Resolve a handle, channel id or URL through the Data API. Never raises."""
    key = resolve("youtube")
    if not key:
        return None
    ref = (ref or "").strip()
    channel_id = ""
    if ref.startswith("UC") and len(ref) == 24:
        channel_id = ref
    elif "youtube.com" in ref or "youtu.be" in ref:
        parsed = urllib.parse.urlparse(ref if "//" in ref else f"https://{ref}")
        path = parsed.path.strip("/")
        if path.startswith("channel/"):
            channel_id = path.split("/")[1]
        elif path.startswith("@"):
            ref = path[1:]
    if not channel_id:
        url = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode({
            "part": "snippet", "q": ref, "type": "channel", "maxResults": "1", "key": key,
        })
        data = _get_json(url)
        items = (data or {}).get("items") or []
        if not items:
            return None
        channel_id = ((items[0].get("id") or {}).get("channelId")) or ""
        if not channel_id:
            return None
    url = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode({
        "part": "snippet,statistics", "id": channel_id, "key": key,
    })
    data = _get_json(url)
    items = (data or {}).get("items") or []
    if not items:
        return None
    snippet = items[0].get("snippet") or {}
    stats = items[0].get("statistics") or {}
    return {
        "resolved_id": channel_id,
        "resolved_handle": snippet.get("customUrl"),
        "display_name": snippet.get("title"),
        "avatar_url": (snippet.get("thumbnails") or {}).get("default", {}).get("url"),
        "subscriber_count": _int_or_none(stats.get("subscriberCount")),
    }


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _get_json(url: str) -> dict | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "clipdesk-research/0.3"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return None


_CHANNEL_COLUMNS = (
    "c.id, c.platform, c.channel_ref, c.resolved_handle, c.display_name, "
    "c.subscriber_count, c.connection_method, c.verified_ownership, c.scopes, "
    "c.persona, c.strategy, c.persona_version, c.strategy_version, c.updated_at"
)


def _channel(row) -> dict:
    return {
        "id": str(row[0]), "platform": row[1], "channel_ref": row[2],
        "handle": row[3], "display_name": row[4], "subscribers": row[5],
        "connection_method": row[6], "verified_ownership": bool(row[7]),
        "scopes": row[8] or [], "persona": row[9] or {},
        "strategy": row[10] or {}, "persona_version": row[11] or 0,
        "strategy_version": row[12] or 0,
        "updated_at": row[13].isoformat() if row[13] else None,
    }


def get_channel(user_id: str, channel_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_CHANNEL_COLUMNS} FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "WHERE p.user_id = %s AND c.id = %s",
                (user_id, channel_id),
            )
            row = cur.fetchone()
    return _channel(row) if row else None


def list_channels(user_id: str) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_CHANNEL_COLUMNS} FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "WHERE p.user_id = %s ORDER BY c.created_at DESC",
                (user_id,),
            )
            rows = cur.fetchall()
    return [_channel(r) for r in rows]


def _ensure_profile(cur, user_id: str) -> str:
    cur.execute("SELECT id FROM creator_profiles WHERE user_id = %s", (user_id,))
    row = cur.fetchone()
    if row:
        return str(row[0])
    cur.execute(
        "INSERT INTO creator_profiles (user_id) VALUES (%s) RETURNING id", (user_id,)
    )
    return str(cur.fetchone()[0])


def add_channel(user_id: str, ref: str, *, display_name: str | None = None,
                platform: str = "youtube", persona: dict | None = None,
                strategy: dict | None = None) -> dict:
    """Create a channel from a public reference, or a planned channel with no
    external account at all. Persona and strategy are stored versioned."""
    ref = (ref or "").strip()
    name = (display_name or "").strip()
    if not ref and not name:
        raise HTTPException(422, "a channel name or a public reference is required")
    resolved = None
    if ref:
        if not resolve("youtube"):
            raise HTTPException(
                503, "YouTube Data API key is not configured; public reference is unavailable"
            )
        resolved = _youtube_public(ref)
        if not resolved:
            raise HTTPException(404, "no public YouTube channel matched that reference")
    with db.session() as conn:
        with conn.cursor() as cur:
            profile_id = _ensure_profile(cur, user_id)
            if resolved:
                channel_ref = ref
                method = "public_reference"
                row = (
                    resolved["resolved_handle"], resolved["resolved_id"],
                    resolved["display_name"] or name, resolved["avatar_url"],
                    resolved["subscriber_count"],
                )
            else:
                # A planned channel needs a stable unique reference; the name is
                # the creator's own identifier, not an external claim.
                channel_ref = name
                method = "manual"
                row = (None, None, name, None, None)
            cur.execute(
                "INSERT INTO creator_channels "
                "(profile_id, platform, channel_ref, resolved_handle, resolved_id, "
                " display_name, avatar_url, subscriber_count, connection_method) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (profile_id, platform, channel_ref) DO UPDATE SET "
                "resolved_handle = EXCLUDED.resolved_handle, "
                "resolved_id = EXCLUDED.resolved_id, "
                "display_name = EXCLUDED.display_name, "
                "avatar_url = EXCLUDED.avatar_url, "
                "subscriber_count = EXCLUDED.subscriber_count, "
                "updated_at = now() RETURNING id",
                (profile_id, platform, channel_ref, *row, method),
            )
            channel_id = str(cur.fetchone()[0])
            if persona is not None:
                _save_version(cur, channel_id, "persona", persona, user_id)
            if strategy is not None:
                _save_version(cur, channel_id, "strategy", strategy, user_id)
    audit(user_id, "channel.attach", "creator_channel", channel_id,
          {"ref": ref or name, "method": method})
    return get_channel(user_id, channel_id)


def _save_version(cur, channel_id: str, kind: str, payload: dict,
                  user_id: str) -> int:
    """Append one immutable persona/strategy version and point the channel at it."""
    column = "persona" if kind == "persona" else "strategy"
    version_column = f"{column}_version"
    cur.execute(
        f"SELECT {version_column} FROM creator_channels WHERE id = %s", (channel_id,)
    )
    row = cur.fetchone()
    next_version = int(row[0]) if row and row[0] else 0
    next_version += 1
    cur.execute(
        f"UPDATE creator_channels SET {column} = %s, {version_column} = %s, "
        "updated_at = now() WHERE id = %s",
        (json.dumps(payload or {}), next_version, channel_id),
    )
    cur.execute(
        "INSERT INTO creator_channel_versions (channel_id, kind, version, payload, created_by) "
        "VALUES (%s, %s, %s, %s, %s)",
        (channel_id, kind, next_version, json.dumps(payload or {}), user_id),
    )
    return next_version


def save_channel_plan(user_id: str, channel_id: str, payload: dict) -> dict:
    """Save the channel's own persona and strategy, each as a new version."""
    persona = payload.get("persona")
    strategy = payload.get("strategy")
    if persona is None and strategy is None:
        raise HTTPException(422, "persona or strategy is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM creator_channels WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (channel_id, user_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "channel not found")
            if persona is not None:
                _save_version(cur, channel_id, "persona", persona, user_id)
            if strategy is not None:
                _save_version(cur, channel_id, "strategy", strategy, user_id)
    audit(user_id, "channel.plan", "creator_channel", channel_id,
          {"persona": persona is not None, "strategy": strategy is not None})
    return get_channel(user_id, channel_id)


def channel_versions(user_id: str, channel_id: str, kind: str) -> list[dict]:
    if kind not in ("persona", "strategy"):
        raise HTTPException(422, "kind must be persona or strategy")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT v.version, v.payload, v.created_at FROM creator_channel_versions v "
                "JOIN creator_channels c ON c.id = v.channel_id "
                "WHERE v.channel_id = %s AND v.kind = %s AND c.profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s) "
                "ORDER BY v.version DESC LIMIT 20",
                (channel_id, kind, user_id),
            )
            rows = cur.fetchall()
    return [
        {"version": r[0], "payload": r[1] or {},
         "created_at": r[2].isoformat() if r[2] else None}
        for r in rows
    ]


def _provider_revoke(user_id: str, channel_id: str) -> dict:
    """Ask Google to revoke the stored token.

    Returns the real outcome; a failed provider call is never reported as a
    successful external revocation.
    """
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT refresh_token_enc, access_token_enc FROM creator_channels "
                "WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (channel_id, user_id),
            )
            row = cur.fetchone()
    if row is None:
        return {"revoked": False, "error": "channel not found"}
    token = None
    for encrypted in row:
        if encrypted:
            try:
                token = decrypt(settings.session_secret, encrypted)
                break
            except Exception:
                continue
    if not token:
        return {"revoked": False, "error": "no revocable token stored"}
    try:
        body = urllib.parse.urlencode({"token": token}).encode()
        req = urllib.request.Request(
            "https://oauth2.googleapis.com/revoke", data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            ok = 200 <= resp.status < 300
            status = resp.status
    except Exception as exc:
        audit(user_id, "channel.revoke", "creator_channel", channel_id,
              {"ok": False, "error": type(exc).__name__})
        return {"revoked": False, "error": f"{type(exc).__name__}: network/timeout"}
    audit(user_id, "channel.revoke", "creator_channel", channel_id,
          {"ok": ok, "http_status": status})
    return {
        "revoked": ok,
        "error": None if ok else f"provider returned HTTP {status}",
    }


def delete_channel(user_id: str, channel_id: str) -> None:
    revocation = _provider_revoke(user_id, channel_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM creator_channels WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s) RETURNING id",
                (channel_id, user_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "channel not found")
    audit(user_id, "channel.delete", "creator_channel", channel_id,
          {"provider_revoked": revocation["revoked"]})


# --- verified OAuth connection --------------------------------------------

def oauth_configured() -> bool:
    return bool(settings.youtube_oauth_client_id and settings.youtube_oauth_client_secret)


def _redirect_uri() -> str:
    return settings.youtube_oauth_redirect_uri or f"{settings.web_origin}/api/oauth/youtube/callback"


def connect_url(user_id: str, channel_id: str) -> dict:
    if not oauth_configured():
        raise HTTPException(
            503,
            "YouTube OAuth client is not configured; verified connection is unavailable",
        )
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")
    state = secrets.token_urlsafe(24)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM oauth_states WHERE expires_at < now()"
            )
            cur.execute(
                "INSERT INTO oauth_states (state, channel_id, code_verifier, redirect_uri, expires_at) "
                "VALUES (%s, %s, %s, %s, now() + interval '10 minutes')",
                (state, channel_id, verifier, _redirect_uri()),
            )
    query = urllib.parse.urlencode({
        "client_id": settings.youtube_oauth_client_id,
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "scope": YOUTUBE_READONLY,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return {
        "url": f"https://accounts.google.com/o/oauth2/v2/auth?{query}",
        "state": state,
        "expires_in_seconds": 600,
    }


def callback(state: str, code: str) -> dict:
    """Redeem the authorization code. Any failure is reported, never faked."""
    if not state or not code:
        raise HTTPException(400, "state and code are required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT state, channel_id, code_verifier, redirect_uri FROM oauth_states "
                "WHERE state = %s AND expires_at > now()",
                (state,),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(400, "state is invalid or expired")
            channel_id, verifier, redirect_uri = str(row[1]), row[2], row[3]
            cur.execute("DELETE FROM oauth_states WHERE state = %s", (state,))
    body = urllib.parse.urlencode({
        "client_id": settings.youtube_oauth_client_id,
        "client_secret": settings.youtube_oauth_client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token", data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            token = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:300].decode(errors="replace")
        raise HTTPException(400, f"YouTube rejected the authorization: {detail}")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise HTTPException(502, f"could not complete the token exchange: {type(exc).__name__}")
    access = token.get("access_token")
    refresh = token.get("refresh_token")
    if not access:
        raise HTTPException(400, "YouTube returned no access token")
    expires = None
    if token.get("expires_in"):
        import datetime

        expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
            seconds=int(token["expires_in"])
        )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE creator_channels SET access_token_enc = %s, "
                "refresh_token_enc = COALESCE(%s, refresh_token_enc), "
                "token_expires_at = %s, scopes = %s, verified_ownership = true, "
                "connection_method = 'oauth', updated_at = now() WHERE id = %s",
                (
                    encrypt(settings.session_secret, access),
                    encrypt(settings.session_secret, refresh) if refresh else None,
                    expires, [YOUTUBE_READONLY], channel_id,
                ),
            )
    audit(None, "channel.oauth", "creator_channel", channel_id, {})
    return {"ok": True, "channel_id": channel_id, "verified_ownership": True}


def disconnect(user_id: str, channel_id: str) -> dict:
    revocation = _provider_revoke(user_id, channel_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE creator_channels SET access_token_enc = NULL, "
                "refresh_token_enc = NULL, token_expires_at = NULL, scopes = '{}', "
                "verified_ownership = false, connection_method = 'public_reference', "
                "updated_at = now() WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s) "
                "RETURNING id",
                (channel_id, user_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "channel not found")
    audit(user_id, "channel.disconnect", "creator_channel", channel_id,
          {"provider_revoked": revocation["revoked"]})
    # Local credentials are always cleared, even when the provider call fails.
    return {
        "ok": True,
        "locally_disconnected": True,
        "provider_revoked": revocation["revoked"],
        "provider_error": revocation.get("error"),
    }


def access_token(user_id: str, channel_id: str) -> str:
    """A usable read-only token, refreshing when needed. '' when disconnected."""
    import datetime

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT access_token_enc, refresh_token_enc, token_expires_at "
                "FROM creator_channels WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (channel_id, user_id),
            )
            row = cur.fetchone()
    if row is None:
        return ""
    access = decrypt(settings.session_secret, row[0]) if row[0] else ""
    refresh = decrypt(settings.session_secret, row[1]) if row[1] else ""
    expires = row[2]
    if access and expires:
        exp = expires if expires.tzinfo else expires.replace(tzinfo=datetime.timezone.utc)
        if exp > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=2):
            return access
    if not refresh:
        return access
    body = urllib.parse.urlencode({
        "client_id": settings.youtube_oauth_client_id,
        "client_secret": settings.youtube_oauth_client_secret,
        "refresh_token": refresh,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token", data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            token = json.load(resp)
    except Exception:
        return access
    new_access = token.get("access_token")
    if not new_access:
        return access
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE creator_channels SET access_token_enc = %s, updated_at = now() "
                "WHERE id = %s",
                (encrypt(settings.session_secret, new_access), channel_id),
            )
    return new_access


# --- routes ----------------------------------------------------------------

@router.get("/me/profile")
def profile(request: Request):
    user = current_user(request)
    return {"profile": get_profile(user["id"])}


@router.put("/me/profile")
def put_profile(request: Request, payload: dict):
    user = current_user(request)
    saved = save_profile(user["id"], payload)
    audit(user["id"], "profile.save", "creator_profile", saved["id"], {})
    return {"profile": saved}


@router.get("/me/channels")
def channels(request: Request):
    user = current_user(request)
    return {"items": list_channels(user["id"]), "oauth_configured": oauth_configured()}


@router.post("/me/channels")
def attach_channel(request: Request, payload: dict):
    user = current_user(request)
    return add_channel(
        user["id"], payload.get("channel_ref") or "",
        display_name=payload.get("display_name"),
        platform=payload.get("platform") or "youtube",
        persona=payload.get("persona"),
        strategy=payload.get("strategy"),
    )


@router.put("/me/channels/{channel_id}")
def save_channel(request: Request, channel_id: str, payload: dict):
    user = current_user(request)
    return save_channel_plan(user["id"], channel_id, payload)


@router.get("/me/channels/{channel_id}/versions/{kind}")
def channel_version_history(channel_id: str, kind: str, request: Request):
    user = current_user(request)
    return {"items": channel_versions(user["id"], channel_id, kind)}


@router.delete("/me/channels/{channel_id}")
def remove_channel(channel_id: str, request: Request):
    user = current_user(request)
    delete_channel(user["id"], channel_id)
    return {"deleted": True}


@router.post("/me/channels/{channel_id}/disconnect")
def disconnect_channel(channel_id: str, request: Request):
    user = current_user(request)
    return disconnect(user["id"], channel_id)


@router.get("/me/channels/{channel_id}/connect-url")
def channel_connect_url(channel_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM creator_channels WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (channel_id, user["id"]),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "channel not found")
    return connect_url(user["id"], channel_id)


@router.get("/oauth/youtube/callback")
def youtube_callback(state: str | None = None, code: str | None = None):
    return callback(state or "", code or "")
