"""One call writes the outline and the narration; a short reply falls back."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import scripts  # noqa: E402


def _beat(name="Discovery", words=20):
    return {"beat": name, "point": "what happens",
            "narration": " ".join(["word"] * words)}


def test_a_complete_single_pass_reply_is_used(monkeypatch):
    reply = {"hook": "Hook", "beats": [_beat(f"B{i}") for i in range(6)],
             "payoff": "Payoff"}
    seen: dict = {}

    def fake(*a, **k):
        seen["schema"] = a[5] if len(a) > 5 else k.get("schema")
        return reply, False

    monkeypatch.setattr(scripts, "run_ai", fake)
    out = scripts.single_pass_script({"id": "u"}, {"name": "t"}, {"title": "x"},
                                     "ctx")
    assert out is not None and len(out["beats"]) == 6
    assert seen["schema"] is scripts.FULL_SCRIPT_SCHEMA


def test_a_short_beat_falls_back(monkeypatch):
    reply = {"beats": [_beat("B1", 20), _beat("B2", 3), _beat("B3", 20),
                        _beat("B4", 20), _beat("B5", 20), _beat("B6", 20)]}
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (reply, False))
    assert scripts.single_pass_script({"id": "u"}, {}, {}, "ctx") is None


def test_a_model_failure_falls_back(monkeypatch):
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (None, True))
    assert scripts.single_pass_script({"id": "u"}, {}, {}, "ctx") is None


def test_a_long_single_pass_line_is_accepted_and_stored_wrapped(monkeypatch):
    """The stored script is shaped, so the check must be on the shaped text.

    The single-pass reply is used verbatim; validating the raw beats rejected a
    whole script over one 30-word line that the stored script wraps at 22
    (the GitHub Free Tier idea failed 15 times this way on 2026-12-06).
    """
    long_line = " ".join([f"w{i}" for i in range(30)])
    reply = {
        "hook": "Hook",
        "why_now": "why", "audience": "devs", "angle": "a",
        "beats": [
            {"beat": f"B{i}", "point": "p", "visual": "v",
             "narration": f"{long_line} " + " ".join(["word"] * 20),
             "duration_seconds": 30}
            for i in range(4)
        ],
        "payoff": "Payoff", "estimated_minutes": 4,
        "production_effort": "medium", "used_fact_ids": ["f1"],
    }
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (reply, False))
    script, error = scripts.generate_full_script(
        {"id": "u"}, {"name": "t", "slug": "s", "region": None, "language": "en"},
        {"title": "T", "angle": "a", "hook": "h"},
        [{"id": "e1", "title": "Source", "summary": "summary"}],
        plan={"facts": [{"id": "f1", "text": "a fact", "source_ids": ["e1"]}]})
    assert error is None, error
    assert script is not None
    for beat in script["narrative"]:
        for line in beat["narration"].splitlines():
            assert len(line.split()) <= scripts.MAX_LINE_WORDS
    assert scripts.completeness(script)[0] is True


def test_too_few_beats_falls_back(monkeypatch):
    reply = {"beats": [_beat(f"B{i}") for i in range(2)]}
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (reply, False))
    assert scripts.single_pass_script({"id": "u"}, {}, {}, "ctx") is None
