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


# --- Mission 008: reversible like / dislike ---------------------------------

def test_like_then_unlike_reverses_exactly():
    prefs = personalization.apply_reaction({}, "idea-1", "like", "more_original")
    assert prefs["reactions"]["idea-1"] == "like"
    assert prefs["adjustments"]["originality_differentiation"] == 0.5
    undone = personalization.apply_reaction(prefs, "idea-1", "unlike")
    assert undone["reactions"] == {}
    assert undone["adjustments"].get("originality_differentiation", 0.0) == 0.0


def test_dislike_then_undislike_restores_the_signal():
    prefs = personalization.apply_reaction({}, "idea-2", "dislike", "too_generic")
    assert prefs["reactions"]["idea-2"] == "dislike"
    assert prefs["adjustments"]["originality_differentiation"] == -0.5
    undone = personalization.apply_reaction(prefs, "idea-2", "undislike")
    assert undone["reactions"] == {}
    assert undone["adjustments"].get("originality_differentiation", 0.0) == 0.0


def test_replacing_a_reaction_does_not_double_count():
    prefs = personalization.apply_reaction({}, "idea-3", "dislike", "too_generic")
    prefs = personalization.apply_reaction(prefs, "idea-3", "like", "more_original")
    # The dislike's -0.5 is reversed before the like's +0.5 is applied.
    assert prefs["adjustments"]["originality_differentiation"] == 0.5
    assert prefs["reactions"]["idea-3"] == "like"


def test_unknown_reaction_action_is_rejected():
    with pytest.raises(ValueError):
        personalization.apply_reaction({}, "idea-4", "love")


def test_like_lifts_only_a_strong_dimension():
    prefs = personalization.apply_reaction({}, "idea-5", "like", "stronger_hook")
    candidate = {"editorial": {"breakdown": {
        "hook_packaging_potential": {"rating": 4},
        "viewer_value_payoff": {"rating": 1},
    }}}
    assert personalization.ranking_boost(candidate, prefs) == 0.5


def test_reactions_for_returns_only_known_ideas():
    prefs = personalization.apply_reaction({}, "idea-6", "like")
    assert personalization.reactions_for(prefs, ["idea-6", "idea-7"]) == {"idea-6": "like"}


def test_unlike_reverses_after_history_eviction():
    """Reversal must not depend on the capped history (Mission 008 audit)."""
    prefs = personalization.apply_reaction({}, "idea-7", "like", "more_original")
    for i in range(personalization.HISTORY_LIMIT):
        prefs = personalization.apply_feedback(prefs, "weak_payoff", note=str(i))
    assert all(h.get("idea_id") != "idea-7" for h in prefs["history"])
    undone = personalization.apply_reaction(prefs, "idea-7", "unlike")
    assert undone["reactions"] == {}
    assert undone["adjustments"].get("originality_differentiation", 0.0) == 0.0
