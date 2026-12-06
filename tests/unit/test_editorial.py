"""The deterministic editorial core: rubric arithmetic, gates, lifecycle."""
import datetime as dt
import json
import pathlib
import sys

import jsonschema
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "shared"))

from editorial import (  # noqa: E402
    DIMENSIONS,
    TOTAL_WEIGHT,
    classify_lifecycle,
    extract_features,
    score_card,
    score_opportunity,
)

ALL = {name: 4 for name in DIMENSIONS}
EVIDENCED = {name: True for name in DIMENSIONS}


def _at(days_ago: float, value: float):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_ago), value)


def test_weights_sum_to_one_hundred():
    assert TOTAL_WEIGHT == 100


def test_perfect_ratings_score_one_hundred():
    result = score_opportunity(ALL, EVIDENCED)
    assert result["score"] == 100
    assert result["verdict"] == "BREAKOUT"
    assert result["coverage"] == 1.0
    assert result["uncertainty"] == 0.0


def test_breakout_bar_is_eighty_five_with_coverage():
    """Cream-of-crop auto-script uses 85/100; below that stays PROMISING."""
    ratings = {name: 3.4 for name in DIMENSIONS}  # 3.4/4 * 100 = 85
    result = score_opportunity(ratings, EVIDENCED)
    assert result["score"] == 85
    assert result["verdict"] == "BREAKOUT"
    just_under = {name: 3.3 for name in DIMENSIONS}  # 82.5
    under = score_opportunity(just_under, EVIDENCED)
    assert under["score"] < 85
    assert under["verdict"] == "PROMISING"


def test_zero_ratings_are_weak_not_rejected():
    result = score_opportunity({name: 0 for name in DIMENSIONS}, {})
    assert result["score"] == 0
    assert result["verdict"] == "WEAK"
    assert result["rejected"] is False


def test_missing_evidence_lowers_coverage_but_not_by_guesswork():
    ratings = dict(ALL)
    partial = score_opportunity(ratings, {"audience_relevance": True})
    assert partial["score"] == 100  # ratings still stand
    assert partial["coverage"] == 0.2
    assert partial["uncertainty"] == 0.8
    assert partial["verdict"] == "VIABLE"  # coverage below the promising bar


def test_a_gate_rejects_a_high_score():
    result = score_opportunity(
        ALL, EVIDENCED, {"fabricated_claim": True}
    )
    assert result["score"] == 100
    assert result["rejected"] is True
    assert result["verdict"] == "REJECTED"
    assert result["rejection_gates"] == ["fabricated_claim"]


@pytest.mark.parametrize("bad", [-1, 4.5, "four", None])
def test_malformed_ratings_are_refused(bad):
    ratings = dict(ALL)
    ratings["timeliness"] = bad
    with pytest.raises(ValueError):
        score_opportunity(ratings)


def test_unknown_gate_is_refused():
    with pytest.raises(ValueError):
        score_opportunity(ALL, {}, {"viral_guarantee": True})


def test_breakdown_names_every_dimension_and_rule():
    ratings = {name: 0 for name in DIMENSIONS}
    ratings["timeliness"] = 3
    result = score_opportunity(ratings, {"timeliness": True})
    assert set(result["breakdown"]) == set(DIMENSIONS)
    assert set(result["rules_applied"]) == set(DIMENSIONS)
    assert result["breakdown"]["timeliness"]["weighted"] == 3.75


# --- lifecycle ------------------------------------------------------------

def test_lifecycle_needs_two_comparable_observations():
    assert classify_lifecycle([])["lifecycle"] == "INSUFFICIENT_EVIDENCE"
    one = classify_lifecycle([_at(2, 10)])
    assert one["lifecycle"] == "INSUFFICIENT_EVIDENCE"
    assert one["observations"] == 1


def test_missing_values_are_counted_not_treated_as_zero():
    points = [_at(3, 10), _at(2, None), _at(1, 14)]
    result = classify_lifecycle(points)
    assert result["observations"] == 2
    assert result["missing_observations"] == 1
    assert result["lifecycle"] == "EMERGING"


def test_a_cooling_trend():
    result = classify_lifecycle([_at(10, 100), _at(5, 80), _at(1, 60)])
    assert result["lifecycle"] == "COOLING"
    assert result["relative_growth"] < 0


def test_an_accelerating_trend():
    result = classify_lifecycle(
        [_at(20, 10), _at(15, 12), _at(10, 15), _at(5, 25), _at(1, 60)]
    )
    assert result["accelerating"] is True
    assert result["lifecycle"] == "ACCELERATING"


def test_a_long_flat_series_is_evergreen():
    base = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=60)
    points = [
        (base + dt.timedelta(days=i * 5), 100 + (i % 3))
        for i in range(12)
    ]
    result = classify_lifecycle(points)
    assert result["lifecycle"] == "EVERGREEN"


# --- evidence extraction --------------------------------------------------

def test_extract_features_only_fills_what_the_sources_prove():
    sources = [
        {"kind": "youtube", "url": "https://y/1", "published_at": (
            dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)
        ).isoformat()},
        {"kind": "news", "url": "https://n/1", "published_at": None},
    ]
    ratings, evidence = extract_features({"question": "Q"}, sources)
    assert ratings["timeliness"] == 3 and evidence["timeliness"] is True
    assert ratings["evidence_quality"] >= 1 and evidence["evidence_quality"] is True
    assert ratings["hook_packaging_potential"] == 0
    assert evidence["hook_packaging_potential"] is False


def test_score_card_returns_a_complete_record():
    card = score_card({"question": "Q"}, [])
    assert card["algorithm_version"]
    assert 0 <= card["score"] <= 100
    assert card["verdict"] in {"PROMISING", "VIABLE", "WEAK", "REJECTED"}
    assert card["coverage"] == 0.0


def test_editorial_block_validates_against_the_contract():
    schema = json.loads(
        (ROOT / "contracts" / "mission-card.schema.json").read_text()
    )
    block = score_card({"question": "Q"}, [])
    jsonschema.validate(block, schema["properties"]["editorial"])
