"""Clipdesk Creator Intelligence Engine — the deterministic core.

Two jobs, both computed here and never by a language model:

* `score_opportunity` turns anchored 0-4 ratings into the Editorial Opportunity
  Score (the rubric in docs/ALGORITHM_SPECIFICATION.md). A model or an editor
  may propose the ratings; the weighted total, the gates and the evidence
  coverage are arithmetic.
* `classify_lifecycle` labels a trend from comparable observations, using
  explicit missing values instead of treating absent data as zero.

Everything here is pure so the worker, the API and the tests share one answer.
"""
from __future__ import annotations

import datetime as _dt

ALGORITHM_VERSION = "ccie-editorial-1"

# dimension id -> (weight out of 100, anchor meaning of a 4)
DIMENSIONS: dict[str, tuple[int, str]] = {
    "audience_relevance": (20, "the intended audience clearly wants this"),
    "verified_current_demand": (15, "permitted current evidence shows demand"),
    "originality_differentiation": (15, "a distinguishable take, not a copy"),
    "hook_packaging_potential": (15, "a strong opening and an honest title"),
    "viewer_value_payoff": (15, "the promised value is delivered inside"),
    "creator_production_fit": (10, "the creator can actually make it"),
    "timeliness": (5, "it matters this week, not last year"),
    "evidence_quality": (5, "claims trace to legitimate sources"),
}
TOTAL_WEIGHT = sum(w for w, _ in DIMENSIONS.values())
assert TOTAL_WEIGHT == 100

# Hard rejection gates. A true gate overrides any score.
GATES = {
    "fabricated_claim": "a factual claim has no legitimate source",
    "misleading_title": "the packaging overstates what the video delivers",
    "missing_audience_value": "no viewer would care after watching",
    "unproduceable_promise": "the creator cannot deliver the promised result",
    "unacceptable_originality_risk": "the take copies existing work",
    "unsupported_source_assertion": "a source-dependent claim is unchecked",
    "incompatible_creator_preferences": "the creator excluded this subject",
    "policy_conflict": "a mandatory platform, copyright or privacy rule applies",
}

# Lifecycle thresholds. Heuristics, recorded as hypotheses in the registry.
ACCELERATION_RATIO = 1.2
COOLING_REL = -0.15
EMERGING_REL = 0.20
FLAT_REL = 0.10
ESTABLISHED_DAYS = 14
EVERGREEN_DAYS = 28


def score_opportunity(
    ratings: dict[str, float],
    evidence: dict[str, bool] | None = None,
    gates: dict[str, bool] | None = None,
) -> dict:
    """Score one opportunity. Raises ValueError on a malformed rating.

    Missing evidence costs points: a dimension with `evidence=False` keeps its
    rating but is reported as unevidenced and lowers `coverage`, so an
    incomplete candidate can never look complete.
    """
    evidence = evidence or {}
    gates = gates or {}
    breakdown = {}
    for dim, (weight, anchor) in DIMENSIONS.items():
        raw = ratings.get(dim)
        if raw is None:
            raise ValueError(f"rating required for {dim}")
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{dim} rating must be a number")
        if not 0 <= value <= 4:
            raise ValueError(f"{dim} rating must be within 0..4")
        backed = bool(evidence.get(dim, False))
        breakdown[dim] = {
            "rating": round(value, 2),
            "weight": weight,
            "weighted": round(weight * value / 4, 2),
            "evidenced": backed,
            "anchor_4": anchor,
        }
    triggered = sorted(g for g, on in gates.items() if on and g in GATES)
    unknown_gates = sorted(g for g in gates if g not in GATES)
    if unknown_gates:
        raise ValueError(f"unknown gate(s): {', '.join(unknown_gates)}")

    total = round(sum(d["weighted"] for d in breakdown.values()), 2)
    coverage = round(
        sum(d["weight"] for d in breakdown.values() if d["evidenced"]) / TOTAL_WEIGHT,
        3,
    )
    # Uncertainty is the unevidenced weight share, not a calibrated probability.
    uncertainty = round(1 - coverage, 3)
    rejected = bool(triggered)
    # BREAKOUT (≥85 with strong coverage) is the cream-of-crop bar used to
    # auto-develop scripts. It is an editorial prioritization signal, never a
    # probability of views. Gates still override any score.
    if rejected:
        verdict = "REJECTED"
    elif total >= 85 and coverage >= 0.8:
        verdict = "BREAKOUT"
    elif total >= 70 and coverage >= 0.8:
        verdict = "PROMISING"
    elif total >= 50:
        verdict = "VIABLE"
    else:
        verdict = "WEAK"
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "score": total,
        "score_max": TOTAL_WEIGHT,
        "verdict": verdict,
        "rejected": rejected,
        "rejection_gates": triggered,
        "coverage": coverage,
        "uncertainty": uncertainty,
        "breakdown": breakdown,
        "rules_applied": sorted(breakdown),
    }


def classify_lifecycle(points: list, now: _dt.datetime | None = None) -> dict:
    """Label a trend from comparable (observed_at, value) pairs.

    `value=None` is an explicit missing observation: it is counted, never
    treated as zero. Fewer than two real observations is INSUFFICIENT_EVIDENCE.
    """
    valid = []
    missing = 0
    for point in points or []:
        at, value = point
        if value is None:
            missing += 1
            continue
        valid.append((at, float(value)))
    valid.sort(key=lambda p: p[0])
    if len(valid) < 2:
        return {
            "lifecycle": "INSUFFICIENT_EVIDENCE",
            "observations": len(valid),
            "missing_observations": missing,
            "velocity_per_day": None,
            "relative_growth": None,
            "note": "fewer than two comparable observations",
        }
    first, last = valid[0], valid[-1]
    span = (last[0] - first[0]).total_seconds() / 86400
    if span <= 0:
        span = 1 / 1440  # same-minute samples: one minute of evidence
    velocity = (last[1] - first[1]) / span
    base = abs(first[1]) if first[1] else 1.0
    relative = (last[1] - first[1]) / base

    mid = len(valid) // 2
    head_span = max((valid[mid][0] - first[0]).total_seconds() / 86400, 1 / 1440)
    tail_span = max((last[0] - valid[mid][0]).total_seconds() / 86400, 1 / 1440)
    head_v = (valid[mid][1] - first[1]) / head_span
    tail_v = (last[1] - valid[mid][1]) / tail_span
    accelerating = tail_v > head_v * ACCELERATION_RATIO

    if relative <= COOLING_REL:
        lifecycle = "COOLING"
    elif relative >= 0.50 and accelerating:
        lifecycle = "ACCELERATING"
    elif relative >= EMERGING_REL:
        lifecycle = "EMERGING"
    elif span >= EVERGREEN_DAYS and abs(relative) <= FLAT_REL:
        lifecycle = "EVERGREEN"
    elif span >= ESTABLISHED_DAYS and abs(relative) <= FLAT_REL:
        lifecycle = "ESTABLISHED"
    else:
        lifecycle = "SATURATED" if abs(relative) <= FLAT_REL else "ESTABLISHED"
    return {
        "lifecycle": lifecycle,
        "observations": len(valid),
        "missing_observations": missing,
        "span_days": round(span, 3),
        "velocity_per_day": round(velocity, 4),
        "relative_growth": round(relative, 4),
        "accelerating": accelerating,
    }


def extract_features(card: dict, sources: list[dict]) -> tuple[dict, dict]:
    """Evidence-backed features only, for a mission card and its sources.

    Subjective dimensions are returned as 0/unevidenced rather than guessed;
    the caller may override them with a rated review. This keeps an untouched
    card's score honestly low.
    """
    evidence = {dim: False for dim in DIMENSIONS}
    ratings = {dim: 0 for dim in DIMENSIONS}
    stamps = []
    for source in sources or []:
        raw = source.get("published_at")
        if not raw:
            continue
        try:
            stamps.append(_dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00")))
        except ValueError:
            continue
    kinds = {s.get("kind") for s in sources or [] if s.get("kind")}
    if stamps:
        newest = max(stamps)
        age_days = (_dt.datetime.now(newest.tzinfo) - newest).total_seconds() / 86400
        if age_days <= 1:
            ratings["timeliness"] = 3
        elif age_days <= 7:
            ratings["timeliness"] = 2
        elif age_days <= 30:
            ratings["timeliness"] = 1
        evidence["timeliness"] = True
    if sources:
        n = len(sources)
        ratings["evidence_quality"] = 3 if (len(kinds) >= 3 and n >= 5) else 2 if n >= 2 else 1
        evidence["evidence_quality"] = True
    return ratings, evidence


def score_card(card: dict, sources: list[dict]) -> dict:
    """Return the `editorial` block for a stored card.

    Subjective dimensions are not invented, so an unrated card scores low with
    low coverage rather than appearing strong.
    """
    ratings, evidence = extract_features(card, sources)
    return score_opportunity(ratings, evidence)
