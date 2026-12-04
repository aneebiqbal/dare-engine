"""Audience problem map: deterministic extraction, safe model degradation."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import audience_problems  # noqa: E402


def _ev(fp, title, summary=None, provider="reddit", authority="social", url=None):
    return {
        "provider": provider, "method": "test",
        "source_url": url or f"https://x.test/{fp}", "external_id": fp,
        "title": title, "summary": summary,
        "published_at": "2026-11-20T00:00:00+00:00",
        "retrieved_at": "2026-11-21T00:00:00+00:00", "fingerprint": fp,
        "authority": authority,
    }


def test_extracts_verbatim_problem_language_and_counts_frequency():
    evidence = [
        _ev("e1", "How do I fix a leaky tap?"),
        _ev("e2", "I can't get my sourdough to rise", url="https://x.test/e2"),
        _ev("e3", "Best flour for bread", url="https://x.test/e3"),
    ]
    problems = audience_problems.build_problem_map(evidence)
    assert [p["problem"] for p in problems] == [
        "How do I fix a leaky tap?", "I can't get my sourdough to rise"]
    first = problems[0]
    assert first["evidence_ids"] == ["e1"]
    assert first["audience_language"] == ["How do I fix a leaky tap?"]
    assert first["frequency_signal"]["mentions"] == 1
    assert first["frequency_signal"]["providers"] == ["reddit"]
    assert first["underserved"] is False
    assert problems[1]["evidence_ids"] == ["e2"]


def test_underserved_true_until_a_factual_source_covers_the_problem():
    evidence = [
        _ev("e1", "How do I fix a leaky tap?"),
        _ev("e2", "How do I fix a leaky tap? help", url="https://x.test/e2"),
    ]
    problem = audience_problems.build_problem_map(evidence)[0]
    assert problem["frequency_signal"]["evidence_items"] == 2
    assert problem["underserved"] is True
    evidence.append(_ev("e3", "Fixing a leaky tap", provider="gdelt", authority="news",
                        url="https://news.test/tap"))
    problem = audience_problems.build_problem_map(evidence)[0]
    assert problem["underserved"] is False


def test_model_phrasing_is_used_when_it_answers(monkeypatch):
    evidence = [_ev("e1", "How do I fix a leaky tap?")]
    problems = audience_problems.build_problem_map(evidence)
    phrasing = {"how do i fix a leaky tap?": "Shoot a 20-second repair."}
    out = audience_problems.build_problem_map(evidence, phrasing=phrasing)
    assert out[0]["creative_opportunity"] == "Shoot a 20-second repair."
    assert problems[0]["creative_opportunity"].startswith("Answer")


def test_model_failure_degrades_to_the_deterministic_result(monkeypatch):
    evidence = [_ev("e1", "How do I fix a leaky tap?")]
    problems = audience_problems.build_problem_map(evidence)

    def boom(*args, **kwargs):
        raise RuntimeError("no model")

    monkeypatch.setattr(audience_problems, "run_ai", boom)
    assert audience_problems.phrase_opportunities({"id": "u"}, problems) is None
    monkeypatch.setattr(audience_problems, "run_ai", lambda *a, **k: (None, True))
    assert audience_problems.phrase_opportunities({"id": "u"}, problems) is None
    out = audience_problems._apply_phrasing(problems, None)
    assert out[0]["creative_opportunity"].startswith("Answer")


def test_non_audience_factual_records_are_ignored():
    evidence = [_ev("e1", "Interest rates rise again", provider="gdelt",
                    authority="news")]
    assert audience_problems.build_problem_map(evidence) == []


def test_problem_map_is_deterministic_and_carries_no_invented_metrics():
    evidence = [
        _ev("e1", "How do I fix a leaky tap?"),
        _ev("e2", "Why does my sourdough not rise?", url="https://x.test/e2"),
    ]
    first = audience_problems.build_problem_map(evidence)
    second = audience_problems.build_problem_map(evidence)
    assert first == second
    assert "ctr" not in json.dumps(first).lower()
    assert "views" not in json.dumps(first).lower()
    assert set(first[0]) == {
        "problem", "evidence_ids", "frequency_signal", "audience_language",
        "underserved", "creative_opportunity"}
