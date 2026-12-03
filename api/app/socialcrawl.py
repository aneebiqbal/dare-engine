"""SocialCrawl primary research provider (single retrieve path).

Uses documented endpoints only:
- GET /v1/credits/balance (0 credits) — connection + balance
- GET /v1/search/multi — economical multi-platform discovery
- Individual platform searches only when multi cannot cover them
- GET /v1/search/everywhere — never the default (20 credits)

Hacker News is never requested. Credentials come from the encrypted vault
(`socialcrawl` / SOCIALCRAWL_API_KEY). Keys are never logged.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request

from . import db
from .keys import resolve
from .users import audit, current_user, require_admin

router = APIRouter(tags=["socialcrawl"], dependencies=[Depends(require_admin)])

BASE_URL = "https://www.socialcrawl.dev/v1"
DASHBOARD_API = "https://www.socialcrawl.dev/dashboard/api"
DOCS_QUICKSTART = "https://www.socialcrawl.dev/docs/quickstart.md"

# Platforms accepted by GET /v1/search/multi (docs/search/multi).
MULTI_PLATFORMS = (
    "tiktok", "instagram", "youtube", "reddit", "threads",
    "twitter", "facebook", "linkedin", "telegram",
)
MULTI_PAGE_CREDITS = {
    "tiktok": 1, "instagram": 1, "youtube": 1, "reddit": 1, "threads": 1,
    "twitter": 1, "facebook": 1, "linkedin": 5, "telegram": 2,
}
# Always excluded from every SocialCrawl request.
EXCLUDED_PLATFORMS = frozenset({"hackernews", "hacker_news", "hn"})

# Topic-family → preferred multi platforms (subset of MULTI_PLATFORMS).
TOPIC_ROUTES: dict[str, tuple[str, ...]] = {
    "technology": ("youtube", "reddit", "twitter"),
    "programming": ("youtube", "reddit", "twitter"),
    "software": ("youtube", "reddit", "twitter"),
    "ai": ("youtube", "reddit", "twitter"),
    "creative": ("youtube", "reddit", "tiktok", "instagram", "twitter"),
    "video": ("youtube", "reddit", "tiktok", "instagram"),
    "editing": ("youtube", "reddit", "tiktok", "instagram"),
    "finance": ("youtube", "reddit", "twitter"),
    "education": ("youtube", "reddit"),
    "gaming": ("youtube", "reddit", "twitter", "tiktok"),
}

DEFAULT_MULTI = ("youtube", "reddit", "twitter")
EVERYWHERE_CREDITS = 20

_lock = threading.Lock()


class SocialCrawlError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None,
                 code: str | None = None, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details or {}


def configured() -> bool:
    return bool(resolve("socialcrawl"))


def enabled() -> bool:
    settings = get_settings()
    return bool(settings.get("enabled")) and configured()


def get_settings() -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT enabled, daily_budget, per_run_budget, connection_test_budget, "
                "live_test_budget, auto_recharge_allowed, disabled_platforms, updated_at "
                "FROM socialcrawl_settings WHERE id = 1"
            )
            row = cur.fetchone()
    if not row:
        return {
            "enabled": False, "daily_budget": 30, "per_run_budget": 12,
            "connection_test_budget": 0, "live_test_budget": 3,
            "auto_recharge_allowed": False,
            "disabled_platforms": ["hackernews"], "updated_at": None,
        }
    disabled = row[6] if isinstance(row[6], list) else ["hackernews"]
    if "hackernews" not in disabled:
        disabled = list(disabled) + ["hackernews"]
    return {
        "enabled": bool(row[0]),
        "daily_budget": int(row[1]),
        "per_run_budget": int(row[2]),
        "connection_test_budget": int(row[3]),
        "live_test_budget": int(row[4]),
        "auto_recharge_allowed": bool(row[5]),
        "disabled_platforms": disabled,
        "updated_at": row[7].isoformat() if row[7] else None,
        "dashboard_url": DASHBOARD_API,
        "docs_url": DOCS_QUICKSTART,
        "multi_platforms": list(MULTI_PLATFORMS),
        "everywhere_credits": EVERYWHERE_CREDITS,
    }


def update_settings(payload: dict) -> dict:
    current = get_settings()
    enabled_v = bool(payload["enabled"]) if "enabled" in payload else current["enabled"]
    daily = int(payload.get("daily_budget", current["daily_budget"]))
    per_run = int(payload.get("per_run_budget", current["per_run_budget"]))
    live_test = int(payload.get("live_test_budget", current["live_test_budget"]))
    auto = bool(payload.get("auto_recharge_allowed", current["auto_recharge_allowed"]))
    disabled = payload.get("disabled_platforms", current["disabled_platforms"])
    if not isinstance(disabled, list):
        raise HTTPException(422, "disabled_platforms must be a list")
    disabled = [str(x).strip().lower() for x in disabled if str(x).strip()]
    if "hackernews" not in disabled:
        disabled.append("hackernews")
    for value, label, lo, hi in (
        (daily, "daily_budget", 0, 10_000),
        (per_run, "per_run_budget", 0, 500),
        (live_test, "live_test_budget", 0, 50),
    ):
        if value < lo or value > hi:
            raise HTTPException(422, f"{label} must be between {lo} and {hi}")
    if auto and not current.get("auto_recharge_allowed"):
        # Owner must explicitly authorize; refusing silent enable of recharge.
        raise HTTPException(
            403,
            "Automatic SocialCrawl recharge requires explicit owner authorization "
            "outside this default path. Leave auto_recharge_allowed false.",
        )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO socialcrawl_settings "
                "(id, enabled, daily_budget, per_run_budget, connection_test_budget, "
                " live_test_budget, auto_recharge_allowed, disabled_platforms) "
                "VALUES (1, %s, %s, %s, 3, %s, false, %s::jsonb) "
                "ON CONFLICT (id) DO UPDATE SET "
                "enabled=EXCLUDED.enabled, daily_budget=EXCLUDED.daily_budget, "
                "per_run_budget=EXCLUDED.per_run_budget, "
                "live_test_budget=EXCLUDED.live_test_budget, "
                "auto_recharge_allowed=EXCLUDED.auto_recharge_allowed, "
                "disabled_platforms=EXCLUDED.disabled_platforms, updated_at=now()",
                (enabled_v, daily, per_run, live_test, json.dumps(disabled)),
            )
    return get_settings()


def _headers(idempotency_key: str | None = None) -> dict[str, str]:
    key = resolve("socialcrawl")
    if not key:
        raise SocialCrawlError("SocialCrawl API key is not configured", code="NO_KEY")
    headers = {
        "x-api-key": key,
        "Accept": "application/json",
        "User-Agent": "clipdesk-research/0.2",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _request(method: str, path: str, *, params: dict | None = None,
             idempotency_key: str | None = None, timeout: int = 45) -> dict:
    query = urllib.parse.urlencode(
        {k: v for k, v in (params or {}).items() if v is not None and v != ""},
        doseq=True,
    )
    url = f"{BASE_URL}{path}" + (f"?{query}" if query else "")
    try:  # never outlive the caller's run or scan deadline
        from . import connectors

        left = connectors.remaining_time()
        if left is not None:
            if left < 1.0:
                raise SocialCrawlError("the run's deadline was reached before SocialCrawl "
                                       "was asked", code="DEADLINE")
            timeout = max(1, min(int(timeout), int(left)))
    except ImportError:  # pragma: no cover
        pass
    req = urllib.request.Request(url, method=method.upper(), headers=_headers(idempotency_key))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
            body.setdefault("_http_status", getattr(resp, "status", 200))
            return body
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw or "{}")
        except json.JSONDecodeError:
            payload = {}
        err = (payload.get("error") or {}) if isinstance(payload, dict) else {}
        raise SocialCrawlError(
            err.get("message") or f"SocialCrawl HTTP {exc.code}",
            status=exc.code,
            code=err.get("type") or err.get("code"),
            details=err.get("details") if isinstance(err.get("details"), dict) else {},
        ) from exc
    except Exception as exc:
        raise SocialCrawlError(f"SocialCrawl unreachable ({type(exc).__name__})") from exc


def _note_failure(exc: "SocialCrawlError") -> None:
    """Record a refused or failed request with a plain reason, for the
    provider status page."""
    from . import connectors

    if exc.status:
        kind, reason = connectors.classify_http("socialcrawl", int(exc.status))
    elif exc.code in ("DAILY_BUDGET", "PER_RUN_BUDGET", "LIVE_TEST_BUDGET"):
        kind, reason = "budget_exhausted", f"App budget reached: {exc}"
    elif exc.code == "INSUFFICIENT_CREDITS":
        kind, reason = "credits_exhausted", f"SocialCrawl credits are used up: {exc}"
    elif exc.code in ("DISABLED", "NO_KEY", "NO_PLATFORMS", "NO_QUERY", "HN_EXCLUDED"):
        return  # a local refusal, not something the provider did
    else:
        kind, reason = "error", str(exc)[:200]
    connectors._status("socialcrawl", False,
                       f"http {exc.status}" if exc.status else (exc.code or "error"),
                       http_status=exc.status, kind=kind, reason=reason)


def credits_balance() -> dict:
    """Free connection check (0 credits)."""
    try:
        body = _request("GET", "/credits/balance", timeout=20)
    except SocialCrawlError as exc:
        _note_failure(exc)
        raise
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    return {
        "success": bool(body.get("success")),
        "balance": data.get("balance", body.get("credits_remaining")),
        "credits_used": body.get("credits_used", 0),
        "credits_remaining": body.get("credits_remaining"),
        "request_id": body.get("request_id"),
        "checkout_url": data.get("checkout_url"),
        "top_up_url": data.get("top_up_url"),
        "auto_recharge": data.get("auto_recharge"),
        "runway": data.get("runway"),
        "recommended_pack": data.get("recommended_pack"),
        "cached": bool(body.get("cached")),
    }


def estimate_multi_credits(platforms: list[str]) -> int:
    return sum(MULTI_PAGE_CREDITS.get(p, 1) for p in platforms)


def normalize_platforms(platforms: list[str] | None, *, disabled: list[str] | None = None) -> list[str]:
    disabled = {*(disabled or []), *EXCLUDED_PLATFORMS}
    out: list[str] = []
    for raw in platforms or []:
        name = str(raw).strip().lower()
        if not name or name in disabled or name in out:
            continue
        if name not in MULTI_PLATFORMS:
            continue
        out.append(name)
    return out


def _youtube_direct_paused() -> bool:
    """True when the YouTube Data API is skipped today (quota used up)."""
    try:
        from . import connectors

        # youtube_block resolves the key only when a block exists today.
        return connectors.youtube_block() is not None
    except Exception:  # noqa: BLE001 - routing hint only
        return False


def platforms_for_topic(topic_name: str, categories: list[str] | None = None,
                        disabled: list[str] | None = None) -> list[str]:
    """Multi platforms for a topic. While the YouTube Data API quota is used
    up, SocialCrawl's youtube platform leads so video discovery continues."""
    hay = " ".join([topic_name or "", *(categories or [])]).lower()
    chosen: list[str] = []
    for key, plats in TOPIC_ROUTES.items():
        if key in hay:
            chosen.extend(plats)
    if not chosen:
        chosen = list(DEFAULT_MULTI)
    if _youtube_direct_paused():
        chosen = ["youtube", *[p for p in chosen if p != "youtube"]]
    # Preserve order, unique.
    ordered: list[str] = []
    for p in chosen:
        if p not in ordered:
            ordered.append(p)
    return normalize_platforms(ordered, disabled=disabled)


def fingerprint(query: str, platforms: list[str], purpose: str,
                bucket: int | None = None) -> str:
    """Idempotency key for one logical request.

    ``bucket`` bounds reuse in time: a request is only deduplicated against an
    identical one in the same window, so daily research and trend monitoring get
    fresh evidence instead of one result reused forever. ``bucket=None`` keeps
    the bare key stable for tests and exact duplicates.
    """
    raw = json.dumps(
        {"q": (query or "").strip().lower(), "p": platforms, "purpose": purpose,
         "bucket": bucket},
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode()).hexdigest()


# How long an identical request may be reused before it is asked again. Long
# enough that a retry or a parked run is free; short enough that a daily brief
# is not answering from a stale result.
REUSE_TTL_SECONDS = max(60, int(os.environ.get("SOCIALCRAWL_REUSE_TTL", "3600")))


def reuse_bucket(now: float | None = None) -> int:
    """The reuse window of one identical request: the calendar day (one paid
    search per query per day, across runs and trending clicks), unless
    ``SOCIALCRAWL_REUSE_TTL`` sets a window explicitly."""
    if os.environ.get("SOCIALCRAWL_REUSE_TTL"):
        return int((now or time.time()) // REUSE_TTL_SECONDS)
    return datetime.date.fromtimestamp(now or time.time()).toordinal()


# Credits charged today PLUS credits reserved by requests still in flight.
# Counting only finished charges let two concurrent requests both pass the
# check and overspend the cap. A reservation older than this is a crashed
# request and stops counting.
_IN_FLIGHT_MINUTES = 15
_USED_SQL = (
    "SELECT COALESCE((SELECT credits_used FROM socialcrawl_daily WHERE day = %s), 0) "
    "+ COALESCE((SELECT sum(credits_reserved) FROM socialcrawl_requests "
    "WHERE status IN ('reserved', 'running') "
    f"AND created_at > now() - interval '{_IN_FLIGHT_MINUTES} minutes'), 0)"
)


def _today_used() -> int:
    today = datetime.date.today()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_USED_SQL, (today,))
            row = cur.fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def next_reset(now: datetime.datetime | None = None) -> datetime.datetime:
    """When the daily budget resets: the ledger's next local midnight, in UTC."""
    local = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone()
    midnight = datetime.datetime.combine(local.date() + datetime.timedelta(days=1),
                                         datetime.time(0), tzinfo=local.tzinfo)
    return midnight.astimezone(datetime.timezone.utc)


def unavailable(min_credits: int | None = None) -> dict | None:
    """Why SocialCrawl must be skipped now, without any request, or None.

    Disabled, no key, or today's budget cannot cover the smallest request
    (default: the default multi search). Read from the ledger and the current
    settings on every call, so an owner who raises the cap is honoured at
    once; the cap itself is never changed here."""
    try:
        settings = get_settings()
    except Exception:  # noqa: BLE001 - settings unreadable: not usable
        return None
    if not settings.get("enabled") or not configured():
        return None  # not planned at all; the plan reports it as not configured
    need = int(min_credits or estimate_multi_credits(list(DEFAULT_MULTI)))
    used = _today_used()
    cap = int(settings.get("daily_budget") or 0)
    if used + need <= cap:
        return None
    resets = next_reset()
    reason = f"daily budget spent ({used} of {cap} credits used; a search needs {need})"
    return {"provider": "socialcrawl", "kind": "budget_exhausted", "reason": reason,
            "resets_at": resets.isoformat(),
            "detail": f"unavailable: {reason}, resets {resets.strftime('%Y-%m-%d %H:%M UTC')}"}


def _add_daily(credits: int) -> None:
    today = datetime.date.today()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO socialcrawl_daily (day, credits_used, requests) "
                "VALUES (%s, %s, 1) "
                "ON CONFLICT (day) DO UPDATE SET "
                "credits_used = socialcrawl_daily.credits_used + EXCLUDED.credits_used, "
                "requests = socialcrawl_daily.requests + 1",
                (today, max(0, int(credits))),
            )


# Serializes the daily-budget check and reservation across API replicas: the
# advisory transaction lock is held from the check through the insert, so two
# concurrent identical requests cannot both pass the budget and over-reserve.
_BUDGET_LOCK_KEY = 0x53434C44


def _reserve(purpose: str, endpoint: str, query: str, platforms: list[str],
             reserved: int, *, channel_id: str | None, run_id: str | None,
             idempotency_key: str, daily_budget: int) -> str:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (_BUDGET_LOCK_KEY,))
            # A duplicate is free to reuse: look it up before spending budget
            # headroom, so an exhausted day never blocks an already-paid result.
            cur.execute(
                "SELECT id::text, status FROM socialcrawl_requests "
                "WHERE idempotency_key = %s",
                (idempotency_key,),
            )
            existing = cur.fetchone()
            retry_failed = bool(existing) and len(existing) > 1 and existing[1] == "failed"
            if existing and not retry_failed:
                return existing[0]
            # Charged today plus every reservation still in flight: inside the
            # lock, so concurrent requests can never both fit under the cap.
            cur.execute(_USED_SQL, (datetime.date.today(),))
            row = cur.fetchone()
            used = int(row[0]) if row and row[0] is not None else 0
            if used + reserved > int(daily_budget):
                raise SocialCrawlError(
                    f"Daily SocialCrawl budget would be exceeded "
                    f"({used}+{reserved} > {daily_budget})",
                    code="DAILY_BUDGET",
                )
            if retry_failed:
                # The same request failed earlier today: reserve it again so
                # the retry's charge is counted (a finished "failed" row was
                # never finalized again, so its retry used to go uncounted).
                cur.execute(
                    "UPDATE socialcrawl_requests SET status = 'reserved', "
                    "credits_reserved = %s, credits_used = 0, error = NULL "
                    "WHERE id = %s RETURNING id::text",
                    (reserved, existing[0]),
                )
                return cur.fetchone()[0]
            cur.execute(
                "INSERT INTO socialcrawl_requests "
                "(channel_id, research_run_id, purpose, endpoint, query, platforms, "
                "idempotency_key, status, credits_reserved) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, 'reserved', %s) "
                "RETURNING id::text",
                (channel_id, run_id, purpose, endpoint, query, platforms,
                 idempotency_key, reserved),
            )
            return cur.fetchone()[0]


def _finish(request_id: str, *, status: str, credits_used: int,
            credits_remaining, remote_request_id: str | None,
            remote_run_id: str | None, http_status: int | None,
            error: str | None, summary: dict) -> None:
    # Idempotent: only a row still in flight is finalized. Two concurrent
    # identical requests must not both count their charge against the budget.
    with db.session() as conn:
        with conn.cursor() as cur:
            # The same lock as `_reserve`: the row leaves "in flight" and its
            # charge enters the daily ledger before any reservation can look.
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (_BUDGET_LOCK_KEY,))
            cur.execute(
                "UPDATE socialcrawl_requests SET status=%s, credits_used=%s, "
                "credits_remaining=%s, remote_request_id=%s, remote_run_id=%s, "
                "http_status=%s, error=%s, response_summary=%s::jsonb "
                "WHERE id=%s AND status IN ('reserved', 'running') "
                "RETURNING id",
                (status, credits_used, credits_remaining, remote_request_id,
                 remote_run_id, http_status, (error or "")[:2000] or None,
                 json.dumps(summary), request_id),
            )
            finalized = cur.fetchone()
            if finalized and credits_used:
                # Count every charged request, including one the provider
                # reported as failed: an uncertain outcome must not silently
                # bypass the daily budget. Committed while the lock is held.
                _add_daily(credits_used)


def assert_budget(reserved: int, *, purpose: str) -> None:
    settings = get_settings()
    if not settings["enabled"] and purpose not in ("connection_test", "live_test"):
        raise SocialCrawlError("SocialCrawl is disabled in admin settings", code="DISABLED")
    if purpose == "connection_test":
        return
    # Local ledger first: a spent day is refused without asking SocialCrawl
    # anything (the balance check is a network round trip on every search).
    today = _today_used()
    if today + reserved > int(settings["daily_budget"]):
        raise SocialCrawlError(
            f"Daily SocialCrawl budget would be exceeded "
            f"({today}+{reserved} > {settings['daily_budget']})",
            code="DAILY_BUDGET",
        )
    balance = credits_balance()
    available = balance.get("balance")
    if available is not None and int(available) < reserved:
        raise SocialCrawlError(
            f"Insufficient SocialCrawl credits ({available} < {reserved})",
            code="INSUFFICIENT_CREDITS",
            details={"checkout_url": balance.get("checkout_url")},
        )
    if purpose == "live_test" and reserved > int(settings["live_test_budget"]):
        raise SocialCrawlError(
            f"Live test budget is {settings['live_test_budget']} credits",
            code="LIVE_TEST_BUDGET",
        )
    if purpose == "research" and reserved > int(settings["per_run_budget"]):
        raise SocialCrawlError(
            f"Per-run SocialCrawl budget is {settings['per_run_budget']} credits",
            code="PER_RUN_BUDGET",
        )


def search_multi(
    query: str,
    platforms: list[str],
    *,
    purpose: str = "research",
    channel_id: str | None = None,
    run_id: str | None = None,
    since: str | None = None,
    timeout: int = 45,
) -> dict:
    """Documented multi-platform search with reserve → execute → reconcile."""
    settings = get_settings()
    plats = normalize_platforms(platforms, disabled=settings["disabled_platforms"])
    if not plats:
        raise SocialCrawlError("No permitted SocialCrawl platforms selected", code="NO_PLATFORMS")
    if any(p in EXCLUDED_PLATFORMS for p in plats):
        raise SocialCrawlError("Hacker News is excluded from SocialCrawl research", code="HN_EXCLUDED")
    query = (query or "").strip()[:500]
    if not query:
        raise SocialCrawlError("query is required", code="NO_QUERY")

    reserved = estimate_multi_credits(plats)
    try:
        assert_budget(reserved, purpose=purpose)
    except SocialCrawlError as exc:
        _note_failure(exc)
        raise
    idem = fingerprint(query, plats, purpose, bucket=reuse_bucket())
    local_id = _reserve(
        purpose, "/search/multi", query, plats, reserved,
        channel_id=channel_id, run_id=run_id, idempotency_key=idem,
        daily_budget=settings["daily_budget"],
    )
    # Reuse completed identical request without a second charge.
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, credits_used, response_summary, remote_request_id, "
                "created_at FROM socialcrawl_requests WHERE id=%s",
                (local_id,),
            )
            row = cur.fetchone()
    if row and row[0] == "ok" and isinstance(row[2], dict) and row[2].get("items") is not None:
        from . import connectors

        connectors._status("socialcrawl", True,
                           f"{len(row[2].get('items') or [])} item(s), reused (no credits)")
        return {
            "local_request_id": local_id,
            "reused": True,
            "credits_used": int(row[1] or 0),
            "request_id": row[3],
            # The original retrieval time: reused evidence is never shown as fresh.
            "retrieved_at": row[4].isoformat() if row[4] else None,
            **row[2],
        }

    try:
        body = _request(
            "GET", "/search/multi",
            params={
                "query": query,
                "platforms": ",".join(plats),
                "since": since,
            },
            idempotency_key=idem,
            timeout=timeout,
        )
    except SocialCrawlError as exc:
        _finish(
            local_id, status="failed", credits_used=0, credits_remaining=None,
            remote_request_id=None, remote_run_id=None, http_status=exc.status,
            error=str(exc), summary={"error_code": exc.code, "details": exc.details},
        )
        _note_failure(exc)
        raise

    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    # When the provider omits usage, assume the reserved amount was charged:
    # an uncertain outcome must not silently bypass the daily budget.
    credits_used = int(
        body.get("credits_used") or data.get("credits_charged") or reserved or 0
    )
    summary = {
        "query": data.get("query") or query,
        "platforms": data.get("platforms") or plats,
        "sources": data.get("sources") or {},
        "items": _compact_items(data.get("items") or []),
        "total": data.get("total"),
        "duplicates_removed": data.get("duplicates_removed"),
        "search_status": data.get("search_status"),
        "credits_charged": data.get("credits_charged"),
    }
    _finish(
        local_id, status="ok" if body.get("success") else "failed",
        credits_used=credits_used,
        credits_remaining=body.get("credits_remaining"),
        remote_request_id=body.get("request_id"),
        remote_run_id=None,
        http_status=body.get("_http_status"),
        error=None if body.get("success") else "SocialCrawl reported success=false",
        summary=summary,
    )
    from . import connectors

    if body.get("success"):
        connectors._status("socialcrawl", True,
                           f"{len(summary['items'])} item(s), {credits_used} credit(s)")
    else:
        connectors._status("socialcrawl", False, "success=false", kind="provider_error",
                           reason="SocialCrawl answered but reported the search as failed.")
    return {
        "local_request_id": local_id,
        "reused": False,
        "credits_used": credits_used,
        "credits_remaining": body.get("credits_remaining"),
        "request_id": body.get("request_id"),
        "cached": bool(body.get("cached")),
        **summary,
    }


_TITLE_KEYS = ("title", "name", "caption", "headline", "text", "description", "content")
_COUNT_KEYS = ("views", "view_count", "viewCount", "play_count", "plays",
               "likes", "like_count", "score", "upvotes")


def _first_text(*sources: dict, keys=_TITLE_KEYS) -> str:
    for source in sources:
        for key in keys:
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return " ".join(value.split())
    return ""


def _engagement(post: dict, item: dict) -> dict:
    """View/like counts wherever the platform puts them. Absent stays absent:
    a missing count is never reported as zero."""
    out: dict = {}
    for source in (post, post.get("metrics") or {}, post.get("stats") or {},
                   post.get("statistics") or {}, item.get("metrics") or {}):
        if not isinstance(source, dict):
            continue
        for key in _COUNT_KEYS:
            value = source.get(key)
            if isinstance(value, str) and value.isdigit():
                value = int(value)
            if isinstance(value, (int, float)) and key not in out:
                out[key] = int(value)
    views = next((out[k] for k in ("views", "view_count", "viewCount", "play_count", "plays")
                  if k in out), None)
    return {"views": views, "likes": out.get("likes", out.get("like_count")),
            "score": out.get("score", out.get("upvotes"))}


def _compact_items(items: list) -> list[dict]:
    out = []
    for item in items[:80]:
        if not isinstance(item, dict):
            continue
        platform = item.get("platform")
        post = item.get("post") if isinstance(item.get("post"), dict) else {}
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        url = post.get("url") or author.get("url") or item.get("url")
        # A YouTube item stored with an empty title became evidence whose only
        # words were its URL. Try every field a platform uses for its headline.
        title = _first_text(post, item) or author.get("name") or ""
        out.append({
            "platform": platform,
            "url": url,
            "id": post.get("id") or author.get("id") or author.get("username"),
            "title": title[:400],
            "author": author.get("name") or author.get("username") or None,
            "published_at": post.get("published_at") or post.get("created_at")
            or item.get("published_at"),
            "snippet": _first_text(post, item, keys=("text", "description", "caption",
                                                      "content"))[:500],
            **_engagement(post, item),
        })
    return out


def items_to_records(result: dict) -> list[dict]:
    """Normalize SocialCrawl multi items into connector `_record` shape."""
    from . import connectors

    records = []
    for item in result.get("items") or []:
        url = (item.get("url") or "").strip()
        if not url:
            continue
        platform = item.get("platform") or "socialcrawl"
        records.append(connectors._record(
            "socialcrawl",
            f"search.multi.{platform}",
            url,
            item.get("title") or url,
            external_id=str(item.get("id") or "") or None,
            summary=item.get("snippet"),
            published_at=item.get("published_at"),
        ))
        # Extra provenance for store_evidence callers that forward unknown keys.
        records[-1]["socialcrawl_request_id"] = result.get("request_id")
        records[-1]["socialcrawl_credits_used"] = result.get("credits_used")
        records[-1]["original_platform"] = platform
        # Real engagement only: a count the platform did not report stays None.
        records[-1]["views"] = _count(item.get("views"))
        records[-1]["likes"] = _count(item.get("likes"))
        records[-1]["author"] = item.get("author")
        if result.get("reused"):
            records[-1]["reused"] = True
            if result.get("retrieved_at"):
                records[-1]["retrieved_at"] = result["retrieved_at"]
    return records


def _count(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def usage_summary(*, limit: int = 30) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT credits_used, requests FROM socialcrawl_daily WHERE day = CURRENT_DATE"
            )
            today = cur.fetchone() or (0, 0)
            cur.execute(
                "SELECT channel_id::text, COALESCE(SUM(credits_used),0)::int, COUNT(*)::int "
                "FROM socialcrawl_requests WHERE status='ok' AND created_at > now() - interval '30 days' "
                "AND channel_id IS NOT NULL GROUP BY channel_id ORDER BY 2 DESC LIMIT 20"
            )
            by_channel = [
                {"channel_id": r[0], "credits_used": r[1], "requests": r[2]}
                for r in cur.fetchall()
            ]
            cur.execute(
                "SELECT id::text, created_at, purpose, endpoint, query, platforms, status, "
                "credits_reserved, credits_used, credits_remaining, remote_request_id, error, "
                "research_run_id::text "
                "FROM socialcrawl_requests ORDER BY created_at DESC LIMIT %s",
                (limit,),
            )
            history = []
            for r in cur.fetchall():
                history.append({
                    "id": r[0],
                    "created_at": r[1].isoformat() if r[1] else None,
                    "purpose": r[2],
                    "endpoint": r[3],
                    "query": r[4],
                    "platforms": r[5] or [],
                    "status": r[6],
                    "credits_reserved": r[7],
                    "credits_used": r[8],
                    "credits_remaining": r[9],
                    "remote_request_id": r[10],
                    "error": r[11],
                    "research_run_id": r[12],
                })
    settings = get_settings()
    return {
        "settings": settings,
        "today": {"credits_used": int(today[0]), "requests": int(today[1])},
        "by_channel": by_channel,
        "history": history,
        "configured": configured(),
    }


# --- admin routes ----------------------------------------------------------

@router.get("/admin/socialcrawl")
def admin_overview():
    out = usage_summary()
    balance = None
    balance_error = None
    if configured():
        try:
            balance = credits_balance()
        except SocialCrawlError as exc:
            balance_error = str(exc)
    out["balance"] = balance
    out["balance_error"] = balance_error
    return out


@router.patch("/admin/socialcrawl")
def admin_patch(request: Request, payload: dict):
    user = current_user(request)
    settings = update_settings(payload or {})
    audit(user["id"], "socialcrawl.settings", "integration", "socialcrawl",
          {"enabled": settings["enabled"], "daily_budget": settings["daily_budget"],
           "per_run_budget": settings["per_run_budget"]})
    return settings


@router.post("/admin/socialcrawl/test")
def admin_test(request: Request, payload: dict | None = None):
    """Connection test (0 credits) or bounded live multi search."""
    user = current_user(request)
    payload = payload or {}
    mode = payload.get("mode") or "connection"
    if not configured():
        raise HTTPException(422, "Save a SocialCrawl API key first")
    if mode == "connection":
        try:
            bal = credits_balance()
        except SocialCrawlError as exc:
            raise HTTPException(502, str(exc)) from exc
        audit(user["id"], "socialcrawl.test", "integration", "socialcrawl",
              {"mode": "connection", "balance": bal.get("balance")})
        return {"ok": True, "mode": "connection", "credits_used": 0, "balance": bal}

    # Live test: max live_test_budget credits, default youtube+reddit only.
    settings = get_settings()
    query = str(payload.get("query") or "DaVinci Resolve tutorial").strip()[:200]
    platforms = normalize_platforms(
        payload.get("platforms") or ["youtube", "reddit"],
        disabled=settings["disabled_platforms"],
    )[:3]
    reserved = estimate_multi_credits(platforms)
    if reserved > int(settings["live_test_budget"]):
        platforms = platforms[: max(1, int(settings["live_test_budget"]))]
    try:
        # live_test is allowed while the provider is disabled so admins can verify
        # without opening research to every channel run.
        result = search_multi(query, platforms, purpose="live_test")
    except SocialCrawlError as exc:
        raise HTTPException(402 if exc.code == "INSUFFICIENT_CREDITS" else 502, str(exc)) from exc
    audit(user["id"], "socialcrawl.test", "integration", "socialcrawl",
          {"mode": "live", "credits_used": result.get("credits_used"),
           "platforms": result.get("platforms")})
    return {
        "ok": True,
        "mode": "live",
        "credits_used": result.get("credits_used"),
        "credits_remaining": result.get("credits_remaining"),
        "platforms": result.get("platforms"),
        "total": result.get("total"),
        "request_id": result.get("request_id"),
        "sources": result.get("sources"),
        "sample": (result.get("items") or [])[:5],
    }
