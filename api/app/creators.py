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
import datetime
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, HTTPException, Request

from key_crypto import decrypt, encrypt

from . import dashboard, db, personalization
from .config import settings
from .keys import resolve
from .users import audit, current_user

router = APIRouter()

YOUTUBE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
PROFILE_FIELDS = (
    "display_name", "expertise", "interests", "audience", "language", "region",
    "goals", "preferred_formats", "production_resources",
    "weekly_recording_minutes", "avoid_topics", "research_timezone",
    "research_hour", "daily_research_enabled", "preferences",
)


# --- profile ---------------------------------------------------------------

def get_profile(user_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, display_name, expertise, interests, audience, language, "
                "region, goals, preferred_formats, production_resources, "
                "weekly_recording_minutes, avoid_topics, research_timezone, "
                "research_hour, daily_research_enabled, preferences "
                "FROM creator_profiles WHERE user_id = %s",
                (user_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    prefs = row[15]
    if isinstance(prefs, str):
        prefs = json.loads(prefs)
    return {
        "id": str(row[0]), "display_name": row[1], "expertise": row[2] or [],
        "interests": row[3] or [], "audience": row[4], "language": row[5],
        "region": row[6], "goals": row[7] or [], "preferred_formats": row[8] or [],
        "production_resources": row[9] or {},
        "weekly_recording_minutes": row[10], "avoid_topics": row[11] or [],
        "research_timezone": row[12], "research_hour": row[13],
        "daily_research_enabled": bool(row[14]),
        "preferences": prefs if isinstance(prefs, dict) else personalization.empty(),
    }


def save_profile(user_id: str, payload: dict) -> dict:
    sets = {k: v for k, v in payload.items() if k in PROFILE_FIELDS}
    if not sets:
        raise HTTPException(422, "no supported profile field supplied")
    # The creator can reverse learned preferences: "reset" clears every
    # adjustment and the history; a partial object is merged so they can also
    # turn learning off without losing the record.
    if "preferences" in sets:
        if sets["preferences"] == "reset":
            sets["preferences"] = personalization.empty()
        elif isinstance(sets["preferences"], dict):
            sets["preferences"] = {**personalization.empty(), **sets["preferences"]}
        else:
            raise HTTPException(422, "preferences must be an object or 'reset'")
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
    # jsonb columns (e.g. production_resources) must be serialized: psycopg3
    # does not adapt a plain dict.
    values = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in sets.values()]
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

def _parse_ref(ref: str) -> tuple[str, str]:
    """Classify a reference as ('id'|'handle'|'username'|'text', value)."""
    ref = (ref or "").strip()
    if ref.startswith("UC") and len(ref) == 24 and " " not in ref:
        return "id", ref
    if "youtube.com" in ref or "youtu.be" in ref:
        parsed = urllib.parse.urlparse(ref if "//" in ref else f"https://{ref}")
        parts = [x for x in parsed.path.split("/") if x]
        if len(parts) >= 2 and parts[0] == "channel":
            return "id", parts[1]
        if parts and parts[0].startswith("@"):
            return "handle", parts[0][1:]
        if len(parts) >= 2 and parts[0] == "user":
            return "username", parts[1]
        if len(parts) >= 2 and parts[0] == "c":
            return "handle", parts[1]
        return "text", parts[0] if parts else ""
    if ref.startswith("@"):
        return "handle", ref[1:]
    if ref and " " not in ref:
        return "handle", ref
    return "text", ref


def _record_youtube_units(units: int) -> None:
    """Ledger the permitted request in the shared provider usage table."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO provider_usage (provider, day, requests, units) "
                    "VALUES ('youtube', current_date, 1, %s) "
                    "ON CONFLICT (provider, day) DO UPDATE SET "
                    "requests = provider_usage.requests + 1, "
                    "units = provider_usage.units + EXCLUDED.units",
                    (units,),
                )
    except Exception:  # noqa: BLE001 - the ledger must never break a lookup
        pass


def _channel_from_item(item: dict) -> dict:
    """Only what the API returned. A hidden subscriber count stays null."""
    snippet = item.get("snippet") or {}
    stats = item.get("statistics") or {}
    channel_id = item.get("id") or ""
    thumbs = snippet.get("thumbnails") or {}
    avatar = None
    for size in ("medium", "default", "high"):
        if (thumbs.get(size) or {}).get("url"):
            avatar = thumbs[size]["url"]
            break
    hidden = bool(stats.get("hiddenSubscriberCount"))
    return {
        "resolved_id": channel_id,
        "resolved_handle": snippet.get("customUrl") or None,
        "display_name": snippet.get("title") or None,
        "avatar_url": avatar,
        "description": snippet.get("description") or None,
        "subscriber_count": None if hidden else _int_or_none(stats.get("subscriberCount")),
        "video_count": _int_or_none(stats.get("videoCount")),
        "channel_published_at": snippet.get("publishedAt") or None,
        "public_url": f"https://www.youtube.com/channel/{channel_id}" if channel_id else None,
        "country": snippet.get("country") or None,
        "default_language": snippet.get("defaultLanguage") or None,
    }


def _youtube_lookup(ref: str, *, allow_search: bool = False) -> tuple[str, dict | None]:
    """Resolve a reference to ('ok'|'not_found'|'unavailable', channel).

    A handle is matched exactly (channels.list forHandle, 1 quota unit). The
    fuzzy search.list fallback is opt-in because a near match is not the
    channel the creator named. Never raises.
    """
    key = resolve("youtube")
    if not key:
        return "unavailable", None
    kind, value = _parse_ref(ref)
    if not value:
        return "not_found", None
    params = {"part": "snippet,statistics", "key": key}
    if kind == "id":
        params["id"] = value
    elif kind == "username":
        params["forUsername"] = value
    elif kind == "handle":
        params["forHandle"] = value
    items: list = []
    if kind != "text":
        data = _get_json(
            "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(params)
        )
        if data is None:
            return "unavailable", None
        _record_youtube_units(1)
        items = data.get("items") or []
    if not items and allow_search and kind in ("handle", "text"):
        data = _get_json("https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode({
            "part": "snippet", "q": value, "type": "channel", "maxResults": "1", "key": key,
        }))
        if data is None:
            return "unavailable", None
        _record_youtube_units(100)
        found = data.get("items") or []
        channel_id = ((found[0].get("id") or {}).get("channelId")) if found else ""
        if channel_id:
            data = _get_json("https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode({
                "part": "snippet,statistics", "id": channel_id, "key": key,
            }))
            if data is None:
                return "unavailable", None
            _record_youtube_units(1)
            items = data.get("items") or []
    if not items:
        return "not_found", None
    channel = _channel_from_item(items[0])
    if not channel["resolved_id"]:
        return "not_found", None
    return "ok", channel


def _youtube_public(ref: str) -> dict | None:
    """Resolve a handle, channel id or URL through the Data API. Never raises.

    Kept for callers that want a best match (reference channels); channel
    attachment uses the exact ``_youtube_lookup``.
    """
    _status, channel = _youtube_lookup(ref, allow_search=True)
    return channel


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
    "c.persona, c.strategy, c.persona_version, c.strategy_version, c.updated_at, "
    "c.resolved_id, c.avatar_url, c.description, c.video_count, "
    "c.channel_published_at, c.public_url, c.metadata_refreshed_at, "
    "c.last_refresh_ok_at, c.provider_status, c.refresh_error, c.category, c.niches"
)

FRESH_SECONDS = 24 * 3600
REFRESH_WINDOW_SECONDS = 15 * 60
FAILED_RETRY_SECONDS = 60
# The default Data API project quota is 10,000 units a day; routine refreshes
# stop short of it so research keeps its share. A forced refresh still runs.
YOUTUBE_REFRESH_BUDGET_UNITS = 9000
_CONNECTION_TYPES = {"manual": "planned", "public_reference": "public_reference"}


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _age_seconds(value) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return (datetime.datetime.now(datetime.timezone.utc) - value).total_seconds()


def _freshness(method: str, refreshed_at, stored_status: str | None) -> tuple[str, str]:
    """(provider_status, freshness) computed from stored facts only."""
    if method == "manual":
        return ("pending" if stored_status == "pending" else "n/a"), "unknown"
    age = _age_seconds(refreshed_at)
    if age is None:
        return ("failed" if stored_status == "failed" else "pending"), "unknown"
    freshness = "fresh" if age < FRESH_SECONDS else "stale"
    if stored_status == "failed":
        return "failed", freshness
    return ("ok" if freshness == "fresh" else "stale"), freshness


def _channel(row) -> dict:
    method = row[6]
    verified = bool(row[7])
    provider_status, freshness = _freshness(method, row[20], row[22])
    niches = row[25] if isinstance(row[25], list) else []
    return {
        "id": str(row[0]), "platform": row[1], "channel_ref": row[2],
        "handle": row[3], "display_name": row[4], "subscribers": row[5],
        "subscriber_count": row[5],
        "connection_method": method, "verified_ownership": verified,
        "scopes": row[8] or [], "persona": row[9] or {},
        "strategy": row[10] or {}, "persona_version": row[11] or 0,
        "strategy_version": row[12] or 0,
        "updated_at": _iso(row[13]),
        "resolved_id": row[14], "avatar_url": row[15], "description": row[16],
        "video_count": row[17], "channel_created_at": _iso(row[18]),
        "public_url": row[19],
        "connection_type": "oauth" if verified else _CONNECTION_TYPES.get(method, "public_reference"),
        # Ownership is a fact established by OAuth, never by a pasted link.
        "ownership_state": "verified" if verified else "unverified",
        "metadata_refreshed_at": _iso(row[20]),
        "last_refresh_ok_at": _iso(row[21]),
        "provider_status": provider_status,
        "freshness": freshness,
        "refresh_error": row[23],
        "category": row[24],
        "niches": niches,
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


def _find_by_resolved_id(cur, user_id: str, platform: str, resolved_id: str) -> str | None:
    cur.execute(
        "SELECT c.id FROM creator_channels c JOIN creator_profiles p ON p.id = c.profile_id "
        "WHERE p.user_id = %s AND c.platform = %s AND c.resolved_id = %s "
        "ORDER BY c.created_at LIMIT 1",
        (user_id, platform, resolved_id),
    )
    row = cur.fetchone()
    return str(row[0]) if row else None


_METADATA_SET = (
    "resolved_handle = %s, resolved_id = %s, display_name = COALESCE(%s, display_name), "
    "avatar_url = %s, subscriber_count = %s, description = %s, video_count = %s, "
    "channel_published_at = %s, public_url = %s, metadata_refreshed_at = now(), "
    "last_refresh_ok_at = now(), provider_status = 'ok', refresh_error = NULL, "
    "updated_at = now()"
)


def _metadata_values(resolved: dict) -> tuple:
    return (
        resolved.get("resolved_handle"), resolved.get("resolved_id"),
        resolved.get("display_name"), resolved.get("avatar_url"),
        resolved.get("subscriber_count"), resolved.get("description"),
        resolved.get("video_count"), resolved.get("channel_published_at"),
        resolved.get("public_url"),
    )


def _clean_niches(niches) -> list[str] | None:
    if niches is None:
        return None
    if not isinstance(niches, list):
        raise HTTPException(422, "niches must be a list")
    out = []
    for item in niches:
        label = item.get("label") if isinstance(item, dict) else item
        label = str(label or "").strip()[:120]
        if label and label not in out:
            out.append(label)
    return out[:20]


def resolve_channel(user_id: str, ref: str, platform: str = "youtube") -> dict:
    """Look a public reference up without attaching anything."""
    ref = (ref or "").strip()
    if not ref:
        raise HTTPException(422, "a channel handle, id or URL is required")
    status, channel = _youtube_lookup(ref)
    if status != "ok":
        return {"found": False, "provider_status": status, "channel": None,
                "already_attached": None}
    with db.session() as conn:
        with conn.cursor() as cur:
            existing = _find_by_resolved_id(cur, user_id, platform, channel["resolved_id"])
    return {
        "found": True, "provider_status": "ok",
        "channel": {
            "resolved_id": channel["resolved_id"],
            "handle": channel["resolved_handle"],
            "display_name": channel["display_name"],
            "avatar_url": channel["avatar_url"],
            "description": channel["description"],
            "subscriber_count": channel["subscriber_count"],
            "video_count": channel["video_count"],
            "channel_created_at": channel["channel_published_at"],
            "public_url": channel["public_url"],
            "country": channel["country"],
            "default_language": channel["default_language"],
        },
        "already_attached": existing,
    }


def add_channel(user_id: str, ref: str, *, display_name: str | None = None,
                platform: str = "youtube", persona: dict | None = None,
                strategy: dict | None = None, category: str | None = None,
                niches: list | None = None, allow_draft: bool = False) -> dict:
    """Attach a public channel, or create a planned channel.

    Identity is the canonical provider id: attaching the same channel again,
    even under a renamed handle, updates and returns the existing row. A
    reference that cannot be confirmed never becomes a public channel; with
    ``allow_draft`` it is kept as a clearly marked planned draft. Ownership is
    never set here.
    """
    ref = (ref or "").strip()
    name = (display_name or "").strip()
    if not ref and not name:
        raise HTTPException(422, "a channel name or a public reference is required")
    # Plan entitlement: a NEW channel beyond the plan's cap is refused
    # (re-attaching an existing one is not). See user_limits.enforce_channels.
    from .user_limits import enforce_channels

    enforce_channels(user_id, ref or name)
    niches = _clean_niches(niches)
    category = (str(category).strip()[:80] or None) if category is not None else None
    resolved = None
    draft_status = None
    if ref:
        status, resolved = _youtube_lookup(ref)
        if status != "ok":
            resolved = None
            if not allow_draft:
                if status == "unavailable":
                    raise HTTPException(
                        503, "YouTube could not be reached or no Data API key is "
                             "configured; the channel was not verified"
                    )
                raise HTTPException(404, "no public YouTube channel matched that reference")
            # Unconfirmed: keep the reference so a later refresh can check it.
            draft_status = "pending"
    already = False
    with db.session() as conn:
        with conn.cursor() as cur:
            profile_id = _ensure_profile(cur, user_id)
            if resolved:
                method = "public_reference"
                channel_id = _find_by_resolved_id(cur, user_id, platform, resolved["resolved_id"])
                if channel_id:
                    already = True
                    # channel_ref is left alone: it is the row's stable key and
                    # the handle may simply have been renamed. An OAuth
                    # connection keeps its method; a draft is upgraded.
                    cur.execute(
                        f"UPDATE creator_channels SET {_METADATA_SET}, "
                        "connection_method = CASE WHEN connection_method = 'manual' "
                        "THEN 'public_reference' ELSE connection_method END "
                        "WHERE id = %s",
                        (*_metadata_values(resolved), channel_id),
                    )
                else:
                    cur.execute(
                        "INSERT INTO creator_channels "
                        "(profile_id, platform, channel_ref, connection_method) "
                        "VALUES (%s, %s, %s, 'public_reference') "
                        "ON CONFLICT (profile_id, platform, channel_ref) DO UPDATE SET "
                        "connection_method = CASE WHEN creator_channels.connection_method = 'manual' "
                        "THEN 'public_reference' ELSE creator_channels.connection_method END, "
                        "updated_at = now() RETURNING id",
                        (profile_id, platform, ref),
                    )
                    channel_id = str(cur.fetchone()[0])
                    cur.execute(
                        f"UPDATE creator_channels SET {_METADATA_SET} WHERE id = %s",
                        (*_metadata_values(resolved), channel_id),
                    )
            else:
                # A planned channel has no external account. Its reference is
                # the creator's own identifier, not an external claim.
                method = "manual"
                channel_ref = ref or name
                cur.execute(
                    "INSERT INTO creator_channels "
                    "(profile_id, platform, channel_ref, display_name, connection_method, "
                    " provider_status) VALUES (%s, %s, %s, %s, 'manual', %s) "
                    "ON CONFLICT (profile_id, platform, channel_ref) DO UPDATE SET "
                    "display_name = COALESCE(EXCLUDED.display_name, creator_channels.display_name), "
                    "updated_at = now() RETURNING id",
                    (profile_id, platform, channel_ref, name or None, draft_status),
                )
                channel_id = str(cur.fetchone()[0])
            if category is not None:
                cur.execute("UPDATE creator_channels SET category = %s WHERE id = %s",
                            (category, channel_id))
            if niches is not None:
                cur.execute("UPDATE creator_channels SET niches = %s WHERE id = %s",
                            (json.dumps(niches), channel_id))
            if persona is not None:
                _save_version(cur, channel_id, "persona", persona, user_id)
            if strategy is not None:
                _save_version(cur, channel_id, "strategy", strategy, user_id)
    audit(user_id, "channel.attach", "creator_channel", channel_id,
          {"ref": ref or name, "method": method, "already_attached": already})
    dashboard.invalidate(user_id)
    channel = get_channel(user_id, channel_id) or {}
    channel["already_attached"] = already
    return channel


# --- metadata refresh ------------------------------------------------------

_refresh_guard = threading.Lock()
_refresh_locks: dict[str, threading.Lock] = {}
_refresh_attempts: dict[str, float] = {}


def _refresh_lock(channel_id: str) -> threading.Lock:
    with _refresh_guard:
        lock = _refresh_locks.get(channel_id)
        if lock is None:
            lock = _refresh_locks[channel_id] = threading.Lock()
        return lock


def _youtube_units_today() -> int | None:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT units FROM provider_usage WHERE provider = 'youtube' "
                    "AND day = current_date"
                )
                row = cur.fetchone()
        return int(row[0]) if row else 0
    except Exception:  # noqa: BLE001 - unknown usage must not block a refresh
        return None


def _refresh_row(user_id: str, channel_id: str):
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.platform, c.channel_ref, c.resolved_id, c.connection_method, "
                "c.metadata_refreshed_at, c.provider_status FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "WHERE p.user_id = %s AND c.id = %s",
                (user_id, channel_id),
            )
            return cur.fetchone()


def _mark_refresh_failed(channel_id: str, error: str) -> None:
    """Previous metadata is kept; only the failure is recorded."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE creator_channels SET provider_status = 'failed', "
                "refresh_error = %s WHERE id = %s",
                (error[:300], channel_id),
            )


def refresh_channel(user_id: str, channel_id: str, *, force: bool = False) -> dict:
    """Re-read public metadata for one channel.

    Concurrent calls for the same channel coalesce onto one provider request;
    a recent successful refresh is reused unless ``force``; a provider failure
    keeps the stored values and is reported as ``provider_status: failed``.
    """
    row = _refresh_row(user_id, channel_id)
    if row is None:
        raise HTTPException(404, "channel not found")
    if row[3] == "manual" and row[5] != "pending":
        channel = get_channel(user_id, channel_id) or {}
        channel["refresh"] = "not_applicable"
        return channel
    lock = _refresh_lock(channel_id)
    if not lock.acquire(blocking=False):
        # Another request is already refreshing this channel: wait for it and
        # return its outcome instead of spending a second provider call.
        with lock:
            pass
        channel = get_channel(user_id, channel_id) or {}
        channel["refresh"] = "coalesced"
        return channel
    outcome = "refreshed"
    try:
        row = _refresh_row(user_id, channel_id)
        if row is None:
            raise HTTPException(404, "channel not found")
        platform, channel_ref, resolved_id, _method, refreshed_at, stored_status = row
        age = _age_seconds(refreshed_at)
        last_attempt = _refresh_attempts.get(channel_id)
        if (not force and stored_status == "ok" and age is not None
                and age < REFRESH_WINDOW_SECONDS):
            outcome = "fresh"
        elif (not force and last_attempt is not None
                and time.monotonic() - last_attempt < FAILED_RETRY_SECONDS):
            outcome = "throttled"
        elif not force and (_youtube_units_today() or 0) >= YOUTUBE_REFRESH_BUDGET_UNITS:
            outcome = "quota_budget_reached"
        else:
            _refresh_attempts[channel_id] = time.monotonic()
            status, resolved = _youtube_lookup(resolved_id or channel_ref)
            if status == "ok":
                with db.session() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            f"UPDATE creator_channels SET {_METADATA_SET}, "
                            "connection_method = CASE WHEN connection_method = 'manual' "
                            "THEN 'public_reference' ELSE connection_method END "
                            "WHERE id = %s",
                            (*_metadata_values(resolved), channel_id),
                        )
            elif row[3] == "manual":
                # An unconfirmed draft stays a pending draft.
                outcome = status
            else:
                outcome = "failed"
                _mark_refresh_failed(
                    channel_id,
                    "the channel was not returned by YouTube" if status == "not_found"
                    else "YouTube could not be reached or no Data API key is configured",
                )
    finally:
        lock.release()
    # Cheap even when nothing changed (a cache pop); keeps a long-lived
    # dashboard tab from going stale between its own 3s server-side TTL
    # windows once a refresh has actually run.
    dashboard.invalidate(user_id)
    channel = get_channel(user_id, channel_id) or {}
    channel["refresh"] = outcome
    return channel


def _save_version(cur, channel_id: str, kind: str, payload: dict,
                  user_id: str, *, persona_id: str | None = None) -> int:
    """Append one immutable persona/strategy/context version and point the
    channel at it. ``context`` needs migration 0069.

    Persona and strategy versions are scoped to ``channel_personas`` when
    migration 0097 is present; the active persona is mirrored on
    ``creator_channels`` for existing intelligence callers."""
    column = {"persona": "persona", "strategy": "strategy", "context": "context"}.get(kind)
    if column is None:
        raise ValueError(f"unknown version kind {kind!r}")
    version_column = f"{column}_version"
    persona_row_id = None
    if kind in ("persona", "strategy"):
        from . import channel_personas

        persona_row_id = persona_id or channel_personas.active_persona_id(cur, channel_id)
        cur.execute(
            f"SELECT {version_column}, is_active FROM channel_personas WHERE id = %s",
            (persona_row_id,),
        )
        prow = cur.fetchone()
        if prow is None:
            raise HTTPException(404, "persona not found")
        next_version = int(prow[0] or 0) + 1
        persona_active = bool(prow[1])
        cur.execute(
            f"UPDATE channel_personas SET {column} = %s, {version_column} = %s, "
            "updated_at = now() WHERE id = %s",
            (json.dumps(payload or {}), next_version, persona_row_id),
        )
        if persona_active:
            cur.execute(
                f"UPDATE creator_channels SET {column} = %s, {version_column} = %s, "
                "updated_at = now() WHERE id = %s",
                (json.dumps(payload or {}), next_version, channel_id),
            )
        cur.execute(
            "INSERT INTO creator_channel_versions "
            "(channel_id, persona_id, kind, version, payload, created_by) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (channel_id, persona_row_id, kind, next_version,
             json.dumps(payload or {}), user_id),
        )
        return next_version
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
    dashboard.invalidate(user_id)
    return get_channel(user_id, channel_id)


def channel_versions(user_id: str, channel_id: str, kind: str) -> list[dict]:
    if kind not in ("persona", "strategy", "context"):
        raise HTTPException(422, "kind must be persona, strategy or context")
    with db.session() as conn:
        with conn.cursor() as cur:
            persona_filter = ""
            params: list = [channel_id, kind, user_id]
            if kind in ("persona", "strategy"):
                from . import channel_personas

                pid = channel_personas.ensure_default_persona(cur, channel_id)
                persona_filter = " AND (v.persona_id = %s OR v.persona_id IS NULL) "
                params.insert(2, pid)
            cur.execute(
                "SELECT v.version, v.payload, v.created_at FROM creator_channel_versions v "
                "JOIN creator_channels c ON c.id = v.channel_id "
                f"WHERE v.channel_id = %s AND v.kind = %s{persona_filter}"
                "AND c.profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s) "
                "ORDER BY v.version DESC LIMIT 20",
                tuple(params),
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
    dashboard.invalidate(user_id)


# --- verified OAuth connection --------------------------------------------

def _youtube_mine(access: str) -> list[dict] | None:
    """Channels owned by the authorised account. None when it cannot be read."""
    url = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode({
        "part": "snippet,statistics", "mine": "true", "maxResults": "50",
    })
    try:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access}"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return None
    channels = [_channel_from_item(item) for item in (data.get("items") or [])]
    return [c for c in channels if c["resolved_id"]]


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
        expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
            seconds=int(token["expires_in"])
        )
    # Consent alone proves nothing about THIS channel: ownership is verified
    # only when the authorised account's own channel is the attached one.
    owned = _youtube_mine(access)
    if owned is None:
        raise HTTPException(
            502, "could not confirm which channel the Google account owns; "
                 "nothing was verified"
        )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT resolved_id FROM creator_channels WHERE id = %s", (channel_id,))
            found = cur.fetchone()
    if found is None:
        raise HTTPException(404, "channel not found")
    expected = found[0]
    match = next((c for c in owned if c["resolved_id"] == expected), None) if expected \
        else (owned[0] if owned else None)
    if match is None:
        audit(None, "channel.oauth_mismatch", "creator_channel", channel_id, {})
        raise HTTPException(
            403, "the authorised Google account does not own this channel; "
                 "ownership was not verified"
        )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE creator_channels SET {_METADATA_SET} WHERE id = %s",
                (*_metadata_values(match), channel_id),
            )
            cur.execute(
                "UPDATE creator_channels SET access_token_enc = %s, "
                "refresh_token_enc = COALESCE(%s, refresh_token_enc), "
                "token_expires_at = %s, scopes = %s, verified_ownership = true, "
                "ownership_state = 'verified', "
                "connection_method = 'oauth', updated_at = now() WHERE id = %s",
                (
                    encrypt(settings.session_secret, access),
                    encrypt(settings.session_secret, refresh) if refresh else None,
                    expires, [YOUTUBE_READONLY], channel_id,
                ),
            )
    audit(None, "channel.oauth", "creator_channel", channel_id, {})
    # The OAuth callback has no user_id in scope (only channel_id and a
    # redeemed authorization code); clearing every cached dashboard is cheap
    # and this path runs rarely, so it is not worth a lookup query just to
    # scope the invalidation to one user.
    dashboard.invalidate()
    return {"ok": True, "channel_id": channel_id, "verified_ownership": True}


def disconnect(user_id: str, channel_id: str) -> dict:
    revocation = _provider_revoke(user_id, channel_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE creator_channels SET access_token_enc = NULL, "
                "refresh_token_enc = NULL, token_expires_at = NULL, scopes = '{}', "
                "verified_ownership = false, ownership_state = 'unverified', "
                "connection_method = CASE WHEN resolved_id IS NULL THEN 'manual' "
                "ELSE 'public_reference' END, "
                "updated_at = now() WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s) "
                "RETURNING id",
                (channel_id, user_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "channel not found")
    audit(user_id, "channel.disconnect", "creator_channel", channel_id,
          {"provider_revoked": revocation["revoked"]})
    dashboard.invalidate(user_id)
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


def _audit_after_plan(user: dict, channel: dict, *, only_first: bool) -> None:
    """Onboarding (or a first plan save) starts the bounded channel audit.

    Background and best-effort: the save has already succeeded; the audit's
    own state is visible on GET /me/channels/{id}/context.
    """
    channel_id = (channel or {}).get("id")
    if not channel_id:
        return
    try:
        from . import channel_context

        if only_first and channel_context.get_context(user["id"], channel_id)["version"]:
            return
        channel_context.start_audit(user, channel_id, "onboarding")
    except Exception:  # noqa: BLE001 - never fail the save because of the audit
        pass


@router.post("/me/channels")
def attach_channel(request: Request, payload: dict):
    user = current_user(request)
    channel = _attach(user, payload)
    if payload.get("persona") is not None or payload.get("strategy") is not None:
        _audit_after_plan(user, channel, only_first=False)
    return channel


def _attach(user: dict, payload: dict) -> dict:
    return add_channel(
        user["id"], payload.get("ref") or payload.get("channel_ref") or "",
        display_name=payload.get("display_name"),
        platform=payload.get("platform") or "youtube",
        persona=payload.get("persona"),
        strategy=payload.get("strategy"),
        category=payload.get("category"),
        niches=payload.get("niches"),
        allow_draft=bool(payload.get("allow_draft")),
    )


@router.post("/me/channels/resolve")
def resolve_channel_route(request: Request, payload: dict):
    user = current_user(request)
    return resolve_channel(
        user["id"], payload.get("ref") or payload.get("channel_ref") or "",
        payload.get("platform") or "youtube",
    )


@router.post("/me/channels/{channel_id}/refresh")
def refresh_channel_route(channel_id: str, request: Request, payload: dict | None = None,
                          force: bool = False):
    user = current_user(request)
    return refresh_channel(
        user["id"], channel_id, force=bool(force or (payload or {}).get("force")),
    )


@router.put("/me/channels/{channel_id}")
def save_channel(request: Request, channel_id: str, payload: dict):
    user = current_user(request)
    channel = save_channel_plan(user["id"], channel_id, payload)
    # A channel whose first plan lands here (wizard on an existing row) gets its
    # first audit; later plan edits wait for an explicit refresh.
    _audit_after_plan(user, channel, only_first=True)
    return channel


# --- channel context ---------------------------------------------------------

@router.get("/me/channels/{channel_id}/context")
def channel_context_get(channel_id: str, request: Request):
    from . import channel_context

    user = current_user(request)
    return channel_context.get_context(user["id"], _owned_channel_id(user, channel_id))


@router.post("/me/channels/{channel_id}/context/refresh")
def channel_context_refresh(channel_id: str, request: Request):
    """Run the bounded channel audit again ("Refresh channel context")."""
    from . import channel_context

    user = current_user(request)
    from .user_limits import enforce

    enforce(user, "audit")
    channel_id = _owned_channel_id(user, channel_id)
    audit(user["id"], "channel.context.refresh", "creator_channel", channel_id, {})
    return {"audit": channel_context.start_audit(user, channel_id, "manual")}


@router.put("/me/channels/{channel_id}/context")
def channel_context_edit(channel_id: str, request: Request, payload: dict):
    from . import channel_context

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    fields = (payload or {}).get("fields")
    out = channel_context.edit_context(user["id"], channel_id, fields)
    audit(user["id"], "channel.context.edit", "creator_channel", channel_id,
          {"fields": sorted(fields)[:20]})
    return out


# --- channel profile questionnaire, strategy proposals and health --------------
# (channel_profile.py; the strategy job is the channel audit, channel_audit.v2,
# so cancelling uses POST /me/channels/{id}/context/cancel.)

@router.get("/me/channels/{channel_id}/profile")
def channel_profile_get(channel_id: str, request: Request):
    from . import channel_profile

    user = current_user(request)
    return channel_profile.refresh_followups(_owned_channel_id(user, channel_id))


@router.put("/me/channels/{channel_id}/profile")
def channel_profile_answer(channel_id: str, request: Request, payload: dict):
    """Body: {"answers": {question_id: [values]}, "skip": [question_id]}. An
    empty list clears an answer; values that are not option ids are the
    creator's own words."""
    from . import channel_profile

    user = current_user(request)
    return channel_profile.save_answers(user["id"], _owned_channel_id(user, channel_id),
                                        payload or {})


@router.post("/me/channels/{channel_id}/profile/followups")
def channel_profile_followups(channel_id: str, request: Request):
    """The one optional model call: up to two interest-specific questions."""
    from . import channel_profile

    user = current_user(request)
    return channel_profile.request_followups(user, _owned_channel_id(user, channel_id))


@router.post("/me/channels/{channel_id}/profile/complete")
def channel_profile_complete(channel_id: str, request: Request):
    """Answers -> persona version, then the intelligence job proposes a strategy."""
    from . import channel_profile
    from .user_limits import enforce

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    enforce(user, "audit")
    audit(user["id"], "channel.context.refresh", "creator_channel", channel_id,
          {"trigger": "strategy", "via": "questionnaire"})
    out = channel_profile.complete(user, channel_id)
    dashboard.invalidate(user["id"])
    return out


@router.get("/me/channels/{channel_id}/creative-brief")
def channel_creative_brief(channel_id: str, request: Request):
    """The channel's creative identity, with confirmed fields distinct from proposals."""
    from . import channel_profile

    user = current_user(request)
    return channel_profile.creative_brief(_owned_channel_id(user, channel_id))


@router.post("/me/channels/{channel_id}/creative-brief")
def channel_creative_brief_decide(channel_id: str, request: Request, payload: dict | None = None):
    """Approve, edit or reject one creative-identity field. The same decision twice is a no-op."""
    from . import channel_profile

    user = current_user(request)
    payload = payload or {}
    channel_id = _owned_channel_id(user, channel_id)
    brief = channel_profile.decide_creative_field(
        user["id"], channel_id, str(payload.get("field") or ""),
        str(payload.get("action") or ""), payload.get("value"))
    audit(user["id"], "channel.creative_brief.decide", "creator_channel", channel_id,
          {"field": payload.get("field"), "action": payload.get("action")})
    return brief


@router.get("/me/channels/{channel_id}/strategy")
def channel_strategy_get(channel_id: str, request: Request):
    from . import channel_profile

    user = current_user(request)
    return channel_profile.strategy_view(user["id"], _owned_channel_id(user, channel_id))


@router.post("/me/channels/{channel_id}/strategy/generate")
def channel_strategy_generate(channel_id: str, request: Request):
    """Run the channel intelligence job; its proposal lands as a draft."""
    from . import channel_context
    from .user_limits import enforce

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    enforce(user, "audit")
    audit(user["id"], "channel.context.refresh", "creator_channel", channel_id,
          {"trigger": "strategy"})
    return {"audit": channel_context.start_audit(user, channel_id, "strategy")}


@router.put("/me/channels/{channel_id}/strategy/sections/{key}")
def channel_strategy_edit(channel_id: str, key: str, request: Request, payload: dict):
    """Body: {"value": text | [labels or {label, detail}]}. Edits the draft, or
    starts one from the approved strategy; never edits the approved row."""
    from . import channel_profile

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    out = channel_profile.edit_section(user["id"], channel_id, key, (payload or {}).get("value"))
    audit(user["id"], "channel.strategy.edit", "creator_channel", channel_id, {"section": key})
    return out


@router.post("/me/channels/{channel_id}/strategy/approve")
def channel_strategy_approve(channel_id: str, request: Request, payload: dict | None = None):
    from . import channel_profile

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    out = channel_profile.approve(user["id"], channel_id, (payload or {}).get("proposal_id"))
    audit(user["id"], "channel.strategy.approve", "creator_channel", channel_id,
          {"version": (out.get("approved") or {}).get("version")})
    dashboard.invalidate(user["id"])
    return out


@router.post("/me/channels/{channel_id}/strategy/discard")
def channel_strategy_discard(channel_id: str, request: Request, payload: dict | None = None):
    from . import channel_profile

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    out = channel_profile.discard(user["id"], channel_id, (payload or {}).get("proposal_id"))
    audit(user["id"], "channel.strategy.discard", "creator_channel", channel_id, {})
    return out


@router.get("/me/channels/{channel_id}/health")
def channel_health_get(channel_id: str, request: Request):
    from . import channel_profile

    user = current_user(request)
    return channel_profile.health(user["id"], _owned_channel_id(user, channel_id))


@router.post("/me/channels/{channel_id}/health/pause-topics")
def channel_health_pause(channel_id: str, request: Request, payload: dict):
    """The health action for research topics outside the approved strategy."""
    from . import channel_profile

    user = current_user(request)
    channel_id = _owned_channel_id(user, channel_id)
    out = channel_profile.pause_topics(user["id"], channel_id,
                                       (payload or {}).get("interest_ids") or [])
    audit(user["id"], "channel.interests.pause", "creator_channel", channel_id, out)
    return out


def _owned_channel_id(user: dict, channel_id: str) -> str:
    import uuid

    try:
        channel_id = str(uuid.UUID(str(channel_id)))
    except (ValueError, TypeError):
        raise HTTPException(404, "channel not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM creator_channels WHERE id = %s AND profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (channel_id, user["id"]),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "channel not found")
    return channel_id


@router.get("/me/channels/{channel_id}/versions/{kind}")
def channel_version_history(channel_id: str, kind: str, request: Request):
    user = current_user(request)
    # Another account's channel is "not found", not an empty history.
    channel_id = _owned_channel_id(user, channel_id)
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
