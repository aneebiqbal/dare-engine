"""Release-blocking guard: no invented scores, no sample data in production."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ai, connectors, intelligence  # noqa: E402


def test_clip_review_assessment_states():
    assert ai.assessment_state(None, True) == ("UNRATED", None)
    assert ai.assessment_state({"hook_line": "x"}, False) == (
        "PARTIALLY_EVALUATED", None
    )
    assert ai.assessment_state({"score": 72}, False) == ("EVALUATED", 72.0)
    assert ai.assessment_state({"score": 12, "rejected": True}, False) == (
        "REJECTED", 12.0
    )


def test_clip_review_schema_does_not_require_a_score():
    schema = ai._schema("clip_review")
    assert "score" not in schema["required"]


def test_the_old_fake_score_is_gone_from_source():
    source = (ROOT / "api" / "app" / "ai.py").read_text()
    assert "60 if words else 30" not in source
    assert "score = 60" not in source


def test_no_production_module_silently_uses_the_sample_feed():
    """Sample data is a screenshot fixture; production research must not use it."""
    for module in (intelligence, connectors):
        source = pathlib.Path(module.__file__).read_text()
        assert "sample_feed" not in source


def test_empty_sources_yield_no_invented_evidence(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    monkeypatch.setattr(connectors, "youtube_search", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "gdelt_articles", lambda *a, **k: [])
    monkeypatch.setattr(connectors, "curated_for", lambda cats: [])
    asked: list[str] = []
    monkeypatch.setattr(connectors, "stackexchange_search",
                        lambda *a, **k: asked.append("se") or [])
    monkeypatch.setattr(connectors, "github_issues_search",
                        lambda *a, **k: asked.append("gh") or [])
    records, counters = intelligence.collect_evidence({
        "name": "Anything", "keywords": [], "categories": [],
    })
    assert records == []
    assert counters["evidence"] == 0
    assert counters["providers"] == {}
    assert asked, "the keyless fallback must be attempted, never a fabrication"
