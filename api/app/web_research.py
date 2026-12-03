"""Paid web research providers: Tavily, Exa and Firecrawl.

Three key-managed, budgeted evidence sources that keep research supplied
when the free ones (YouTube quota, GDELT rate limits) are not answering:

    tavily     recent web search                POST https://api.tavily.com/search
    exa        semantic ("overlooked/adjacent") discovery
                                                POST https://api.exa.ai/search
    firecrawl  extraction of 1-2 top authoritative pages, only to enrich the
               summary of evidence already found
                                                POST https://api.firecrawl.dev/v2/scrape

Every search returns the normalized connector record (``connectors._record``).
Keys are resolved through ``keys.resolve`` (stored, encrypted, env fallback),
travel only in the ``Authorization`` header, and are never logged, stored on a
record or put in a URL.

Budgets, sized to stay inside the providers' free tiers: a per-run cap on
calls (``RunBudget``) and a per-day cap on billed units, ledgered in the
existing ``provider_usage.units`` column (``record_usage`` only adds
``requests`` for these providers, so the two never double count). A call
reserves its units atomically before it is made and is reconciled after it:
released when the provider explicitly refused it (an HTTP error status, or no
connection at all), adjusted to the provider's reported charge when it reports
one, and kept when the outcome is uncertain (a timeout mid-request). A
reservation that would cross either cap raises ``BudgetExhausted`` and no
request is sent.

Duplicate paid requests are not sent: an identical request (same provider,
same body) within ``REUSE_SECONDS`` reuses the stored result, which keeps its
ORIGINAL ``retrieved_at``. Concurrent identical requests in one process wait
for the first (single flight); across processes the stored result is shared
through ``global_settings`` (``webcache:<sha256>``, pruned on write). A reused
result spends no run budget and no daily units.
"""
from __future__ import annotations

import copy
import datetime
import email.utils
import hashlib
import http.client
import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait

from . import connectors, db
from .config import settings

PROVIDERS = ("tavily", "exa", "firecrawl")

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
EXA_SEARCH_URL = "https://api.exa.ai/search"
FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"

# Billed units reserved per call, before the provider reports its charge.
# Tavily: a `basic` search is 1 credit (`advanced` is 2; never used here).
# Exa: billed in dollars, so the ledger counts requests.
# Firecrawl: 1 credit per scraped page (markdown only; no paid add-ons).
UNIT_COST = {"tavily": 1, "exa": 1, "firecrawl": 1}

# Exa is for discovery of under-covered and adjacent material, which is not
# only this fortnight's news: its window is wider than the news window.
EXA_WINDOW_DAYS = 180
MAX_SUMMARY = 800


# --- errors -----------------------------------------------------------------

class ProviderRefused(RuntimeError):
    """A web research call that was not made or not answered usefully.

    ``reason`` uses the research failure vocabulary (``unauthorized``,
    ``budget_exhausted``, ``provider_error`` ...)."""

    reason = "provider_error"

    def __init__(self, message: str, *, reason: str | None = None):
        super().__init__(message)
        if reason:
            self.reason = reason


class BudgetExhausted(ProviderRefused):
    reason = "budget_exhausted"


# HTTP statuses that mean "the plan or the credits are used up", not a bad key:
# Exa 402, Tavily 432 (plan/key limit) and 433 (pay-as-you-go limit),
# Firecrawl 402 (payment required).
_BUDGET_STATUSES = (402, 432, 433)


def failure_detail(exc: BaseException) -> dict | None:
    """The research failure entry for errors this module knows better than the
    generic mapper; None means "use the generic mapping" (401/403 ->
    unauthorized, 429 -> rate_limited, URLError/timeout -> network)."""
    if isinstance(exc, ProviderRefused):
        return {"reason": exc.reason, "detail": f"{type(exc).__name__}: {exc}"[:200]}
    if isinstance(exc, urllib.error.HTTPError) and exc.code in _BUDGET_STATUSES:
        return {"reason": "budget_exhausted",
                "detail": f"provider plan or credit limit reached (HTTP {exc.code})"}
    return None


# --- credentials --------------------------------------------------------------

_configured_cache: dict = {}
_CONFIGURED_CACHE_SECONDS = 20.0


def invalidate_cache() -> None:
    _configured_cache.pop("value", None)


def configured_providers() -> dict[str, bool]:
    """Which of the three have a key: one ``resolve_many`` round trip, bounded
    to 0.2 s and cached briefly, so a slow credential store cannot delay a
    run's planning stage (same rule as ``intelligence``'s reddit/brave check)."""
    cached = _configured_cache.get("value")
    if cached and time.monotonic() - _configured_cache.get("at", 0.0) < _CONFIGURED_CACHE_SECONDS:
        return cached

    def _check() -> dict[str, bool]:
        from .keys import resolve_many

        values = resolve_many(PROVIDERS)
        return {p: bool(values.get(p)) for p in PROVIDERS}

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        result = pool.submit(_check).result(timeout=0.2)
    except Exception:
        result = {p: False for p in PROVIDERS}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    _configured_cache["value"] = result
    _configured_cache["at"] = time.monotonic()
    return result


def _key(provider: str, key: str | None) -> str:
    if key:
        return key
    from .keys import resolve

    value = resolve(provider)
    if not value:
        raise ProviderRefused(f"{provider}: no credentials", reason="unauthorized")
    return value


# --- budgets ------------------------------------------------------------------

def per_run_cap(provider: str) -> int:
    return max(0, int(getattr(settings, f"{provider}_per_run", 0) or 0))


def daily_cap(provider: str) -> int:
    field = {"tavily": "tavily_daily_credits", "exa": "exa_daily_requests",
             "firecrawl": "firecrawl_daily_credits"}[provider]
    return max(0, int(getattr(settings, field, 0) or 0))


class RunBudget:
    """Per-run call caps, shared by every lane of one research sweep."""

    def __init__(self, caps: dict[str, int] | None = None):
        self._caps = caps if caps is not None else {p: per_run_cap(p) for p in PROVIDERS}
        self._used: dict[str, int] = {}
        self._lock = threading.Lock()

    def take(self, provider: str) -> None:
        with self._lock:
            used = self._used.get(provider, 0)
            cap = self._caps.get(provider, 0)
            if used + 1 > cap:
                raise BudgetExhausted(
                    f"{provider}: per-run cap reached ({used}/{cap} calls this run)")
            self._used[provider] = used + 1

    def used(self, provider: str) -> int:
        return self._used.get(provider, 0)


def reserve_daily(provider: str, units: int) -> None:
    """Atomically add ``units`` to today's ledger unless that crosses the cap.

    One conditional upsert: two concurrent runs cannot both pass the check.
    Fails closed — an unreachable ledger spends nothing."""
    cap = daily_cap(provider)
    if units > cap:
        raise BudgetExhausted(f"{provider}: daily cap is {cap} unit(s)")
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO provider_usage (provider, day, requests, units) "
                    "VALUES (%s, current_date, 0, %s) "
                    "ON CONFLICT (provider, day) DO UPDATE SET "
                    "units = provider_usage.units + EXCLUDED.units "
                    "WHERE provider_usage.units + EXCLUDED.units <= %s "
                    "RETURNING units",
                    (provider, units, cap),
                )
                row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001 - fail closed, never spend unledgered
        raise BudgetExhausted(
            f"{provider}: usage ledger unavailable ({type(exc).__name__}); not spending"
        ) from exc
    if row is None:
        raise BudgetExhausted(f"{provider}: daily cap of {cap} unit(s) reached")


def adjust_daily(provider: str, delta: int) -> None:
    """Reconcile a reservation (negative releases). Never below zero; never fatal."""
    if not delta:
        return
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE provider_usage SET units = GREATEST(0, units + %s) "
                    "WHERE provider = %s AND day = current_date",
                    (int(delta), provider),
                )
    except Exception:
        pass


def _not_billed(exc: BaseException) -> bool:
    """True when the provider certainly did not process (and bill) the call."""
    if isinstance(exc, urllib.error.HTTPError):
        return True
    # Refused before sending, or never connected: nothing reached the provider.
    return isinstance(exc, connectors.UnsafeDestination)


def _metered(provider: str, budget: RunBudget | None, call):
    """Reserve -> call -> reconcile. ``call`` returns (result, charged_units|None)."""
    budget = budget if budget is not None else RunBudget()
    budget.take(provider)
    units = UNIT_COST[provider]
    reserve_daily(provider, units)
    try:
        result, charged = call()
    except BaseException as exc:
        if _not_billed(exc):
            adjust_daily(provider, -units)
        raise
    if charged is not None and charged != units:
        adjust_daily(provider, int(charged) - units)
    return result


# --- reuse of identical requests ---------------------------------------------------

REUSE_SECONDS = max(0, int(os.environ.get("WEB_RESEARCH_REUSE_SECONDS", "1800") or 0))
_CACHE_PREFIX = "webcache:"
_flight_locks: dict[str, threading.Lock] = {}
_flight_guard = threading.Lock()


def reuse_key(provider: str, body: dict) -> str:
    """Identity of one paid request. The credential is not part of it (it
    travels in a header), so a key rotation does not defeat reuse."""
    raw = json.dumps({"p": provider, "b": body}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def _cache_read(key: str) -> list[dict] | None:
    """A stored result younger than ``REUSE_SECONDS``, or None. Bounded: a
    slow database means "not cached", never a stalled research lane."""
    rows = connectors.bounded_read(
        "SELECT value FROM global_settings WHERE key = %s", (_CACHE_PREFIX + key,))
    if not rows:
        return None
    try:
        stored = json.loads(rows[0][0])
    except (TypeError, ValueError):
        return None
    if float(stored.get("expires_at") or 0) < time.time():
        return None
    records = stored.get("records")
    return records if isinstance(records, list) else None


def _cache_write(key: str, records: list[dict]) -> None:
    value = json.dumps({"expires_at": time.time() + REUSE_SECONDS,
                        "stored_at": time.time(), "records": records}, default=str)
    connectors.background_write(
        "WITH pruned AS (DELETE FROM global_settings WHERE key LIKE 'webcache:%%' "
        "AND (value::jsonb->>'expires_at')::float8 < extract(epoch from now())) "
        "INSERT INTO global_settings (key, value) VALUES (%s, %s) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (_CACHE_PREFIX + key, value),
    )


def _flight_lock(key: str) -> threading.Lock:
    with _flight_guard:
        lock = _flight_locks.get(key)
        if lock is None:
            if len(_flight_locks) > 2000:
                _flight_locks.clear()
            lock = _flight_locks[key] = threading.Lock()
        return lock


def _reused(provider: str, body: dict, fetch) -> list[dict]:
    """Serve an identical recent request from storage, else ``fetch()`` once
    and store its records. Returned records are copies (callers mutate them)."""
    if REUSE_SECONDS <= 0:
        return fetch()
    key = reuse_key(provider, body)
    with _flight_lock(key):
        hit = _cache_read(key)
        if hit is not None:
            connectors._status(provider, True, f"{len(hit)} result(s), reused from an "
                               f"identical request in the last {REUSE_SECONDS // 60} min")
            out = copy.deepcopy(hit)
            for record in out:
                record["reused"] = True
            return out
        records = fetch()
        _cache_write(key, records)
        return copy.deepcopy(records)


# --- transport ------------------------------------------------------------------

def _post_json(url: str, body: dict, api_key: str, timeout: float,
               provider: str) -> dict:
    """POST JSON over the same pinned, validated connection the GET connectors
    use. No redirect is followed (a POST carrying a key never leaves the
    provider's host), the response is capped at ``connectors.MAX_BYTES``, and
    an error status raises ``HTTPError`` without the key or a query string."""
    connectors.validate_destination(url)
    parsed = urllib.parse.urlparse(url)
    payload = json.dumps(body).encode()
    headers = {
        "User-Agent": connectors.USER_AGENT,
        "Accept": "application/json",
        "Accept-Encoding": "identity",
        "Content-Type": "application/json",
        "Content-Length": str(len(payload)),
        "Authorization": f"Bearer {api_key}",
    }
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    sock = connectors._pin_connect(parsed, timeout)
    connection = http.client.HTTPConnection(parsed.hostname, port, timeout=timeout)
    connection.sock = sock
    try:
        connection.request("POST", parsed.path or "/", body=payload, headers=headers)
        response = connection.getresponse()
        status = response.status
        raw = response.read(connectors.MAX_BYTES + 1)
        reason, resp_headers = response.reason, response.headers
    finally:
        connection.close()
    if 300 <= status < 400:
        exc = urllib.error.HTTPError(f"https://{parsed.hostname}{parsed.path}", status,
                                     "unexpected redirect", resp_headers, None)
        connectors._note_http(provider, exc)
        raise exc
    if status >= 400:
        exc = urllib.error.HTTPError(f"https://{parsed.hostname}{parsed.path}", status,
                                     reason or "error", resp_headers, io.BytesIO(raw[:4000]))
        connectors._note_http(provider, exc)
        raise exc
    if len(raw) > connectors.MAX_BYTES:
        raise ProviderRefused(f"{provider}: response too large")
    try:
        data = json.loads(raw or b"null")
    except ValueError as exc:
        raise ProviderRefused(f"{provider}: response is not JSON") from exc
    if not isinstance(data, dict):
        raise ProviderRefused(f"{provider}: unexpected response shape")
    return data


# --- helpers ----------------------------------------------------------------------

def _iso(value) -> str | None:
    """A provider date as ISO-8601 UTC, or None. Never guessed."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    try:
        parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = email.utils.parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc).isoformat()


def _clean(text) -> str:
    return " ".join(str(text or "").split())


_MD_IMAGE = re.compile(r"!\[[^\]]{0,300}\]\([^)]{0,600}\)")
_MD_LINK = re.compile(r"\[([^\]]{0,300})\]\([^)]{0,600}\)")
_MD_LEAD = re.compile(r"^\s*(?:#{1,6}|>|[*+-]|\d+[.)])\s+", re.M)
_MD_EMPH = re.compile(r"\*{1,3}|_{2,3}|`+|~~")


def markdown_excerpt(markdown: str, limit: int = MAX_SUMMARY) -> str:
    """The page's first substantive prose paragraphs as plain text."""
    out: list[str] = []
    size = 0
    for block in re.split(r"\n\s*\n", markdown or ""):
        if block.count("|") > 2:
            continue  # a table, not prose
        text = _MD_IMAGE.sub(" ", block)
        text = _MD_LINK.sub(r"\1", text)
        text = _MD_LEAD.sub("", text)
        text = _MD_EMPH.sub("", text)
        text = _clean(text)
        # Navigation crumbs, captions and buttons are short; prose is not.
        if len(text) < 80 or text.count(" ") < 10:
            continue
        out.append(text)
        size += len(text) + 1
        if size >= limit:
            break
    return " ".join(out)[:limit].strip()


# --- providers ----------------------------------------------------------------------

def tavily_search(query: str, max_results: int = 5, timeout: float = 10,
                  days: int | None = None, *, budget: RunBudget | None = None,
                  key: str | None = None) -> list[dict]:
    """Recent web search. ``days`` limits results to pages published since
    then (sent as ``start_date``; Tavily's old ``days`` field is no longer in
    its spec). ``search_depth`` is pinned to ``basic`` (1 credit)."""
    query = _clean(query)[:400]
    if not query:
        return []
    api_key = _key("tavily", key)
    body: dict = {
        "query": query,
        "search_depth": "basic",
        "topic": "general",
        "max_results": max(1, min(int(max_results), 20)),
        "include_answer": False,
        "include_raw_content": False,
        "include_images": False,
        "include_published_date": True,
        "include_usage": True,
    }
    if days:
        since = datetime.date.today() - datetime.timedelta(days=int(days))
        body["start_date"] = since.isoformat()

    def call():
        data = _post_json(TAVILY_SEARCH_URL, body, api_key, timeout, "tavily")
        charged = (data.get("usage") or {}).get("credits")
        return data, (int(charged) if isinstance(charged, (int, float)) else None)

    return _reused("tavily", body,
                   lambda: _tavily_records(_metered("tavily", budget, call)))


def _tavily_records(data: dict) -> list[dict]:
    results = data.get("results") or []
    connectors._status("tavily", True, f"{len(results)} result(s)")
    out = []
    for item in results:
        if not isinstance(item, dict):
            continue
        url, title = item.get("url"), _clean(item.get("title"))
        if not (url and title):
            continue
        out.append(connectors._record(
            "tavily", "search", url, title,
            summary=_clean(item.get("content")) or None,
            published_at=_iso(item.get("published_date")),
        ))
    return out


def exa_search(query: str, max_results: int = 5, timeout: float = 10,
               start_published_date=None, *, budget: RunBudget | None = None,
               key: str | None = None) -> list[dict]:
    """Semantic search (``type: auto``) with short highlights as the summary.
    ``start_published_date`` is a date, datetime or ISO string."""
    query = _clean(query)[:400]
    if not query:
        return []
    api_key = _key("exa", key)
    body: dict = {
        "query": query,
        "type": "auto",
        "numResults": max(1, min(int(max_results), 10)),
        "contents": {"highlights": {"maxCharacters": 600}},
    }
    if start_published_date:
        value = start_published_date
        if isinstance(value, datetime.datetime):
            value = value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        elif isinstance(value, datetime.date):
            value = value.isoformat() + "T00:00:00.000Z"
        body["startPublishedDate"] = str(value)

    def call():
        return _post_json(EXA_SEARCH_URL, body, api_key, timeout, "exa"), None

    return _reused("exa", body, lambda: _exa_records(_metered("exa", budget, call)))


def _exa_records(data: dict) -> list[dict]:
    results = data.get("results") or []
    connectors._status("exa", True, f"{len(results)} result(s)")
    out = []
    for item in results:
        if not isinstance(item, dict):
            continue
        url, title = item.get("url"), _clean(item.get("title"))
        if not (url and title):
            continue
        highlights = item.get("highlights") or []
        summary = (
            _clean(item.get("summary"))
            or _clean(" … ".join(h for h in highlights if isinstance(h, str)))
            or _clean(item.get("text"))
        )
        out.append(connectors._record(
            "exa", "search", url, title,
            external_id=str(item["id"])[:200] if item.get("id") else None,
            summary=summary[:MAX_SUMMARY] or None,
            published_at=_iso(item.get("publishedDate")),
        ))
    return out


def firecrawl_extract(url: str, timeout: float = 15, *,
                      budget: RunBudget | None = None,
                      key: str | None = None) -> list[dict]:
    """Main content of one public page, as a single record whose summary is
    the page's own description or first prose paragraphs. Empty when the page
    itself answered with an error or has no title."""
    connectors.validate_destination(url)  # never hand a private URL onward
    api_key = _key("firecrawl", key)
    # Firecrawl's own timeout (ms) ends before ours, so a slow page is
    # reported by the provider instead of cutting the connection.
    remote_ms = int(max(1.0, float(timeout) - 2.0) * 1000)
    body = {
        "url": url,
        "formats": ["markdown"],
        "onlyMainContent": True,
        "timeout": max(1000, min(remote_ms, 300000)),
    }

    def call():
        return _post_json(FIRECRAWL_SCRAPE_URL, body, api_key, timeout, "firecrawl"), None

    # The remote timeout is transport, not identity: the same page is the same request.
    identity = {k: v for k, v in body.items() if k != "timeout"}
    return _reused("firecrawl", identity,
                   lambda: _firecrawl_records(_metered("firecrawl", budget, call), url))


def _firecrawl_records(data: dict, url: str) -> list[dict]:
    if not data.get("success", True):
        raise ProviderRefused(f"firecrawl: {_clean(data.get('error'))[:150] or 'scrape failed'}")
    page = data.get("data") or {}
    meta = page.get("metadata") or {}
    status = meta.get("statusCode")
    if isinstance(status, int) and status >= 400:
        connectors._status("firecrawl", True, f"page answered http {status}")
        return []
    title = _clean(meta.get("title") or meta.get("ogTitle"))
    if not title:
        connectors._status("firecrawl", True, "page has no title")
        return []
    description = _clean(meta.get("description") or meta.get("ogDescription"))
    excerpt = markdown_excerpt(page.get("markdown") or "")
    summary = excerpt if len(excerpt) > len(description) else description
    published = None
    for field in ("publishedTime", "article:published_time", "datePublished"):
        published = _iso(meta.get(field))
        if published:
            break
    connectors._status("firecrawl", True, "1 page extracted")
    return [connectors._record(
        "firecrawl", "scrape", meta.get("sourceURL") or url, title,
        summary=summary or None, published_at=published,
    )]


# --- research integration -------------------------------------------------------------

def plan_sources() -> tuple[list[dict], list[dict]]:
    """(planned, skipped) source-plan entries for the three providers."""
    configured = configured_providers()
    reasons = {
        "tavily": ("recent web coverage of the subject (Tavily, at most "
                   f"{per_run_cap('tavily')} searches per run)", "facts"),
        "exa": ("semantic discovery of overlooked and adjacent angles (Exa, at "
                f"most {per_run_cap('exa')} searches per run)", "facts"),
        "firecrawl": ("reads the top 1-2 authoritative pages to enrich their "
                      f"summaries (Firecrawl, at most {per_run_cap('firecrawl')} "
                      "pages per run)", "facts"),
    }
    sources: list[dict] = []
    skipped: list[dict] = []
    for provider in PROVIDERS:
        if not configured.get(provider):
            skipped.append({"source": provider, "reason": "no credentials"})
        elif not (per_run_cap(provider) and daily_cap(provider)):
            skipped.append({"source": provider, "reason": "budget set to 0 (disabled)"})
        else:
            reason, role = reasons[provider]
            sources.append({"source": provider, "reason": reason, "role": role,
                            "provider": provider})
    return sources, skipped


def exa_queries(topic_name: str) -> list[str]:
    """Natural-language prompts for Exa's neural index: what is under-covered
    about the subject, and what sits next to it."""
    name = _clean(re.sub(r"[?!\"“”]", " ", topic_name or ""))
    if not name:
        return []
    return [
        f"an in-depth analysis of an overlooked or underreported aspect of {name}",
        f"a lesser-known topic closely related to {name} that experts discuss",
    ]


def lanes(topic: dict, queries: list[str], *, timeout: float, window_days: int,
          budget: RunBudget, planned: set[str]) -> list[tuple[str, str, object]]:
    """``collect_evidence`` tasks (key, provider, callable) for Tavily and Exa,
    never more than the per-run cap of each."""
    tasks: list[tuple[str, str, object]] = []
    if "tavily" in planned:
        for query in queries[:per_run_cap("tavily")]:
            tasks.append(("tavily", "tavily",
                          lambda q=query: tavily_search(q, max_results=5, timeout=timeout,
                                                        days=window_days, budget=budget)))
    if "exa" in planned:
        since = datetime.date.today() - datetime.timedelta(days=EXA_WINDOW_DAYS)
        for query in exa_queries(topic.get("name") or "")[:per_run_cap("exa")]:
            tasks.append(("exa", "exa",
                          lambda q=query: exa_search(q, max_results=5, timeout=timeout,
                                                     start_published_date=since,
                                                     budget=budget)))
    return tasks


def enrich_top(records: list[dict], *, timeout: float, remaining: float,
               budget: RunBudget, scan: int = 8) -> list[tuple[str, object]]:
    """Firecrawl the top authoritative records (at most the per-run cap) and
    replace their summary when the page yields a longer one. The record keeps
    its own provider, URL and fingerprint; ``enriched_by`` marks the change.

    Bounded by ``remaining`` seconds. Returns one outcome per attempted page:
    ("ok", record) | ("error", exception) | ("timeout", url)."""
    limit = per_run_cap("firecrawl")
    picks = [r for r in records[:scan]
             if str(r.get("source_url") or "").startswith(("http://", "https://"))
             and connectors.is_authoritative(r)][:limit]
    if not picks or remaining < 3:
        return []
    per_call = max(3.0, min(float(timeout), remaining))
    pool = ThreadPoolExecutor(max_workers=len(picks))
    outcomes: list[tuple[str, object]] = []
    try:
        futures = {pool.submit(firecrawl_extract, r["source_url"], per_call,
                               budget=budget): r for r in picks}
        done, _pending = wait(list(futures), timeout=remaining)
        for future, record in futures.items():
            if future not in done:
                future.cancel()
                outcomes.append(("timeout", record["source_url"]))
                continue
            try:
                got = future.result()
            except Exception as exc:  # noqa: BLE001 - reported by the caller
                outcomes.append(("error", exc))
                continue
            summary = (got[0].get("summary") if got else None) or ""
            if len(summary) > len(record.get("summary") or ""):
                record["summary"] = summary[:MAX_SUMMARY]
                record["enriched_by"] = "firecrawl"
            outcomes.append(("ok", record))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return outcomes
