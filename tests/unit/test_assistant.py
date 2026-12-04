"""Assistant intent parsing and action safety (no database required)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import assistant  # noqa: E402


def test_intents_are_deterministic():
    assert assistant._parse_intent("add topic video editing") == (
        "add_topic", {"name": "video editing"})
    assert assistant._parse_intent("Research AI tools")[0] == "research"
    assert assistant._parse_intent("suggest topics")[0] == "suggest_topics"
    assert assistant._parse_intent("what is retention?")[0] == "question"


def test_research_more_is_not_a_topic_named_more():
    intent, detail = assistant._parse_intent("research more")
    assert intent == "research"
    assert detail["more"] is True and not detail["name"]


def test_every_feedback_phrase_maps_to_a_known_signal():
    phrases = ["more like this", "less technical", "funnier", "more surprising",
               "easier to record", "too generic", "too difficult",
               "different direction", "not my audience"]
    for phrase in phrases:
        intent, detail = assistant._parse_intent(phrase)
        assert intent == "feedback", phrase
        assert detail["code"], phrase


def test_mappable_codes_have_a_real_preference_reason():
    from app import personalization

    for code, reason in assistant.CODE_TO_REASON.items():
        assert reason in personalization.REASONS, (code, reason)


def test_unmappable_codes_are_still_recorded_as_signals_only():
    # "funnier" shapes the brief but has no rejection reason of its own.
    assert "funnier" not in assistant.CODE_TO_REASON


def test_question_without_channel_degrades_honestly(monkeypatch):
    monkeypatch.setattr(assistant, "_channels", lambda user_id: [])
    monkeypatch.setattr(assistant, "run_ai", lambda *a, **k: (None, True))
    reply, action, intent = assistant.respond(
        {"id": "u"}, "how do I export the production PDF?", {})
    assert intent == "question"
    assert action["fallback"] is True
    assert "cannot reach a model" in reply


def test_empty_text_is_refused_before_any_work():
    import pytest
    from fastapi import HTTPException

    class Req:
        cookies = {}

    with pytest.raises(HTTPException):
        assistant.chat(Req(), {"text": "   "})
