"""Content-type awareness: the pipeline must not assume every video is gaming."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
sys.path.insert(0, str(ROOT / "shared"))

from clip import beats, content, local_scoring  # noqa: E402


def test_gaming_language_is_detected():
    assert content.detect_content_type(
        "Alright chat, today we are doing a boss fight in minecraft, let's play "
        "and try to get a headshot with this new spawn point."
    ) == "gaming"


def test_tutorial_language_is_detected():
    assert content.detect_content_type(
        "In this tutorial I will show you how to install the tool step by step "
        "and follow along with the settings."
    ) == "tutorial"


def test_silent_or_unknown_transcript_stays_mixed():
    assert content.detect_content_type("") == "mixed"
    assert content.detect_content_type("word " * 20) == "mixed"


def test_every_type_has_prompt_guidance():
    for name in content.CONTENT_TYPES:
        assert content.guidance(name).strip()


def test_beat_selection_prompt_carries_the_content_type(monkeypatch):
    seen = {}

    class FakeLLM:
        def complete_json(self, system, user, schema, kind=None):
            seen["system"] = system
            return {"setup": [{"start": 1.0, "end": 3.0}]}

    spans = beats.select_setup([], 0.0, 30.0, FakeLLM(), content_type="podcast")
    assert spans == [(1.0, 3.0)]
    assert "podcast" in seen["system"].lower()
    assert "gameplay shorts" not in seen["system"].lower()


def test_scoring_prompt_states_the_content_type(monkeypatch):
    captured = {}

    def fake_post(messages, temperature, timeout=300):
        captured["system"] = messages[0]["content"]
        captured["user"] = messages[1]["content"]
        scores = {dim: 7 for dim in local_scoring.DIMENSIONS}
        return ('{"scores": ' + str(scores).replace("'", '"') +
                ', "label": "story", "hook": "x"}')

    monkeypatch.setattr(local_scoring, "_post", fake_post)
    data = local_scoring.score_window("A guest explains the interview.", "", "en",
                                      content_type="interview")
    assert data["keep"] is True
    assert "CONTENT TYPE: interview" in captured["user"]
