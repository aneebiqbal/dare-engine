"""Stack Exchange: what people actually ask about a subject, with answers.

API: https://api.stackexchange.com/docs (v2.3). No key is needed for low
volume: an IP gets ``quota_max`` (300) requests a day; every response reports
``quota_remaining``. Rules honoured here (https://api.stackexchange.com/docs/throttle):

* ``backoff`` (seconds) in a response: the same method is not called again
  until it passes (tracked per method, and the shared connector block is set
  too so the older ``connectors.stackexchange_search`` lane honours it);
* ``error_id`` 502 ``throttle_violation`` ("more requests available in N
  seconds"): every method stops for N seconds (at least 60);
* ``quota_remaining`` below ``QUOTA_FLOOR``: no more requests today from this
  process, so other features on the same IP keep their share;
* at most one request per ``MIN_INTERVAL`` seconds (the API asks for no more
  than 30 a second; we stay far below);
* gzip bodies are inflated with a byte cap.

Attribution (https://stackoverflow.com/legal/terms-of-service/public): content
is CC BY-SA; reuse must link the question, name the author and link the
author's profile. Every record therefore carries ``site``, the question
``source_url``, ``author`` (the display name the author chose to publish) and
``author_url``, plus ``license``. Quotes are short (<= 200 chars) excerpts.

Answers to the selected questions are read in ONE extra request per site
(``/questions/{ids}/answers``) and kept as workaround evidence.

Results are cached in-process and in ``global_settings`` (``secache:<sha>``)
for ``CACHE_SECONDS``: a repeated plan costs no quota.
"""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse

from .. import connectors
from . import http

API = "https://api.stackexchange.com/2.3"
PROVIDER = "stackexchange"
LICENSE = "CC BY-SA 4.0 (Stack Exchange); attribution: author + link"
MIN_INTERVAL = 0.5
QUOTA_FLOOR = 40           # keep this many daily requests for the rest of the app
CACHE_SECONDS = 12 * 3600
MAX_PAGESIZE = 20
_CACHE_PREFIX = "secache:"
FILTER = "withbody"        # built-in filter: the default fields plus ``body``

_lock = threading.Lock()
_last_call = 0.0
_method_backoff: dict[str, float] = {}   # method -> monotonic time it may run again
_quota: dict = {"remaining": None, "max": None, "at": 0.0}
_cache: dict[str, tuple[float, object]] = {}


class Throttled(connectors.RateLimited):
    """Stack Exchange asked us to wait (backoff, throttle or a spent quota)."""


def quota() -> dict:
    """The last quota the API reported to this process (None = not asked yet)."""
    return {"remaining": _quota["remaining"], "max": _quota["max"]}


def text_of(markup: str | None, limit: int = 1500) -> str:
    """Words of a question/answer body: code blocks dropped, tags stripped."""
    raw = re.sub(r"<pre\b[^>]*>.*?</pre>", " ", markup or "", flags=re.S | re.I)
    raw = re.sub(r"<code\b[^>]*>(.{0,40}?)</code>", r"\1", raw, flags=re.S | re.I)
    raw = re.sub(r"<code\b[^>]*>.*?</code>", " ", raw, flags=re.S | re.I)
    return connectors.plain_text(raw)[:limit]


def _method_of(path: str) -> str:
    # "/questions/1;2/answers" -> "/questions/{ids}/answers"
    return re.sub(r"/[0-9;]+(/|$)", r"/{ids}\1", path)


def _pause_from_error(data: dict) -> float | None:
    if not isinstance(data, dict):
        return None
    if data.get("error_id") == 502 or data.get("error_name") == "throttle_violation":
        match = re.search(r"(\d+)\s*seconds", str(data.get("error_message") or ""))
        return max(60.0, min(float(match.group(1)) if match else 600.0, 86400.0))
    return None


def _block_all(seconds: float) -> None:
    until = time.monotonic() + seconds
    for name in list(_method_backoff) + ["*"]:
        _method_backoff[name] = max(_method_backoff.get(name, 0.0), until)
    # The older connector lane reads this module attribute (round4/C: shared
    # cooldown, no edit to connectors.py needed).
    connectors._stackexchange_blocked_until = max(
        getattr(connectors, "_stackexchange_blocked_until", 0.0), until)


def blocked_for(path: str = "") -> float:
    """Seconds until ``path``'s method may be called (0 = now)."""
    now = time.monotonic()
    waits = [_method_backoff.get("*", 0.0) - now,
             getattr(connectors, "_stackexchange_blocked_until", 0.0) - now]
    if path:
        waits.append(_method_backoff.get(_method_of(path), 0.0) - now)
    remaining = _quota["remaining"]
    if remaining is not None and remaining < QUOTA_FLOOR:
        return 3600.0
    return max(0.0, *waits)


def _cache_get(key: str):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    rows = connectors.bounded_read(
        "SELECT value FROM global_settings WHERE key = %s", (_CACHE_PREFIX + key,))
    if rows:
        try:
            stored = json.loads(rows[0][0])
            if time.time() - float(stored.get("at") or 0) < CACHE_SECONDS:
                _cache[key] = (float(stored["at"]), stored["data"])
                return stored["data"]
        except (TypeError, ValueError, KeyError):
            return None
    return None


def _cache_put(key: str, data) -> None:
    now = time.time()
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = (now, data)
    try:
        connectors.background_write(
            "WITH pruned AS (DELETE FROM global_settings WHERE key LIKE 'secache:%%' "
            "AND (value::jsonb->>'at')::float8 < extract(epoch from now()) - %s) "
            "INSERT INTO global_settings (key, value) VALUES (%s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (CACHE_SECONDS, _CACHE_PREFIX + key, json.dumps({"at": now, "data": data})),
        )
    except Exception:  # noqa: BLE001 - the cache is an optimisation
        pass


def call(path: str, params: dict, *, timeout: float = 8.0) -> dict:
    """One API request (cached). Raises ``Throttled`` instead of asking while
    any backoff, throttle or the quota floor applies."""
    global _last_call
    params = {k: v for k, v in params.items() if v not in (None, "")}
    key = hashlib.sha256(json.dumps([path, params], sort_keys=True).encode()).hexdigest()
    cached = _cache_get(key)
    if cached is not None:
        return {**cached, "_cached": True}
    wait = blocked_for(path)
    if wait > 0:
        connectors._status(PROVIDER, False, "rate limited; cooling down", kind="rate_limited",
                           reason=f"Stack Exchange asked us to wait ({int(wait)} s) or the "
                                  "daily quota floor was reached.")
        raise Throttled(f"Stack Exchange: wait {int(wait)} s before {_method_of(path)}")
    url = f"{API}{path}?" + urllib.parse.urlencode(params)
    with _lock:
        gap = MIN_INTERVAL - (time.monotonic() - _last_call)
        if gap > 0:
            time.sleep(gap)
        _last_call = time.monotonic()
    try:
        with connectors.call_scope(PROVIDER):
            response = http.get(url, timeout=timeout, provider=PROVIDER, gzip_ok=True)
        data = response.json()
    except urllib.error.HTTPError as exc:
        body = b""
        try:
            body = exc.read() or b""
            body = connectors._capped_gunzip(body)
            data = json.loads(body or b"{}")
        except Exception:  # noqa: BLE001
            data = {}
        pause = _pause_from_error(data) or (60.0 if exc.code == 429 else None)
        if pause:
            _block_all(pause)
            connectors._status(PROVIDER, False, f"throttled (http {exc.code})",
                               http_status=exc.code, kind="rate_limited",
                               reason=str(data.get("error_message") or "throttled")[:300])
            raise Throttled(f"Stack Exchange throttle (HTTP {exc.code})") from None
        connectors._status(PROVIDER, False, f"http {exc.code}", http_status=exc.code,
                           reason=str(data.get("error_message") or "")[:300] or None)
        raise
    if not isinstance(data, dict):
        raise ValueError("Stack Exchange: unexpected response")
    if isinstance(data.get("quota_remaining"), int):
        _quota.update(remaining=data["quota_remaining"], max=data.get("quota_max"),
                      at=time.time())
    if data.get("backoff"):
        try:
            seconds = max(1.0, min(float(data["backoff"]), 3600.0))
        except (TypeError, ValueError):
            seconds = 30.0
        _method_backoff[_method_of(path)] = time.monotonic() + seconds
    pause = _pause_from_error(data)
    if pause:
        _block_all(pause)
        raise Throttled("Stack Exchange throttle_violation")
    if data.get("error_id"):
        connectors._status(PROVIDER, False, f"error {data.get('error_name')}",
                           reason=str(data.get("error_message") or "")[:300])
        return {"items": []}
    connectors._status(PROVIDER, True, f"{len(data.get('items') or [])} item(s)")
    _cache_put(key, data)
    return data


def _iso(epoch) -> str | None:
    try:
        return datetime.datetime.fromtimestamp(int(epoch), tz=datetime.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def question_records(data: dict, site: str) -> list[dict]:
    """Normalized records for the questions in one API response."""
    out = []
    for item in (data or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        link, title = item.get("link"), item.get("title")
        if not (link and title):
            continue
        body = text_of(item.get("body"))
        record = connectors._record(
            PROVIDER, "search.advanced", link, html.unescape(str(title)),
            external_id=str(item.get("question_id") or "") or None,
            summary=body[:800] or None,
            published_at=_iso(item.get("creation_date")),
        )
        owner = item.get("owner") or {}
        record.update({
            "authority": "social",
            "site": site,
            "text": body,
            "score": item.get("score") if isinstance(item.get("score"), int) else None,
            "answer_count": item.get("answer_count")
            if isinstance(item.get("answer_count"), int) else None,
            "view_count": item.get("view_count")
            if isinstance(item.get("view_count"), int) else None,
            "is_answered": bool(item.get("is_answered")),
            "tags": [t for t in (item.get("tags") or []) if isinstance(t, str)][:8],
            "author": html.unescape(str(owner.get("display_name") or "")) or None,
            "author_url": owner.get("link") if isinstance(owner.get("link"), str) else None,
            "license": LICENSE,
            "question_id": item.get("question_id"),
            "last_activity_at": _iso(item.get("last_activity_date")),
        })
        out.append(record)
    return out


def search(site: str, *, q: str | None = None, tagged: str | None = None,
           sort: str = "votes", since_days: int | None = 1095,
           pagesize: int = 10, timeout: float = 8.0) -> list[dict]:
    """Questions on ``site`` matching ``q`` (free text) and/or ``tagged``."""
    terms = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-']*", q or "")[:6])
    if not terms and not tagged:
        return []
    params = {
        "site": site, "order": "desc",
        "sort": sort if sort in ("votes", "relevance", "activity", "creation") else "votes",
        "q": terms or None, "tagged": tagged,
        "pagesize": max(1, min(int(pagesize), MAX_PAGESIZE)),
        "filter": FILTER,
    }
    if since_days:
        params["fromdate"] = int(time.time() - int(since_days) * 86400)
    return question_records(call("/search/advanced", params, timeout=timeout), site)


def top_questions(site: str, *, since_days: int = 1095, pagesize: int = 15,
                  timeout: float = 8.0) -> list[dict]:
    """The site's most-voted questions of the window (``/questions``)."""
    params = {"site": site, "order": "desc", "sort": "votes",
              "pagesize": max(1, min(int(pagesize), MAX_PAGESIZE)), "filter": FILTER,
              "fromdate": int(time.time() - int(since_days) * 86400)}
    return question_records(call("/questions", params, timeout=timeout), site)


def answer_excerpts(data: dict) -> dict[int, list[dict]]:
    """question_id -> [{text, score, accepted, author, author_url, link}] (best first)."""
    out: dict[int, list[dict]] = {}
    for item in (data or {}).get("items") or []:
        if not isinstance(item, dict) or not item.get("question_id"):
            continue
        owner = item.get("owner") or {}
        text = text_of(item.get("body"), 600)
        if not text:
            continue
        out.setdefault(int(item["question_id"]), []).append({
            "text": text,
            "score": item.get("score") if isinstance(item.get("score"), int) else 0,
            "accepted": bool(item.get("is_accepted")),
            "author": html.unescape(str(owner.get("display_name") or "")) or None,
            "author_url": owner.get("link") if isinstance(owner.get("link"), str) else None,
            "answer_id": item.get("answer_id"),
        })
    for answers in out.values():
        answers.sort(key=lambda a: (not a["accepted"], -(a["score"] or 0)))
    return out


def attach_answers(records: list[dict], site: str, *, per_question: int = 2,
                   max_questions: int = 20, timeout: float = 8.0) -> int:
    """Add the best answers to answered questions of ``site`` (ONE request).
    Returns how many questions received answers."""
    picks = [r for r in records if r.get("site") == site and r.get("question_id")
             and (r.get("answer_count") or 0) > 0][:max_questions]
    if not picks:
        return 0
    ids = ";".join(str(int(r["question_id"])) for r in picks)
    data = call(f"/questions/{ids}/answers", {
        "site": site, "order": "desc", "sort": "votes", "pagesize": 60, "filter": FILTER,
    }, timeout=timeout)
    by_question = answer_excerpts(data)
    attached = 0
    for record in picks:
        answers = by_question.get(int(record["question_id"])) or []
        if answers:
            base = record["source_url"].split("#")[0]
            record["answers"] = [
                {**a, "link": f"{base}#{a['answer_id']}" if a.get("answer_id") else base}
                for a in answers[:per_question]
            ]
            attached += 1
    return attached
