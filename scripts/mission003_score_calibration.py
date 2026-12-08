#!/usr/bin/env python3
"""Editorial rubric calibration for Mission 003.

Scores a compact labelled set through the deterministic rubric
(``shared/editorial.score_opportunity``) and checks that the dimensions
separate the cases the mission named: an excellent concept, a good but
incomplete one, a generic news idea, a misleading clickbait title, a strong
original concept with weak evidence, and a near-duplicate.

The ratings are labelled inputs (a model or a human proposes them); the
arithmetic is the product's. This report does not change any weight or gate.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))

from editorial import DIMENSIONS, score_opportunity  # noqa: E402

# id, label, ratings, evidence flags
CASES = [
    ("excellent", "Excellent: original experiment, real demand, filmable", {
        "audience_relevance": 4, "verified_current_demand": 4,
        "originality_differentiation": 4, "hook_packaging_potential": 4,
        "viewer_value_payoff": 4, "creator_production_fit": 4,
        "timeliness": 3, "evidence_quality": 3,
    }, {k: True for k in DIMENSIONS}),
    ("good_incomplete", "Good but incomplete: no observable demand yet", {
        "audience_relevance": 3, "verified_current_demand": 0,
        "originality_differentiation": 4, "hook_packaging_potential": 3,
        "viewer_value_payoff": 3, "creator_production_fit": 3,
        "timeliness": 2, "evidence_quality": 2,
    }, {"audience_relevance": True, "verified_current_demand": False,
        "originality_differentiation": True, "hook_packaging_potential": False,
        "viewer_value_payoff": False, "creator_production_fit": True,
        "timeliness": True, "evidence_quality": True}),
    ("bp_real", "Real Breakthrough Pulse candidate (run 3b7caa29)", {
        "audience_relevance": 4, "verified_current_demand": 4,
        "originality_differentiation": 4, "hook_packaging_potential": 3,
        "viewer_value_payoff": 3, "creator_production_fit": 1,
        "timeliness": 4, "evidence_quality": 3,
    }, {"audience_relevance": True, "verified_current_demand": True,
        "originality_differentiation": True, "hook_packaging_potential": False,
        "viewer_value_payoff": False, "creator_production_fit": True,
        "timeliness": True, "evidence_quality": True}),
    ("generic_news", "Generic news idea: a release, no mechanism", {
        "audience_relevance": 1, "verified_current_demand": 1,
        "originality_differentiation": 1, "hook_packaging_potential": 1,
        "viewer_value_payoff": 1, "creator_production_fit": 2,
        "timeliness": 4, "evidence_quality": 3,
    }, {"audience_relevance": False, "verified_current_demand": False,
        "originality_differentiation": True, "hook_packaging_potential": False,
        "viewer_value_payoff": False, "creator_production_fit": True,
        "timeliness": True, "evidence_quality": True}),
    ("clickbait", "Misleading clickbait: overstates the payoff", {
        "audience_relevance": 3, "verified_current_demand": 2,
        "originality_differentiation": 2, "hook_packaging_potential": 1,
        "viewer_value_payoff": 0, "creator_production_fit": 2,
        "timeliness": 2, "evidence_quality": 1,
    }, {"audience_relevance": True, "verified_current_demand": False,
        "originality_differentiation": False, "hook_packaging_potential": False,
        "viewer_value_payoff": False, "creator_production_fit": True,
        "timeliness": True, "evidence_quality": False}),
    ("strong_weak_evidence", "Strong original concept, weak evidence", {
        "audience_relevance": 3, "verified_current_demand": 0,
        "originality_differentiation": 4, "hook_packaging_potential": 4,
        "viewer_value_payoff": 3, "creator_production_fit": 3,
        "timeliness": 1, "evidence_quality": 0,
    }, {"audience_relevance": False, "verified_current_demand": False,
        "originality_differentiation": True, "hook_packaging_potential": False,
        "viewer_value_payoff": False, "creator_production_fit": True,
        "timeliness": True, "evidence_quality": False}),
    ("near_duplicate", "Near-duplicate of an existing idea", {
        "audience_relevance": 3, "verified_current_demand": 3,
        "originality_differentiation": 0, "hook_packaging_potential": 2,
        "viewer_value_payoff": 2, "creator_production_fit": 3,
        "timeliness": 2, "evidence_quality": 2,
    }, {"audience_relevance": True, "verified_current_demand": True,
        "originality_differentiation": True, "hook_packaging_potential": False,
        "viewer_value_payoff": False, "creator_production_fit": True,
        "timeliness": True, "evidence_quality": True}),
]


def main() -> int:
    rows = []
    for cid, label, ratings, evidence in CASES:
        out = score_opportunity(ratings, evidence)
        rows.append({"id": cid, "label": label, "score": out["score"],
                     "verdict": out["verdict"], "coverage": out["coverage"],
                     "uncertainty": out["uncertainty"]})
    order = {r["id"]: r["score"] for r in rows}
    checks = {
        "excellent_is_breakout": order["excellent"] >= 85,
        "generic_news_is_below_promising": order["generic_news"] < 70,
        "clickbait_is_below_good": order["clickbait"] < order["good_incomplete"],
        "near_duplicate_is_below_good": order["near_duplicate"] < order["good_incomplete"],
        "strong_weak_evidence_is_below_excellent":
            order["strong_weak_evidence"] < order["excellent"],
        "bp_real_is_viable_or_better": order["bp_real"] >= 70,
    }
    report = {
        "algorithm_version": score_opportunity(
            {k: 0 for k in DIMENSIONS}, {k: False for k in DIMENSIONS}
        )["algorithm_version"],
        "dimensions": {k: w for k, (w, _a) in DIMENSIONS.items()},
        "cases": rows,
        "checks": checks,
        "threshold_unchanged": True,
        "note": ("The rubric is unchanged. The real candidate's deficit is "
                 "viewer_value_payoff and creator_production_fit (unevidenced / "
                 "thin persona), not a miscalibrated weight."),
    }
    out = ROOT / "docs" / "mission-003" / "score-calibration.json"
    out.write_text(json.dumps(report, indent=2))
    for r in rows:
        print(f"{r['score']:6.2f}  {r['verdict']:10s}  {r['id']}")
    print(json.dumps(checks, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
