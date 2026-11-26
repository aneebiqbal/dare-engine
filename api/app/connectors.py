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

USER_AGENT = "clipdesk-research/0.2"
MAX_BYTES = 2_000_000
DEFAULT_TIMEOUT = 10


class UnsafeDestination(ValueError):
    """The URL must not be fetched (scheme, credentials or private range)."""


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


def _fetch(url: str, headers: dict | None = None) -> bytes:
    validate_destination(url)
    req = urllib.request.Request(url, headers=headers or {"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
        body = resp.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    return body


def fetch_json(url: str, headers: dict | None = None) -> dict | None:
    try:
        return json.loads(_fetch(url, headers))
    except (urllib.error.URLError, ValueError, json.JSONDecodeError):
        return None


def fetch_text(url: str, headers: dict | None = None) -> str | None:
    try:
        return _fetch(url, headers).decode("utf-8", "replace")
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
                   max_results: int = 10) -> list[dict]:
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
    data = fetch_json(url)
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

def hackernews_search(query: str, max_results: int = 15) -> list[dict]:
    url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({
        "query": query, "tags": "story", "hitsPerPage": max_results,
    })
    data = fetch_json(url)
    out = []
    for hit in (data or {}).get("hits", []):
        title = hit.get("title")
        link = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        if not title:
            continue
        out.append(_record(
            "hackernews", "algolia.search", link, title,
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


def gdelt_articles(query: str, max_records: int = 60) -> list[dict]:
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
        "query": query, "mode": "ArtList", "format": "json",
        "maxrecords": max_records, "sort": "DateDesc",
    })
    data = fetch_json(url)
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
               max_items: int = 30) -> list[dict]:
    text = fetch_text(url)
    if not text:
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
    return out


# Initial registry. Entries are public, key-free feeds; each must be verified
# before its review date (docs/DATA_SOURCE_REGISTRY.md).
CURATED_FEEDS: dict[str, list[str]] = {
    "technology": ["https://feeds.bbci.co.uk/news/technology/rss.xml"],
    "business": ["https://feeds.bbci.co.uk/news/business/rss.xml"],
    "science": ["https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"],
    "world": ["https://www.aljazeera.com/xml/rss/all.xml"],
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
