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


def test_too_few_beats_falls_back(monkeypatch):
    reply = {"beats": [_beat(f"B{i}") for i in range(2)]}
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (reply, False))
    assert scripts.single_pass_script({"id": "u"}, {}, {}, "ctx") is None
