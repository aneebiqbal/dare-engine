"""Independent research connectors with provenance and an SSRF guard.

Every connector returns the same normalized record:

    provider, method, source_url, external_id, title, summary,
    published_at (ISO-8601 or None), fingerprint

A missing publication time stays ``None`` — it is never guessed. Destinations
are validated before a socket is opened: http(s) only, no embedded credentials,
and no address that resolves to a private, loopback, link-local, reserved or
multicast range. Custom feeds go through the same check.
"""
from __future__ import annotations

import base64
import contextlib
import datetime
import email.utils
import hashlib
import html
import http.client
import io
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .keys import resolve

import queue
import time
import threading
from concurrent.futures import ThreadPoolExecutor

USER_AGENT = "clipdesk-research/0.2"
MAX_BYTES = 2_000_000
DEFAULT_TIMEOUT = 10
GDELT_MIN_INTERVAL = 5.5  # GDELT asks for at most one request every 5 seconds

# Last observed outcome per provider, for honest health reporting. Never a
# fabricated success: an unreachable provider stays `unreachable`.
LAST_STATUS: dict[str, dict] = {}
_last_gdelt_call = 0.0


def _status(provider: str, ok: bool, detail: str, *, http_status: int | None = None,
            kind: str | None = None, reason: str | None = None) -> None:
    """Record what a provider just did. ``detail`` keeps its short machine form
    ("http 429", "5 items"); ``kind`` and ``reason`` are the classified outcome
    and the plain sentence an admin reads. The entry is also persisted (shared
    with the API and the research worker), throttled to state changes."""
    entry = {
        "ok": ok,
        "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "detail": detail[:300],
        "http_status": http_status,
        "kind": kind or ("ok" if ok else "error"),
        "reason": (reason or detail)[:300],
    }
    LAST_STATUS[provider] = entry
    # The run (or scan) that made this call sees its OWN outcome: concurrent
    # runs no longer read each other's status (QA D9).
    sink = getattr(_ctx, "sink", None)
    if sink is not None:
        sink[provider] = entry
    _persist_status(provider, entry)


# --- per-call context: provider, run deadline and a run-scoped status sink -------
# A research run (or a topic scan) sets this around each provider call. The
# HTTP layer reads it to pick the provider's own connect/read timeouts and to
# never outlive the caller's deadline; `_status` also records into ``sink`` so
# the caller classifies an empty answer from its own requests only.

_ctx = threading.local()

# (connect, read) seconds per provider. A TLS handshake counts as "connect":
# GDELT's handshake hanging for the whole read timeout was the slow failure.
PROVIDER_TIMEOUTS: dict[str, tuple[float, float]] = {
    "gdelt": (4.0, 8.0), "rss": (4.0, 8.0), "references": (4.0, 8.0),
    "github_issues": (4.0, 8.0), "github_releases": (4.0, 8.0),
    "changelog": (4.0, 8.0), "youtube": (4.0, 10.0), "reddit": (4.0, 10.0),
    "brave": (4.0, 10.0), "quora": (4.0, 10.0),
    "stackexchange": (4.0, 8.0),
}
DEFAULT_CONNECT_TIMEOUT = 5.0
# Free, idempotent GETs may be retried once on a connect failure or a 502-504,
# only while the deadline allows. Rate-limited and paid providers never are.
RETRY_PROVIDERS = frozenset({"rss", "references", "github_releases", "changelog"})
MAX_RETRIES = 1
_RETRY_STATUSES = (502, 503, 504)


class DeadlineExceeded(TimeoutError):
    """The caller's deadline passed before (or while) a provider was asked."""


@contextlib.contextmanager
def call_scope(provider: str | None = None, *, deadline: float | None = None,
               sink: dict | None = None):
    """Run provider calls under a provider name, a monotonic ``deadline`` (the
    earlier of this and any outer deadline wins) and a status ``sink``."""
    prev = (getattr(_ctx, "provider", None), getattr(_ctx, "deadline", None),
            getattr(_ctx, "sink", None))
    _ctx.provider = provider or prev[0]
    if deadline is not None and prev[1] is not None:
        _ctx.deadline = min(deadline, prev[1])
    else:
        _ctx.deadline = deadline if deadline is not None else prev[1]
    _ctx.sink = sink if sink is not None else prev[2]
    try:
        yield
    finally:
        _ctx.provider, _ctx.deadline, _ctx.sink = prev


def remaining_time() -> float | None:
    """Seconds left before the current call scope's deadline, or None."""
    deadline = getattr(_ctx, "deadline", None)
    return None if deadline is None else deadline - time.monotonic()


def _timeouts(provider: str | None, requested: float) -> tuple[float, float]:
    """(connect, read) for one attempt, clamped to the caller's deadline."""
    connect, read = PROVIDER_TIMEOUTS.get(provider or "", (DEFAULT_CONNECT_TIMEOUT, requested))
    read = min(read, requested)
    connect = min(connect, read)
    left = remaining_time()
    if left is not None:
        if left < 0.5:
            raise DeadlineExceeded(
                f"the run's deadline was reached before {provider or 'the provider'} was asked")
        read, connect = min(read, left), min(connect, left)
    return max(0.5, connect), max(0.5, read)


# --- cross-run circuit: a provider that is down is skipped instantly ------------
# One TLS handshake timeout from GDELT used to cost every run (and every
# trending click) its full timeout again. After a network failure the provider
# is not asked by any run in any process until the circuit's reset time; the
# run's coverage says "unavailable: <reason>, resets <time>".

_CIRCUIT_PREFIX = "provider_circuit:"
CIRCUIT_SECONDS = {"gdelt": 600.0}
DEFAULT_CIRCUIT_SECONDS = 300.0
# Network failures in a row (across runs) before the circuit opens.
CIRCUIT_THRESHOLD = {"gdelt": 1}
DEFAULT_CIRCUIT_THRESHOLD = 2
_circuits: dict[str, dict] = {}
_circuit_strikes: dict[str, int] = {}
_circuit_lock = threading.Lock()


def note_provider_failure(provider: str, detail: str, *, kind: str = "error") -> None:
    """Record a provider failure a caller caught itself.

    A discovery family or an enrichment batch swallows an exception so one bad
    query cannot sink a run; without this the run's own status sink and the
    cross-run circuit would never hear about it and the next run would repeat
    the same failing call.
    """
    _status(provider, False, detail[:300], kind=kind)


def note_network_failure(provider: str, reason: str,
                         now: datetime.datetime | None = None) -> dict | None:
    """Count a network-level failure; open the provider's circuit at the
    threshold. Returns the open circuit, if it opened."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    with _circuit_lock:
        strikes = _circuit_strikes.get(provider, 0) + 1
        _circuit_strikes[provider] = strikes
        if strikes < CIRCUIT_THRESHOLD.get(provider, DEFAULT_CIRCUIT_THRESHOLD):
            return None
        seconds = CIRCUIT_SECONDS.get(provider, DEFAULT_CIRCUIT_SECONDS)
        entry = {
            "provider": provider, "kind": "network",
            "reason": " ".join(str(reason).split())[:200],
            "opened_at": now.isoformat(),
            "until": (now + datetime.timedelta(seconds=seconds)).isoformat(),
        }
        _circuits[provider] = entry
    _upsert_setting(_CIRCUIT_PREFIX + provider, entry)
    _read_cache.pop("value", None)
    return entry


def note_provider_ok(provider: str) -> None:
    """A provider answered: close its circuit and reset its strikes."""
    with _circuit_lock:
        _circuit_strikes.pop(provider, None)
        was_open = _circuits.pop(provider, None)
    if was_open is not None:
        _upsert_setting(_CIRCUIT_PREFIX + provider, {"provider": provider, "closed": True})
        _read_cache.pop("value", None)


def _open_circuit(provider: str, now: datetime.datetime) -> dict | None:
    candidates = [_circuits.get(provider),
                  (persisted_state().get("circuits") or {}).get(provider)]
    for entry in candidates:
        if not entry or entry.get("closed"):
            continue
        until = _parse_time(entry.get("until"))
        if until and until > now:
            return entry
    return None


RATE_LIMIT_BACKOFF_SECONDS = 600.0
# Separate publishers or keyless feeds: one 429 is not the whole source.
_NO_BACKOFF = frozenset({"rss", "references", "changelog", "github_releases"})


def _fmt_reset(when: datetime.datetime | None) -> str:
    return when.strftime("%Y-%m-%d %H:%M UTC") if when else "unknown"


def unavailable(provider: str, now: datetime.datetime | None = None) -> dict | None:
    """Why ``provider`` must not be asked right now, or None.

    ``{"provider", "kind", "reason", "resets_at", "detail"}`` where ``detail``
    is the coverage line "unavailable: <reason>, resets <time>". Checks the
    cross-run circuit, the YouTube quota block and the in-process GDELT and
    GitHub cooldowns. Never makes a network call."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    kind, reason, resets = None, None, None
    circuit = _open_circuit(provider, now)
    if circuit:
        kind, reason = "network", circuit.get("reason") or "unreachable"
        resets = _parse_time(circuit.get("until"))
    elif provider == "youtube":
        try:
            block = youtube_block()
        except Exception:  # noqa: BLE001 - quota state is advisory
            block = None
        if block:
            kind = "quota_exhausted"
            reason = "daily quota used up"
            resets = _parse_time(block.get("until"))
    elif provider == "gdelt" and time.monotonic() < _gdelt_blocked_until:
        kind, reason = "rate_limited", "rate limited (one request every 5 seconds)"
        resets = now + datetime.timedelta(seconds=_gdelt_blocked_until - time.monotonic())
    elif provider == "github_issues" and time.monotonic() < _github_blocked_until:
        kind, reason = "rate_limited", "search rate limit (10 a minute)"
        resets = now + datetime.timedelta(seconds=_github_blocked_until - time.monotonic())
    elif provider == "stackexchange" and time.monotonic() < _stackexchange_blocked_until:
        kind, reason = "rate_limited", "request limit cooling down (backoff)"
        resets = now + datetime.timedelta(
            seconds=_stackexchange_blocked_until - time.monotonic())
    if not kind and provider not in _NO_BACKOFF:
        # A provider that answered "rate limited" moments ago (any process) is
        # not asked again until the backoff passes: repeating it only extends
        # the block and spends a request.
        seen = last_status(provider) or {}
        checked = _parse_time(seen.get("checked_at"))
        if seen.get("ok") is False and seen.get("kind") == "rate_limited" and checked:
            until = checked + datetime.timedelta(seconds=RATE_LIMIT_BACKOFF_SECONDS)
            if until > now:
                kind, reason, resets = "rate_limited", (seen.get("reason") or "rate limited"), until
    if not kind:
        return None
    return {"provider": provider, "kind": kind, "reason": reason,
            "resets_at": resets.isoformat() if resets else None,
            "detail": f"unavailable: {reason}, resets {_fmt_reset(resets)}"}


# --- shared, persisted provider state ------------------------------------------
# The research worker and the API are separate processes: what one saw (a
# YouTube quota refusal, a rejected key) must be visible to the other and must
# survive a restart. State lives in `global_settings` (key/value text), written
# by one background writer so a research lane never waits on the database, and
# read with a short bound so a slow database never delays a run's planning.

_STATUS_PREFIX = "provider_status:"
YOUTUBE_BLOCK_KEY = "provider_block:youtube"
YOUTUBE_DAILY_UNITS = 10_000  # Google's default project quota (units/day)
_PERSIST_EVERY = 300.0        # an unchanged state is re-persisted at most this often
_READ_BOUND = 0.8             # seconds a status read may wait on the database
_READ_CACHE_SECONDS = 30.0
_DB_DOWN_SECONDS = 30.0

_persist_memo: dict[str, tuple] = {}
_persist_lock = threading.Lock()
_writes: "queue.Queue[tuple[str, tuple] | None]" = queue.Queue()
_writer_started = False
_writer_lock = threading.Lock()
_read_cache: dict = {}
_db_down_until = 0.0
# Tests flip this to run writes inline against a stub; production stays async.
BACKGROUND_SYNC = False


def _db_write(sql: str, params: tuple) -> None:
    from . import db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)


def _writer_loop() -> None:
    while True:
        item = _writes.get()
        if item is None:
            return
        try:
            _db_write(*item)
        except Exception:  # noqa: BLE001 - shared state is best effort
            pass


def background_write(sql: str, params: tuple) -> None:
    """Queue one statement for the background writer. Never blocks, never raises."""
    global _writer_started
    if BACKGROUND_SYNC:
        try:
            _db_write(sql, params)
        except Exception:  # noqa: BLE001
            pass
        return
    with _writer_lock:
        if not _writer_started:
            threading.Thread(target=_writer_loop, name="provider-state-writer",
                             daemon=True).start()
            _writer_started = True
    if _writes.qsize() < 500:
        _writes.put((sql, params))


def bounded_read(sql: str, params: tuple, *, timeout: float = _READ_BOUND):
    """Rows of one SELECT, or None when the database did not answer in time.

    After a miss the database is not asked again for ``_DB_DOWN_SECONDS``:
    planning and status pages stay fast when it is unreachable."""
    global _db_down_until
    if time.monotonic() < _db_down_until:
        return None

    def run():
        from . import db

        return db.read(sql, params)

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(run).result(timeout=timeout)
    except Exception:  # noqa: BLE001 - timeout, missing table, no database
        _db_down_until = time.monotonic() + _DB_DOWN_SECONDS
        return None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _upsert_setting(key: str, value: dict) -> None:
    background_write(
        "INSERT INTO global_settings (key, value) VALUES (%s, %s) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (key, json.dumps(value, default=str)),
    )


def _persist_status(provider: str, entry: dict) -> None:
    signature = (entry["ok"], entry.get("kind"), entry.get("http_status"))
    now = time.monotonic()
    with _persist_lock:
        last = _persist_memo.get(provider)
        if last and last[0] == signature and now - last[1] < _PERSIST_EVERY:
            return
        _persist_memo[provider] = (signature, now)
    _upsert_setting(_STATUS_PREFIX + provider, entry)
    _read_cache.pop("value", None)


def persisted_state() -> dict:
    """``{"status": {provider: entry}, "youtube_block": {...} | None}`` as
    stored by any process. Cached briefly; empty when the database is slow."""
    cached = _read_cache.get("value")
    if cached is not None and time.monotonic() - _read_cache.get("at", 0.0) < _READ_CACHE_SECONDS:
        return cached
    rows = bounded_read(
        "SELECT key, value FROM global_settings "
        "WHERE key LIKE 'provider_status:%%' OR key LIKE 'provider_circuit:%%' "
        "OR key = %s",
        (YOUTUBE_BLOCK_KEY,),
    )
    state: dict = {"status": {}, "youtube_block": None, "circuits": {}}
    for key, value in rows or []:
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            continue
        if key == YOUTUBE_BLOCK_KEY:
            state["youtube_block"] = parsed
        elif key.startswith(_STATUS_PREFIX):
            state["status"][key[len(_STATUS_PREFIX):]] = parsed
        elif key.startswith(_CIRCUIT_PREFIX):
            state["circuits"][key[len(_CIRCUIT_PREFIX):]] = parsed
    _read_cache["value"] = state
    _read_cache["at"] = time.monotonic()
    return state


def last_status(provider: str) -> dict | None:
    """The newest observed outcome for a provider, from this process or any
    other (research worker, API)."""
    local = LAST_STATUS.get(provider)
    shared = persisted_state()["status"].get(provider)
    if local and shared:
        return local if str(local.get("checked_at")) >= str(shared.get("checked_at")) else shared
    return local or shared


# --- HTTP outcome classification -----------------------------------------------

def _error_reasons(body: bytes | str | None) -> tuple[list[str], str]:
    """Google-style ``error.errors[].reason`` values and ``error.message``."""
    if not body:
        return [], ""
    try:
        data = json.loads(body if isinstance(body, str) else body.decode("utf-8", "replace"))
    except (ValueError, AttributeError):
        return [], ""
    err = data.get("error") if isinstance(data, dict) else None
    if not isinstance(err, dict):
        return [], ""
    reasons = [str(e.get("reason")) for e in err.get("errors") or []
               if isinstance(e, dict) and e.get("reason")]
    for detail in err.get("details") or []:
        if isinstance(detail, dict) and detail.get("reason"):
            reasons.append(str(detail["reason"]))
    return reasons, str(err.get("message") or "")


_YT_QUOTA = {"quotaExceeded", "dailyLimitExceeded", "RATE_LIMIT_EXCEEDED_DAILY"}
_YT_RATE = {"rateLimitExceeded", "userRateLimitExceeded"}
_YT_KEY = {"keyInvalid", "API_KEY_INVALID", "keyExpired", "API_KEY_EXPIRED"}
_YT_ACCESS = {"accessNotConfigured", "SERVICE_DISABLED", "ipRefererBlocked",
              "API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED",
              "forbidden", "API_KEY_SERVICE_BLOCKED"}

LABELS = {
    "youtube": "YouTube", "tavily": "Tavily", "exa": "Exa", "firecrawl": "Firecrawl",
    "socialcrawl": "SocialCrawl", "brave": "Brave Search", "reddit": "Reddit",
    "gdelt": "GDELT", "rss": "RSS feeds", "github_issues": "GitHub issues",
    "github_releases": "GitHub releases", "stackexchange": "Stack Exchange",
    "youtube_comments": "YouTube comments",
}


def classify_http(provider: str, code: int, body: bytes | str | None = None) -> tuple[str, str]:
    """(kind, plain reason) for an HTTP error from a provider.

    kind: quota_exhausted | credits_exhausted | key_rejected | rate_limited |
    provider_error | error. The reason is one sentence an admin can act on."""
    name = LABELS.get(provider, provider)
    if provider == "youtube":
        reasons, message = _error_reasons(body)
        found = set(reasons)
        if found & _YT_QUOTA or (code == 429 and not found & _YT_RATE):
            return ("quota_exhausted",
                    "YouTube's daily quota (10,000 units) is used up; it resets at "
                    "midnight Pacific time. Research uses other sources until then.")
        if found & _YT_RATE:
            return "rate_limited", "YouTube is rate limiting requests; try again in a few minutes."
        if found & _YT_KEY or (code == 400 and "api key" in message.lower()):
            return "key_rejected", "YouTube rejected the API key: check it was copied in full."
        if found & _YT_ACCESS:
            return ("key_rejected",
                    "YouTube refused the key: enable YouTube Data API v3 for its Google "
                    "Cloud project and check the key's API/IP restrictions.")
        if code in (401, 403):
            return "key_rejected", f"YouTube refused the request (HTTP {code})."
    if code in (402, 432, 433):
        return ("credits_exhausted",
                f"{name} plan or credit limit is reached (HTTP {code}); add credits or "
                "wait for the plan to renew.")
    if code in (401, 403):
        return "key_rejected", f"{name} rejected the API key (HTTP {code})."
    if code == 429:
        return "rate_limited", f"{name} is rate limiting requests (HTTP 429); try again later."
    if code >= 500:
        return "provider_error", f"{name} had a server error (HTTP {code})."
    return "error", f"{name} answered HTTP {code}."


def _http_body(exc: BaseException) -> bytes:
    fp = getattr(exc, "fp", None)
    if fp is None:
        return b""
    try:
        body = fp.read(4000)
        if hasattr(fp, "seek"):
            fp.seek(0)  # callers (GDELT) may still read the notice
        return body or b""
    except Exception:  # noqa: BLE001
        return b""


# --- YouTube quota: skip the provider for the rest of its quota day -------------

def _pacific_offset(now_utc: datetime.datetime) -> datetime.timedelta:
    """UTC offset of US Pacific time (DST: 2nd Sunday March to 1st Sunday Nov)."""
    try:
        from zoneinfo import ZoneInfo

        return now_utc.astimezone(ZoneInfo("America/Los_Angeles")).utcoffset()
    except Exception:  # noqa: BLE001 - no tz database: the published rule
        year = now_utc.year

        def nth_sunday(month: int, n: int) -> datetime.datetime:
            first = datetime.datetime(year, month, 1, tzinfo=datetime.timezone.utc)
            offset = (6 - first.weekday()) % 7
            return first + datetime.timedelta(days=offset + 7 * (n - 1))

        start = nth_sunday(3, 2) + datetime.timedelta(hours=10)   # 02:00 PST
        end = nth_sunday(11, 1) + datetime.timedelta(hours=9)     # 02:00 PDT
        return datetime.timedelta(hours=-7 if start <= now_utc < end else -8)


def pacific_today(now: datetime.datetime | None = None) -> datetime.date:
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return (now + _pacific_offset(now)).date()


def next_pacific_midnight(now: datetime.datetime | None = None) -> datetime.datetime:
    """The next YouTube quota reset, as a UTC datetime."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    day = pacific_today(now) + datetime.timedelta(days=1)
    guess = datetime.datetime(day.year, day.month, day.day, tzinfo=datetime.timezone.utc)
    return guess - _pacific_offset(guess + datetime.timedelta(hours=8))


def _key_fp(key: str | None) -> str:
    return hashlib.sha256((key or "").encode()).hexdigest()[:12] if key else ""


_youtube_block_mem: dict[str, dict] = {}


def mark_youtube_quota_exhausted(http_status: int | None, reason: str,
                                 key: str | None = None,
                                 now: datetime.datetime | None = None) -> dict:
    """Remember, for every process, that YouTube's quota is used up for this
    key until the next midnight Pacific. Never stores the key itself."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if key is None:
        try:
            key = resolve("youtube")
        except Exception:  # noqa: BLE001
            key = ""
    block = {
        "pacific_day": pacific_today(now).isoformat(),
        "until": next_pacific_midnight(now).isoformat(),
        "detected_at": now.isoformat(),
        "http_status": http_status,
        "reason": reason[:300],
        "key_fp": _key_fp(key),
    }
    _youtube_block_mem[block["key_fp"]] = block
    _upsert_setting(YOUTUBE_BLOCK_KEY, block)
    _read_cache.pop("value", None)
    return block


def youtube_block(key: str | None = None,
                  now: datetime.datetime | None = None) -> dict | None:
    """The active quota block for this key, or None. A block ends at midnight
    Pacific and does not apply after the key is replaced."""
    today = pacific_today(now).isoformat()
    candidates = [b for b in (*_youtube_block_mem.values(),
                              persisted_state().get("youtube_block"))
                  if b and b.get("pacific_day") == today]
    if not candidates:
        return None  # the common case: no key lookup needed
    if key is None:
        key = resolve("youtube")
    if not key:
        return None
    fp = _key_fp(key)
    return next((b for b in candidates if b.get("key_fp") == fp), None)


def youtube_available(key: str | None = None) -> bool:
    """True when YouTube search may be asked now: a key exists and its daily
    quota was not seen exhausted today. Research planning should use this
    instead of "a key exists" (see intelligence.source_plan)."""
    if key is None:
        key = resolve("youtube")
    return bool(key) and youtube_block(key) is None


def youtube_skip_reason(key: str | None = None) -> str | None:
    """Why YouTube is skipped right now (plain sentence), or None."""
    if key is None:
        key = resolve("youtube")
    if not key:
        return "no YouTube Data API key configured"
    block = youtube_block(key)
    if block:
        return ("YouTube's daily quota is used up (HTTP "
                f"{block.get('http_status') or '?'}); skipped until midnight Pacific "
                f"({str(block.get('until'))[:16].replace('T', ' ')} UTC). Discovery "
                "uses SocialCrawl, Tavily, Exa and RSS meanwhile.")
    return None


def record_youtube_units(units: int) -> None:
    """Ledger YouTube quota units spent outside a research run (trending)."""
    if units > 0:
        background_write(
            "INSERT INTO provider_usage (provider, day, requests, units) "
            "VALUES ('youtube', current_date, 1, %s) "
            "ON CONFLICT (provider, day) DO UPDATE SET "
            "requests = provider_usage.requests + 1, "
            "units = provider_usage.units + EXCLUDED.units",
            (int(units),),
        )


# --- freshness of stored evidence ------------------------------------------------

FRESHNESS_DAYS = 7
_FRESH_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("version number", re.compile(r"\b(?:v|version\s*)\d+(?:\.\d+)*\b|\b\d+\.\d+(?:\.\d+)+\b", re.I)),
    ("says new/latest", re.compile(
        r"\b(?:new|newest|latest|just (?:released|launched|announced)|now available|"
        r"recently|upcoming|this (?:week|month|year)|today|currently|announced|launch(?:es|ed)?)\b",
        re.I)),
    ("date", re.compile(
        r"\b(?:19|20)\d{2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b",
        re.I)),
)


def freshness_sensitive(text: str | None) -> list[str]:
    """Why a claim's truth may have changed since it was retrieved (version
    numbers, "new"/"latest", dates). Empty when it is not time-sensitive."""
    found = []
    for label, pattern in _FRESH_PATTERNS:
        if pattern.search(text or ""):
            found.append(label)
    return found


def _parse_time(value) -> datetime.datetime | None:
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


def needs_revalidation(text: str | None, retrieved_at,
                       now: datetime.datetime | None = None,
                       max_age_days: int = FRESHNESS_DAYS) -> dict:
    """``{"needs_revalidation", "age_days", "reasons"}`` for one claim or record.

    A freshness-sensitive claim resting on evidence retrieved more than
    ``max_age_days`` ago is flagged, never silently passed. Unknown retrieval
    time on a sensitive claim is flagged too."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    reasons = freshness_sensitive(text)
    when = _parse_time(retrieved_at)
    age = round((now - when).total_seconds() / 86400, 1) if when else None
    stale = bool(reasons) and (age is None or age > max_age_days)
    return {"needs_revalidation": stale, "age_days": age, "reasons": reasons if stale else []}


def annotate_freshness(records: list[dict], now: datetime.datetime | None = None,
                       reused: bool = False) -> list[dict]:
    """Add ``retrieved_at`` age and the revalidation flag to each record (in
    place). ``reused`` marks records served from storage instead of fetched
    now; their ``retrieved_at`` must be the ORIGINAL retrieval time."""
    for record in records:
        verdict = needs_revalidation(
            f"{record.get('title') or ''} {record.get('summary') or ''}",
            record.get("retrieved_at"), now)
        record["age_days"] = verdict["age_days"]
        record["needs_revalidation"] = verdict["needs_revalidation"]
        record["revalidation_reasons"] = verdict["reasons"]
        if reused:
            record["reused"] = True
    return records


# Providers channel research may plan. Hacker News was removed by an earlier
# owner decision and restored on 2026-12-07 (keyless Algolia search API); it is
# planned as an audience lane like Stack Exchange and GitHub issues.
ACTIVE_PROVIDERS = ("youtube", "gdelt", "rss", "hackernews")
DISABLED_PROVIDERS: tuple[str, ...] = ()


class UnsafeDestination(ValueError):
    """The URL must not be fetched (scheme, credentials or private range)."""


class ConnectFailed(UnsafeDestination):
    """TCP connect or TLS handshake to a validated public address failed.

    A network failure, not a policy block. It subclasses UnsafeDestination only
    so older ``except UnsafeDestination`` callers keep working."""


def health() -> list[dict]:
    """Live-ish provider status. Only reports what a connector actually saw."""
    providers = []
    for name in ACTIVE_PROVIDERS:
        seen = LAST_STATUS.get(name)
        providers.append({
            "provider": name,
            "configured": bool(resolve(name)) if name == "youtube" else True,
            "ok": seen["ok"] if seen else None,
            "checked_at": seen["checked_at"] if seen else None,
            "detail": seen["detail"] if seen else "not attempted yet",
        })
    return providers


# --- destination safety ---------------------------------------------------

def resolve_public(hostname: str) -> list[str]:
    """Resolve a hostname and refuse any address that is not globally routable."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise UnsafeDestination(f"unresolvable host: {hostname}") from exc
    addresses = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeDestination(
                f"refusing non-public address {ip} for {hostname}"
            )
        if str(ip) not in addresses:
            addresses.append(str(ip))
    if not addresses:
        raise UnsafeDestination(f"unresolvable host: {hostname}")
    return addresses


def validate_destination(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeDestination(f"not an http(s) URL: {url}")
    if parsed.username or parsed.password:
        raise UnsafeDestination("embedded credentials are not allowed")
    resolve_public(parsed.hostname)
    return url


def _pin_connect(parsed, timeout: float):
    """Connect to a validated public IP without re-resolving the hostname.

    The TLS handshake still uses the real hostname (SNI + certificate
    verification), so a rebinding answer cannot impersonate the site.
    """
    import ssl

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    last: Exception | None = None
    # At most two addresses: a host whose every address hangs must not cost
    # one full connect timeout per address.
    for ip in resolve_public(parsed.hostname)[:2]:
        sock = None
        try:
            sock = socket.create_connection((ip, port), timeout=timeout)
            if parsed.scheme == "https":
                context = ssl.create_default_context()
                sock = context.wrap_socket(sock, server_hostname=parsed.hostname)
            return sock
        except (OSError, ssl.SSLError) as exc:
            last = exc
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    raise ConnectFailed(
        f"could not connect to {parsed.hostname}: {last}"
    )


# Headers that must never leave the provider's own host: a redirect to another
# domain (or a compromised endpoint) must not carry a live credential with it.
_SENSITIVE_HEADERS = frozenset({
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "x-subscription-token", "x-api-key", "api-key", "x-auth-token",
})


def _raw_fetch(url: str, headers: dict, timeout: float,
               connect_timeout: float | None = None) -> bytes:
    """Fetch with destination pinning and bounded redirects. ``timeout`` is
    the read timeout; ``connect_timeout`` (default: the same) bounds the TCP
    connect and the TLS handshake."""
    current = url
    original_host = urllib.parse.urlparse(url).hostname
    for _ in range(6):
        validate_destination(current)
        parsed = urllib.parse.urlparse(current)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        sock = _pin_connect(parsed, connect_timeout or timeout)
        if connect_timeout and hasattr(sock, "settimeout"):
            sock.settimeout(timeout)
        connection = http.client.HTTPConnection(parsed.hostname, port, timeout=timeout)
        connection.sock = sock
        # Same-host redirects keep the credential; a cross-host hop gets only
        # the generic headers, so a provider can never leak its key onward.
        hop_headers = headers
        if parsed.hostname != original_host:
            hop_headers = {
                k: v for k, v in headers.items()
                if k.lower() not in _SENSITIVE_HEADERS
            }
        # HTTPConnection's default port is 80, so for an https URL on 443 it
        # would send "Host: name:443". Some servers (forum.shotcut.org)
        # redirect that to themselves until the hop limit. Send the Host a
        # browser sends: the bare name on the scheme's default port.
        default_port = 443 if parsed.scheme == "https" else 80
        hop_headers = {**hop_headers, "Host": parsed.hostname if port == default_port
                       else f"{parsed.hostname}:{port}"}
        connection.request("GET", path, headers=hop_headers)
        response = connection.getresponse()
        body = response.read(MAX_BYTES + 1)
        location = response.getheader("Location")
        status = response.status
        connection.close()
        if status in (301, 302, 303, 307, 308) and location:
            current = urllib.parse.urljoin(current, location)
            continue
        if len(body) > MAX_BYTES:
            raise ValueError("response too large")
        if status >= 400:
            # An error status is an error, never an empty answer. Before this,
            # a YouTube 429 (daily quota used up) or a 403 read as "0 items,
            # ok" and research silently found nothing. The body is kept on the
            # exception for callers that read provider notices (GDELT). The
            # URL is not included: it can carry a provider key.
            raise urllib.error.HTTPError(
                f"https://{parsed.hostname}{parsed.path}", status,
                response.reason or "error", response.headers, io.BytesIO(body[:4000]),
            )
        return body
    raise UnsafeDestination("too many redirects")


def _fetch(url: str, headers: dict | None = None, timeout: int | None = None) -> bytes:
    # `identity` keeps a server from hiding a decompression bomb behind gzip;
    # the byte cap is enforced on what we actually read.
    merged = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    merged.update(headers or {})
    wait = float(DEFAULT_TIMEOUT if timeout is None else timeout)
    provider = getattr(_ctx, "provider", None)
    attempts = 1 + (MAX_RETRIES if provider in RETRY_PROVIDERS else 0)
    for attempt in range(attempts):
        # Provider-specific connect/read timeouts, never past the run deadline.
        connect, read = _timeouts(provider, wait)
        try:
            return _raw_fetch(url, merged, read, connect_timeout=connect)
        except urllib.error.HTTPError as exc:
            if attempt + 1 >= attempts or exc.code not in _RETRY_STATUSES:
                raise
        except (ConnectFailed, ConnectionResetError):
            if attempt + 1 >= attempts:
                raise
        left = remaining_time()
        if left is not None and left < connect + 1.0:
            raise DeadlineExceeded("no time left to retry before the run's deadline")
        time.sleep(0.3)
    raise DeadlineExceeded("retries exhausted")  # pragma: no cover - loop always returns or raises


def _note_http(provider: str | None, exc: BaseException) -> str | None:
    """Record the HTTP status so a 401/403/429 is never reported as a network
    outage, with the classified reason. No secret is in the status line.

    A YouTube quota refusal also blocks YouTube for the rest of its quota day
    (shared by every process). Returns the classified kind."""
    code = getattr(exc, "code", None)
    if not (provider and code):
        return None
    code = int(code)
    kind, reason = classify_http(provider, code, _http_body(exc))
    detail = f"http {code}"
    if provider == "youtube" and kind == "quota_exhausted":
        mark_youtube_quota_exhausted(code, reason)
        if code != 429:
            # "HTTP 403" in capitals: the run's failure mapper reads lowercase
            # "http 403" as a rejected key, and this is a quota/rate limit.
            detail = f"daily quota used up (HTTP {code} quotaExceeded); rate limit until midnight Pacific"
    _status(provider, False, detail, http_status=code, kind=kind, reason=reason)
    return kind


def fetch_json(url: str, headers: dict | None = None,
               timeout: int | None = None,
               provider: str | None = None) -> dict | None:
    try:
        return json.loads(_fetch(url, headers, timeout))
    except urllib.error.HTTPError as exc:
        _note_http(provider, exc)
        return None
    except (urllib.error.URLError, ValueError, json.JSONDecodeError):
        return None


def fetch_text(url: str, headers: dict | None = None,
               timeout: int | None = None,
               provider: str | None = None) -> str | None:
    try:
        return _fetch(url, headers, timeout).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        _note_http(provider, exc)
        return None
    except urllib.error.URLError:
        return None


def _record(provider, method, url, title, external_id=None, summary=None,
            published_at=None) -> dict:
    return {
        "provider": provider,
        "method": method,
        "source_url": url.strip(),
        "external_id": external_id,
        "title": title.strip()[:400],
        "summary": (summary or "").strip()[:800] or None,
        "published_at": published_at,
        "fingerprint": hashlib.sha256(f"{provider}:{url.strip()}".encode()).hexdigest(),
        # When this copy of the source was fetched. Reused/cached records keep
        # the ORIGINAL time, so a stale fact is never shown as fresh.
        "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


# --- evidence fingerprints: one source, one row PER TOPIC (QA D8) ----------------
# ``evidence_items.fingerprint`` is UNIQUE across every account, and the older
# production code still inserts with ``ON CONFLICT (fingerprint)``. A record's
# own fingerprint (sha256 of provider:url) therefore can only be stored once in
# the whole database: a second account's topic reading the same feed stored
# nothing. New rows store ``<fingerprint>@<topic_id>``: unique per topic, so
# the existing global index stays valid for old and new code alike, and every
# reader maps it back with ``logical_fingerprint``.

def scoped_fingerprint(fingerprint: str, topic_id: str) -> str:
    return f"{logical_fingerprint(fingerprint)}@{topic_id}"


def logical_fingerprint(value) -> str:
    """The source's own fingerprint, whether stored scoped or (legacy) bare."""
    return str(value or "").split("@", 1)[0]


def dedupe(records: list[dict]) -> tuple[list[dict], int]:
    """Drop repeat fingerprints, keeping the first occurrence.

    A record with no usable fingerprint cannot be stored or de-duplicated, so it
    is dropped rather than allowed to crash retrieval (a malformed provider
    reply must degrade, not fail the run).
    """
    seen = set()
    out = []
    dropped = 0
    for record in records:
        fp = record.get("fingerprint")
        if not isinstance(fp, str) or not fp:
            dropped += 1
            continue
        if fp in seen:
            dropped += 1
            continue
        seen.add(fp)
        out.append(record)
    return out, dropped


# --- YouTube Data API -----------------------------------------------------

def youtube_units_today() -> int | None:
    """YouTube units ledgered today, or None when the ledger is unreadable.

    Discovery planning reads this to spend only what is left after the reserve
    for interactive creator requests (mandate §4). None means "unknown", which
    callers must treat as "do not assume capacity", never as zero.
    """
    rows = bounded_read(
        "SELECT units FROM provider_usage WHERE provider = 'youtube' "
        "AND day = current_date", ())
    if rows is None:
        return None
    return int(rows[0][0]) if rows else 0


def youtube_search(query: str, published_after: str | None = None,
                   max_results: int = 10, timeout: int | None = None,
                   order: str = "viewCount") -> list[dict]:
    api_key = resolve("youtube")
    if not api_key:
        return []
    if youtube_block(api_key):
        # The daily quota was seen used up today (by any process): asking
        # again only burns a request. The detail says "rate limit" so a run
        # opens this provider's circuit at once instead of retrying it.
        _status("youtube", False,
                "daily quota used up; not asked again until midnight Pacific (rate limit)",
                kind="quota_exhausted", reason=youtube_skip_reason(api_key) or "")
        return []
    params = {
        "part": "snippet",
        "q": query,
        # viewCount inside a 30-day window hides established references; the
        # caller picks the order that fits the objective (see video_discovery).
        "order": order,
        "type": "video",
        "maxResults": max_results,
        "key": api_key,
    }
    if published_after:
        params["publishedAfter"] = published_after
    url = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode(params)
    data = fetch_json(url, timeout=timeout, provider="youtube")
    if data is None:
        if (LAST_STATUS.get("youtube") or {}).get("ok") is not False:
            _status("youtube", False, "no response")
        return []
    _status("youtube", True, f"{len(data.get('items', []))} items")
    # search.list costs 100 units whether or not it returns anything. The
    # discovery planner reads this ledger to hold back the reserve for the
    # owner's own requests, so an empty answer is still spent capacity.
    record_youtube_units(100)
    out = []
    for item in (data or {}).get("items", []):
        video_id = (item.get("id") or {}).get("videoId")
        snippet = item.get("snippet") or {}
        if not video_id or not snippet.get("title"):
            continue
        # The API returns HTML-escaped text ("America&#39;s"); evidence is words.
        out.append(_record(
            "youtube", "search.list",
            f"https://www.youtube.com/watch?v={video_id}",
            html.unescape(snippet["title"]), external_id=video_id,
            summary=html.unescape(snippet.get("description") or "") or None,
            published_at=snippet.get("publishedAt"),
        ))
        # search.list carries no statistics: the view count is unknown, never 0.
        # It does carry the channel identity, which discovery needs to group the
        # videos a topic's audience actually watches.
        out[-1]["views"] = None
        out[-1]["channel_title"] = html.unescape(snippet.get("channelTitle") or "") or None
        out[-1]["channel_id"] = snippet.get("channelId") or None
        thumb = (snippet.get("thumbnails") or {}).get("default") or {}
        out[-1]["thumbnail"] = thumb.get("url") or None
    return out


_ISO_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_iso_duration(value) -> int | None:
    """ISO 8601 duration (PT1H2M3S) -> seconds; None when unreadable."""
    match = _ISO_DURATION.match(str(value or ""))
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (int(x or 0) for x in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _stat_int(value):
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def youtube_video_details(video_ids, timeout: int | None = None) -> dict:
    """Public duration and statistics for up to 50 videos, keyed by video id.

    ``videos.list`` costs 1 unit per call regardless of how many ids (up to 50),
    so one call enriches a whole discovery batch. Statistics are public API
    fields only; private analytics (CTR, retention, impressions) are never
    requested. An unavailable key or a spent quota returns an empty map, and
    the caller keeps the metadata it already has.
    """
    api_key = resolve("youtube")
    if not api_key or youtube_block(api_key):
        return {}
    ids = [str(v) for v in dict.fromkeys(video_ids) if v][:50]
    if not ids:
        return {}
    params = {
        "part": "snippet,statistics,contentDetails",
        "id": ",".join(ids), "maxResults": len(ids), "key": api_key,
    }
    url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(params)
    data = fetch_json(url, timeout=timeout, provider="youtube")
    record_youtube_units(1)
    out: dict[str, dict] = {}
    for item in (data or {}).get("items", []):
        video_id = item.get("id")
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        details = item.get("contentDetails") or {}
        if not video_id:
            continue
        thumb = (snippet.get("thumbnails") or {}).get("default") or {}
        out[str(video_id)] = {
            "duration_seconds": parse_iso_duration(details.get("duration")),
            "view_count": _stat_int(stats.get("viewCount")),
            "like_count": _stat_int(stats.get("likeCount")),
            "comment_count": _stat_int(stats.get("commentCount")),
            "channel_title": html.unescape(snippet.get("channelTitle") or "") or None,
            "channel_id": snippet.get("channelId") or None,
            "thumbnail": thumb.get("url") or None,
        }
    return out


# --- Hacker News ----------------------------------------------------------

def hackernews_search(query: str, max_results: int = 15,
                      since_days: int | None = None,
                      timeout: int | None = None) -> list[dict]:
    # `search_by_date` plus a created_at filter keeps the window honest; the
    # default relevance sort otherwise returns months-old stories.
    params = {"query": query, "tags": "story", "hitsPerPage": max_results}
    endpoint = "search"
    if since_days:
        endpoint = "search_by_date"
        params["numericFilters"] = f"created_at_i>{int(time.time() - since_days * 86400)}"
    url = f"https://hn.algolia.com/api/v1/{endpoint}?" + urllib.parse.urlencode(params)
    data = fetch_json(url, timeout=timeout, provider="hackernews")
    _status("hackernews", data is not None,
            f"{len((data or {}).get('hits', []))} hits" if data else "no response")
    out = []
    cutoff = time.time() - since_days * 86400 if since_days else None
    for hit in (data or {}).get("hits", []):
        title = hit.get("title")
        link = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        if not title:
            continue
        created = hit.get("created_at_i")
        if cutoff and (not created or created < cutoff):
            continue
        out.append(_record(
            "hackernews", f"algolia.{endpoint}", link, title,
            external_id=hit.get("objectID"), summary=hit.get("story_text"),
            published_at=hit.get("created_at"),
        ))
    return out


# --- GDELT ----------------------------------------------------------------

def _gdelt_date(value: str | None) -> str | None:
    if not value:
        return None
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.datetime.strptime(value, fmt).replace(
                tzinfo=datetime.timezone.utc
            ).isoformat()
        except ValueError:
            continue
    return None


_gdelt_lock = threading.Lock()
# After GDELT answers with its plain-text rate-limit notice (or HTTP 429) it is
# not asked again for this long: repeating the request only extends the block.
GDELT_COOLDOWN = 60.0
_gdelt_blocked_until = 0.0
MAX_GDELT_QUERIES_PER_RUN = 2


class RateLimited(RuntimeError):
    """The provider refused the request because of its rate limit."""


class ProviderUnavailable(RuntimeError):
    """The provider is skipped without a request: its circuit is open, its
    quota or budget is used up. ``info`` is ``unavailable(provider)``."""

    def __init__(self, info: dict):
        super().__init__(info.get("detail") or "unavailable")
        self.info = info


def gdelt_query(terms: list[str], language: str | None = "english") -> str:
    """One well-formed GDELT DOC query from a few phrases.

    GDELT rejects words shorter than three characters and bare punctuation;
    phrases are quoted and OR-ed inside one parenthesised group, so a run asks
    one question instead of one per phrase."""
    cleaned: list[str] = []
    for term in terms:
        words = [w for w in re.findall(r"[A-Za-z0-9]+", term or "") if len(w) >= 3]
        if not words:
            continue
        phrase = " ".join(words[:5])
        value = f'"{phrase}"' if len(words) > 1 else phrase
        if value.lower() not in [c.lower() for c in cleaned]:
            cleaned.append(value)
    if not cleaned:
        return ""
    body = cleaned[0] if len(cleaned) == 1 else "(" + " OR ".join(cleaned[:5]) + ")"
    return body + (f" sourcelang:{language}" if language else "")


def gdelt_articles(query: str, max_records: int = 60,
                   timeout: int | None = None,
                   timespan: str | None = None) -> list[dict]:
    """Recent articles for one query. Raises ``RateLimited`` when GDELT refuses.

    GDELT allows one request every five seconds and answers a plain-text notice
    (HTTP 429) when exceeded. We wait our turn, and after a refusal we stop
    asking for ``GDELT_COOLDOWN`` seconds instead of hammering it. The lock also
    serialises concurrent research threads sharing this process.
    """
    global _last_gdelt_call, _gdelt_blocked_until
    blocked = unavailable("gdelt")
    if blocked and blocked["kind"] == "network":
        # Down for every run until the circuit resets: not one more handshake.
        _status("gdelt", False, blocked["detail"], kind="unavailable", reason=blocked["detail"])
        raise ProviderUnavailable(blocked)
    left = remaining_time()
    if not _gdelt_lock.acquire(timeout=-1 if left is None else max(0.0, left)):
        raise DeadlineExceeded("GDELT was busy with another request until the deadline")
    try:
        if time.monotonic() < _gdelt_blocked_until:
            _status("gdelt", False, "rate limited; cooling down")
            raise RateLimited("GDELT rate limit: cooling down, not asked again yet")
        wait = GDELT_MIN_INTERVAL - (time.monotonic() - _last_gdelt_call)
        left = remaining_time()
        if left is not None and wait > 0 and left < wait + 2.0:
            raise DeadlineExceeded("GDELT's 5-second spacing would pass the deadline")
        if wait > 0:
            time.sleep(wait)
        params = {
            "query": query, "mode": "ArtList", "format": "json",
            "maxrecords": max_records, "sort": "DateDesc",
        }
        if timespan:
            params["timespan"] = timespan
        url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(params)
        blocked = unavailable("gdelt")
        if blocked and blocked["kind"] == "network":
            # Another thread's request just opened the circuit while we waited.
            _status("gdelt", False, blocked["detail"], kind="unavailable",
                    reason=blocked["detail"])
            raise ProviderUnavailable(blocked)
        try:
            with call_scope("gdelt"):
                body = _fetch(url, timeout=timeout).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            _last_gdelt_call = time.monotonic()
            notice = exc.read().decode("utf-8", "replace") if exc.fp else ""
            if exc.code == 429 or "limit requests" in notice.lower():
                _gdelt_blocked_until = time.monotonic() + GDELT_COOLDOWN
                _status("gdelt", False, "rate limited (http 429)")
                raise RateLimited("GDELT rate limit: " + " ".join(notice.split())[:120])
            _status("gdelt", False, f"http {exc.code}")
            return []
        except (urllib.error.URLError, ConnectFailed, TimeoutError, OSError) as exc:
            _last_gdelt_call = time.monotonic()
            if isinstance(exc, DeadlineExceeded):
                raise
            # A TLS handshake that never completes is GDELT being unreachable
            # from here: open the circuit so no other run waits on it again.
            note_network_failure("gdelt", f"{type(exc).__name__}: {exc}")
            _status("gdelt", False, "no response", kind="network",
                    reason=f"GDELT could not be reached ({type(exc).__name__}).")
            if isinstance(exc, ConnectFailed):
                raise
            return []
        finally:
            _last_gdelt_call = time.monotonic()
        try:
            data = json.loads(body)
        except ValueError:
            # Not JSON: this is GDELT's rate-limit (or query-error) notice.
            limited = "limit requests" in body.lower() or not body.strip()
            if limited:
                _gdelt_blocked_until = time.monotonic() + GDELT_COOLDOWN
                _status("gdelt", False, "rate limited (non-JSON response)")
                raise RateLimited("GDELT rate limit: " + " ".join(body.split())[:120])
            _status("gdelt", False, "non-JSON response: " + " ".join(body.split())[:120])
            return []
    finally:
        _gdelt_lock.release()
    note_provider_ok("gdelt")
    _status("gdelt", True, f"{len((data or {}).get('articles', []))} articles")
    out = []
    for article in (data or {}).get("articles", []):
        title = article.get("title")
        link = article.get("url")
        if not title or not link:
            continue
        out.append(_record(
            "gdelt", "doc.artlist", link, title,
            external_id=article.get("domain"),
            summary=f"{article.get('language') or ''} {article.get('country') or ''}".strip(),
            published_at=_gdelt_date(article.get("seendate")),
        ))
    return out


# --- RSS / Atom -----------------------------------------------------------

_TAG = re.compile(r"<[^>]{0,400}>")


def plain_text(value: str) -> str:
    """Feed descriptions carry HTML; evidence text must be the words only."""
    text = _TAG.sub(" ", html.unescape(value or ""))
    return " ".join(html.unescape(text).split())


_DROP_BLOCKS = re.compile(
    r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.I | re.S)


def _optional_trafilatura(markup: str) -> str | None:
    """Article text via ``trafilatura`` (a core dependency since 2026-12-07)."""
    try:
        import trafilatura
    except ImportError:
        return None
    try:
        return trafilatura.extract(markup) or None
    except Exception:  # noqa: BLE001 - extraction is best-effort
        return None


def extract_text(markup: str, *, limit: int = 4000) -> str:
    """Words from an HTML fragment. Never fetches a URL.

    Uses trafilatura only when that package is already installed. Otherwise
    script and style blocks are dropped and ``plain_text`` strips the tags.
    """
    raw = markup or ""
    text = _optional_trafilatura(raw) if "<" in raw else ""
    if not text:
        text = plain_text(_DROP_BLOCKS.sub(" ", raw))
    text = " ".join((text or "").split())
    if limit is not None and int(limit) >= 0:
        return text[: int(limit)]
    return text


def feed_items(url: str, keywords: list[str] | None = None,
               max_items: int = 30, timeout: int | None = None) -> list[dict]:
    try:
        validate_destination(url)
    except UnsafeDestination:
        _status("rss", False, f"blocked destination {url}")
        raise
    with call_scope(getattr(_ctx, "provider", None) or "rss"):
        text = fetch_text(url, timeout=timeout, provider="rss")
    if not text:
        _status("rss", False, "no response")
        return []
    needles = [k.lower() for k in (keywords or []) if k]
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return _feed_records_feedparser(text, needles, max_items)
    out = []
    for node in root.iter():
        if not node.tag.lower().endswith(("item", "entry")):
            continue
        fields = {}
        for child in node:
            name = child.tag.lower().split("}")[-1]
            value = (child.text or "").strip()
            if name == "link" and not value:
                # Atom carries the URL in an attribute; keep the first
                # (alternate) link rather than a later rel="self"/"edit" one.
                value = (child.attrib.get("href") or "").strip()
                if fields.get("link"):
                    continue
            fields[name] = value
        record = _feed_record(fields, needles)
        if record:
            out.append(record)
        if len(out) >= max_items:
            break
    _status("rss", True, f"{len(out)} items")
    return out


def _feed_record(fields: dict, needles: list[str]) -> dict | None:
    """One normalised feed entry as an evidence record, or None if it is not
    relevant or not readable."""
    title = plain_text(fields.get("title") or "")
    link = fields.get("link") or fields.get("id") or ""
    summary = plain_text(
        fields.get("description") or fields.get("summary")
        or fields.get("encoded") or fields.get("content") or ""
    )
    haystack = f"{title} {summary}".lower()
    if needles and not any(n in haystack for n in needles):
        return None
    published = fields.get("pubdate") or fields.get("published") or fields.get("updated")
    parsed = None
    if published:
        try:
            dt = email.utils.parsedate_to_datetime(published)
            parsed = (dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)).isoformat()
        except (TypeError, ValueError):
            parsed = None
        if parsed is None:
            # Atom feeds publish ISO-8601 rather than RFC 2822.
            try:
                dt = datetime.datetime.fromisoformat(published.replace("Z", "+00:00"))
                parsed = (dt if dt.tzinfo else dt.replace(
                    tzinfo=datetime.timezone.utc)).isoformat()
            except ValueError:
                parsed = None
    if not link or not title:
        return None
    return _record("rss", "feed.entry", link, title, summary=summary,
                   published_at=parsed)


def _feed_records_feedparser(text: str, needles: list[str],
                             max_items: int) -> list[dict]:
    """Fallback parser for markup ElementTree refuses. Real feeds in the wild
    ship unescaped entities and truncated XML; dropping them silently would
    lose the publisher entirely (mandate §2)."""
    out: list[dict] = []
    try:
        import feedparser

        for entry in feedparser.parse(text).entries[:max_items]:
            record = _feed_record({
                "title": entry.get("title", ""),
                "link": entry.get("link", ""),
                "description": entry.get("summary", ""),
                "pubdate": entry.get("published", "") or entry.get("updated", ""),
            }, needles)
            if record:
                out.append(record)
    except Exception:  # noqa: BLE001 - a broken feed yields no items, never a crash
        pass
    _status("rss", True, f"{len(out)} items")
    return out


# Registry of public, key-free feeds from well-known publishers. Each must be
# verified before its review date (docs/DATA_SOURCE_REGISTRY.md). Every fetch
# still passes the SSRF guard in ``feed_items``. Hacker News is deliberately
# absent (owner decision).
CURATED_FEEDS: dict[str, list[str]] = {
    # Every URL in this mapping answered with items when it was added. The
    # Breakthrough Pulse set (verified live 2026-12-07 from the research host)
    # favours unusual experiments, forgotten technology and making-of writing
    # over general news; candidates that refused this client or returned no
    # items (The Verge AI index 404, Slashdot feed.pl 404, arXiv cs.AI empty)
    # were left out rather than listed and never read.
    "technology": [
        "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "https://www.theguardian.com/technology/rss",
        "https://techcrunch.com/category/artificial-intelligence/feed/",
        "https://feeds.arstechnica.com/arstechnica/index",
        "https://hackaday.com/feed/",
    ],
    "programming": [
        "https://github.blog/feed/",
        "https://stackoverflow.blog/feed/",
        "https://lobste.rs/rss",
    ],
    "business": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.theguardian.com/business/rss",
    ],
    # Finance and economics lead with primary sources: the institutions that
    # actually set policy publish their own decisions, speeches and research.
    # Every URL here answered with items when it was added (2026-12); feeds that
    # refused this client (IMF 403, World Bank 404, St. Louis Fed TLS refusal,
    # OECD 403) or exceed the response cap (Liberty Street Economics, >2 MB)
    # are deliberately absent rather than listed and never read.
    "finance": [
        "https://www.federalreserve.gov/feeds/press_all.xml",
        "https://www.federalreserve.gov/feeds/speeches.xml",
        "https://www.ecb.europa.eu/rss/press.html",
        "https://www.bankofengland.co.uk/rss/news",
        "https://www.bis.org/doclist/cbspeeches.rss",
        "https://www.frbsf.org/feed/",
        "https://www.theguardian.com/business/markets/rss",
        "https://www.theguardian.com/money/rss",
    ],
    "economics": [
        "https://www.federalreserve.gov/feeds/press_monetary.xml",
        "https://www.ecb.europa.eu/rss/blog.html",
        "https://www.bankofengland.co.uk/rss/bank-overground",
        "https://www.bis.org/doclist/all_pressrels.rss",
        "https://cepr.org/rss/vox-content",
        "https://www.piie.com/rss/update.xml",
        "https://theconversation.com/global/business/articles.atom",
        "https://feeds.bbci.co.uk/news/business/economy/rss.xml",
        "https://www.theguardian.com/business/economics/rss",
    ],
    "science": [
        "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "https://www.theguardian.com/science/rss",
        "https://www.sciencedaily.com/rss/top/science.xml",
    ],
    "health": [
        "https://feeds.bbci.co.uk/news/health/rss.xml",
        "https://www.theguardian.com/society/health/rss",
        "https://www.who.int/rss-feeds/news-english.xml",
    ],
    "education": [
        "https://www.theguardian.com/education/rss",
        "https://feeds.bbci.co.uk/news/education/rss.xml",
    ],
    # Filmmaking and creative engineering: production craft, not celebrity news.
    "entertainment": [
        "https://www.theguardian.com/culture/rss",
        "https://www.premiumbeat.com/blog/feed/",
        "https://nofilmschool.com/feed",
    ],
    "lifestyle": ["https://www.theguardian.com/lifeandstyle/rss"],
    "travel": ["https://www.theguardian.com/travel/rss"],
    "food": ["https://www.theguardian.com/food/rss"],
    "sports": ["https://www.theguardian.com/sport/rss"],
    "world": [
        "https://www.aljazeera.com/xml/rss/all.xml",
        "https://www.theguardian.com/world/rss",
    ],
    "regional": ["https://www.bbc.co.uk/news/world/rss.xml"],
    # Gaming is one optional vertical among many, never the default centre.
    "gaming": [
        "https://www.polygon.com/rss/index.xml",
        "https://kotaku.com/rss",
        "https://www.rockpapershotgun.com/feed",
        "https://www.eurogamer.net/feed",
    ],
}

# Authority class of a source, by domain. A labelled, editable heuristic:
#   official       the institution itself (central banks, governments, bodies)
#   authoritative  research and expert explainers with named authors/editors
#   news           reporting and commentary
# Video and social records are classed by provider, never by domain.
AUTHORITY_CLASSES = ("official", "authoritative", "news", "video", "social")
_OFFICIAL_DOMAINS = (
    "federalreserve.gov", "ecb.europa.eu", "bankofengland.co.uk", "bis.org",
    "imf.org", "worldbank.org", "treasury.gov", "boj.or.jp", "snb.ch",
    "bankofcanada.ca", "who.int", "europa.eu", "un.org", "oecd.org", "wto.org",
    ".gov", ".gov.uk",
)
_AUTHORITATIVE_DOMAINS = (
    "newyorkfed.org", "stlouisfed.org", "frbsf.org", "cepr.org", "nber.org",
    "piie.com", "theconversation.com", "bankunderground.co.uk", "nature.com",
    "science.org", "arxiv.org", "sciencedaily.com", ".edu", ".ac.uk",
    "brookings.edu",
)
_VIDEO_PROVIDERS = ("youtube", "references")
_SOCIAL_PROVIDERS = ("hackernews", "reddit", "x", "tiktok", "instagram", "quora_indexed",
                     "github_issues", "youtube_comments", "stackexchange")
_VIDEO_DOMAINS = ("youtube.com", "youtu.be", "vimeo.com", "tiktok.com")


def _host(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url or "").hostname or "").lower()
    except ValueError:
        return ""


def _domain_in(host: str, domains: tuple[str, ...]) -> bool:
    for domain in domains:
        if domain.startswith("."):
            if host.endswith(domain):
                return True
        elif host == domain or host.endswith("." + domain):
            return True
    return False


# Frustration lanes. A video title is coverage. These records are the problem
# a person actually hit. Keyless github_issues and stackexchange sit ahead of
# paid search in ROUTING_ORDER. Reddit needs a key and stays a later fallback.
AUDIENCE_PROBLEM_PROVIDERS = frozenset({
    "reddit", "stackexchange", "github_issues", "quora", "quora_indexed",
    "youtube_comments",
})


_PROBLEM_HOSTS = ("reddit.com", "quora.com", "stackoverflow.com",
                   "stackexchange.com")


def is_audience_problem(record: dict) -> bool:
    """True when the record is audience language, not a headline or an article."""
    provider = str(record.get("provider") or "").lower()
    if provider in AUDIENCE_PROBLEM_PROVIDERS:
        return True
    host = _host(record.get("source_url") or record.get("url") or "")
    if any(host == domain or host.endswith("." + domain) for domain in _PROBLEM_HOSTS):
        return True
    authority = record.get("authority")
    if not authority:
        authority = authority_class(provider, record.get("source_url") or record.get("url"))
    return authority == "social"


def authority_class(provider: str | None, url: str | None) -> str:
    """official | authoritative | news | video | social for one evidence record."""
    provider = (provider or "").lower()
    host = _host(url or "")
    # A project's own release notes, not a random GitHub page and not a
    # government source. Issues stay social via ``_SOCIAL_PROVIDERS``.
    if provider == "github_releases":
        return "authoritative"
    if provider in _SOCIAL_PROVIDERS:
        return "social"
    if provider in _VIDEO_PROVIDERS or _domain_in(host, _VIDEO_DOMAINS):
        return "video"
    if _domain_in(host, _OFFICIAL_DOMAINS):
        return "official"
    if _domain_in(host, _AUTHORITATIVE_DOMAINS):
        return "authoritative"
    return "news"


def is_authoritative(record: dict) -> bool:
    """True when a factual claim may rest on this record alone."""
    return (record.get("authority") or authority_class(
        record.get("provider"), record.get("source_url") or record.get("url")
    )) in ("official", "authoritative")


# --- Reddit ----------------------------------------------------------------
# App-only (client_credentials) OAuth: read access to public Reddit search,
# no username/password needed. The same grant `keys.py`'s admin "Test" button
# already exercises; this is the first thing that actually calls it for
# research instead of just confirming the credential works.

_reddit_token_lock = threading.Lock()
_reddit_token: dict = {}


def _reddit_credential_key(client_id: str, secret: str) -> str:
    return hashlib.sha256(f"{client_id}:{secret}".encode()).hexdigest()


def invalidate_reddit_token() -> None:
    """Drop the cached OAuth token after the app credential changes/removal."""
    with _reddit_token_lock:
        _reddit_token.clear()


def _reddit_access_token() -> str | None:
    client_id, secret = resolve("reddit_client"), resolve("reddit_secret")
    if not (client_id and secret):
        return None
    key = _reddit_credential_key(client_id, secret)
    with _reddit_token_lock:
        cached = _reddit_token.get(key)
        if cached and time.monotonic() < cached.get("expires_at", 0.0):
            return cached.get("access_token")
        basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
        req = urllib.request.Request(
            "https://www.reddit.com/api/v1/access_token",
            data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
            headers={"User-Agent": USER_AGENT, "Authorization": f"Basic {basic}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.load(resp)
        except (urllib.error.URLError, ValueError, TimeoutError) as exc:
            _status("reddit", False, f"could not reach the OAuth endpoint ({type(exc).__name__})")
            return None
        token = data.get("access_token")
        if not token:
            _status("reddit", False, "Reddit returned no access token")
            return None
        _reddit_token[key] = {
            "access_token": token,
            "expires_at": (
                time.monotonic() + float(data.get("expires_in") or 3600) - 60
            ),
        }
        return token


def reddit_search(query: str, max_results: int = 15,
                  timeout: int | None = None) -> list[dict]:
    """Real Reddit search through the admin-configured app. Returns nothing
    — never a fabricated result — when no credential is stored or the token
    exchange fails."""
    token = _reddit_access_token()
    if not token:
        return []
    params = {"q": query, "limit": max_results, "sort": "relevance", "type": "link"}
    url = "https://oauth.reddit.com/search?" + urllib.parse.urlencode(params)
    data = fetch_json(url, headers={
        "Authorization": f"Bearer {token}", "User-Agent": USER_AGENT,
    }, timeout=timeout, provider="reddit")
    children = ((data or {}).get("data") or {}).get("children") or []
    _status("reddit", data is not None,
            f"{len(children)} result(s)" if data else "no response")
    out = []
    for child in children:
        post = child.get("data") or {}
        permalink, title = post.get("permalink"), post.get("title")
        if not (permalink and title):
            continue
        created = post.get("created_utc")
        out.append(_record(
            "reddit", "search", f"https://www.reddit.com{permalink}", title,
            external_id=post.get("id"),
            summary=(post.get("selftext") or "")[:800] or None,
            published_at=(
                datetime.datetime.fromtimestamp(
                    float(created), tz=datetime.timezone.utc
                ).isoformat() if created else None
            ),
        ))
    return out


# --- Brave Search (general web; also permitted Quora indexed discovery) ---

def brave_search(query: str, max_results: int = 10, timeout: int | None = None,
                 site: str | None = None) -> list[dict]:
    """General web search via Brave. ``site`` scopes to one domain — used for
    permitted indexed discovery (e.g. Quora), never an official API for that
    site. Brave's result shape has no reliable structured publish date for an
    arbitrary web page, so ``published_at`` stays unset rather than guessed."""
    api_key = resolve("brave")
    if not api_key:
        return []
    q = f"site:{site} {query}" if site else query
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": q, "count": max_results}
    )
    data = fetch_json(url, headers={
        "Accept": "application/json", "X-Subscription-Token": api_key,
    }, timeout=timeout, provider="brave")
    results = ((data or {}).get("web") or {}).get("results") or []
    _status("brave", data is not None,
            f"{len(results)} result(s)" if data else "no response")
    out = []
    for item in results:
        page_url, title = item.get("url"), item.get("title")
        if not (page_url and title):
            continue
        out.append(_record(
            "brave", "web.search", page_url, html.unescape(title),
            summary=html.unescape(item.get("description") or "") or None,
        ))
    return out


def quora_discovery(query: str, max_results: int = 10,
                    timeout: int | None = None) -> list[dict]:
    """Permitted indexed discovery of Quora questions through Brave's general
    web index — NOT an official Quora search API; Quora publishes none, and
    this never reverse-engineers one. Every record is relabelled
    ``quora_indexed`` so nothing downstream can mistake it for a direct
    Quora API result."""
    records = brave_search(query, max_results=max_results, timeout=timeout,
                           site="quora.com")
    for r in records:
        r["provider"] = "quora_indexed"
        r["fingerprint"] = hashlib.sha256(
            f"quora_indexed:{r['source_url']}".encode()
        ).hexdigest()
    return records


# --- GitHub issues (keyless, public search API) --------------------------------
# Audience problems for software niches: what users of a tool report as broken
# or missing. Unauthenticated search allows 10 requests a minute per IP, so
# this is bounded three ways: one request every GITHUB_MIN_INTERVAL seconds per
# process, a cooldown until GitHub's own reset after a 403/429 rate-limit
# answer, and an in-process cache of GITHUB_CACHE_SECONDS per query. No key is
# read or sent. Records are labelled ``github_issues`` (social discussion:
# never an authoritative source for a fact).

GITHUB_SEARCH_URL = "https://api.github.com/search/issues"
GITHUB_MIN_INTERVAL = 6.5          # 10 searches/min unauthenticated, with margin
GITHUB_COOLDOWN = 120.0            # when GitHub gives no reset time
GITHUB_CACHE_SECONDS = 3600.0
GITHUB_MAX_RESULTS = 10
_github_lock = threading.Lock()
_github_last_call = 0.0
_github_blocked_until = 0.0
_github_cache: dict[str, tuple[float, list[dict]]] = {}

# Words that place a subject among software products, where issue trackers
# hold real user problems. Deterministic; no match means GitHub is not asked.
_SOFTWARE_STEMS = (
    "software", "app", "apps", "api", "sdk", "cli", "plugin", "extension",
    "open source", "open-source", "self-host", "self host", "home lab", "homelab",
    "github", "python", "javascript", "typescript", "nodejs", "node.js",
    "rust", "golang", "docker",
    "kubernetes", "linux", "ffmpeg", "obs", "davinci", "kdenlive", "shotcut",
    "blender", "premiere", "after effects", "capcut", "framework", "library",
    "database", "devops", "programming", "coding", "developer", "llm", "ai agent",
    "automation", "workflow", "browser", "vscode", "neovim", "comfyui",
    "stable diffusion", "whisper", "home assistant", "raspberry pi",
)


def is_software_topic(*texts: str) -> bool:
    """True when the subject names software, a tool or a developer topic."""
    haystack = " ".join(t for t in texts if t).lower()
    if "programming" in categories_for_text(haystack):
        return True
    return any(re.search(rf"\b{re.escape(stem)}\b", haystack) for stem in _SOFTWARE_STEMS)


def github_issues_search(query: str, max_results: int = GITHUB_MAX_RESULTS,
                         timeout: int | None = None,
                         since_days: int | None = 365,
                         repos: list[str] | None = None,
                         created_since: str | None = None) -> list[dict]:
    """Open and closed GitHub issues whose title matches ``query``, most
    reacted first. Keyless, rate limited, cached. Raises ``RateLimited`` while
    GitHub's search limit is cooling down (callers treat it as "no answer").

    ``repos`` limits the search to those repositories (``query`` may then be
    empty); ``created_since`` (ISO date) replaces the ``since_days`` window."""
    global _github_last_call, _github_blocked_until
    terms = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*", query or "")[:6])
    repo_names = [r for r in (repos or []) if re.fullmatch(r"[\w.\-]+/[\w.\-]+", r or "")]
    if not terms and not repo_names:
        return []
    q = f"{terms} in:title is:issue" if terms else "is:issue"
    q += "".join(f" repo:{r}" for r in repo_names)
    if created_since and re.fullmatch(r"\d{4}-\d{2}-\d{2}", created_since):
        q += f" created:>={created_since}"
    elif since_days:
        since = (datetime.date.today() - datetime.timedelta(days=int(since_days))).isoformat()
        q += f" created:>={since}"
    per_page = max(1, min(int(max_results), 20))
    cache_key = f"{q}|{per_page}"
    now = time.monotonic()
    hit = _github_cache.get(cache_key)
    if hit and now - hit[0] < GITHUB_CACHE_SECONDS:
        return copy_records(hit[1], reused=True)
    with _github_lock:
        if time.monotonic() < _github_blocked_until:
            _status("github_issues", False, "rate limited; cooling down", kind="rate_limited",
                    reason="GitHub's unauthenticated search limit is cooling down.")
            raise RateLimited("GitHub search rate limit: cooling down")
        wait = GITHUB_MIN_INTERVAL - (time.monotonic() - _github_last_call)
        if wait > 0:
            time.sleep(wait)
        url = GITHUB_SEARCH_URL + "?" + urllib.parse.urlencode({
            "q": q, "sort": "reactions", "order": "desc", "per_page": per_page,
        })
        try:
            with call_scope("github_issues"):
                body = _fetch(url, headers={"Accept": "application/vnd.github+json",
                                            "X-GitHub-Api-Version": "2022-11-28"},
                              timeout=timeout)
        except urllib.error.HTTPError as exc:
            _github_last_call = time.monotonic()
            if exc.code in (403, 429):
                reset = None
                try:
                    reset = float((exc.headers or {}).get("X-RateLimit-Reset") or 0)
                except (TypeError, ValueError):
                    reset = None
                pause = (reset - time.time()) if reset else GITHUB_COOLDOWN
                _github_blocked_until = time.monotonic() + max(10.0, min(pause, 3600.0))
                _status("github_issues", False, f"rate limited (http {exc.code})",
                        http_status=exc.code, kind="rate_limited",
                        reason="GitHub's unauthenticated search limit (10/min) was reached.")
                raise RateLimited(f"GitHub search rate limit (HTTP {exc.code})") from None
            _status("github_issues", False, f"http {exc.code}", http_status=exc.code)
            return []
        except (urllib.error.URLError, OSError, ValueError):
            _github_last_call = time.monotonic()
            _status("github_issues", False, "no response")
            return []
        _github_last_call = time.monotonic()
    try:
        data = json.loads(body)
    except ValueError:
        _status("github_issues", False, "non-JSON response")
        return []
    items = (data or {}).get("items") or []
    _status("github_issues", True, f"{len(items)} issue(s)")
    out = []
    for item in items:
        link, title = item.get("html_url"), item.get("title")
        if not (link and title) or item.get("pull_request"):
            continue
        record = _record(
            "github_issues", "search.issues", link, title,
            external_id=str(item.get("id")) if item.get("id") else None,
            summary=" ".join(str(item.get("body") or "").split())[:400] or None,
            published_at=item.get("created_at"),
        )
        # Engagement the tracker reports (never invented): how many people
        # reacted or replied is how widely the problem is shared.
        record["comments"] = item.get("comments") if isinstance(item.get("comments"), int) else None
        reactions = (item.get("reactions") or {}).get("total_count")
        record["reactions"] = reactions if isinstance(reactions, int) else None
        record["state"] = item.get("state")
        repo = str(item.get("repository_url") or "").rsplit("/repos/", 1)[-1]
        record["repository"] = repo or None
        out.append(record)
    if len(_github_cache) > 500:
        _github_cache.clear()
    _github_cache[cache_key] = (time.monotonic(), out)
    return copy_records(out)


# --- Stack Exchange: audience problems (keyless, rate-limited) -----------------
# https://api.stackexchange.com/docs — no key required for low volume; honour
# backoff. Audience questions, not primary facts.

STACKEXCHANGE_SEARCH_URL = "https://api.stackexchange.com/2.3/search/advanced"
STACKEXCHANGE_SITES = ("stackoverflow", "superuser", "softwareengineering")
STACKEXCHANGE_MAX_RESULTS = 8
STACKEXCHANGE_MIN_INTERVAL = 1.1
STACKEXCHANGE_CACHE_SECONDS = 900
_stackexchange_cache: dict[str, tuple[float, list]] = {}
_stackexchange_lock = threading.Lock()
_stackexchange_last_call = 0.0
_stackexchange_blocked_until = 0.0


def _capped_gunzip(body: bytes, limit: int = MAX_BYTES) -> bytes:
    """Decode a gzip body only up to ``limit`` bytes. Plain bytes pass through.

    Stack Exchange always gzips. The cap is the same one ``_raw_fetch`` already
    applied to the compressed bytes, so a bomb cannot expand without bound.
    """
    if not body or body[:2] != b"\x1f\x8b":
        return body
    import gzip
    with gzip.GzipFile(fileobj=io.BytesIO(body)) as handle:
        out = handle.read(limit + 1)
    if len(out) > limit:
        raise ValueError("response too large")
    return out


def _stackexchange_pause(body: bytes) -> float | None:
    """Seconds to wait when a body is a throttle notice, else None."""
    try:
        text = _capped_gunzip(body).decode("utf-8", "replace")
        data = json.loads(text)
    except (ValueError, OSError, EOFError, TypeError):
        text, data = "", None
    lowered = (text or "").lower()
    throttled = (
        "throttle" in lowered or "too many requests" in lowered
        or (isinstance(data, dict) and data.get("error_id") in (502, 503))
        or (isinstance(data, dict) and data.get("backoff"))
    )
    if not throttled:
        return None
    try:
        return max(10.0, min(float((data or {}).get("backoff") or 60), 3600.0))
    except (TypeError, ValueError):
        return 60.0


def stackexchange_search(query: str, max_results: int = STACKEXCHANGE_MAX_RESULTS,
                         timeout: int | None = None,
                         site: str = "stackoverflow") -> list[dict]:
    """Recent Stack Exchange questions matching ``query`` (audience problems).

    Keyless public API. Raises ``RateLimited`` while cooling down. Empty when
    the query is too short or the site is unknown.
    """
    global _stackexchange_last_call, _stackexchange_blocked_until
    terms = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*", query or "")[:8])
    if len(terms) < 3:
        return []
    site = site if site in STACKEXCHANGE_SITES else "stackoverflow"
    per_page = max(1, min(int(max_results), 20))
    cache_key = f"{site}|{terms}|{per_page}"
    now = time.monotonic()
    hit = _stackexchange_cache.get(cache_key)
    if hit and now - hit[0] < STACKEXCHANGE_CACHE_SECONDS:
        return copy_records(hit[1], reused=True)
    with _stackexchange_lock:
        if time.monotonic() < _stackexchange_blocked_until:
            _status("stackexchange", False, "rate limited; cooling down",
                    kind="rate_limited",
                    reason="Stack Exchange's request limit is cooling down.")
            raise RateLimited("Stack Exchange rate limit: cooling down")
        wait = STACKEXCHANGE_MIN_INTERVAL - (time.monotonic() - _stackexchange_last_call)
        if wait > 0:
            time.sleep(wait)
        url = STACKEXCHANGE_SEARCH_URL + "?" + urllib.parse.urlencode({
            "order": "desc", "sort": "relevance", "q": terms, "site": site,
            "pagesize": per_page, "filter": "default",
        })
        try:
            with call_scope("stackexchange"):
                # The API gzips every body. Override the global identity
                # preference for this call only, then cap the inflate.
                body = _capped_gunzip(_fetch(
                    url, headers={"Accept-Encoding": "gzip"}, timeout=timeout))
        except urllib.error.HTTPError as exc:
            _stackexchange_last_call = time.monotonic()
            err = b""
            try:
                err = exc.read() or b""
            except Exception:  # noqa: BLE001 - the status is enough
                err = b""
            pause = _stackexchange_pause(err) if exc.code in (400, 429, 503) else None
            if exc.code == 429 and pause is None:
                pause = 60.0
            if pause is not None:
                _stackexchange_blocked_until = time.monotonic() + pause
                _status("stackexchange", False, f"rate limited (http {exc.code})",
                        http_status=exc.code, kind="rate_limited",
                        reason="Stack Exchange refused the request (backoff).")
                raise RateLimited(f"Stack Exchange rate limit (HTTP {exc.code})") from None
            _status("stackexchange", False, f"http {exc.code}", http_status=exc.code)
            return []
        except (urllib.error.URLError, OSError, ValueError, EOFError):
            _stackexchange_last_call = time.monotonic()
            _status("stackexchange", False, "no response")
            return []
        _stackexchange_last_call = time.monotonic()
    try:
        data = json.loads(body)
    except ValueError:
        _status("stackexchange", False, "non-JSON response")
        return []
    if not isinstance(data, dict):
        _status("stackexchange", False, "non-JSON response")
        return []
    if data.get("backoff"):
        try:
            _stackexchange_blocked_until = time.monotonic() + max(
                1.0, min(float(data["backoff"]), 3600.0))
        except (TypeError, ValueError):
            _stackexchange_blocked_until = time.monotonic() + 30.0
    if data.get("error_id"):
        throttled = bool(data.get("backoff")) or data.get("error_id") in (502, 503)
        if throttled and not data.get("backoff"):
            _stackexchange_blocked_until = time.monotonic() + 60.0
        _status("stackexchange", False,
                f"error {data.get('error_name') or data.get('error_id')}",
                kind="rate_limited" if throttled else "provider_error",
                reason=str(data.get("error_message") or "Stack Exchange refused the request.")[:300])
        if throttled:
            raise RateLimited("Stack Exchange rate limit (backoff)")
        return []
    items = data.get("items") or []
    _status("stackexchange", True, f"{len(items)} question(s)")
    out = []
    for item in items:
        link, title = item.get("link"), item.get("title")
        if not (link and title):
            continue
        title = html.unescape(str(title))
        record = _record(
            "stackexchange", "search.advanced", link, title,
            external_id=str(item.get("question_id")) if item.get("question_id") else None,
            summary=None,
            published_at=(
                datetime.datetime.fromtimestamp(
                    int(item["creation_date"]), tz=datetime.timezone.utc
                ).isoformat()
                if item.get("creation_date") else None
            ),
        )
        record["score"] = item.get("score") if isinstance(item.get("score"), int) else None
        record["answer_count"] = (
            item.get("answer_count") if isinstance(item.get("answer_count"), int) else None
        )
        record["tags"] = [t for t in (item.get("tags") or []) if isinstance(t, str)][:8]
        record["site"] = site
        out.append(record)
    if len(_stackexchange_cache) > 500:
        _stackexchange_cache.clear()
    _stackexchange_cache[cache_key] = (time.monotonic(), out)
    return copy_records(out)


def copy_records(records: list[dict], reused: bool = False) -> list[dict]:
    """Independent copies; ``reused`` marks a cached answer. ``retrieved_at``
    stays the ORIGINAL retrieval time."""
    out = [dict(r) for r in records]
    if reused:
        for r in out:
            r["reused"] = True
    return out


# --- YouTube comments: audience questions under the top videos ------------------
# commentThreads.list costs 1 unit. Only the comment text is kept (no author
# name or channel): a question is evidence of demand, not a person to profile.

def youtube_comment_questions(video_id: str, max_results: int = 50,
                              timeout: int | None = None) -> list[dict]:
    """Question-shaped top-level comments on one video, as records labelled
    ``youtube_comments``. Disabled comments are an empty answer, not an error."""
    api_key = resolve("youtube")
    if not api_key or not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video_id or ""):
        return []
    if youtube_block(api_key):
        return []
    url = "https://www.googleapis.com/youtube/v3/commentThreads?" + urllib.parse.urlencode({
        "part": "snippet", "videoId": video_id, "maxResults": max(1, min(int(max_results), 100)),
        "order": "relevance", "textFormat": "plainText", "key": api_key,
    })
    try:
        data = json.loads(_fetch(url, timeout=timeout))
    except urllib.error.HTTPError as exc:
        reasons, _ = _error_reasons(_http_body(exc))
        if set(reasons) & {"commentsDisabled", "videoNotFound", "forbidden"} and \
                not set(reasons) & (_YT_QUOTA | _YT_KEY):
            return []  # a property of this video, not of the key
        _note_http("youtube", exc)
        return []
    except (urllib.error.URLError, ValueError, OSError):
        return []
    record_youtube_units(1)
    out = []
    for item in (data or {}).get("items") or []:
        top = ((item.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}
        text = " ".join(html.unescape(str(top.get("textDisplay") or "")).split())
        if not text or len(text) > 300 or not COMMENT_QUESTION.search(text):
            continue
        comment_id = (item.get("id") or "")[:80]
        record = _record(
            "youtube_comments", "commentThreads.list",
            f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}",
            text[:400], external_id=comment_id or None,
            published_at=top.get("publishedAt"),
        )
        likes = top.get("likeCount")
        record["likes"] = likes if isinstance(likes, int) else None
        record["video_id"] = video_id
        out.append(record)
    return out


# A comment that asks something: a question mark, or a help/how phrase.
COMMENT_QUESTION = re.compile(
    r"\?|\b(how (do|can|to|did) (i|you|we)|can (you|someone) (make|do|explain|show)|"
    r"please (make|explain|do)|what (app|software|tool|plugin|settings)|"
    r"does (this|it) work|anyone know|tutorial (on|for)|kaise|kya)\b", re.I)


def coverage(records: list[dict]) -> dict:
    """How many records of each authority class a run actually holds."""
    out = {"official": 0, "authoritative": 0, "news": 0, "video": 0,
           "social_discussion": 0}
    for record in records:
        kind = record.get("authority") or authority_class(
            record.get("provider"), record.get("source_url"))
        out["social_discussion" if kind == "social" else kind] += 1
    # `authoritative` is what a reader means by "sources I can check": the
    # institution itself plus expert research. `official` stays visible on its own.
    out["authoritative"] += out["official"]
    out["total"] = len(records)
    return out


# A creator's question rarely uses the words its primary sources use: "who
# controls the money" is answered by documents about central banks and monetary
# policy. These are the subject's own terms, used only to recognise an on-topic
# item in a feed already chosen for the category. Deterministic, small, and a
# heuristic: no match means the plain topic words decide alone.
_CONCEPT_TERMS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("money", "monetary", "currenc", "central bank", "dollar", "reserve",
      "federal reserve", "interest rate"),
     ("central bank", "monetary policy", "federal reserve", "interest rate",
      "policy rate", "reserve currency", "money supply", "exchange rate",
      "foreign exchange", "balance sheet", "quantitative", "liquidity",
      "fomc", "monetary", "currency", "dollar", "euro area", "reserves",
      "payment system", "payments", "stablecoin", "digital currency", "cbdc",
      "digital euro", "sovereign debt", "treasury", "financial stability",
      "international monetary", "global financial", "banking system",
      "inflation", "swift")),
    (("inflation", "prices", "cost of living"),
     ("inflation", "consumer prices", "price stability", "cost of living",
      "interest rate", "wage", "monetary policy")),
    (("invest", "stock", "market", "wealth", "retire", "saving"),
     ("stock market", "equities", "bond", "yield", "investor", "pension",
      "savings", "interest rate", "valuation", "index fund")),
    (("debt", "deficit", "budget", "tax"),
     ("public debt", "sovereign debt", "deficit", "fiscal", "budget", "tax",
      "bond market", "borrowing")),
    (("crypto", "bitcoin", "stablecoin"),
     ("crypto", "bitcoin", "stablecoin", "digital asset", "digital currency",
      "cbdc", "tokenis", "tokeniz")),
    (("trade", "tariff", "globalis", "globaliz", "econom", "recession", "gdp"),
     ("tariff", "trade", "recession", "growth", "gdp", "labour market",
      "labor market", "unemployment", "productivity", "supply chain")),
)


def concept_terms(*texts: str) -> list[str]:
    """Subject terms for free text, in registry order. Empty when none apply."""
    haystack = " ".join(t for t in texts if t).lower()
    out: list[str] = []
    for triggers, terms in _CONCEPT_TERMS:
        if any(re.search(rf"\b{re.escape(trigger)}", haystack) for trigger in triggers):
            for term in terms:
                if term not in out:
                    out.append(term)
    return out


# Word stems that place free text (an interest, a channel category, a niche) in
# a feed category. Deterministic and deliberately small: no match means no
# curated feed is queried, never a default one.
_CATEGORY_STEMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("food", ("food", "cook", "recipe", "bak", "kitchen", "cuisine", "chef",
              "meal", "restaurant")),
    ("finance", ("financ", "money", "invest", "bank", "stock", "crypto",
                 "wealth", "budget", "saving", "trading", "currenc", "debt",
                 "tax", "retire")),
    ("economics", ("econom", "inflation", "monetary", "central bank",
                   "recession", "gdp", "trade", "currenc", "money")),
    ("business", ("business", "startup", "entrepreneur", "marketing",
                  "ecommerce", "e-commerce", "freelanc", "sales", "career")),
    ("programming", ("programming", "coding", "developer", "software",
                     "python", "javascript", "devops", "open source")),
    ("technology", ("tech", "ai", "artificial intelligence", "gadget",
                    "software", "robot", "cyber", "hardware", "smartphone",
                    "machine learning")),
    ("science", ("science", "scientif", "physics", "space", "astronom",
                 "biolog", "chemi", "climate", "nature", "engineering")),
    ("health", ("health", "fitness", "medic", "nutrition", "wellness",
                "mental", "workout", "diet", "sleep", "exercise")),
    ("education", ("education", "learning", "study", "student", "teach",
                   "school", "universit", "exam", "tutorial")),
    ("gaming", ("gaming", "game", "esport", "playstation", "xbox", "nintendo")),
    ("sports", ("sport", "football", "soccer", "basketball", "cricket",
                "tennis", "formula 1", "athlet")),
    ("travel", ("travel", "tourism", "destination", "backpack")),
    ("lifestyle", ("lifestyle", "fashion", "beauty", "home", "parenting",
                   "diy", "garden", "minimalis")),
    ("entertainment", ("entertainment", "movie", "film", "music", "tv",
                       "celebrit", "anime", "comedy")),
    ("world", ("politic", "geopolit", "world", "history", "war", "government",
               "election", "news", "society")),
)


def categories_for_text(*texts: str, limit: int = 3) -> list[str]:
    """Feed categories for free text, in the order the text earns them."""
    haystack = " ".join(t for t in texts if t).lower()
    scored: list[tuple[int, int, str]] = []
    for order, (category, stems) in enumerate(_CATEGORY_STEMS):
        hits = sum(
            1 for stem in stems
            if re.search(rf"\b{re.escape(stem)}" + (r"\b" if len(stem) <= 3 else ""),
                         haystack)
        )
        if hits:
            scored.append((-hits, order, category))
    return [category for _, _, category in sorted(scored)[:limit]]


# Every source the product knows about, with its honest state. `integrated`
# means a connector exists here; anything else is reported unavailable rather
# than imitated with a scraper.
SOURCE_REGISTRY: tuple[dict, ...] = (
    {"id": "socialcrawl", "label": "SocialCrawl multi-platform search"},
    {"id": "youtube", "label": "YouTube search"},
    {"id": "gdelt", "label": "GDELT news index"},
    {"id": "rss", "label": "Curated publisher feeds (RSS)"},
    {"id": "references", "label": "Your reference channels (public feeds)"},
    {"id": "hackernews", "label": "Hacker News"},
    {"id": "reddit", "label": "Reddit"},
    {"id": "x", "label": "X (Twitter)"},
    {"id": "web_search", "label": "Web search (Brave)"},
    {"id": "searxng", "label": "SearXNG (private meta-search, no commercial key)"},
    {"id": "tavily", "label": "Tavily web research"},
    {"id": "exa", "label": "Exa semantic discovery"},
    {"id": "firecrawl", "label": "Firecrawl page extraction (enriches top sources)"},
    {"id": "quora", "label": "Quora (indexed discovery only, not an official API)"},
    {"id": "github_issues", "label": "GitHub issues (public search, no key)"},
    {"id": "github_releases", "label": "GitHub releases (public Atom, no key)"},
    {"id": "stackexchange", "label": "Stack Exchange questions (public API, no key)"},
    {"id": "instagram", "label": "Instagram"},
    {"id": "tiktok", "label": "TikTok"},
    {"id": "google_trends", "label": "Google Trends"},
)


def source_status() -> list[dict]:
    """`[{id, label, status, reason}]` for ``GET /research/sources``.

    `available` means a connector exists and is configured — not that the
    provider answered just now; the last observed outcome is added when one
    exists. Nothing is reported available that research cannot actually use.
    """
    youtube = bool(resolve("youtube"))
    socialcrawl_key = bool(resolve("socialcrawl"))
    socialcrawl_on = False
    if socialcrawl_key:
        try:
            from . import socialcrawl as sc

            socialcrawl_on = bool(sc.enabled())
        except Exception:
            socialcrawl_on = False
    out = []
    for entry in SOURCE_REGISTRY:
        sid = entry["id"]
        if sid == "socialcrawl":
            if socialcrawl_on:
                status, reason = "available", "SocialCrawl enabled (primary multi-platform research)"
            elif socialcrawl_key:
                status, reason = "unavailable", "key saved but SocialCrawl is disabled in admin"
            else:
                status, reason = "unavailable", "no SocialCrawl API key configured"
        elif sid == "youtube":
            status = "available" if youtube else "unavailable"
            reason = ("YouTube Data API key configured" if youtube
                      else "no YouTube Data API key configured")
            skip = youtube_skip_reason() if youtube else None
            if skip:
                status, reason = "paused", skip
            if socialcrawl_on:
                reason += "; also reachable via SocialCrawl multi search"
        elif sid == "gdelt":
            status = "available"
            reason = ("public news index, no key required; one query per run "
                      "and it often refuses with a rate limit")
        elif sid == "rss":
            status = "available"
            reason = (f"{sum(len(v) for v in CURATED_FEEDS.values())} public feeds in "
                      f"{len(CURATED_FEEDS)} categories; used only when a category matches")
        elif sid == "references":
            status = "available"
            reason = "public upload feeds of the reference channels you added"
        elif sid == "hackernews":
            status, reason = "available", "keyless Algolia search; audience lane only"
        elif sid == "reddit":
            reddit_ok = bool(resolve("reddit_client") and resolve("reddit_secret"))
            if socialcrawl_on:
                status, reason = "available", "via SocialCrawl multi search (primary)"
            elif reddit_ok:
                status, reason = "available", "Reddit app credentials configured (fallback)"
            else:
                status, reason = "unavailable", "no Reddit credentials and SocialCrawl off"
        elif sid in ("x", "instagram", "tiktok"):
            if socialcrawl_on:
                status = "available"
                reason = f"via SocialCrawl multi search ({sid if sid != 'x' else 'twitter'})"
            else:
                status = "unavailable"
                reason = dict(UNAVAILABLE_SOURCES).get(sid, "not integrated")
        elif sid == "web_search":
            brave_ok = bool(resolve("brave"))
            status = "available" if brave_ok else "unavailable"
            reason = ("Brave Search key configured" if brave_ok
                      else "no Brave Search key configured")
        elif sid == "searxng":
            from . import searxng as sx
            from .config import settings

            if sx.configured():
                status = "available"
                engines = len(sx.allowlist())
                reason = (f"private SearXNG instance configured (SEARXNG_URL); "
                          f"keyless web discovery through {engines} approved engine(s)")
                token = (getattr(settings, "searxng_token", "") or "").strip()
                if token:
                    reason += "; gateway bearer token set (SEARXNG_TOKEN)"
            else:
                status = "unavailable"
                reason = "no private SearXNG instance configured (SEARXNG_URL)"
        elif sid in ("tavily", "exa", "firecrawl"):
            ok = bool(resolve(sid))
            status = "available" if ok else "unavailable"
            reason = (f"{entry['label']} key configured; capped per run and per day"
                      if ok else f"no {sid.title()} API key configured")
        elif sid == "github_issues":
            status = "available"
            reason = ("public issue search, no key; audience problems for every "
                      "topic, at most one request every "
                      f"{GITHUB_MIN_INTERVAL:.0f}s, answers cached for "
                      f"{int(GITHUB_CACHE_SECONDS // 60)} min")
        elif sid == "github_releases":
            status = "available"
            reason = ("public Atom release feeds, no key; software topics that name "
                      "a mapped project only")
        elif sid == "stackexchange":
            status = "available"
            reason = ("public Stack Exchange API, no key for light use; audience "
                      "questions for every topic; backoff is honored")
        elif sid == "quora":
            brave_ok = bool(resolve("brave"))
            status = "available" if brave_ok else "unavailable"
            reason = ("indexed discovery through Brave Search; not an official "
                      "Quora API, since Quora publishes none" if brave_ok
                      else "needs a Brave Search key; Quora has no official search API")
        else:
            status = "unavailable"
            reason = dict(UNAVAILABLE_SOURCES).get(sid, "not integrated")
        item = {"id": sid, "label": entry["label"], "status": status, "reason": reason}
        seen = last_status(_STATUS_ALIAS.get(sid, sid)) if status in ("available", "paused") else None
        if seen:
            item["last_ok"] = seen.get("ok")
            item["last_checked_at"] = seen.get("checked_at")
            item["last_kind"] = seen.get("kind")
            item["last_http_status"] = seen.get("http_status")
            if seen.get("ok") is False:
                # The plain sentence, never just "http 403".
                item["last_error"] = seen.get("reason") or seen.get("detail")
        out.append(item)
    return out


# Registry ids whose live status is recorded under a connector's own name.
_STATUS_ALIAS = {"web_search": "brave", "quora": "brave"}


# --- provider status for admins ------------------------------------------------
# Setup facts per provider: where to get a key and where it goes. Nothing here
# is a secret; `env` is the environment variable, `settings_field` the Admin →
# Integration keys entry that overrides it.
PROVIDER_SETUP: dict[str, dict] = {
    "youtube": {
        "label": "YouTube Data API", "cost": "free (10,000 units/day)",
        "docs": "https://console.cloud.google.com/apis/credentials",
        "env": "YOUTUBE_API_KEY", "settings_field": "YouTube Data API",
        "steps": "Google Cloud Console → enable YouTube Data API v3 → Credentials → "
                 "Create API key. A search costs 100 units, so about 100 searches a day.",
    },
    "socialcrawl": {
        "label": "SocialCrawl", "cost": "paid credits (1 per platform page)",
        "docs": "https://www.socialcrawl.dev/dashboard/api",
        "env": "SOCIALCRAWL_API_KEY", "settings_field": "SocialCrawl",
        "steps": "SocialCrawl dashboard → API → create key, save it here, then "
                 "'Enable for research' in the SocialCrawl panel.",
    },
    "tavily": {
        "label": "Tavily", "cost": "free tier 1,000 credits/month (1 per search)",
        "docs": "https://app.tavily.com/home",
        "env": "TAVILY_API_KEY", "settings_field": "Tavily (recent web search)",
        "steps": "app.tavily.com → API Keys → copy the tvly- key.",
    },
    "exa": {
        "label": "Exa", "cost": "paid per request (free starter credit)",
        "docs": "https://dashboard.exa.ai/api-keys",
        "env": "EXA_API_KEY", "settings_field": "Exa (semantic web discovery)",
        "steps": "dashboard.exa.ai → API Keys → create key.",
    },
    "firecrawl": {
        "label": "Firecrawl", "cost": "free tier 500 credits (1 per page)",
        "docs": "https://www.firecrawl.dev/app/api-keys",
        "env": "FIRECRAWL_API_KEY", "settings_field": "Firecrawl (selective page extraction)",
        "steps": "firecrawl.dev → API Keys → copy the fc- key.",
    },
    "brave": {
        "label": "Brave Search", "cost": "free tier (2,000 queries/month)",
        "docs": "https://api-dashboard.search.brave.com/documentation",
        "env": "BRAVE_API_KEY",
        "settings_field": "Brave Search (web search + Quora indexed discovery)",
        "steps": "api-dashboard.search.brave.com → subscribe to the free plan → API keys.",
    },
    "searxng": {
        "label": "SearXNG", "cost": "free, no commercial key (self-hosted)",
        "docs": "https://docs.searxng.org/",
        "env": "SEARXNG_URL (+ optional SEARXNG_TOKEN for the internal gateway)",
        "settings_field": None,
        "steps": "Run the private stack (docker-compose.searxng.yml). SEARXNG_URL must "
                 "point at a private address; set SEARXNG_TOKEN when the gateway requires "
                 "a bearer token. Keyless web discovery runs only when SEARXNG_URL is set.",
    },
    "reddit": {
        "label": "Reddit", "cost": "free (app-only OAuth)",
        "docs": "https://www.reddit.com/prefs/apps",
        "env": "REDDIT_CLIENT_ID + REDDIT_CLIENT_SECRET",
        "settings_field": "Reddit client ID and Reddit client secret",
        "steps": "reddit.com/prefs/apps → create a 'script' app → copy the ID under "
                 "its name and the secret.",
    },
    "gdelt": {
        "label": "GDELT news index", "cost": "free, no key",
        "docs": "https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/",
        "env": None, "settings_field": None,
        "steps": "No key needed. GDELT allows one request every 5 seconds.",
    },
    "rss": {
        "label": "Curated RSS feeds", "cost": "free, no key",
        "docs": None, "env": None, "settings_field": None,
        "steps": "No key needed. Used when a topic matches a feed category.",
    },
    "github_issues": {
        "label": "GitHub issues", "cost": "free, no key (10 searches/min per IP)",
        "docs": "https://docs.github.com/en/rest/search/search#search-issues-and-pull-requests",
        "env": None, "settings_field": None,
        "steps": "No key needed. Planned for every topic as audience problems (rate "
                 "limited and cached); never a factual source.",
    },
    "github_releases": {
        "label": "GitHub releases", "cost": "free, no key (public Atom)",
        "docs": "https://docs.github.com/en/repositories/releasing-projects-on-github/viewing-your-repositorys-releases-and-tags",
        "env": None, "settings_field": None,
        "steps": "No key needed. https://github.com/<owner>/<repo>/releases.atom "
                 "for a project the topic names.",
    },
    "stackexchange": {
        "label": "Stack Exchange", "cost": "free, no key (300 requests/day per IP)",
        "docs": "https://api.stackexchange.com/docs/advanced-search",
        "env": None, "settings_field": None,
        "steps": "No key needed for light use. Honor the backoff field. Planned for "
                 "every topic as audience questions, not a factual source.",
    },
}

# Discovery order: free first, then paid, each only when it can answer.
ROUTING_ORDER = ("youtube", "rss", "gdelt", "github_releases", "github_issues",
                 "stackexchange", "socialcrawl", "tavily", "exa", "brave",
                 "reddit", "firecrawl")


def _usage_today() -> dict[str, dict]:
    """Units/requests ledgered today, per provider (provider_usage, socialcrawl_daily)."""
    rows = bounded_read(
        "SELECT provider, requests, units FROM provider_usage WHERE day = current_date "
        "UNION ALL SELECT 'socialcrawl', requests, credits_used FROM socialcrawl_daily "
        "WHERE day = current_date",
        (),
    )
    return {r[0]: {"requests": int(r[1] or 0), "units": int(r[2] or 0)} for r in rows or []}


def _state_for(provider: str, configured: bool, seen: dict | None,
               block: dict | None) -> tuple[str, str]:
    """(state, plain message) shown to the admin."""
    name = LABELS.get(provider, provider)
    if block:
        return "quota_exhausted", youtube_skip_reason() or "quota exhausted"
    if not configured:
        return "not_configured", f"No {name} key is configured."
    if not seen:
        return "untested", f"{name} is configured but has not been used yet."
    if seen.get("ok"):
        return "ok", f"Working: {seen.get('detail') or 'answered'}."
    kind = seen.get("kind") or "error"
    return kind, seen.get("reason") or seen.get("detail") or f"{name} failed."


def provider_overview(live_usage: dict[str, dict] | None = None) -> list[dict]:
    """Every research provider: configured?, last live result, quota/credits,
    routing position and setup instructions. ``live_usage`` carries numbers
    fetched from the providers' own free usage endpoints (keys.py)."""
    from . import web_research
    from .keys import resolve_many

    names = ("youtube", "socialcrawl", "tavily", "exa", "firecrawl", "brave",
             "reddit_client", "reddit_secret")
    try:
        keys = resolve_many(names)
    except Exception:  # noqa: BLE001
        keys = {n: "" for n in names}
    configured = {
        "youtube": bool(keys.get("youtube")), "socialcrawl": bool(keys.get("socialcrawl")),
        "tavily": bool(keys.get("tavily")), "exa": bool(keys.get("exa")),
        "firecrawl": bool(keys.get("firecrawl")), "brave": bool(keys.get("brave")),
        "reddit": bool(keys.get("reddit_client") and keys.get("reddit_secret")),
        "gdelt": True, "rss": True, "github_issues": True,
        "github_releases": True, "stackexchange": True,
    }
    socialcrawl_enabled = None
    if configured["socialcrawl"]:
        try:
            from . import socialcrawl as sc

            socialcrawl_enabled = bool(sc.get_settings().get("enabled"))
        except Exception:  # noqa: BLE001
            socialcrawl_enabled = None
    usage = _usage_today()
    live_usage = live_usage or {}
    block = youtube_block(keys.get("youtube")) if configured["youtube"] else None
    out = []
    for position, provider in enumerate(ROUTING_ORDER):
        setup = PROVIDER_SETUP[provider]
        seen = last_status(provider)
        state, message = _state_for(provider, configured[provider], seen,
                                    block if provider == "youtube" else None)
        enabled = configured[provider]
        if provider == "socialcrawl" and configured[provider] and socialcrawl_enabled is False:
            enabled = False
            if state in ("ok", "untested"):
                state, message = "disabled", "Key saved, but SocialCrawl is disabled for research."
        used = usage.get(provider, {})
        quota = None
        if provider == "youtube":
            quota = {"used": used.get("units", 0), "limit": YOUTUBE_DAILY_UNITS,
                     "unit": "units", "period": "day (resets midnight Pacific)",
                     "resets_at": next_pacific_midnight().isoformat(), "source": "ledger",
                     "note": "units ledgered by this app today; other apps on the same "
                             "Google project also spend this quota"}
        elif provider in ("tavily", "exa", "firecrawl"):
            quota = {"used": used.get("units", 0), "limit": web_research.daily_cap(provider),
                     "unit": "credits" if provider != "exa" else "requests",
                     "period": "day (app cap)", "source": "ledger"}
        elif provider == "socialcrawl":
            try:
                from . import socialcrawl as sc

                cap = int(sc.get_settings().get("daily_budget") or 0) if configured[provider] else 0
            except Exception:  # noqa: BLE001
                cap = None
            quota = {"used": used.get("units", 0), "limit": cap, "unit": "credits",
                     "period": "day (app cap)", "source": "ledger"}
        if provider in live_usage:
            quota = {**(quota or {}), "provider": live_usage[provider]}
            live = live_usage[provider]
            if live.get("error_kind") and state in ("ok", "untested"):
                state, message = live["error_kind"], live.get("error") or message
        out.append({
            "id": provider,
            "label": setup["label"],
            "routing_position": position + 1,
            "cost": setup["cost"],
            "configured": configured[provider],
            "enabled": enabled,
            "state": state,
            "message": message,
            "last_result": ({
                "ok": seen.get("ok"), "http_status": seen.get("http_status"),
                "kind": seen.get("kind"), "reason": seen.get("reason") or seen.get("detail"),
                "checked_at": seen.get("checked_at"),
            } if seen else None),
            "blocked_until": block.get("until") if (provider == "youtube" and block) else None,
            "quota": quota,
            "setup": {k: setup[k] for k in ("docs", "env", "settings_field", "steps")},
        })
        out[-1]["credential"] = credential_status(provider, out[-1])
    return out


_KEYLESS = ("gdelt", "rss", "github_issues", "github_releases", "stackexchange")
_EXHAUSTED_STATES = ("quota_exhausted", "credits_exhausted", "budget_exhausted")


def _next_utc_midnight(now: datetime.datetime | None = None) -> datetime.datetime:
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return datetime.datetime.combine(now.date() + datetime.timedelta(days=1),
                                     datetime.time(0), tzinfo=datetime.timezone.utc)


def credential_status(provider: str, entry: dict) -> dict:
    """``{"status", "resets_at", "detail"}`` for one provider row of
    ``provider_overview``. status: present | absent | invalid | exhausted |
    not_required. Never carries a key value, only whether one exists and what
    the provider last said about it."""
    state = entry.get("state")
    quota = entry.get("quota") or {}
    if provider in _KEYLESS:
        status, resets, detail = "not_required", None, "No key needed."
    elif not entry.get("configured"):
        status, resets, detail = "absent", None, "No key is configured."
    elif state == "key_rejected":
        status, resets, detail = "invalid", None, entry.get("message") or "The key was rejected."
    elif state in _EXHAUSTED_STATES or (
            quota.get("limit") and int(quota.get("used") or 0) >= int(quota["limit"])):
        status, detail = "exhausted", entry.get("message") or "Today's allowance is used up."
        if provider == "youtube":
            resets = entry.get("blocked_until") or next_pacific_midnight().isoformat()
        elif provider == "socialcrawl":
            try:
                from . import socialcrawl as sc

                resets = sc.next_reset().isoformat()
            except Exception:  # noqa: BLE001
                resets = _next_utc_midnight().isoformat()
        elif state == "credits_exhausted":
            resets = None  # the provider's own plan: renews or needs credits
        else:
            resets = _next_utc_midnight().isoformat()
    else:
        status, resets, detail = "present", None, "A key is configured."
    availability = unavailable(provider)
    if availability and status in ("present", "not_required"):
        detail = availability["detail"]
        resets = availability.get("resets_at")
        if availability["kind"] in _EXHAUSTED_STATES:
            status = "exhausted"
    return {"status": status, "resets_at": resets, "detail": detail,
            "available": availability is None and status in ("present", "not_required")}


def discovery_route(youtube_key: str | None = None) -> dict:
    """Which discovery sources to use now, free first. When YouTube's quota is
    used up, discovery goes to SocialCrawl's youtube platform, Tavily, Exa (when
    configured) and RSS. Pure decision; callers plan the lanes."""
    from .keys import resolve_many

    try:
        keys = resolve_many(("youtube", "socialcrawl", "tavily", "exa"))
    except Exception:  # noqa: BLE001
        keys = {}
    key = youtube_key if youtube_key is not None else keys.get("youtube")
    skip = youtube_skip_reason(key) if key else "no YouTube Data API key configured"
    use_youtube = bool(key) and not youtube_block(key)
    fallbacks = [p for p in ("socialcrawl", "tavily", "exa") if keys.get(p)]
    return {
        "youtube": use_youtube,
        "youtube_skip_reason": None if use_youtube else skip,
        "socialcrawl_youtube_platform": bool(keys.get("socialcrawl")) and not use_youtube,
        "fallbacks": fallbacks + ["rss", "gdelt"],
    }


def reference_feed_url(resolved_id: str | None) -> str | None:
    """Public upload feed for a YouTube channel id, or None when not one."""
    value = (resolved_id or "").strip()
    if re.fullmatch(r"UC[0-9A-Za-z_-]{22}", value):
        return "https://www.youtube.com/feeds/videos.xml?channel_id=" + value
    return None


MAX_FEEDS_PER_RUN = 24


def curated_for(categories: list[str]) -> list[tuple[str, str]]:
    """(category, url) pairs for the requested categories, deduplicated."""
    pairs = []
    seen = set()
    for category in categories or []:
        for url in CURATED_FEEDS.get(category.lower(), []):
            if url not in seen:
                seen.add(url)
                pairs.append((category, url))
    return pairs[:MAX_FEEDS_PER_RUN]


# Sources with no usable connector, and the honest reason. Static: asking for
# this list never touches a key store or the network.
UNAVAILABLE_SOURCES: tuple[tuple[str, str], ...] = (
    ("x", "not integrated"),
    ("instagram", "not integrated"),
    ("tiktok", "not integrated"),
    # No documented public RSS or export. The unofficial widgets feed and
    # browser-session scrapers are not used.
    ("google_trends", "no documented public RSS or export; scraping is not used"),
)


def unavailable_sources() -> list[dict]:
    """Sources research cannot use, with the honest reason for each."""
    return [{"source": sid, "reason": reason} for sid, reason in UNAVAILABLE_SOURCES]
