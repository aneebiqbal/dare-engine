"""A run must never end with zero evidence when a keyless lane can answer."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence  # noqa: E402


def _quiet(monkeypatch):
    """Every planned lane fails; the keyless fallback is the only answer."""
    monkeypatch.setattr(intelligence, "source_plan", lambda topic: {
        "sources": [{"source": "rss", "reason": "test"}], "skipped": [],
        "feeds": [], "reference_feeds": [],
    })
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "github_issues_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "stackexchange_search", lambda *a, **k: [])
    monkeypatch.setattr(intelligence.settings, "retrieval_deadline", 5)
    monkeypatch.setattr(intelligence.settings, "retrieval_workers", 1)


def test_fallback_rescues_a_zero_evidence_sweep(monkeypatch):
    _quiet(monkeypatch)
    rec = connectors._record(
        "stackexchange", "search", "https://stackoverflow.com/q/1",
        "How do editors manage a video editing workflow?",
        summary="video editing timeline question")
    monkeypatch.setattr(connectors, "stackexchange_search",
                        lambda *a, **k: [rec])
    topic = {"name": "Video editing", "keywords": ["editing"],
             "categories": ["technology"], "region": None, "language": None}
    records, counters = intelligence.collect_evidence(topic)
    assert records, "the keyless fallback must rescue a zero-evidence sweep"
    assert counters["fallback_used"] >= 1
    assert records[0]["provider"] == "stackexchange"


def test_fallback_drops_off_topic_items(monkeypatch):
    _quiet(monkeypatch)
    off = connectors._record(
        "stackexchange", "search", "https://stackoverflow.com/q/2",
        "How do I centre a div in CSS?", summary="pure frontend styling")
    monkeypatch.setattr(connectors, "stackexchange_search",
                        lambda *a, **k: [off])
    topic = {"name": "Video editing", "keywords": ["editing"],
             "categories": ["technology"], "region": None, "language": None}
    records, counters = intelligence.collect_evidence(topic)
    assert records == [], "an off-topic answer is dropped, not invented"
    assert counters["fallback_used"] == 0


def test_no_fallback_when_the_sweep_already_has_evidence(monkeypatch):
    _quiet(monkeypatch)
    monkeypatch.setattr(intelligence, "source_plan", lambda topic: {
        "sources": [{"source": "rss", "reason": "test"}], "skipped": [],
        "feeds": [("technology", "https://example.test/feed")],
        "reference_feeds": [],
    })
    asked = []
    monkeypatch.setattr(connectors, "stackexchange_search",
                        lambda *a, **k: asked.append(1) or [])
    good = connectors._record(
        "rss", "feed.entry", "https://example.test/1",
        "A video editing workflow guide", published_at="2026-12-01T00:00:00+00:00")
    monkeypatch.setattr(connectors, "feed_items", lambda *a, **k: [good])
    topic = {"name": "Video editing", "keywords": ["editing"],
             "categories": ["technology"], "region": None, "language": None}
    records, counters = intelligence.collect_evidence(topic)
    assert records and counters["fallback_used"] == 0
