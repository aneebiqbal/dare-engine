"""Bounded pairwise ranking for a shortlist of qualified opportunities.

Absolute scores compress a diverse shortlist into a narrow band. A bounded
head-to-head pass asks, for each pair, which video is more useful, more
original, more feasible and better evidenced — and records the reason. The
canonical editorial score is preserved separately; this is a comparative
preference, never a new absolute number.

The model pass is optional and bounded (a shortlist, not all pairs of a large
pool). A deterministic Borda fallback from the canonical dimensions keeps the
capability usable when the model is unavailable, and is labelled as such.
"""
from __future__ import annotations

import itertools
import json

from .ai import run_ai
from .config import settings

MAX_SHORTLIST = 5

SYSTEM = (
    "You are a senior creator editor comparing video opportunities head to "
    "head. For each pair, decide which is the better video to make for this "
    "creator and audience, considering viewer usefulness, originality, "
    "feasibility and evidence. Do not invent evidence. Return JSON only."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "comparisons": {
            "type": "array",
            "maxItems": 10,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "a": {"type": "integer", "minimum": 0},
                    "b": {"type": "integer", "minimum": 0},
                    "winner": {"type": "integer", "minimum": 0},
                    "reason": {"type": "string", "minLength": 10},
                },
                "required": ["a", "b", "winner", "reason"],
            },
        }
    },
    "required": ["comparisons"],
}


def _summary(idea: dict) -> dict:
    concept = idea.get("concept") or {}
    return {
        "title": idea.get("title"),
        "promise": idea.get("promise"),
        "audience_problem": concept.get("audience_problem"),
        "demonstration": concept.get("demonstration"),
        "experiment_status": concept.get("experiment_status"),
        "score": (idea.get("editorial") or {}).get("score"),
        "coverage": (idea.get("editorial") or {}).get("coverage"),
    }


def deterministic_ranking(ideas: list[dict]) -> list[dict]:
    """Borda count from the canonical dimensions. Labelled, model-free."""
    scores = []
    for idea in ideas:
        editorial = idea.get("editorial") or {}
        concept = idea.get("concept") or {}
        points = (
            (editorial.get("score") or 0) * 1.0
            + (editorial.get("coverage") or 0) * 20
            + (4 if concept.get("demonstration") else 0)
        )
        scores.append((points, idea))
    scores.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            "id": i.get("id"), "title": i.get("title"),
            "points": round(points, 2), "source": "deterministic_borda",
        }
        for points, i in scores
    ]


def compare(user: dict, ideas: list[dict]) -> dict:
    """One bounded model pass over the shortlist. Returns a ranking + reasons."""
    if len(ideas) < 2:
        return {
            "ranking": deterministic_ranking(ideas),
            "comparisons": [],
            "fallback": True,
            "source": "deterministic_borda",
        }
    shortlist = ideas[:MAX_SHORTLIST]
    pairs = list(itertools.combinations(range(len(shortlist)), 2))
    payload = [_summary(i) for i in shortlist]
    prompt = (
        "Shortlist:\n" + json.dumps(payload, ensure_ascii=False)
        + "\n\nCompare every pair. For each, set a and b to the shortlist "
        "indices, winner to the better index, and a short reason."
    )
    model = settings.creative_model or settings.script_model or None
    result, fallback = run_ai(
        user, "research", "pairwise_rank", SYSTEM, prompt, SCHEMA, model=model,
        durable=True,
    )
    wins = [0] * len(shortlist)
    comparisons = []
    if not fallback and result:
        for item in result.get("comparisons", []):
            a, b, winner = item.get("a"), item.get("b"), item.get("winner")
            if not all(isinstance(x, int) for x in (a, b, winner)):
                continue
            if not (0 <= a < len(shortlist) and 0 <= b < len(shortlist)):
                continue
            if winner not in (a, b):
                continue
            wins[winner] += 1
            comparisons.append({
                "a": shortlist[a].get("title"),
                "b": shortlist[b].get("title"),
                "winner": shortlist[winner].get("title"),
                "reason": (item.get("reason") or "")[:300],
                "source": "model_pairwise",
            })
    if not comparisons:
        return {
            "ranking": deterministic_ranking(shortlist),
            "comparisons": [],
            "fallback": True,
            "source": "deterministic_borda",
        }
    order = sorted(range(len(shortlist)), key=lambda i: wins[i], reverse=True)
    ranking = [
        {
            "id": shortlist[i].get("id"), "title": shortlist[i].get("title"),
            "wins": wins[i], "source": "model_pairwise",
        }
        for i in order
    ]
    return {
        "ranking": ranking,
        "comparisons": comparisons,
        "fallback": False,
        "source": "model_pairwise",
    }
