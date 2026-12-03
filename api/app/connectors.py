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

import time
import threading

USER_AGENT = "clipdesk-research/0.2"
MAX_BYTES = 2_000_000
DEFAULT_TIMEOUT = 10
GDELT_MIN_INTERVAL = 5.5  # GDELT asks for at most one request every 5 seconds

# Last observed outcome per provider, for honest health reporting. Never a
# fabricated success: an unreachable provider stays `unreachable`.
LAST_STATUS: dict[str, dict] = {}
_last_gdelt_call = 0.0


def _status(provider: str, ok: bool, detail: str) -> None:
    LAST_STATUS[provider] = {
        "ok": ok,
        "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "detail": detail[:300],
    }


# Providers channel research may plan. Hacker News was removed by owner
# decision: the connector function stays for historical provenance and admin
# probes, but nothing here plans, schedules or falls back to it.
ACTIVE_PROVIDERS = ("youtube", "gdelt", "rss")
DISABLED_PROVIDERS = ("hackernews",)


class UnsafeDestination(ValueError):
    """The URL must not be fetched (scheme, credentials or private range)."""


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
    for ip in resolve_public(parsed.hostname):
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
    raise UnsafeDestination(
        f"could not connect to {parsed.hostname}: {last}"
    )


# Headers that must never leave the provider's own host: a redirect to another
# domain (or a compromised endpoint) must not carry a live credential with it.
_SENSITIVE_HEADERS = frozenset({
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "x-subscription-token", "x-api-key", "api-key", "x-auth-token",
})


def _raw_fetch(url: str, headers: dict, timeout: float) -> bytes:
    """Fetch with destination pinning and bounded redirects."""
    current = url
    original_host = urllib.parse.urlparse(url).hostname
    for _ in range(6):
        validate_destination(current)
        parsed = urllib.parse.urlparse(current)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        sock = _pin_connect(parsed, timeout)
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
    wait = DEFAULT_TIMEOUT if timeout is None else timeout
    return _raw_fetch(url, merged, float(wait))


def _note_http(provider: str | None, exc: BaseException) -> None:
    """Record the HTTP status so a 401/403/429 is never reported as a network
    outage. No secret is in the status line."""
    code = getattr(exc, "code", None)
    if provider and code:
        _status(provider, False, f"http {int(code)}")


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
    }


def dedupe(records: list[dict]) -> tuple[list[dict], int]:
    """Drop repeat fingerprints, keeping the first occurrence."""
    seen = set()
    out = []
    for record in records:
        fp = record["fingerprint"]
        if fp in seen:
            continue
        seen.add(fp)
        out.append(record)
    return out, len(records) - len(out)


# --- YouTube Data API -----------------------------------------------------

def youtube_search(query: str, published_after: str | None = None,
                   max_results: int = 10, timeout: int | None = None) -> list[dict]:
    api_key = resolve("youtube")
    if not api_key:
        return []
    params = {
        "part": "snippet",
        "q": query,
        "order": "viewCount",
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
    with _gdelt_lock:
        if time.monotonic() < _gdelt_blocked_until:
            _status("gdelt", False, "rate limited; cooling down")
            raise RateLimited("GDELT rate limit: cooling down, not asked again yet")
        wait = GDELT_MIN_INTERVAL - (time.monotonic() - _last_gdelt_call)
        if wait > 0:
            time.sleep(wait)
        params = {
            "query": query, "mode": "ArtList", "format": "json",
            "maxrecords": max_records, "sort": "DateDesc",
        }
        if timespan:
            params["timespan"] = timespan
        url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(params)
        try:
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
        except urllib.error.URLError:
            _last_gdelt_call = time.monotonic()
            _status("gdelt", False, "no response")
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


def feed_items(url: str, keywords: list[str] | None = None,
               max_items: int = 30, timeout: int | None = None) -> list[dict]:
    try:
        validate_destination(url)
    except UnsafeDestination:
        _status("rss", False, f"blocked destination {url}")
        raise
    text = fetch_text(url, timeout=timeout, provider="rss")
    if not text:
        _status("rss", False, "no response")
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    needles = [k.lower() for k in (keywords or []) if k]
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
        title = plain_text(fields.get("title") or "")
        link = fields.get("link") or fields.get("id") or ""
        summary = plain_text(
            fields.get("description") or fields.get("summary")
            or fields.get("encoded") or fields.get("content") or ""
        )
        haystack = f"{title} {summary}".lower()
        if needles and not any(n in haystack for n in needles):
            continue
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
            continue
        out.append(_record("rss", "feed.entry", link, title, summary=summary,
                           published_at=parsed))
        if len(out) >= max_items:
            break
    _status("rss", True, f"{len(out)} items")
    return out


# Registry of public, key-free feeds from well-known publishers. Each must be
# verified before its review date (docs/DATA_SOURCE_REGISTRY.md). Every fetch
# still passes the SSRF guard in ``feed_items``. Hacker News is deliberately
# absent (owner decision).
CURATED_FEEDS: dict[str, list[str]] = {
    "technology": [
        "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "https://www.theguardian.com/technology/rss",
    ],
    "programming": [
        "https://github.blog/feed/",
        "https://stackoverflow.blog/feed/",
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
    "entertainment": ["https://www.theguardian.com/culture/rss"],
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
_SOCIAL_PROVIDERS = ("hackernews", "reddit", "x", "tiktok", "instagram", "quora_indexed")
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


def authority_class(provider: str | None, url: str | None) -> str:
    """official | authoritative | news | video | social for one evidence record."""
    provider = (provider or "").lower()
    host = _host(url or "")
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
    {"id": "tavily", "label": "Tavily web research"},
    {"id": "exa", "label": "Exa semantic discovery"},
    {"id": "firecrawl", "label": "Firecrawl page extraction (enriches top sources)"},
    {"id": "quora", "label": "Quora (indexed discovery only, not an official API)"},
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
            status, reason = "disabled", "owner decision"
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
        elif sid in ("tavily", "exa", "firecrawl"):
            ok = bool(resolve(sid))
            status = "available" if ok else "unavailable"
            reason = (f"{entry['label']} key configured; capped per run and per day"
                      if ok else f"no {sid.title()} API key configured")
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
        seen = LAST_STATUS.get(sid)
        if seen and status == "available":
            item["last_ok"] = seen["ok"]
            item["last_checked_at"] = seen["checked_at"]
        out.append(item)
    return out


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
    ("google_trends", "not integrated"),
)


def unavailable_sources() -> list[dict]:
    """Sources research cannot use, with the honest reason for each."""
    return [{"source": sid, "reason": reason} for sid, reason in UNAVAILABLE_SOURCES]
