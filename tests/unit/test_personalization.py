"""Explicit rejection feedback -> bounded, reversible preference adjustments."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import personalization  # noqa: E402


def test_unknown_reason_is_rejected():
    with pytest.raises(ValueError):
        personalization.apply_feedback({}, "because I felt like it")


def test_adjustments_are_clamped_and_explainable():
    prefs = {}
    for _ in range(5):
        prefs = personalization.apply_feedback(prefs, "weak_payoff")
    assert prefs["adjustments"]["viewer_value_payoff"] == -1.0
    assert prefs["history"][0]["reason"] == "weak_payoff"
    assert prefs["history"][0]["adjustments"]["viewer_value_payoff"] == -0.5


def test_history_is_bounded():
    prefs = {}
    for i in range(30):
        prefs = personalization.apply_feedback(prefs, "too_generic", note=str(i))
    assert len(prefs["history"]) == 20
    assert prefs["history"][0]["note"] == "29"


def test_learning_can_be_disabled_and_reset():
    prefs = personalization.apply_feedback({}, "too_generic")
    prefs = personalization.set_enabled(prefs, False)
    assert prefs["learning_enabled"] is False
    assert personalization.reset(prefs) == personalization.empty()


def test_ranking_boost_only_touches_strong_dimensions():
    prefs = {"adjustments": {"viewer_value_payoff": -1.0,
                             "audience_relevance": -0.5},
             "learning_enabled": True, "history": [], "reason_counts": {}}
    candidate = {"editorial": {"breakdown": {
        "viewer_value_payoff": {"rating": 4},
        "audience_relevance": {"rating": 2},
        "timeliness": {"rating": 3},
    }}}
    boost = personalization.ranking_boost(candidate, prefs)
    assert boost == -1.0, "only the strong weak-payoff dimension is adjusted"
    assert personalization.ranking_boost(candidate, personalization.empty()) == 0.0


def test_boost_never_exceeds_its_bound():
    prefs = {"adjustments": {dim: -1.0 for dim in (
        "audience_relevance", "verified_current_demand", "originality_differentiation",
        "hook_packaging_potential", "viewer_value_payoff", "creator_production_fit",
        "timeliness", "evidence_quality")}, "learning_enabled": True,
        "history": [], "reason_counts": {}}
    candidate = {"editorial": {"breakdown": {
        dim: {"rating": 4} for dim in prefs["adjustments"]}}}
    assert personalization.ranking_boost(candidate, prefs) == -5.0


def test_profile_exposes_and_reverses_preferences():
    """The creator can see and reverse what the Brain learned (Mission 005)."""
    from app import creators, db

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (gen_random_uuid()) RETURNING id")
            user = str(cur.fetchone()[0])
    try:
        creators.save_profile(user, {"display_name": "Pref Test"})
        prefs = personalization.apply_feedback({}, "too_generic")
        creators.save_profile(user, {"preferences": prefs})
        got = creators.get_profile(user)
        assert got["preferences"]["adjustments"]["originality_differentiation"] == -0.5

        creators.save_profile(user, {"preferences": "reset"})
        assert creators.get_profile(user)["preferences"] == personalization.empty()

        creators.save_profile(user, {"preferences": {"learning_enabled": False}})
        got = creators.get_profile(user)
        assert got["preferences"]["learning_enabled"] is False
        assert got["preferences"]["history"] == []
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM creator_profiles WHERE user_id=%s", (user,))
                cur.execute("DELETE FROM users WHERE id=%s", (user,))
