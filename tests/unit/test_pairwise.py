"""Pairwise ranking: bounded, comparative, and honestly labelled."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import pairwise  # noqa: E402


def _idea(i, score, coverage, demo=True):
    return {
        "id": f"i{i}", "title": f"Idea {i}", "promise": "p",
        "editorial": {"score": score, "coverage": coverage},
        "concept": {"demonstration": "build and measure" if demo else ""},
    }


def test_deterministic_ranking_uses_canonical_dimensions():
    ideas = [_idea(1, 60, 0.5), _idea(2, 80, 0.2), _idea(3, 70, 0.9)]
    ranking = pairwise.deterministic_ranking(ideas)
    assert [r["id"] for r in ranking] == ["i3", "i2", "i1"]
    assert all(r["source"] == "deterministic_borda" for r in ranking)


def test_shortlist_returns_deterministic_fallback_without_a_model():
    result = pairwise.compare({}, [_idea(1, 50, 0.5)])
    assert result["fallback"] is True
    assert result["ranking"][0]["id"] == "i1"


def test_model_comparison_orders_by_wins(monkeypatch):
    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        return {"comparisons": [
            {"a": 0, "b": 1, "winner": 0, "reason": "more useful and feasible"},
            {"a": 0, "b": 2, "winner": 2, "reason": "stronger evidence"},
            {"a": 1, "b": 2, "winner": 1, "reason": "more original"},
        ]}, False

    monkeypatch.setattr(pairwise, "run_ai", fake_run_ai)
    result = pairwise.compare({}, [_idea(1, 60, 0.5), _idea(2, 70, 0.5), _idea(3, 80, 0.5)])
    assert result["fallback"] is False
    assert result["ranking"][0]["id"] == "i1"  # one win each; stable order
    assert len(result["comparisons"]) == 3
    assert all(c["source"] == "model_pairwise" for c in result["comparisons"])


def test_invalid_pair_is_ignored(monkeypatch):
    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        return {"comparisons": [
            {"a": 0, "b": 9, "winner": 0, "reason": "out of range pair"},
            {"a": 0, "b": 1, "winner": 3, "reason": "winner not in pair"},
        ]}, False

    monkeypatch.setattr(pairwise, "run_ai", fake_run_ai)
    result = pairwise.compare({}, [_idea(1, 60, 0.5), _idea(2, 70, 0.5)])
    assert result["fallback"] is True
