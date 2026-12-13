"""Mission 015 real capture + grounded understanding: pure helpers."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app.recordings import grounded_lines  # noqa: E402


def test_grounded_lines_keep_only_spoken_words():
    transcript = [
        {"start": 0.0, "end": 0.4, "text": "I"},
        {"start": 0.4, "end": 0.8, "text": "made"},
        {"start": 0.8, "end": 1.2, "text": "a"},
        {"start": 1.2, "end": 1.6, "text": "keyboard"},
        {"start": 1.7, "end": 2.1, "text": "that"},
        {"start": 2.1, "end": 2.5, "text": "attacks"},
        {"start": 2.5, "end": 2.9, "text": "you"},
    ]
    lines = grounded_lines(transcript)
    assert lines == ["I made a keyboard that attacks you"]


def test_grounded_lines_never_invent_a_result():
    transcript = [{"start": 0.0, "end": 0.5, "text": "it"},
                  {"start": 0.5, "end": 1.0, "text": "did"},
                  {"start": 1.0, "end": 1.5, "text": "not"},
                  {"start": 1.5, "end": 2.0, "text": "work"}]
    lines = grounded_lines(transcript)
    assert lines == ["it did not work"]
    # The words are the speaker's; nothing about a result was added.
    assert "win" not in " ".join(lines)


def test_grounded_lines_empty_when_silent():
    assert grounded_lines([]) == []
    assert grounded_lines(None) == []
