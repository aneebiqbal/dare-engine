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


def test_sample_fixtures_are_opt_in(monkeypatch):
    """With the flag off, a keyless run reports no sources, never the fixture."""
    from app import research
    from app.config import settings

    monkeypatch.setattr(settings, "allow_sample_fixtures", False)
    monkeypatch.setattr(research, "resolve", lambda name: "")
    monkeypatch.setattr(research, "_youtube_sources", lambda game: [])
    monkeypatch.setattr(research, "_reddit_sources", lambda game: [])
    monkeypatch.setattr(research, "_news_sources", lambda game: [])
    sources, fallback = research.gather_sources({"name": "X", "slug": "x"})
    assert sources == []
    assert fallback is True


def test_sample_fixtures_are_available_when_opted_in(monkeypatch):
    from app import research
    from app.config import settings

    monkeypatch.setattr(settings, "allow_sample_fixtures", True)
    monkeypatch.setattr(research, "resolve", lambda name: "")
    sources, fallback = research.gather_sources({"name": "X", "slug": "x"})
    assert sources == research.sample_feed()
    assert fallback is True


def test_recorded_provider_is_opt_in(monkeypatch):
    """A recorded reply is a fixture: without the flag it is the honest stub."""
    from app import llm, settings_store
    from app.config import settings

    monkeypatch.setattr(settings, "allow_sample_fixtures", False)
    monkeypatch.setattr(settings, "llm_provider", "recorded")
    monkeypatch.setattr(settings_store, "get", lambda key: "")
    assert llm.get_llm().provider == "stub"


def test_saved_games_are_opt_in(monkeypatch):
    from app import games
    from app.config import settings

    monkeypatch.setattr(settings, "allow_sample_fixtures", False)
    monkeypatch.setattr(games, "resolve", lambda name: "")
    monkeypatch.setattr(games, "_rawg", lambda path, params: None)
    assert games._rawg_search("anything") == []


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
