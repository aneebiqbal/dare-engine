"""Launch list and anonymous click counts for the public landing page.

Two public, unauthenticated endpoints and one admin read:

* ``POST /launch/signups``  stores an email address and the time. Nothing else
  about the visitor is stored or logged. New and duplicate addresses get the
  same body, so the endpoint does not reveal who is on the list.
* ``POST /launch/events``   bumps one aggregate counter per (day, event name).
  Names outside the allow-list are ignored. No identifier is stored.
* ``GET /admin/launch/summary``  counts only, for the platform admin.

Both public routes have their own per-address limits on top of the global
middleware, a body-size ceiling, and (for signups) a daily cap and a kill
switch (``LAUNCH_SIGNUP_ENABLED``).
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import db
from .config import settings
from .ratelimit import SlidingWindow, client_ip
from .users import require_admin

router = APIRouter()

MAX_BODY_BYTES = 2048
MAX_EMAIL_CHARS = 254
MAX_LOCAL_CHARS = 64
# New rows per rolling 24 hours, across all visitors. Abuse protection: a
# flood stops being stored instead of filling the table.
DAILY_SIGNUP_CAP = 2000

SIGNUP_LIMIT = SlidingWindow(limit=5, window_seconds=600)
EVENT_LIMIT = SlidingWindow(limit=60, window_seconds=60)

_LOCAL = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*$")
_LABEL = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_TLD = re.compile(r"^[A-Za-z]{2,63}$")
_SOURCE = re.compile(r"^[a-z0-9_-]{1,32}$")

# Every `data-track` name the landing page emits. Anything else is dropped.
EVENT_NAMES = frozenset({
    "nav_github", "nav_get", "menu_get", "menu_github",
    # The nav's app links (data-track on <a href={LINKS.app}>): a click on the
    # product link from the bar and from the mobile menu.
    "nav_use", "menu_use",
    "hero_get", "hero_download", "hero_watch", "hero_github",
    "demo_get", "demo_start", "demo_github",
    "finale_get", "finale_star",
    "signup_ok",
    "get_source", "get_download", "get_app",
    "launch_github", "launch_community", "launch_contact", "launch_share", "launch_brand", "launch_film",
    "oss_repo", "oss_star", "oss_contribute", "oss_issue", "oss_docs", "oss_community",
    "mission_contact", "footer_github", "film_get", "film_github",
    "faq_ask", "get_quickstart", "get_signin", "get_copy_commands", "share_copy", "share_native",
    "strip_get", "demo_run", "demo_copy",
    # Names the page builds from a fixed key (`persona_${key}` and so on). Listed
    # in full: an open prefix would let a caller mint unlimited counter rows.
    "persona_tech", "persona_gamer", "persona_film", "persona_edu", "persona_life", "persona_story",
    "demo_view_idea", "demo_view_why", "demo_view_refs", "demo_view_script", "demo_view_plan",
    "share_x", "share_reddit", "share_linkedin", "share_hn",
    "get_download_mac-arm64", "get_download_mac-x86_64",
})


def normalize_email(raw: object) -> tuple[str, str] | None:
    """(address as given, normalised key), or None when it is not a plausible address.

    Deliberately conservative: an address a mail server would accept but that
    looks malformed is refused rather than stored.
    """
    if not isinstance(raw, str):
        return None
    email = raw.strip()
    if not email or len(email) > MAX_EMAIL_CHARS:
        return None
    if any(ch.isspace() or ord(ch) < 33 or ord(ch) == 127 for ch in email):
        return None
    if email.count("@") != 1:
        return None
    local, domain = email.split("@")
    if not local or len(local) > MAX_LOCAL_CHARS or not _LOCAL.match(local):
        return None
    labels = domain.split(".")
    if len(labels) < 2 or len(domain) > 253:
        return None
    if not all(_LABEL.match(label) for label in labels) or not _TLD.match(labels[-1]):
        return None
    return email, email.lower()


def clean_source(raw: object) -> str:
    return raw if isinstance(raw, str) and _SOURCE.match(raw) else "landing"


async def _json_body(request: Request) -> dict:
    """The request body as a JSON object, refusing anything oversized or malformed."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="request too large")
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="request too large")
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail="invalid request")
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="invalid request")
    return data


_RECENT_SQL = "SELECT count(*) FROM launch_signups WHERE created_at > now() - interval '1 day'"
_INSERT_SQL = (
    "INSERT INTO launch_signups (email, email_norm, source) VALUES (%s, %s, %s) "
    "ON CONFLICT (email_norm) DO NOTHING RETURNING id"
)
_BUMP_SQL = (
    "INSERT INTO launch_event_counts (day, name, count) VALUES (CURRENT_DATE, %s, 1) "
    "ON CONFLICT (day, name) DO UPDATE SET count = launch_event_counts.count + 1"
)


def recent_signups() -> int:
    rows = db.read(_RECENT_SQL)
    return int(rows[0][0]) if rows else 0


def store_signup(email: str, email_norm: str, source: str) -> bool:
    """Insert once. True when a row was created, False when the address was already there."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_INSERT_SQL, (email, email_norm, source))
            created = cur.fetchone() is not None
        conn.commit()
    return created


def bump_event(name: str) -> None:
    db.write_one(_BUMP_SQL, (name,))


@router.post("/launch/signups")
async def signup(request: Request):
    if not settings.launch_signup_enabled:
        raise HTTPException(status_code=503, detail="launch list is not open")
    if not SIGNUP_LIMIT.allow(client_ip(request)):
        raise HTTPException(status_code=429, detail="too many requests; try again later")
    data = await _json_body(request)
    ok = JSONResponse(status_code=200, content={"status": "ok"})
    # Honeypot: a field people never see. A filled one gets the normal answer
    # and nothing is stored.
    if str(data.get("website") or "").strip():
        return ok
    parsed = normalize_email(data.get("email"))
    if parsed is None:
        raise HTTPException(status_code=422, detail="invalid email")
    email, email_norm = parsed
    source = clean_source(data.get("source"))
    if await run_in_threadpool(recent_signups) >= DAILY_SIGNUP_CAP:
        raise HTTPException(status_code=503, detail="launch list is temporarily closed")
    created = await run_in_threadpool(store_signup, email, email_norm, source)
    # Same body either way; only the status code differs (201 created, 200 already there).
    return JSONResponse(status_code=201 if created else 200, content={"status": "ok"})


@router.post("/launch/events", status_code=204)
async def event(request: Request):
    """Always 204: analytics never produce an error a visitor could see."""
    done = Response(status_code=204)
    if not EVENT_LIMIT.allow(client_ip(request)):
        return done
    try:
        data = await _json_body(request)
    except HTTPException:
        return done
    name = data.get("name")
    if isinstance(name, str) and name in EVENT_NAMES:
        try:
            await run_in_threadpool(bump_event, name)
        except Exception:  # noqa: BLE001 - a counter must never fail the page
            pass
    return done


_TOTAL_SQL = "SELECT count(*) FROM launch_signups"
_PER_DAY_SQL = (
    "SELECT (created_at AT TIME ZONE 'UTC')::date AS day, count(*) FROM launch_signups "
    "WHERE created_at > now() - interval '30 days' GROUP BY 1 ORDER BY 1 DESC"
)
_EVENTS_SQL = "SELECT name, count FROM launch_event_counts WHERE day = CURRENT_DATE ORDER BY name"


@router.get("/admin/launch/summary")
def summary(request: Request):
    """Counts only. Addresses are never returned by the API."""
    require_admin(request)
    total = db.read(_TOTAL_SQL)
    return {
        "signups_total": int(total[0][0]) if total else 0,
        "signups_per_day": [{"day": str(r[0]), "count": int(r[1])} for r in db.read(_PER_DAY_SQL)],
        "events_today": {r[0]: int(r[1]) for r in db.read(_EVENTS_SQL)},
        "signup_enabled": bool(settings.launch_signup_enabled),
        "daily_cap": DAILY_SIGNUP_CAP,
    }
