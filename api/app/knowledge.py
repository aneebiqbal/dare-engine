"""Keyless page extraction into the persistent evidence index (mandate §2).

Search snippets are not enough for deep research, so the top-ranked records of
a run get their pages fetched and read with Trafilatura. Extraction is bounded
(size, count, deadline), deduplicated by URL *and* by content hash, and written
into ``evidence_items`` where the full-text index (migration 0102) can reuse it
later. Nothing here needs a commercial key: retrieval goes through the existing
SSRF-pinned ``connectors._fetch``.
"""
from __future__ import annotations

import datetime
import hashlib
import re

import time

import trafilatura

from . import connectors, db

# A page this large is never a useful article, and parsing it would dominate a
# run's deadline on a small host.
MAX_PAGE_BYTES = 2_000_000
MAX_CONTENT_CHARS = 40_000
DEFAULT_TIMEOUT = 8.0
# Academic sources are often PDFs; reading the first few pages is enough for a
# finding and keeps extraction cheap on a small host.
MAX_PDF_PAGES = 5
# Below this much time a page fetch cannot finish; stop instead of overrunning.
MIN_FETCH_SECONDS = 0.5

# How long an extracted page is reused without another fetch. Conditional
# revalidation by ETag/Last-Modified needs a cache table we do not have, so the
# honest equivalent is: refetch only after the item's own freshness window.
# shortcut: no ETag round trip; revisit when knowledge.refresh() is next due.
TTL_DAYS = {"article": 30, "docs": 30, "news": 7, "discussion": 7, "video": 14}

# Video hosts and feeds are metadata sources, not articles: extracting their
# HTML yields player chrome, not findings.
SKIP_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "twitch.tv",
              "twitter.com", "x.com")


def extract_text(html: str, url: str) -> str:
    """Main text of a page, bounded. Never raises."""
    try:
        text = trafilatura.extract(
            html, url=url, output_format="txt", include_comments=False,
            include_tables=True, favor_precision=True,
        ) or ""
    except Exception:  # noqa: BLE001 - extraction is best effort
        return ""
    return " ".join(text.split())[:MAX_CONTENT_CHARS]


def extract_pdf(data: bytes, max_pages: int = MAX_PDF_PAGES) -> str:
    """First pages of a PDF as plain text. Never raises; "" when unreadable."""
    try:
        import io

        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = []
        for page in reader.pages[:max_pages]:
            pages.append(page.extract_text() or "")
        return " ".join(" ".join(pages).split())[:MAX_CONTENT_CHARS]
    except Exception:  # noqa: BLE001 - an unreadable PDF is skipped, not fatal
        return ""


def looks_like_pdf(body: bytes) -> bool:
    return body[:5] == b"%PDF-"


def extract_bytes(body: bytes, url: str) -> str:
    """Text from a fetched response, HTML or PDF."""
    if looks_like_pdf(body):
        return extract_pdf(body)
    return extract_text(body.decode("utf-8", "replace"), url)


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _fresh(topic_id, url: str) -> bool:
    """True when this exact URL was already extracted inside its TTL."""
    try:
        row = db.read(
            "SELECT 1 FROM evidence_items WHERE source_url = %s "
            "AND content_hash IS NOT NULL AND retrieved_at > now() - interval '%s days' "
            "LIMIT 1",
            (url, max(1, TTL_DAYS.get("article") // 2)),
        )
    except Exception:  # noqa: BLE001 - never block a run on bookkeeping
        return False
    return bool(row)


def store(*, url: str, title: str, text: str, provider: str, method: str,
          topic_id=None, channel_id=None, kind: str = "article",
          published_at=None, external_id=None, author=None) -> dict | None:
    """Write one extracted page. The same words under a second URL update the
    existing row instead of duplicating it. Returns the stored record."""
    digest = content_hash(text)
    fingerprint = connectors.scoped_fingerprint(
        hashlib.sha256(f"{provider}:{url}".encode()).hexdigest(),
        str(topic_id or channel_id or "corpus"))
    record = {
        "provider": provider, "method": method, "source_url": url.strip(),
        "external_id": external_id, "title": (title or url).strip()[:400],
        "summary": text[:800] or None, "published_at": published_at,
        "fingerprint": fingerprint,
        "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "kind": kind, "content": text, "content_hash": digest,
        "author": author,
    }
    db.write_one(
        "INSERT INTO evidence_items (topic_id, clipdesk_channel_id, provider, method, "
        "source_url, external_id, title, summary, content, content_hash, kind, author, "
        "published_at, observed_at, retrieved_at, fingerprint, allowed_usage, "
        "retention_until) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
        "'PERMITTED_EDITORIAL_PROCESSING', now() + (%s || ' days')::interval) "
        # The dedup index is partial (NULL hashes are not deduplicated), so the
        # conflict target must repeat its predicate or PostgreSQL refuses it.
        "ON CONFLICT (content_hash) WHERE content_hash IS NOT NULL "
        "DO UPDATE SET retrieved_at = EXCLUDED.retrieved_at, "
        "summary = EXCLUDED.summary, content = EXCLUDED.content, "
        "title = CASE WHEN evidence_items.topic_id IS NULL "
        "THEN EXCLUDED.title ELSE evidence_items.title END "
        "RETURNING id, (xmax = 0)",
        (topic_id, channel_id, provider, method, record["source_url"], external_id,
         record["title"], record["summary"], text, digest, kind, author,
         published_at, published_at, record["retrieved_at"], fingerprint,
         TTL_DAYS.get(kind, 30)))
    return record


def candidates(records: list[dict], limit: int) -> list[dict]:
    """Worth-extracting records: article-like, not video hosts, not already
    fetched inside the freshness window."""
    out: list[dict] = []
    seen: set[str] = set()
    for record in records:
        url = (record.get("source_url") or "").strip()
        if not url or url in seen:
            continue
        host = url.split("/")[2] if "://" in url else ""
        if any(host.endswith(skip) for skip in SKIP_HOSTS):
            continue
        if record.get("has_content"):
            continue
        seen.add(url)
        out.append(record)
        if len(out) >= limit:
            break
    return out


def enrich_records(records: list[dict], *, topic_id=None, channel_id=None,
                   limit: int = 3, timeout: float = DEFAULT_TIMEOUT) -> int:
    """Fetch and extract up to ``limit`` pages, storing them as evidence.

    Returns how many were stored. Never raises: extraction is an enrichment,
    and a run must finish on the evidence it already has. ``timeout`` is the
    whole budget, not a per-page one: every fetch gets only what is left, so
    extraction never outlives the caller's deadline.
    """
    stored = 0
    deadline = time.monotonic() + max(0.0, float(timeout or 0))
    for record in candidates(records, limit):
        remaining = deadline - time.monotonic()
        if remaining < MIN_FETCH_SECONDS:
            break
        url = record["source_url"]
        if _fresh(None, url):
            continue
        try:
            body = connectors._fetch(url, timeout=min(remaining, DEFAULT_TIMEOUT))
        except Exception:  # noqa: BLE001 - one unreadable page must not stop the rest
            continue
        if not body or len(body) > MAX_PAGE_BYTES:
            continue
        text = extract_bytes(body, url)
        if len(text) < 200:                     # navigation chrome, not an article
            continue
        store(url=url, title=record.get("title") or url, text=text,
              provider=record.get("provider") or "page_fetch",
              method="extract.trafilatura", topic_id=topic_id,
              channel_id=channel_id, kind=record.get("kind") or "article",
              published_at=_when(record.get("published_at")),
              external_id=record.get("external_id"))
        record["has_content"] = True
        record["content"] = text[:800]
        # Full text is kept for passage ranking in this run; the index row
        # already holds it for later runs.
        record["extracted_text"] = text
        stored += 1
    return stored


def _when(value) -> datetime.datetime | None:
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


PASSAGE_CHARS = 700


def _passage_terms(topic: dict) -> list[str]:
    """The words worth matching a passage against, from the topic itself."""
    import re

    raw = f"{topic.get('name') or ''} {' '.join(topic.get('keywords') or [])}"
    return [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]{2,}", raw.lower())]


def best_passage(text: str, terms: list[str], limit: int = PASSAGE_CHARS) -> str | None:
    """The most relevant bounded run of sentences, or None.

    Passage-level ranking (not whole-document injection): the model gets the
    part of an extracted page that speaks to this topic, and the record keeps
    its own title, URL and dates, so citations still resolve.
    """
    if not text or not terms:
        return None
    want = set(terms)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 25]
    if not sentences:
        return None
    scored = []
    for i, sentence in enumerate(sentences):
        words = set(re.findall(r"[a-z0-9+#.\-]+", sentence.lower()))
        scored.append((len(words & want), i, sentence))
    best = ""
    for start in sorted(range(len(scored)), key=lambda i: -scored[i][0])[:6]:
        chunk, size = [], 0
        for _hits, i, sentence in scored[start:start + 6]:
            if size + len(sentence) > limit:
                break
            chunk.append(sentence)
            size += len(sentence) + 1
        candidate = " ".join(chunk)
        if len(candidate) > len(best):
            best = candidate
    return best[:limit] or None


def attach_passages(records: list[dict], topic: dict,
                    limit: int = PASSAGE_CHARS) -> int:
    """Replace each record's summary with its most relevant extracted passage.

    Only records whose pages were actually read are touched, and ``published_at``
    is never changed — an old discovery must not look newly published. Returns
    how many records gained a passage.
    """
    terms = _passage_terms(topic)
    attached = 0
    for record in records:
        text = record.get("extracted_text")
        if not text:
            continue
        passage = best_passage(text, terms, limit)
        if not passage:
            continue
        record["summary"] = passage
        record["passage"] = True
        attached += 1
    return attached


def _by_url(url: str) -> dict | None:
    rows = db.read(
        "SELECT id, content_hash, title, provider, method, kind, "
        "published_at, observed_at, topic_id::text, clipdesk_channel_id::text "
        "FROM evidence_items WHERE source_url = %s ORDER BY retrieved_at DESC LIMIT 1",
        (url,))
    if not rows:
        return None
    r = rows[0]
    return {"id": str(r[0]), "content_hash": r[1], "title": r[2], "provider": r[3],
            "method": r[4], "kind": r[5], "published_at": r[6], "observed_at": r[7],
            "topic_id": r[8], "channel_id": r[9]}


def refresh(limit: int = 8, timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Refetch extracted pages whose freshness window passed.

    Three times are kept apart on purpose. Same words: only ``retrieved_at``
    moves (an honest revalidation, ``content_changed_at`` untouched). Different
    words: the stored finding is replaced and ``content_changed_at`` is set —
    while ``published_at`` keeps the date the source itself claims, so an old
    discovery can never look newly published because we read it again. An
    unreachable source is left alone, never marked failed: one bad day must not
    expire the corpus.
    """
    due = refresh_due(limit)
    refreshed = changed = 0
    for row in due:
        url = row.get("source_url")
        if not url:
            continue
        existing = _by_url(url) or row
        try:
            body = connectors._fetch(url, timeout=max(2.0, min(timeout, DEFAULT_TIMEOUT)))
        except Exception:  # noqa: BLE001 - a dead page is skipped quietly
            continue
        if not body or len(body) > MAX_PAGE_BYTES:
            continue
        text = extract_bytes(body, url)
        if len(text) < 200:
            continue
        digest = content_hash(text)
        published = existing.get("published_at") or existing.get("observed_at")
        if existing.get("content_hash") and existing["content_hash"] != digest:
            # The page changed under the same URL: new words, dated as a change.
            db.write_one(
                "UPDATE evidence_items SET content = %s, content_hash = %s, "
                "summary = %s, retrieved_at = now(), content_changed_at = now() "
                "WHERE id = %s",
                (text, digest, text[:800], existing["id"]))
            changed += 1
            refreshed += 1
            continue
        store(url=url, title=existing.get("title") or url, text=text,
              provider=existing.get("provider") or "page_fetch",
              method="refresh.trafilatura", topic_id=existing.get("topic_id"),
              channel_id=existing.get("channel_id"),
              kind=existing.get("kind") or "article", published_at=published,
              external_id=None)
        row["extracted_text"] = text
        refreshed += 1
    return {"due": len(due), "refreshed": refreshed, "changed": changed}


def refresh_due(limit: int = 25) -> list[dict]:
    """Extracted items whose freshness window has passed, oldest first. Used by
    the Golden Time sweep to decide what is worth refetching."""
    try:
        rows = db.read(
            "SELECT source_url, provider, method, kind, topic_id::text, "
            "clipdesk_channel_id::text FROM evidence_items "
            "WHERE content_hash IS NOT NULL "
            "AND retrieved_at < now() - interval '7 days' "
            "ORDER BY retrieved_at LIMIT %s", (int(limit),))
    except Exception:  # noqa: BLE001 - sweep is best effort
        return []
    return [
        {"source_url": r[0], "provider": r[1], "method": r[2], "kind": r[3],
         "topic_id": r[4], "channel_id": r[5]} for r in rows
    ]
