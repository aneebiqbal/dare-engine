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

import datetime
import email.utils
import hashlib
import ipaddress
import json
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


class UnsafeDestination(ValueError):
    """The URL must not be fetched (scheme, credentials or private range)."""


def health() -> list[dict]:
    """Live-ish provider status. Only reports what a connector actually saw."""
    providers = []
    for name in ("youtube", "hackernews", "gdelt", "rss"):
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

def validate_destination(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeDestination(f"not an http(s) URL: {url}")
    if parsed.username or parsed.password:
        raise UnsafeDestination("embedded credentials are not allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise UnsafeDestination(f"unresolvable host: {parsed.hostname}") from exc
    if not infos:
        raise UnsafeDestination(f"unresolvable host: {parsed.hostname}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeDestination(
                f"refusing non-public address {ip} for {parsed.hostname}"
            )
    return url


class _ValidatedRedirect(urllib.request.HTTPRedirectHandler):
    """Every hop is re-validated: a public host may not bounce us to 169.254."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_destination(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_ValidatedRedirect())


def _fetch(url: str, headers: dict | None = None, timeout: int | None = None) -> bytes:
    validate_destination(url)
    # `identity` keeps a server from hiding a decompression bomb behind gzip;
    # the byte cap is enforced on what we actually read.
    merged = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    merged.update(headers or {})
    req = urllib.request.Request(url, headers=merged)
    with _OPENER.open(req, timeout=DEFAULT_TIMEOUT if timeout is None else timeout) as resp:
        body = resp.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    return body


def fetch_json(url: str, headers: dict | None = None,
               timeout: int | None = None) -> dict | None:
    try:
        return json.loads(_fetch(url, headers, timeout))
    except (urllib.error.URLError, ValueError, json.JSONDecodeError):
        return None


def fetch_text(url: str, headers: dict | None = None,
               timeout: int | None = None) -> str | None:
    try:
        return _fetch(url, headers, timeout).decode("utf-8", "replace")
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
    data = fetch_json(url, timeout=timeout)
    _status("youtube", data is not None,
            f"{len((data or {}).get('items', []))} items" if data else "no response")
    out = []
    for item in (data or {}).get("items", []):
        video_id = (item.get("id") or {}).get("videoId")
        snippet = item.get("snippet") or {}
        if not video_id or not snippet.get("title"):
            continue
        out.append(_record(
            "youtube", "search.list",
            f"https://www.youtube.com/watch?v={video_id}",
            snippet["title"], external_id=video_id,
            summary=snippet.get("description"),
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
    data = fetch_json(url, timeout=timeout)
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


def gdelt_articles(query: str, max_records: int = 60,
                   timeout: int | None = None) -> list[dict]:
    global _last_gdelt_call
    # GDELT rate-limits to one request per five seconds and answers a plain-text
    # warning when exceeded; wait our turn instead of hammering it. The lock also
    # serialises concurrent research threads sharing this process.
    with _gdelt_lock:
        wait = GDELT_MIN_INTERVAL - (time.monotonic() - _last_gdelt_call)
        if wait > 0:
            time.sleep(wait)
        _last_gdelt_call = time.monotonic()
        url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
            "query": query, "mode": "ArtList", "format": "json",
            "maxrecords": max_records, "sort": "DateDesc",
        })
        try:
            body = _fetch(url, timeout=timeout).decode("utf-8", "replace")
            data = json.loads(body)
        except (urllib.error.URLError, ValueError):
            _status("gdelt", False, "rate limited or non-JSON response")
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

def feed_items(url: str, keywords: list[str] | None = None,
               max_items: int = 30, timeout: int | None = None) -> list[dict]:
    try:
        validate_destination(url)
    except UnsafeDestination:
        _status("rss", False, f"blocked destination {url}")
        raise
    text = fetch_text(url, timeout=timeout)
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
            fields[child.tag.lower().split("}")[-1]] = (child.text or "").strip()
        title = fields.get("title") or ""
        link = fields.get("link") or fields.get("id") or ""
        summary = fields.get("description") or fields.get("summary") or ""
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
        if not link:
            continue
        out.append(_record("rss", "feed.entry", link, title, summary=summary,
                           published_at=parsed))
        if len(out) >= max_items:
            break
    _status("rss", True, f"{len(out)} items")
    return out


# Initial registry. Entries are public, key-free feeds; each must be verified
# before its review date (docs/DATA_SOURCE_REGISTRY.md).
CURATED_FEEDS: dict[str, list[str]] = {
    "technology": ["https://feeds.bbci.co.uk/news/technology/rss.xml"],
    "programming": ["https://news.ycombinator.com/rss"],
    "business": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.theguardian.com/business/rss",
    ],
    "finance": ["https://www.theguardian.com/business/markets/rss"],
    "science": ["https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"],
    "education": ["https://www.theguardian.com/education/rss"],
    "entertainment": ["https://www.theguardian.com/culture/rss"],
    "lifestyle": ["https://www.theguardian.com/lifeandstyle/rss"],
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


def curated_for(categories: list[str]) -> list[tuple[str, str]]:
    """(category, url) pairs for the requested categories, deduplicated."""
    pairs = []
    seen = set()
    for category in categories or []:
        for url in CURATED_FEEDS.get(category.lower(), []):
            if url not in seen:
                seen.add(url)
                pairs.append((category, url))
    return pairs
