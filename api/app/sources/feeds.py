"""Community forum and official RSS/Atom feeds, read only where permitted.

Each feed is a URL its publisher offers for machine reading (Discourse
``latest.rss`` / ``top.rss`` / tag feeds, XenForo forum RSS, project blogs).
Before a host is read, its ``robots.txt`` is fetched (once per host per
``ROBOTS_SECONDS``) and the feed path must be allowed for our user agent; a
host whose robots.txt cannot be read is skipped, not assumed permitted.
Search endpoints are never used (Discourse robots files disallow them):
items are filtered locally by the plan's terms instead.

Forum posts are user content: records keep the title, a short excerpt of the
opening post and the link, attributed to the forum (``site``). Author names
are not kept (no licence requires them here and they are not needed).
"""
from __future__ import annotations

import datetime
import email.utils
import re
import threading
import time
import urllib.parse
import urllib.robotparser
import xml.etree.ElementTree as ET

from .. import connectors

PROVIDER = "forum"
ROBOTS_SECONDS = 24 * 3600
FEED_CACHE_SECONDS = 20 * 60
connectors.PROVIDER_TIMEOUTS.setdefault(PROVIDER, (4.0, 8.0))

_robots: dict[str, tuple[float, object]] = {}
_robots_lock = threading.Lock()
_feed_cache: dict[str, tuple[float, list[dict]]] = {}


def robots_allows(url: str, *, timeout: float = 6.0) -> bool:
    """True when the host's robots.txt allows ``url`` for our agent."""
    parsed = urllib.parse.urlparse(url)
    host = f"{parsed.scheme}://{parsed.netloc}"
    with _robots_lock:
        hit = _robots.get(host)
    if hit and time.time() - hit[0] < ROBOTS_SECONDS:
        parser = hit[1]
    else:
        text = connectors.fetch_text(f"{host}/robots.txt", timeout=timeout, provider=PROVIDER)
        if text is None:
            parser = None  # unreadable: not assumed permitted
        else:
            parser = urllib.robotparser.RobotFileParser()
            parser.parse(text.splitlines())
        with _robots_lock:
            _robots[host] = (time.time(), parser)
    if parser is None:
        return False
    return bool(parser.can_fetch(connectors.USER_AGENT, url)
                and parser.can_fetch("clipdesk-research", url))


def _date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).isoformat()


_DISCOURSE_TAIL = re.compile(r"(\d+ posts? - \d+ participants?|Read full topic)$", re.I)


def parse(text: str, feed_url: str) -> list[dict]:
    """Records for the items of one RSS or Atom document."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    site = urllib.parse.urlparse(feed_url).hostname or ""
    out: list[dict] = []
    for node in root.iter():
        if str(node.tag).lower().split("}")[-1] not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        categories: list[str] = []
        for child in node:
            name = child.tag.lower().split("}")[-1]
            value = (child.text or "").strip()
            if name == "link" and not value:
                value = (child.attrib.get("href") or "").strip()
                if fields.get("link"):
                    continue
            if name == "category":
                term = value or child.attrib.get("term") or ""
                if term:
                    categories.append(connectors.plain_text(term))
                continue
            if name not in fields:
                fields[name] = value
        title = connectors.plain_text(fields.get("title") or "")
        link = fields.get("link") or fields.get("id") or ""
        if not (title and link.startswith(("http://", "https://"))):
            continue
        body = connectors.plain_text(
            fields.get("description") or fields.get("encoded") or fields.get("content")
            or fields.get("summary") or "")
        # Discourse states the thread's size ("3 posts - 3 participants"):
        # real engagement, kept as replies/participants.
        size = re.search(r"(\d+) posts? - (\d+) participants?", body)
        body = _DISCOURSE_TAIL.sub("", body).strip()
        # XenForo (OBS forum) excerpts end in "Click to expand..." / "Read more".
        body = re.sub(r"(Click to expand\.\.\.|Read more)", " ", body)
        body = " ".join(body.split())
        published = _date(fields.get("pubdate") or fields.get("published")
                          or fields.get("updated"))
        record = connectors._record(PROVIDER, "feed.entry", link, title,
                                    summary=body[:800] or None, published_at=published)
        record.update({"authority": "social", "site": site, "text": body[:1500],
                       "tags": categories[:6], "feed": feed_url})
        if size:
            record["comments"] = max(0, int(size.group(1)) - 1)
            record["participants"] = int(size.group(2))
        out.append(record)
    return out


def read(feed_url: str, *, timeout: float = 8.0, max_items: int = 40) -> list[dict]:
    """Items of one permitted feed (cached ``FEED_CACHE_SECONDS``). Raises
    ``PermissionError`` when robots.txt does not allow it."""
    hit = _feed_cache.get(feed_url)
    if hit and time.time() - hit[0] < FEED_CACHE_SECONDS:
        return connectors.copy_records(hit[1], reused=True)
    with connectors.call_scope(PROVIDER):
        if not robots_allows(feed_url, timeout=timeout):
            connectors._status(PROVIDER, False, "robots.txt does not allow this feed",
                               kind="not_permitted",
                               reason=f"robots.txt of {urllib.parse.urlparse(feed_url).hostname} "
                                      "does not allow reading this feed")
            raise PermissionError(f"robots.txt does not allow {feed_url}")
        text = connectors.fetch_text(feed_url, timeout=timeout, provider=PROVIDER)
    if text is None:
        connectors._status(PROVIDER, False, "no response")
        return []
    records = parse(text, feed_url)[:max_items]
    connectors._status(PROVIDER, True, f"{len(records)} item(s)")
    if len(_feed_cache) > 200:
        _feed_cache.clear()
    _feed_cache[feed_url] = (time.time(), records)
    return connectors.copy_records(records)


_POST_NUMBER = re.compile(r"/t/[^/]+/\d+/(\d+)/?$")


def replies_from(text: str, topic_url: str, limit: int = 6) -> list[dict]:
    """Replies (post number > 1) of one Discourse topic feed, oldest first."""
    posts = []
    for record in parse(text, topic_url):
        match = _POST_NUMBER.search(record["source_url"])
        number = int(match.group(1)) if match else None
        if number is None or number <= 1 or not record.get("text"):
            continue
        posts.append({"n": number, "text": record["text"][:600],
                      "link": record["source_url"], "published_at": record.get("published_at")})
    posts.sort(key=lambda p: p["n"])
    return posts[:limit]


def topic_replies(topic_url: str, *, timeout: float = 8.0, limit: int = 6) -> list[dict]:
    """Replies of one Discourse topic from its official topic feed
    (``<topic url>.rss``), robots-checked. [] for other forums."""
    if "/t/" not in topic_url:
        return []
    feed_url = topic_url.split("?")[0].rstrip("/") + ".rss"
    with connectors.call_scope(PROVIDER):
        if not robots_allows(feed_url, timeout=timeout):
            return []
        text = connectors.fetch_text(feed_url, timeout=timeout, provider=PROVIDER)
    return replies_from(text or "", feed_url, limit) if text else []


def matching(records: list[dict], terms: list[str]) -> list[dict]:
    """Records whose title or opening post names any of ``terms`` (whole words)."""
    patterns = [re.compile(rf"(?<![a-z0-9]){re.escape(t.lower())}(?![a-z0-9])")
                for t in terms if t and len(t) >= 3]
    if not patterns:
        return list(records)
    out = []
    for record in records:
        hay = f"{record.get('title') or ''} {record.get('text') or ''}".lower()
        if any(p.search(hay) for p in patterns):
            out.append(record)
    return out
