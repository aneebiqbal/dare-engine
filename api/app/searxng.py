"""Optional private SearXNG meta-search: keyless web discovery we host ourselves.

Contract (https://docs.searxng.org/dev/search_api.html): ``GET /search`` with
``q``, ``format=json``, ``engines``, ``categories``, ``language``,
``time_range`` (day | month | year), ``pageno`` and ``safesearch``. The JSON
format must be enabled under ``search.formats`` in the instance's
``settings.yml``, or the instance answers 403.

Rules this module enforces, not just documents:

* **Private instances only.** ``SEARXNG_URL`` must resolve to loopback, a
  private (RFC 1918 / ULA) or a CGNAT/tailnet address. A public SearXNG
  instance is refused by construction, as are link-local and metadata
  addresses. The resolved address is pinned for the connection, so a DNS
  answer cannot change between the check and the request.
* **Authenticated internal gateway.** When ``SEARXNG_TOKEN`` is set it is sent
  as a bearer token to the internal gateway that fronts SearXNG
  (``deploy/searxng/Caddyfile``). The value is read from the environment and
  never logged or returned.
* **Approved engines only.** Every request names its engines explicitly, taken
  from the allowlist (``SEARXNG_ENGINES``, default ``DEFAULT_ENGINES``). Query
  syntax that would route around it (``!bang``, ``!!`` external bangs and
  ``:lang`` overrides) is stripped before the query leaves this process.
* **Engine circuit breakers.** SearXNG reports ``unresponsive_engines``. An
  engine that fails ``ENGINE_STRIKES`` times in a row is left out of requests
  until its cooldown passes; one that answered with a CAPTCHA, an access denial
  or a rate limit is left out at once for longer. Nothing here retries around
  a block: an upstream that says no is simply not asked.
* Bounded: wall-clock timeout, response-size cap, no redirects, result cache.
"""
from __future__ import annotations

import datetime
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse

from . import connectors
from .config import settings

PROVIDER = "searxng"

# Engines whose upstreams publish an API or explicitly permit programmatic
# queries. General-web engines that scrape a commercial results page (Google,
# Bing, DuckDuckGo, Brave, Startpage, ...) are deliberately absent: their terms
# restrict automated querying. An operator may extend the list explicitly with
# SEARXNG_ENGINES and takes responsibility for those upstreams' terms.
DEFAULT_ENGINES: tuple[str, ...] = (
    "wikipedia", "wikidata", "wikinews",
    "arxiv", "crossref", "openalex", "semantic scholar", "pubmed",
    "github", "stackoverflow", "superuser", "askubuntu",
)
QUESTION_ENGINES: tuple[str, ...] = ("stackoverflow", "superuser", "askubuntu")
CODE_ENGINES: tuple[str, ...] = ("github",)
SCHOLARLY_ENGINES: tuple[str, ...] = ("arxiv", "crossref", "openalex",
                                      "semantic scholar", "pubmed")
# Owner decision: Hacker News is never used as a source (connectors.DISABLED_PROVIDERS).
NEVER_ENGINES = frozenset({"hackernews"})

TIME_RANGES = ("day", "month", "year")
# Measured 2026-12-05 against the pinned image: with ``time_range`` set,
# SearXNG drops every engine without time-range support, and none of the
# approved API engines has it (101 results without, 0 with). The window is
# therefore applied here, on each result's publishedDate; an undated result is
# dropped because its recency cannot be shown.
_WINDOW_DAYS = {"day": 1, "month": 31, "year": 366}
MAX_QUERY = 300
MAX_RESULTS = 30
MAX_BYTES = 2_000_000
ENGINE_STRIKES = 2
ENGINE_COOLDOWN = 600.0
# A CAPTCHA, an access denial or a rate limit is the upstream saying no; it is
# respected for an hour, never worked around.
ENGINE_BLOCK_COOLDOWN = 3600.0
_BLOCK_WORDS = ("captcha", "access denied", "too many request", "429", "403", "forbidden")

_LANGUAGE = re.compile(r"^(?:all|auto|[a-z]{2,3}(?:-[A-Za-z]{2,4})?)$")
_DOMAIN = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_TRACKING = re.compile(r"^(?:utm_[a-z]+|fbclid|gclid|mc_[a-z]+|ref|ref_src)$", re.I)


class SearxngError(RuntimeError):
    """A classified SearXNG failure. ``kind`` is one of: not_configured,
    unsafe_instance, invalid_input, unavailable, misconfigured, unauthorized,
    rate_limited, network, provider_error."""

    def __init__(self, message: str, kind: str = "provider_error"):
        super().__init__(message)
        self.kind = kind


# --- configuration --------------------------------------------------------------

def configured() -> bool:
    return bool((getattr(settings, "searxng_url", "") or "").strip())


def allowlist() -> tuple[str, ...]:
    raw = (getattr(settings, "searxng_engines", "") or "").strip()
    names = [n.strip().lower() for n in raw.split(",")] if raw else list(DEFAULT_ENGINES)
    out: list[str] = []
    for name in names:
        if name and name not in NEVER_ENGINES and name not in out:
            out.append(name)
    return tuple(out)


def _private_address(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback:  # before is_reserved: IPv6 ::1 sits inside reserved ::/8
        return True
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return False
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT:
        return True
    return bool(ip.is_private) and not ip.is_global


def _resolve_private(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise SearxngError(f"SearXNG host does not resolve: {host}", "network") from exc
    addresses: list[str] = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not _private_address(ip):
            raise SearxngError(
                "SEARXNG_URL must point at a private instance (loopback, private "
                f"network or tailnet); {host} resolves to {ip}", "unsafe_instance")
        if str(ip) not in addresses:
            addresses.append(str(ip))
    if not addresses:
        raise SearxngError(f"SearXNG host does not resolve: {host}", "network")
    return addresses


def instance() -> urllib.parse.ParseResult:
    """The configured instance, validated. Raises ``SearxngError``."""
    raw = (getattr(settings, "searxng_url", "") or "").strip()
    if not raw:
        raise SearxngError("no private SearXNG instance is configured (SEARXNG_URL)",
                           "not_configured")
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SearxngError("SEARXNG_URL must be an http(s) URL", "unsafe_instance")
    if parsed.username or parsed.password:
        raise SearxngError("SEARXNG_URL must not embed credentials; use SEARXNG_TOKEN",
                           "unsafe_instance")
    if parsed.query or parsed.fragment:
        raise SearxngError("SEARXNG_URL must not carry a query or fragment",
                           "unsafe_instance")
    return parsed


# --- per-engine circuit breakers ------------------------------------------------

_lock = threading.Lock()
_engine_strikes: dict[str, int] = {}
_engine_open: dict[str, dict] = {}
_cache: dict[str, tuple[float, dict]] = {}


def reset_state() -> None:
    """Forget breakers and cache (tests, and an operator after fixing engines)."""
    with _lock:
        _engine_strikes.clear()
        _engine_open.clear()
        _cache.clear()


def _engine_closed(name: str, now: float) -> bool:
    entry = _engine_open.get(name)
    if not entry:
        return True
    if entry["until"] <= now:
        _engine_open.pop(name, None)
        _engine_strikes.pop(name, None)
        return True
    return False


def note_engines(unresponsive, answered: set[str], now: float | None = None) -> None:
    """Fold one response's engine outcomes into the breakers."""
    now = time.monotonic() if now is None else now
    with _lock:
        for name in answered:
            _engine_strikes.pop(name, None)
            _engine_open.pop(name, None)
        for pair in unresponsive or []:
            if not isinstance(pair, (list, tuple)) or not pair:
                continue
            name = str(pair[0]).lower()
            reason = " ".join(str(pair[1] if len(pair) > 1 else "").split())[:160]
            blocked = any(word in reason.lower() for word in _BLOCK_WORDS)
            strikes = _engine_strikes.get(name, 0) + 1
            _engine_strikes[name] = strikes
            if blocked or strikes >= ENGINE_STRIKES:
                cooldown = ENGINE_BLOCK_COOLDOWN if blocked else ENGINE_COOLDOWN
                _engine_open[name] = {
                    "until": now + cooldown, "reason": reason or "unresponsive",
                    "kind": "blocked" if blocked else "unresponsive",
                }


def engine_state(now: float | None = None) -> list[dict]:
    now = time.monotonic() if now is None else now
    out = []
    with _lock:
        for name in allowlist():
            closed = _engine_closed(name, now)
            entry = _engine_open.get(name) or {}
            out.append({
                "engine": name,
                "state": "closed" if closed else "open",
                "strikes": _engine_strikes.get(name, 0),
                "reason": None if closed else entry.get("reason"),
                "kind": None if closed else entry.get("kind"),
                "retry_in_seconds": None if closed else round(entry["until"] - now),
            })
    return out


def active_engines(requested=None, now: float | None = None) -> tuple[list[str], list[dict]]:
    """(engines to ask, engines skipped with the reason)."""
    now = time.monotonic() if now is None else now
    allowed = allowlist()
    wanted = [e.lower() for e in requested] if requested else list(allowed)
    use, skipped = [], []
    with _lock:
        for name in wanted:
            if name not in allowed:
                skipped.append({"engine": name, "reason": "not on the approved engine list"})
            elif not _engine_closed(name, now):
                entry = _engine_open[name]
                skipped.append({"engine": name,
                                "reason": f"circuit open: {entry['reason']}"})
            elif name not in use:
                use.append(name)
    return use, skipped


# --- query and result hygiene ---------------------------------------------------

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_query(query: str) -> str:
    """The words of a query without engine-routing syntax.

    ``!go``/``!!w`` bangs and ``:de`` language prefixes would let a query pick
    engines or languages outside the approved list; they are removed."""
    text = _CONTROL.sub(" ", str(query or ""))
    words = [w for w in text.split() if not w.startswith(("!", ":"))]
    return " ".join(words)[:MAX_QUERY].strip()


def normalize_url(url: str) -> str:
    """One key per page: scheme/host case, ``www.``, fragment, tracking
    parameters and a trailing slash do not make a second result."""
    parsed = urllib.parse.urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    query = urllib.parse.urlencode(sorted(
        (k, v) for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if not _TRACKING.match(k)))
    path = parsed.path.rstrip("/") or "/"
    return f"{host}{path}" + (f"?{query}" if query else "")


def _host_in(url: str, domain: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


def _iso(value) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        dt = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.isoformat()


def parse_results(data: dict, *, domain: str | None = None,
                  limit: int = MAX_RESULTS) -> list[dict]:
    """SearXNG JSON → evidence records, deduplicated by normalized URL."""
    own_host = (urllib.parse.urlparse(getattr(settings, "searxng_url", "") or "").hostname
                or "").lower() or None
    out: list[dict] = []
    seen: dict[str, dict] = {}
    for item in (data or {}).get("results") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        title = " ".join(str(item.get("title") or "").split())
        if not url.startswith(("http://", "https://")) or not title:
            continue
        if domain and not _host_in(url, domain):
            continue
        if own_host and (urllib.parse.urlparse(url).hostname or "").lower() == own_host:
            continue  # the instance's own pages (/preferences, /stats) are not results
        engines = item.get("engines") or ([item["engine"]] if item.get("engine") else [])
        engines = sorted({str(e).lower() for e in engines if e})
        key = normalize_url(url)
        if key in seen:
            merged = set(seen[key].get("engines") or []) | set(engines)
            seen[key]["engines"] = sorted(merged)
            continue
        record = connectors._record(
            PROVIDER, "search", url, title,
            summary=" ".join(str(item.get("content") or "").split()) or None,
            published_at=_iso(item.get("publishedDate") or item.get("pubdate")),
        )
        record["engines"] = engines
        record["category"] = item.get("category")
        score = item.get("score")
        record["engine_score"] = float(score) if isinstance(score, (int, float)) else None
        seen[key] = record
        out.append(record)
        if len(out) >= limit:
            break
    return out


def within_window(records: list[dict], days: int,
                  now: datetime.datetime | None = None) -> tuple[list[dict], int]:
    """(records published within ``days``, how many undated were dropped)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=days)
    kept, undated = [], 0
    for record in records:
        published = record.get("published_at")
        if not published:
            undated += 1
            continue
        try:
            when = datetime.datetime.fromisoformat(published)
        except ValueError:
            undated += 1
            continue
        if when >= cutoff:
            kept.append(record)
    return kept, undated


_QUERY_STOP = {
    "the", "and", "for", "with", "from", "into", "that", "this", "what", "why", "how",
    "who", "whom", "when", "where", "which", "does", "did", "are", "was", "were", "can",
    "could", "should", "would", "will", "your", "you", "our", "their", "about", "there",
    "best", "way", "ways", "get", "make", "use", "using", "vs", "versus", "not", "any",
}


def query_terms(query: str) -> list[str]:
    """The distinctive words of a query (lowercase, 3+ letters, no filler)."""
    out: list[str] = []
    for word in re.findall(r"[a-z0-9][a-z0-9+#.\-]*", (query or "").lower()):
        word = word.strip(".-")
        if len(word) >= 3 and word not in _QUERY_STOP and word not in out:
            out.append(word)
    return out[:8]


def relevant_to(record: dict, terms: list[str]) -> bool:
    """Most of the query's distinctive words appear in the title or summary.

    Measured 2026-12-05: the approved scholarly engines treat a question as a
    bag of words ("stutter" matched speech-therapy papers for a video-export
    question). Two of three words, three of five, are required; a one-word
    query needs that word."""
    if not terms:
        return True
    text = f"{record.get('title') or ''} {record.get('summary') or ''}".lower()
    hits = sum(1 for t in terms
               if re.search(rf"\b{re.escape(t)}(?:s|es|ed|ing)?\b", text))
    need = min(len(terms), max(2, -(-len(terms) * 3 // 5)))
    return hits >= need


# --- transport -----------------------------------------------------------------

def _connect(parsed: urllib.parse.ParseResult, timeout: float):
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    last: Exception | None = None
    for ip in _resolve_private(parsed.hostname)[:2]:
        sock = None
        try:
            sock = socket.create_connection((ip, port), timeout=timeout)
            if parsed.scheme == "https":
                sock = ssl.create_default_context().wrap_socket(
                    sock, server_hostname=parsed.hostname)
            return sock
        except (OSError, ssl.SSLError) as exc:
            last = exc
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    raise SearxngError(f"could not connect to the SearXNG gateway: {last}", "network")


def _get(path: str, params: dict | None, timeout: float) -> tuple[int, bytes]:
    parsed = instance()
    base = parsed.path.rstrip("/")
    target = f"{base}{path}"
    if params:
        target += "?" + urllib.parse.urlencode(params)
    # Accept-Language is always sent: SearXNG's optional bot limiter rejects a
    # /search without one. Keep the limiter off on the private instance (or
    # list the gateway in pass_ip): it also rejects Accept-Encoding identity.
    language = str((params or {}).get("language") or "en")
    headers = {"Accept": "application/json", "User-Agent": connectors.USER_AGENT,
               "Accept-Encoding": "identity", "Accept-Language": language}
    token = (getattr(settings, "searxng_token", "") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    sock = _connect(parsed, timeout)
    sock.settimeout(timeout)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    conn = http.client.HTTPConnection(parsed.hostname, port, timeout=timeout)
    conn.sock = sock
    try:
        conn.request("GET", target, headers=headers)
        response = conn.getresponse()
        body = response.read(MAX_BYTES + 1)
        status = response.status
    except (OSError, http.client.HTTPException) as exc:
        raise SearxngError(f"SearXNG request failed: {type(exc).__name__}", "network") from None
    finally:
        conn.close()
    if len(body) > MAX_BYTES:
        raise SearxngError("SearXNG response exceeded the size cap", "provider_error")
    return status, body


def _classify(status: int, body: bytes) -> SearxngError:
    text = body[:400].decode("utf-8", "replace").lower()
    if status in (301, 302, 303, 307, 308):
        return SearxngError("SearXNG redirected; redirects are not followed", "misconfigured")
    if status == 401:
        return SearxngError("the SearXNG gateway refused the token", "unauthorized")
    if status == 403 and "format" in text:
        return SearxngError("the instance does not allow format=json "
                            "(enable it under search.formats)", "misconfigured")
    if status == 403:
        return SearxngError("the SearXNG gateway refused the request (403)", "unauthorized")
    if status == 429:
        return SearxngError("the SearXNG instance rate limited this client", "rate_limited")
    return SearxngError(f"SearXNG answered HTTP {status}", "provider_error")


# --- search --------------------------------------------------------------------

def _cache_get(key: str) -> dict | None:
    ttl = float(getattr(settings, "searxng_cache_seconds", 900) or 0)
    with _lock:
        hit = _cache.get(key)
    if not hit or ttl <= 0 or time.monotonic() - hit[0] > ttl:
        return None
    value = dict(hit[1])
    value["records"] = connectors.copy_records(value["records"], reused=True)
    value["cached"] = True
    return value


def _cache_put(key: str, value: dict) -> None:
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = (time.monotonic(), {**value, "records": connectors.copy_records(value["records"])})


def search(query: str, *, engines=None, categories=None, language: str | None = None,
           time_range: str | None = None, domain: str | None = None,
           max_results: int = 10, timeout: float | None = None,
           safesearch: int = 1) -> dict:
    """One bounded search. Returns ``{"records", "engines_used",
    "engines_skipped", "unresponsive", "cached"}``; raises ``SearxngError``."""
    q = sanitize_query(query)
    if not q:
        raise SearxngError("the query is empty after removing engine syntax", "invalid_input")
    if language and not _LANGUAGE.match(language):
        raise SearxngError(f"unsupported language code: {language!r}", "invalid_input")
    if time_range and time_range not in TIME_RANGES:
        raise SearxngError(f"time_range must be one of {', '.join(TIME_RANGES)}",
                           "invalid_input")
    domain = (domain or "").strip().lower() or None
    if domain and not _DOMAIN.match(domain):
        raise SearxngError(f"not a domain name: {domain!r}", "invalid_input")
    instance()  # configuration errors surface before any breaker or cache work
    info = connectors.unavailable(PROVIDER)
    if info:
        raise SearxngError(info["detail"], "unavailable")
    use, skipped = active_engines(engines)
    if not use:
        raise SearxngError("no approved SearXNG engine is available right now",
                           "unavailable")
    limit = max(1, min(int(max_results or 10), MAX_RESULTS))
    params = {"q": f"{q} site:{domain}" if domain else q, "format": "json",
              "engines": ",".join(use), "pageno": 1,
              "safesearch": max(0, min(int(safesearch), 2))}
    if categories:
        params["categories"] = ",".join(str(c) for c in categories)
    if language:
        params["language"] = language
    key = hashlib.sha256(json.dumps([params, limit, time_range], sort_keys=True).encode()).hexdigest()
    cached = _cache_get(key)
    if cached is not None:
        cached["engines_skipped"] = skipped
        return cached
    wait = float(timeout or getattr(settings, "searxng_timeout", 8.0) or 8.0)
    left = connectors.remaining_time()
    if left is not None:
        if left < 0.5:
            raise SearxngError("the caller's deadline passed before SearXNG was asked",
                               "unavailable")
        wait = min(wait, left)
    try:
        status, body = _get("/search", params, max(0.5, wait))
    except SearxngError as exc:
        if exc.kind == "network":
            connectors.note_network_failure(PROVIDER, str(exc))
        connectors._status(PROVIDER, False, str(exc)[:200], kind=exc.kind)
        raise
    if status != 200:
        exc = _classify(status, body)
        connectors._status(PROVIDER, False, f"http {status}", http_status=status,
                           kind=exc.kind, reason=str(exc))
        raise exc
    try:
        data = json.loads(body)
    except ValueError:
        connectors._status(PROVIDER, False, "non-JSON response", kind="provider_error")
        raise SearxngError("SearXNG returned a non-JSON response", "provider_error") from None
    records = parse_results(data, domain=domain, limit=MAX_RESULTS * 4)
    answered = {e for r in records for e in (r.get("engines") or [])}
    undated = 0
    if time_range:
        records, undated = within_window(records, _WINDOW_DAYS[time_range])
    records = records[:limit]
    unresponsive = [
        {"engine": str(p[0]).lower(), "reason": " ".join(str(p[1] if len(p) > 1 else "").split())[:160]}
        for p in (data.get("unresponsive_engines") or [])
        if isinstance(p, (list, tuple)) and p
    ]
    note_engines(data.get("unresponsive_engines"), answered)
    connectors.note_provider_ok(PROVIDER)
    connectors._status(PROVIDER, True, f"{len(records)} result(s)")
    value = {"records": records, "engines_used": use, "engines_skipped": skipped,
             "unresponsive": unresponsive, "cached": False,
             "time_filter": {"range": time_range, "applied": "client",
                             "undated_dropped": undated} if time_range else None}
    _cache_put(key, value)
    return value


def evidence_lane(query: str, *, timeout: float | None = None,
                  max_results: int = 10) -> list[dict]:
    """Research-sweep lane: on-topic records only (``relevant_to``). Raises on
    failure so the sweep classifies it like every other provider."""
    try:
        rows = search(query, timeout=timeout, max_results=MAX_RESULTS)["records"]
        terms = query_terms(sanitize_query(query))
        return [r for r in rows if relevant_to(r, terms)][:max_results]
    except SearxngError as exc:
        if exc.kind == "unavailable":
            raise connectors.ProviderUnavailable(
                connectors.unavailable(PROVIDER)
                or {"provider": PROVIDER, "kind": "unavailable", "reason": str(exc),
                    "resets_at": None, "detail": f"unavailable: {exc}"}) from None
        if exc.kind == "rate_limited":
            raise connectors.RateLimited(str(exc)) from None
        raise


def health(timeout: float = 3.0) -> dict:
    """Configuration, reachability and engine breakers. Never raises."""
    out: dict = {"provider": PROVIDER, "configured": configured(),
                 "reachable": None, "detail": None,
                 "token": bool((getattr(settings, "searxng_token", "") or "").strip()),
                 "engines": engine_state()}
    if not out["configured"]:
        out["detail"] = "not configured (SEARXNG_URL is empty); keyless lanes still run"
        return out
    try:
        status, _ = _get("/healthz", None, timeout)
    except SearxngError as exc:
        out.update(reachable=False, detail=str(exc), kind=exc.kind)
        return out
    out["reachable"] = status == 200
    out["detail"] = "ok" if status == 200 else str(_classify(status, b""))
    return out
