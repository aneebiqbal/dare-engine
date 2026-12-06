"""Free-first research providers: Stack Exchange, GitHub releases, no Trends scrape.

Hermetic: connectors are fed fixtures. Nothing here opens a socket.
"""
import gzip
import io
import json
import pathlib
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence  # noqa: E402
from app import topic_discovery as td  # noqa: E402

MONEY = "Who controls the worldwide money?"


def _record(provider, url, title):
    return connectors._record(provider, "test", url, title,
                              summary=title, published_at="2026-11-28T00:00:00+00:00")


def _reset_stackexchange(monkeypatch):
    monkeypatch.setattr(connectors, "STACKEXCHANGE_MIN_INTERVAL", 0)
    monkeypatch.setattr(connectors, "_stackexchange_last_call", 0.0)
    monkeypatch.setattr(connectors, "_stackexchange_blocked_until", 0.0)
    connectors._stackexchange_cache.clear()


def test_active_providers_are_the_keyless_core():
    # Hacker News rejoined as a keyless audience lane (owner, 2026-12-07).
    assert connectors.ACTIVE_PROVIDERS == ("youtube", "gdelt", "rss", "hackernews")


def test_google_trends_is_not_scraped(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "")
    monkeypatch.setattr(connectors, "last_status", lambda provider: None)
    root = ROOT / "api" / "app"
    for path in root.rglob("*.py"):
        text = path.read_text(errors="replace").lower()
        assert "pytrends" not in text, path.name
        assert "trends.google" not in text, path.name
    reason = dict(connectors.UNAVAILABLE_SOURCES)["google_trends"]
    assert reason == "no documented public RSS or export; scraping is not used"
    by_id = {row["id"]: row for row in connectors.source_status()}
    assert by_id["google_trends"]["status"] == "unavailable"
    assert by_id["google_trends"]["reason"] == reason
    assert by_id["stackexchange"]["status"] == "available"
    assert by_id["github_releases"]["status"] == "available"


def test_extract_text_strips_markup_without_trafilatura(monkeypatch):
    monkeypatch.setattr(connectors, "_optional_trafilatura", lambda markup: None)
    page = "<script>secret()</script><style>.x{}</style><p>Rates &amp; <b>money</b></p>"
    assert connectors.extract_text(page) == "Rates & money"
    assert "secret" not in connectors.extract_text(page)
    assert connectors.extract_text("plain words") == "plain words"
    assert connectors.extract_text("abcdef", limit=3) == "abc"


def test_extract_text_uses_trafilatura_only_when_it_returns_text(monkeypatch):
    monkeypatch.setattr(connectors, "_optional_trafilatura", lambda markup: "Article body")
    assert connectors.extract_text("<p>nav junk</p>") == "Article body"


def test_repos_for_text_is_a_direct_match_not_a_whole_niche():
    assert td.repos_for_text("Artificial intelligence", "LLM") == []
    assert "nodejs/node" in td.repos_for_text("Node.js security releases", "nodejs")
    assert "kubernetes/kubernetes" in td.repos_for_text("kubernetes networking")
    assert td.repos_for_text("curve fitting library") == []
    assert len(td.repos_for_text("Node.js", "kubernetes", "ollama")) <= td.MAX_RESEARCH_RELEASES


def test_ffmpeg_plans_audience_lanes_without_a_release_feed():
    plan = intelligence.source_plan({
        "name": "ffmpeg export plugin", "keywords": ["ffmpeg"],
        "categories": ["programming"], "region": None, "language": None,
    })
    names = {s["source"] for s in plan["sources"]}
    assert "github_issues" in names and "stackexchange" in names
    assert "github_releases" not in names
    skipped = {s["source"]: s["reason"] for s in plan["skipped"]}
    assert skipped["github_releases"] == "software topic with no mapped project release feed"


def test_non_software_topic_plans_github_and_stackexchange(monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "")
    plan = intelligence.source_plan({
        "name": "Sourdough starter", "keywords": ["baking"],
        "categories": ["food"], "region": None, "language": None,
    })
    names = {s["source"] for s in plan["sources"]}
    assert "github_issues" in names and "stackexchange" in names


def test_stackexchange_parses_questions_and_honors_backoff(monkeypatch):
    _reset_stackexchange(monkeypatch)
    calls = []
    payload = json.dumps({
        "items": [{
            "question_id": 42,
            "title": "How to pin a Node.js version",
            "link": "https://stackoverflow.com/questions/42",
            "creation_date": 1700000000,
            "score": 4,
            "answer_count": 2,
            "tags": ["node.js", "nvm"],
        }],
        "backoff": 30,
    }).encode()

    def fetch(url, headers=None, timeout=None):
        calls.append(url)
        assert headers and headers.get("Accept-Encoding") == "gzip"
        assert "api.stackexchange.com" in url
        return payload

    monkeypatch.setattr(connectors, "_fetch", fetch)
    first = connectors.stackexchange_search("nodejs releases")
    assert len(calls) == 1
    assert first[0]["provider"] == "stackexchange"
    assert first[0]["title"] == "How to pin a Node.js version"
    assert first[0]["score"] == 4 and first[0]["answer_count"] == 2
    assert first[0]["published_at"].startswith("2023-11-14")
    assert connectors.authority_class("stackexchange", first[0]["source_url"]) == "social"
    blocked = connectors.unavailable("stackexchange")
    assert blocked and blocked["kind"] == "rate_limited"
    with pytest.raises(connectors.RateLimited):
        connectors.stackexchange_search("ffmpeg export plugin")
    assert len(calls) == 1, "backoff must stop the next request"


def test_stackexchange_reads_gzip_and_a_throttle_error(monkeypatch):
    _reset_stackexchange(monkeypatch)
    body = gzip.compress(json.dumps({
        "items": [{
            "question_id": 7,
            "title": "Kubernetes &amp; probes",
            "link": "https://stackoverflow.com/questions/7",
            "creation_date": 1700000000,
            "score": 1,
            "answer_count": 0,
            "tags": ["kubernetes"],
        }],
    }).encode())
    monkeypatch.setattr(connectors, "_fetch", lambda *a, **k: body)
    got = connectors.stackexchange_search("kubernetes probes")
    assert got[0]["title"] == "Kubernetes & probes"

    _reset_stackexchange(monkeypatch)
    calls = []

    def limited(url, headers=None, timeout=None):
        calls.append(url)
        raise urllib.error.HTTPError(
            url, 429, "Too Many Requests", {},
            io.BytesIO(b'{"error_id":502,"error_message":"throttle violation","backoff":20}'))

    monkeypatch.setattr(connectors, "_fetch", limited)
    with pytest.raises(connectors.RateLimited):
        connectors.stackexchange_search("nodejs releases")
    with pytest.raises(connectors.RateLimited):
        connectors.stackexchange_search("ffmpeg export")
    assert len(calls) == 1


def _quiet_providers(monkeypatch):
    """A previous test's backoff must not hide these lanes."""
    _reset_stackexchange(monkeypatch)
    connectors.LAST_STATUS.pop("stackexchange", None)
    connectors.LAST_STATUS.pop("github_issues", None)
    monkeypatch.setattr(connectors, "last_status", lambda provider: None)


def _money_plan(feeds):
    return {
        "sources": [
            {"source": "rss", "reason": "test", "role": "facts"},
            {"source": "stackexchange", "reason": "test", "role": "audience"},
        ],
        "skipped": [],
        "feeds": feeds,
        "reference_feeds": [],
        "categories": ["finance"],
    }


def test_sufficient_official_and_news_skips_extra_lanes(monkeypatch):
    _quiet_providers(monkeypatch)
    fetched = []
    asked = []

    def feed(url, **kwargs):
        fetched.append(url)
        if "federalreserve" in url:
            return [_record("rss", f"https://www.federalreserve.gov/p{i}",
                            f"{MONEY} statement {i}") for i in range(5)]
        return [_record("rss", f"https://www.theguardian.com/n{i}",
                        f"{MONEY} report {i}") for i in range(3)]

    monkeypatch.setattr(connectors, "feed_items", feed)
    monkeypatch.setattr(connectors, "stackexchange_search",
                        lambda *a, **k: asked.append("se") or [])
    monkeypatch.setattr(intelligence, "MIN_POOL", 1)
    monkeypatch.setattr(intelligence, "MAX_POOL", 1)
    monkeypatch.setattr(intelligence.settings, "retrieval_workers", 1)
    plan = _money_plan([
        ("finance", "https://www.federalreserve.gov/feeds/press_all.xml"),
        ("finance", "https://www.theguardian.com/business/rss"),
    ])
    records, counters = intelligence.collect_evidence({"name": MONEY, "keywords": []}, plan)
    assert len(fetched) == 2, "publisher feeds still run after coverage is enough"
    assert asked == []
    assert counters["skipped_for_sufficiency"] == 1
    assert counters["coverage"]["official"] >= 5
    assert counters["coverage"]["news"] >= 3
    assert not any(info.get("reason") == "sufficient_coverage"
                   for info in counters["failures"].values())
    assert len(records) == 8


def test_thin_coverage_still_asks_stackexchange(monkeypatch):
    _quiet_providers(monkeypatch)
    asked = []

    def feed(url, **kwargs):
        return [_record("rss", "https://www.theguardian.com/n1", f"{MONEY} report")]

    monkeypatch.setattr(connectors, "feed_items", feed)
    monkeypatch.setattr(
        connectors, "stackexchange_search",
        lambda *a, **k: asked.append("se") or [
            _record("stackexchange", "https://stackoverflow.com/questions/1",
                    f"{MONEY} how does it work?"),
        ],
    )
    monkeypatch.setattr(intelligence, "MIN_POOL", 1)
    monkeypatch.setattr(intelligence, "MAX_POOL", 1)
    monkeypatch.setattr(intelligence.settings, "retrieval_workers", 1)
    plan = _money_plan([
        ("finance", "https://www.theguardian.com/business/rss"),
    ])
    records, counters = intelligence.collect_evidence({"name": MONEY, "keywords": []}, plan)
    assert asked == ["se"]
    assert counters["skipped_for_sufficiency"] == 0
    assert any(r["provider"] == "stackexchange" for r in records)


def test_collect_evidence_reads_mapped_release_feeds(monkeypatch):
    td._feed_cache.clear()
    seen = []

    def feed(url, **kwargs):
        seen.append(url)
        if "releases.atom" in url:
            return [connectors._record(
                "rss", "feed.entry",
                "https://github.com/nodejs/node/releases/tag/v22.12.0",
                "Node.js v22.12.0 security release",
                summary="Node.js security release notes",
                published_at="2026-11-01T00:00:00+00:00")]
        return []

    monkeypatch.setattr(connectors, "feed_items", feed)
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: False)
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    topic = {
        "name": "Node.js security releases", "keywords": ["nodejs", "javascript"],
        "categories": ["technology"], "region": None, "language": None,
    }
    plan = intelligence.source_plan(topic)
    plan["sources"] = [
        s for s in plan["sources"]
        if s["source"] in {"rss", "gdelt", "github_releases", "github_issues", "stackexchange"}
    ]
    records, counters = intelligence.collect_evidence(topic, plan)
    assert any("nodejs/node/releases.atom" in url for url in seen)
    release = next(r for r in records if r["provider"] == "github_releases")
    assert "v22.12.0" in release["title"]
    assert release["authority"] == "authoritative"
    assert counters["skipped_for_sufficiency"] == 0
    td._feed_cache.clear()
