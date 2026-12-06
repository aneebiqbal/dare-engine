"""Keyless extraction turns search hits into readable evidence.

Hermetic: no network, no database. The fetch and the writer are recorders.
"""
from __future__ import annotations

import datetime
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, knowledge  # noqa: E402

PAGE = ("<html><body><article><h1>Forgotten protocols</h1>"
        + "".join("<p>Gopher still serves pages.</p>" for _ in range(20))
        + "</article></body></html>")


class _Writer:
    def __init__(self):
        self.rows = []

    def __call__(self, sql, params=None):
        self.rows.append((sql, params or ()))
        return None


def _wire(monkeypatch, pages: dict):
    writer = _Writer()
    monkeypatch.setattr(knowledge.db, "write_one", writer)
    monkeypatch.setattr(knowledge.db, "read", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "_fetch",
                        lambda url, timeout=None: pages.get(url, b""))
    return writer


def test_a_page_is_read_hashed_and_stored(monkeypatch):
    writer = _wire(monkeypatch, {"https://example.test/gopher": PAGE.encode()})
    records = [{"provider": "searxng", "method": "search", "title": "Gopher",
                "source_url": "https://example.test/gopher"}]

    stored = knowledge.enrich_records(records, topic_id="t1")

    assert stored == 1
    sql, params = writer.rows[0]
    assert "INSERT INTO evidence_items" in sql
    assert ("ON CONFLICT (content_hash) WHERE content_hash IS NOT NULL"
            in sql), "the same words must not duplicate (partial index needs its predicate)"
    assert "content_hash" in sql
    assert params[3] == "extract.trafilatura"
    assert params[9] and len(params[9]) == 64            # sha256 hex
    assert params[10] == "article"
    assert records[0]["has_content"] is True


def test_video_hosts_are_not_fetched_as_articles(monkeypatch):
    calls = []

    def boom(url, timeout=None):
        calls.append(url)
        raise AssertionError("must not fetch a video host")

    monkeypatch.setattr(connectors, "_fetch", boom)
    records = [{"provider": "youtube", "title": "v",
                "source_url": "https://www.youtube.com/watch?v=abc"}]

    assert knowledge.enrich_records(records) == 0
    assert calls == []


def test_chrome_and_oversized_pages_are_skipped(monkeypatch):
    writer = _wire(monkeypatch, {
        "https://example.test/short": b"<html><body>menu</body></html>",
        "https://example.test/big": b"x" * (knowledge.MAX_PAGE_BYTES + 1),
    })
    records = [
        {"provider": "rss", "title": "s", "source_url": "https://example.test/short"},
        {"provider": "rss", "title": "b", "source_url": "https://example.test/big"},
    ]

    assert knowledge.enrich_records(records) == 0
    assert writer.rows == []


def test_extraction_is_bounded_to_the_limit(monkeypatch):
    writer = _wire(monkeypatch, {
        f"https://example.test/{i}": PAGE.encode() for i in range(6)})
    records = [{"provider": "searxng", "title": f"p{i}",
                "source_url": f"https://example.test/{i}"} for i in range(6)]

    assert knowledge.enrich_records(records, limit=2) == 2
    assert len(writer.rows) == 2


def test_knowledge_refresh_is_maintenance_not_creator_work():
    from app import golden_time

    assert golden_time.job_class(
        "knowledge.refresh", {"priority": 2}) == golden_time.P6_MAINTENANCE


def test_pdf_bytes_are_detected_and_extracted_instead_of_parsed_as_html():
    assert knowledge.looks_like_pdf(b"%PDF-1.7 ...")
    assert not knowledge.looks_like_pdf(b"<html></html>")
    # garbage PDF: detected, skipped, never a crash
    assert knowledge.extract_bytes(b"%PDF-broken", "https://example.test/a.pdf") == ""


def test_a_garbage_pdf_returns_no_text_without_raising():
    assert knowledge.extract_pdf(b"not a pdf at all") == ""


LONG_ARTICLE = (
    "Introduction. This paper studies an old protocol. Gopher still serves "
    "documents over port 70 without a browser. Modern CDNs cache the responses. "
    "We measured latency across twelve relays. Unrelated cooking recipes follow. "
    "The relays answered in under a second on average."
)


def test_the_most_relevant_passage_is_chosen_not_the_whole_document():
    record = {"summary": "snippet", "published_at": "2024-01-01T00:00:00+00:00",
              "extracted_text": LONG_ARTICLE}
    topic = {"name": "Gopher protocol", "keywords": ["gopher", "port 70"]}

    attached = knowledge.attach_passages([record], topic)

    assert attached == 1 and record["passage"] is True
    assert "gopher" in record["summary"].lower()
    assert len(record["summary"]) <= knowledge.PASSAGE_CHARS
    assert record["published_at"] == "2024-01-01T00:00:00+00:00", \
        "an old discovery must not look newly published"


def test_records_without_extracted_text_are_left_alone():
    records = [{"summary": "keep me", "source_url": "https://example.test/a"}]
    assert knowledge.attach_passages(records, {"name": "Anything"}) == 0
    assert records[0]["summary"] == "keep me"


def test_refresh_refetches_only_what_is_due_and_reports_it(monkeypatch):
    writer = _wire(monkeypatch, {"https://example.test/gopher": PAGE.encode()})
    monkeypatch.setattr(knowledge, "refresh_due", lambda limit: [{
        "source_url": "https://example.test/gopher", "provider": "rss",
        "method": "feed.entry", "kind": "article",
        "topic_id": None, "channel_id": None}])
    monkeypatch.setattr(knowledge.db, "read", lambda *a, **k: [])

    outcome = knowledge.refresh(limit=4)

    assert outcome == {"due": 1, "refreshed": 1, "changed": 0}
    sql, params = writer.rows[0]
    assert params[3] == "refresh.trafilatura"


def test_a_changed_page_is_dated_as_a_change_not_a_new_publication(monkeypatch):
    writer = _wire(monkeypatch, {
        "https://example.test/gopher": PAGE.encode()})
    monkeypatch.setattr(knowledge, "refresh_due", lambda limit: [{
        "source_url": "https://example.test/gopher"}])
    monkeypatch.setattr(knowledge, "_by_url", lambda url: {
        "id": "row-1", "content_hash": "a" * 64, "title": "Old title",
        "provider": "rss", "kind": "article",
        "published_at": datetime.datetime(2019, 5, 1, tzinfo=datetime.timezone.utc),
        "topic_id": None, "channel_id": None})

    outcome = knowledge.refresh(limit=1)

    assert outcome["changed"] == 1
    sql, params = writer.rows[0]
    assert sql.startswith("UPDATE evidence_items SET content")
    assert "content_changed_at = now()" in sql
    assert "published_at" not in sql.split("WHERE")[0], \
        "the source's own publication date must not be rewritten"


def test_refresh_skips_a_dead_page(monkeypatch):
    def dead(url, timeout=None):
        raise OSError("404")

    monkeypatch.setattr(knowledge, "refresh_due", lambda limit: [{
        "source_url": "https://example.test/gone", "provider": "rss",
        "method": "feed.entry", "kind": "article",
        "topic_id": None, "channel_id": None}])
    monkeypatch.setattr(connectors, "_fetch", dead)
    monkeypatch.setattr(knowledge, "_by_url", lambda url: None)
    assert knowledge.refresh() == {"due": 1, "refreshed": 0, "changed": 0}


def test_an_unreadable_page_does_not_stop_the_rest(monkeypatch):
    def flaky(url, timeout=None):
        if "bad" in url:
            raise OSError("blocked")
        return PAGE.encode()

    writer = _wire(monkeypatch, {})
    monkeypatch.setattr(connectors, "_fetch", flaky)
    records = [
        {"provider": "searxng", "title": "bad", "source_url": "https://example.test/bad"},
        {"provider": "searxng", "title": "good", "source_url": "https://example.test/good"},
    ]

    assert knowledge.enrich_records(records) == 1


def test_extraction_never_outlives_its_budget(monkeypatch):
    """The budget is for the whole sweep: a slow page uses it up and the rest
    are not started, and no fetch is granted more time than is left."""
    granted = []

    def slow(url, timeout=None):
        granted.append(timeout)
        time.sleep(0.4)
        raise TimeoutError("slow host")

    monkeypatch.setattr(connectors, "_fetch", slow)
    monkeypatch.setattr(knowledge, "_fresh", lambda *a, **k: False)
    records = [{"source_url": f"https://site{i}.test/a", "title": "t", "provider": "rss"}
               for i in range(5)]
    started = time.monotonic()
    knowledge.enrich_records(records, limit=5, timeout=1.0)
    assert time.monotonic() - started < 1.2
    assert granted and all(t <= 1.0 for t in granted)
    assert len(granted) < 5
