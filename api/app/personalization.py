"""Bounded creator preference learning from explicit feedback.

One rejection is a signal, never a rule. Adjustments are clamped per dimension,
the history is capped, learning can be disabled and preferences can be reset.
The adjustment is a small ranking tie-breaker only; it never changes the
canonical editorial score or invents factual evidence.
"""
from __future__ import annotations

import datetime

REASONS = (
    "not_relevant_to_my_audience", "already_covered_this", "too_generic",
    "too_difficult_to_produce", "wrong_format", "weak_opening", "weak_payoff",
    "not_original_enough", "incorrect_information", "other",
)

# Each explicit reason nudges the editorial dimensions it directly speaks to.
REASON_DELTAS = {
    "not_relevant_to_my_audience": {"audience_relevance": -0.5},
    "already_covered_this": {"originality_differentiation": -0.5},
    "too_generic": {"originality_differentiation": -0.5},
    "not_original_enough": {"originality_differentiation": -0.5},
    "too_difficult_to_produce": {"creator_production_fit": -0.5},
    "wrong_format": {"creator_production_fit": -0.5},
    "weak_opening": {"hook_packaging_potential": -0.5},
    "weak_payoff": {"viewer_value_payoff": -0.5},
    "incorrect_information": {"evidence_quality": -1.0},
    "other": {},
}

ADJUSTMENT_BOUND = 1.0
HISTORY_LIMIT = 20
BOOST_BOUND = 5.0
STRONG_RATING = 3


def empty() -> dict:
    return {"adjustments": {}, "history": [], "reason_counts": {},
            "learning_enabled": True}


def _copy(prefs: dict) -> dict:
    return {
        "adjustments": dict(prefs.get("adjustments") or {}),
        "history": [dict(h) for h in (prefs.get("history") or [])],
        "reason_counts": dict(prefs.get("reason_counts") or {}),
        "learning_enabled": bool(prefs.get("learning_enabled", True)),
    }


def apply_feedback(prefs: dict, reason: str, note: str | None = None) -> dict:
    if reason not in REASONS:
        raise ValueError(f"unknown rejection reason: {reason}")
    out = _copy(prefs)
    entry = {
        "reason": reason, "note": (note or "")[:300],
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "adjustments": {},
    }
    for dim, delta in REASON_DELTAS[reason].items():
        value = (out["adjustments"].get(dim) or 0.0) + delta
        out["adjustments"][dim] = round(
            max(-ADJUSTMENT_BOUND, min(ADJUSTMENT_BOUND, value)), 2
        )
        entry["adjustments"][dim] = delta
    out["reason_counts"][reason] = out["reason_counts"].get(reason, 0) + 1
    out["history"].insert(0, entry)
    out["history"] = out["history"][:HISTORY_LIMIT]
    return out


def set_enabled(prefs: dict, enabled: bool) -> dict:
    out = _copy(prefs)
    out["learning_enabled"] = bool(enabled)
    return out


def reset(prefs: dict) -> dict:
    return empty()


def json_dumps(value) -> str:
    import json

    return json.dumps(value)


def ranking_boost(candidate: dict, prefs: dict) -> float:
    """A bounded tie-breaker in [-5, 5]; zero when learning is off."""
    if not (prefs or {}).get("learning_enabled", True):
        return 0.0
    adjustments = (prefs or {}).get("adjustments") or {}
    breakdown = (candidate.get("editorial") or {}).get("breakdown") or {}
    total = 0.0
    for dim, adjustment in adjustments.items():
        if adjustment >= 0:
            continue
        rating = (breakdown.get(dim) or {}).get("rating") or 0
        if rating >= STRONG_RATING:
            total += adjustment
    return round(max(-BOOST_BOUND, min(BOOST_BOUND, total)), 2)
