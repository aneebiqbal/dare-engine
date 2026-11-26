"""The Editorial Opportunity Score contract.

`GET /editorial/spec` lets the UI show the rubric and the gates.
`POST /editorial/score` computes the score deterministically from ratings; the
language model is never trusted with the arithmetic.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from editorial import (
    ALGORITHM_VERSION,
    DIMENSIONS,
    GATES,
    classify_lifecycle,
    score_opportunity,
)

router = APIRouter()

LIFECYCLES = [
    "EMERGING",
    "ACCELERATING",
    "ESTABLISHED",
    "SATURATED",
    "COOLING",
    "EVERGREEN",
    "INSUFFICIENT_EVIDENCE",
]


class ScoreIn(BaseModel):
    ratings: dict[str, float]
    evidence: dict[str, bool] = {}
    gates: dict[str, bool] = {}


class LifecycleIn(BaseModel):
    points: list[list[str | None, float | None]] = []
    now: str | None = None


@router.get("/editorial/spec")
def spec():
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "dimensions": [
            {"id": name, "weight": weight, "anchor_4": anchor}
            for name, (weight, anchor) in DIMENSIONS.items()
        ],
        "total_weight": sum(w for w, _ in DIMENSIONS.values()),
        "gates": sorted(GATES),
        "gate_reasons": GATES,
        "lifecycles": LIFECYCLES,
        "note": "ratings are anchored 0-4; missing evidence lowers coverage, never the score by guesswork",
    }


@router.post("/editorial/score")
def score(payload: ScoreIn):
    try:
        return score_opportunity(payload.ratings, payload.evidence, payload.gates)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/editorial/lifecycle")
def lifecycle(payload: LifecycleIn):
    import datetime as dt

    def parse(value: str | None) -> dt.datetime | None:
        if not value:
            return None
        try:
            text = value.replace("Z", "+00:00") if isinstance(value, str) else value
            return dt.datetime.fromisoformat(text)
        except ValueError:
            raise HTTPException(422, f"bad timestamp: {value}")

    points = []
    for at, value in payload.points:
        when = parse(at)
        if when is None and at is not None:
            raise HTTPException(422, f"bad timestamp: {at}")
        points.append((when, value))
    return classify_lifecycle(points, parse(payload.now))
