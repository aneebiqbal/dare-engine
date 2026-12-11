"""M2 intelligence: demand signals, hard gates, classification, gap planning."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import demand, gaps, qualification  # noqa: E402


def _record(title, summary="", provider="hackernews", url="https://x.test/1"):
    return {
        "provider": provider,
        "method": "test",
        "source_url": url,
        "title": title,
        "summary": summary,
        "published_at": "2026-12-01T00:00:00Z",
    }


# --- demand ---------------------------------------------------------------

def test_direct_question_is_observed_demand():
    assert demand.classify(_record("Ask HN: how do I learn Python?")) == "OBSERVED_DEMAND"
    assert demand.classify(_record("Why does my Django migration fail?")) == "OBSERVED_DEMAND"


def test_reported_change_is_indirect():
    assert demand.classify(
        _record("Python 3.14 deprecates distutils", "a breaking change for packages")
    ) == "INDIRECT_DEMAND_SIGNAL"


def test_unrelated_article_is_insufficient():
    assert demand.classify(_record("Python wins an award")) == "INSUFFICIENT_EVIDENCE"


def test_extract_dedupes_and_skips_insufficient():
    records = [
        _record("Ask HN: how do I learn Python?", url="https://x.test/a"),
        _record("Ask HN: how do I learn Python?", url="https://x.test/a"),
        _record("Python wins an award", url="https://x.test/b"),
        _record("Django 6.0 breaks migrations", url="https://x.test/c"),
    ]
    signals = demand.extract(records)
    assert len(signals) == 2
    assert all(s["fingerprint"] for s in signals)


# --- hard gates -----------------------------------------------------------

def test_missing_audience_and_payoff_are_repairable_not_hard():
    """A missing audience is a weakness a rewrite can fix, not an integrity block."""
    candidate = {"title": "Python", "angle": "a", "audience": "", "promise": ""}
    gates = qualification.hard_gates(candidate, None, [])
    assert "missing_audience" not in gates
    assert "missing_audience_value" not in gates
    _ed, block = qualification.score(candidate, [], [], None, [])
    assert "missing_audience" in block["repairable"]
    assert "missing_audience_value" in block["repairable"]


def test_generic_premise_is_repairable_not_hard():
    candidate = {
        "title": "The future of Python",
        "angle": "a look ahead at what is coming next in the language",
        "audience": "developers",
        "promise": "you will know what to expect",
        "sources": ["https://x.test/1"],
    }
    assert "generic_premise" not in qualification.hard_gates(candidate, None, [])
    _ed, block = qualification.score(candidate, [], [], None, [])
    assert "generic_premise" in block["repairable"]


def test_creator_exclusions_are_a_gate():
    candidate = {
        "title": "React tutorials for beginners",
        "angle": "a practical walkthrough of React fundamentals",
        "audience": "web developers",
        "promise": "build your first component",
        "sources": ["https://x.test/1"],
    }
    creator = {"avoid_topics": ["React tutorials"]}
    assert "incompatible_creator_preferences" in qualification.hard_gates(
        candidate, creator, []
    )


def test_urgency_without_fresh_evidence_is_a_gate():
    candidate = {
        "title": "A new Python release changes everything",
        "angle": "what the latest release means for your code today",
        "audience": "developers",
        "promise": "update with confidence",
        "why_now": "it launched this week",
        "sources": ["https://x.test/old"],
    }
    old = [_record("Python news", url="https://x.test/old")]
    old[0]["published_at"] = "2020-01-01T00:00:00Z"
    assert "unsupported_urgency" in qualification.hard_gates(candidate, None, old)


# --- classification and scoring ------------------------------------------

def test_classification_is_one_of_the_documented_classes():
    candidate = {
        "title": "Fix a duplicate-files problem with hashing",
        "angle": "build a small tool that removes duplicate files",
        "audience": "beginners",
        "promise": "a clean downloads folder",
        "sources": ["https://x.test/1"],
    }
    signals = [{
        "id": "s1", "classification": "OBSERVED_DEMAND",
        "subject": "fix a duplicate-files problem with hashing",
    }]
    kind = qualification.classify_opportunity(candidate, [], signals)
    assert kind in {
        "BREAKING_DEVELOPMENT", "EMERGING_TOPIC",
        "UNANSWERED_AUDIENCE_QUESTION", "PRACTICAL_PROBLEM",
        "CONTENT_GAP_HYPOTHESIS", "SEASONAL_OPPORTUNITY", "EVERGREEN_OPPORTUNITY",
        "SATURATED_IDEA",
    }


def test_score_marks_unevidenced_dimensions_and_keeps_gates():
    candidate = {
        "title": "Build a Python duplicate-file remover",
        "angle": "a practical hashing project",
        "audience": "beginners",
        "promise": "a clean downloads folder",
        "hook": "here is the exact script",
        "sources": ["https://x.test/1"],
    }
    editorial, qual = qualification.score(candidate, [], [], None, [])
    assert editorial["algorithm_version"] == "ccie-editorial-1"
    assert qual["algorithm_version"] == "ccie-qualification-2"
    assert editorial["coverage"] < 1.0
    assert editorial["uncertainty"] > 0


# --- gap planning ---------------------------------------------------------

def test_followups_are_purpose_tagged_and_deduped():
    clusters = [{"key": "c1", "title": "Python packaging"}]
    planned = gaps.plan_followups(clusters, ["Python packaging"], limit=4)
    assert planned
    assert all(g["purpose"] for g in planned)
    assert len({g["query"] for g in planned}) == len(planned)


# --- provenance-wrapped creator fields and number/question bias ---------------

_WRAPPED_CREATOR = {
    "audience": {"value": "Self-taught developers", "provenance": "USER_SELECTED"},
    "niche": {"value": "AI engineering", "provenance": "AI_SUGGESTED"},
    "expertise": {"value": ["Django", "Python"], "provenance": "USER_SUPPLIED"},
    "avoid_topics": {"value": ["crypto"], "provenance": "USER_SUPPLIED"},
    "format": {"value": "youtube", "provenance": "USER_SELECTED"},
}


def test_score_does_not_crash_on_provenance_wrapped_creator_fields():
    # The owner-run crash: AttributeError: 'dict' object has no attribute 'lower'
    candidate = {"title": "Breaking Django migrations on purpose and fixing each one",
                 "angle": "five failure modes", "hook": "h", "promise": "p",
                 "platform": "youtube"}
    editorial, qual = qualification.score(candidate, [], [], _WRAPPED_CREATOR, [])
    # the wrapped expertise and format were read, so creator fit is evidenced
    assert editorial["breakdown"]["creator_production_fit"]["evidenced"] is True
    assert editorial["breakdown"]["creator_production_fit"]["rating"] >= 2


def test_wrapped_avoid_topics_still_gate():
    gates = qualification.hard_gates(
        {"title": "Why crypto wallets leak keys", "angle": "a", "audience": "x",
         "promise": "p", "source_ids": ["e1"]},
        _WRAPPED_CREATOR, [{"id": "e1", "authority": "official"}])
    assert "incompatible_creator_preferences" in gates


def test_editorial_specificity_ignores_numbers_and_question_marks():
    plain = "Why Django migrations fail on a database restored from a backup"
    dressed = "Why 7 Django migrations fail on a database restored from a backup?"
    assert qualification.specificity(plain) == qualification.specificity(dressed)


def test_creator_context_unwraps_channel_persona_values():
    from app import intelligence

    assert intelligence._plain({"value": "Developers", "provenance": "USER_SELECTED"}) == "Developers"
    assert intelligence._plain([{"value": "a", "provenance": "x"}, "b"]) == ["a", "b"]
    # an ordinary dict (e.g. production_resources) is left alone
    assert intelligence._plain({"camera": True, "value": 1, "budget": "low"}) == {
        "camera": True, "value": 1, "budget": "low"}
