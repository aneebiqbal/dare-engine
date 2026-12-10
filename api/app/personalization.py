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
            "reactions": {}, "reaction_contributions": {}, "learning_enabled": True}


def _copy(prefs: dict) -> dict:
    return {
        "adjustments": dict(prefs.get("adjustments") or {}),
        "history": [dict(h) for h in (prefs.get("history") or [])],
        "reason_counts": dict(prefs.get("reason_counts") or {}),
        "reactions": dict(prefs.get("reactions") or {}),
        "reaction_contributions": {
            k: dict(v) for k, v in (prefs.get("reaction_contributions") or {}).items()
        },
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
    """A bounded tie-breaker in [-5, 5]; zero when learning is off.

    Both directions are honoured: a liked dimension lifts a candidate that is
    already strong on it, a disliked one lowers it. Weak candidates are not
    moved, so a reaction never promotes an idea that fails its editorial bar.
    """
    if not (prefs or {}).get("learning_enabled", True):
        return 0.0
    adjustments = (prefs or {}).get("adjustments") or {}
    breakdown = (candidate.get("editorial") or {}).get("breakdown") or {}
    total = 0.0
    for dim, adjustment in adjustments.items():
        if adjustment == 0:
            continue
        rating = (breakdown.get(dim) or {}).get("rating") or 0
        if rating >= STRONG_RATING:
            total += adjustment
    return round(max(-BOOST_BOUND, min(BOOST_BOUND, total)), 2)


# --- reversible like / dislike reactions -----------------------------------
#
# A reaction is a per-idea signal stored on the creator's preferences. Unlike a
# rejection, it does not change the idea's status; it nudges the bounded
# preference adjustments and is fully reversible. `unlike` / `undislike` undo
# the exact contribution of the previous reaction, not just its visual state.

LIKE_REASONS = (
    "more_entertaining", "better_creative_direction", "easier_to_produce",
    "stronger_hook", "more_original", "better_fit", "other",
)

LIKE_REASON_DELTAS = {
    "more_entertaining": {"hook_packaging_potential": 0.5},
    "better_creative_direction": {"originality_differentiation": 0.5},
    "easier_to_produce": {"creator_production_fit": 0.5},
    "stronger_hook": {"hook_packaging_potential": 0.5},
    "more_original": {"originality_differentiation": 0.5},
    "better_fit": {"audience_relevance": 0.5},
    "other": {},
}

REACTION_ACTIONS = ("like", "unlike", "dislike", "undislike")


def _clamp(value: float) -> float:
    return round(max(-ADJUSTMENT_BOUND, min(ADJUSTMENT_BOUND, value)), 2)


def _deltas_for(action: str, reason: str | None) -> dict:
    if action == "like":
        return dict(LIKE_REASON_DELTAS.get(reason, {})) if reason else {}
    if action == "dislike":
        return dict(REASON_DELTAS.get(reason, {})) if reason else {}
    return {}


def _reverse_contribution(out: dict, idea_id: str) -> None:
    """Subtract the idea's stored reaction contribution exactly once.

    The contribution is stored with the reaction, not derived from `history`:
    history is capped at HISTORY_LIMIT and an evicted entry would otherwise
    leave the learned adjustment behind after an unlike.
    """
    contrib = out["reaction_contributions"].pop(idea_id, None)
    if not contrib:
        return
    for dim, delta in (contrib.get("adjustments") or {}).items():
        out["adjustments"][dim] = _clamp((out["adjustments"].get(dim) or 0.0) - delta)
    reason = contrib.get("reason")
    if reason:
        key = f"{contrib.get('kind')}:{reason}"
        out["reason_counts"][key] = max(0, out["reason_counts"].get(key, 0) - 1)


def apply_reaction(prefs: dict, idea_id: str, action: str,
                   reason: str | None = None, note: str | None = None) -> dict:
    """Apply or reverse a like/dislike on one idea, reversibly and bounded."""
    if action not in REACTION_ACTIONS:
        raise ValueError(f"unknown reaction: {action}")
    out = _copy(prefs)
    kind = "like" if action in ("like", "unlike") else "dislike"

    if action in ("like", "dislike"):
        # Replacing a reaction reverses the old contribution first, so the net
        # adjustment is exactly the new reaction's.
        _reverse_contribution(out, idea_id)
        deltas = _deltas_for(action, reason)
        for dim, delta in deltas.items():
            out["adjustments"][dim] = _clamp((out["adjustments"].get(dim) or 0.0) + delta)
        if reason:
            key = f"{kind}:{reason}"
            out["reason_counts"][key] = out["reason_counts"].get(key, 0) + 1
        out["reaction_contributions"][idea_id] = {
            "kind": kind, "reason": reason, "adjustments": deltas,
        }
        out["history"].insert(0, {
            "reaction": kind, "idea_id": idea_id, "reason": reason,
            "note": (note or "")[:300],
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "adjustments": deltas, "reversed": False,
        })
        out["history"] = out["history"][:HISTORY_LIMIT]
        out["reactions"][idea_id] = kind
    else:
        _reverse_contribution(out, idea_id)
        out["reactions"].pop(idea_id, None)
    return out


def reactions_for(prefs: dict, idea_ids: list[str]) -> dict:
    """The creator's current reaction for each idea, for selected-state UI."""
    reactions = (prefs or {}).get("reactions") or {}
    return {i: reactions[i] for i in idea_ids if reactions.get(i) in ("like", "dislike")}
