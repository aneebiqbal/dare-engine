"""M2 opportunity qualification: hard gates, classification, evidence-fed scoring.

The deterministic rubric in `shared/editorial.py` stays the arithmetic. What
changes is the *evidence* fed into it and the gates applied before a candidate
may lead. A model opinion is never counted as factual evidence; subjective
judgement is rated separately and marked unevidenced.
"""
from __future__ import annotations

import datetime
import re

from . import demand
from .scripts import _tokens
from editorial import DIMENSIONS, score_opportunity

QUALIFICATION_VERSION = "ccie-qualification-1"

GENERIC_PREMISE = re.compile(
    r"\b(future of|what (we|to) can expect|everything you need|top \d+|"
    r"the ultimate guide|a comprehensive guide|beginner'?s guide|"
    r"a guide to|introduction to|explained|for beginners|"
    r"the truth about|why .{0,20} matters)\b",
    re.I,
)
# Specificity markers: a concrete subject, a named tool, a place. Not a number:
# a number is the look of specificity, and scoring it taught the model to
# invent measurements (owner directive).
_SPECIFIC = re.compile(
    r"\b(python|javascript|rust|go\b|django|react|node|docker|kubernetes|"
    r"arduino|raspberry|excel|sql|gta|mario|zelda|minecraft|arcade|capsule|"
    r"crt|dup(e|licate)|hashing|api|budget|rent|exam|interview)\b",
    re.I,
)
# A claim of recency, not the bare words "now" or "new": "it is now the largest
# asset manager" and "a new way to see it" are not urgency, and treating them
# as such rejected every evergreen concept whose rationale used ordinary prose.
_URGENCY = re.compile(
    r"\b(today|tonight|yesterday|this (week|month|morning)|last week|breaking|"
    r"latest|recently|right now|just (launched|released|announced|published|"
    r"happened|dropped|cut|raised|passed)|(newly|just) (released|announced)|"
    r"new (release|report|data|figures|rule|law|study|announcement|decision)|"
    # "Recent discussions on sustainable living…" citing a 2024 thread (run
    # 60156908) is a recency claim the evidence does not support.
    r"recent (discussions?|threads?|posts?|videos?|uploads?|reports?|studies|"
    r"research|news|changes|updates?|releases?|complaints?|reddit threads?)|"
    r"(newly|just) (posted|uploaded|dropped)|went viral)\b",
    re.I,
)
_PROBLEM = re.compile(
    r"\b(how to|fix|solve|avoid|prevent|replace|alternative|migrate|"
    r"remove|clean|speed up|cheap|free)\b",
    re.I,
)
_EVERGREEN_DAYS = 28


def specificity(text: str) -> int:
    """0-4 how concrete a title/angle/hook/promise is. A labelled heuristic.

    A named subject and a concrete act on camera count. A number or a question
    mark does not: both reward the look of specificity, and rewarding them
    taught the model to invent measurements and results. Same rule as
    ``creative.title_specificity``.
    """
    from . import creative

    text = (text or "").strip()
    if not text:
        return 0
    score = 1
    if len(text) >= 25:
        score += 1
    if creative.names_subject(text) or _SPECIFIC.search(text):
        score += 1
    if creative._ACT.search(text):
        score += 1
    return min(score, 4)


def _text(value) -> str:
    """A creator field as text: a provenance wrapper is unwrapped and a list
    joined, so an unexpected shape degrades a rating instead of crashing the
    run (it once raised AttributeError on a {value, provenance} dict)."""
    if isinstance(value, dict):
        value = value.get("value", "")
    if isinstance(value, (list, tuple)):
        return " ".join(_text(v) for v in value)
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _items(value) -> list[str]:
    """A creator list field as lower-case strings, tolerating a wrapper."""
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, str):
        value = [value]
    return [_text(v).lower() for v in (value or []) if _text(v).strip()]


def hard_gates(candidate: dict, creator: dict | None,
               records: list[dict]) -> list[str]:
    """Gates that reject a candidate outright. Each is a documented reason."""
    gates: list[str] = []
    title = candidate.get("title") or ""
    angle = candidate.get("angle") or ""
    audience = (candidate.get("audience") or "").strip()
    promise = (candidate.get("promise") or "").strip()
    if not audience or len(audience) < 4:
        gates.append("missing_audience")
    if not promise or len(promise) < 8:
        gates.append("missing_audience_value")
    if GENERIC_PREMISE.search(title) and specificity(title) < 3:
        gates.append("generic_premise")
    if not candidate.get("sources"):
        gates.append("fabricated_evidence")
    if _URGENCY.search(candidate.get("why_now") or ""):
        stamps = [
            r.get("published_at") for r in records
            if r.get("source_url") in set(candidate.get("sources") or [])
            and r.get("published_at")
        ]
        fresh = False
        for stamp in stamps:
            try:
                age = (
                    datetime.datetime.now(datetime.timezone.utc)
                    - datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                ).days
                if age <= 7:
                    fresh = True
            except ValueError:
                continue
        if not fresh:
            gates.append("unsupported_urgency")
    if creator:
        avoid = set(_items(creator.get("avoid_topics")))
        exclusions = set(_items(creator.get("exclusions")))
        haystack = f"{title} {angle}".lower()
        if any(a and a in haystack for a in avoid | exclusions):
            gates.append("incompatible_creator_preferences")
    from . import creative
    for code in creative.entertainment_block_codes(candidate):
        lowered = code.lower()
        if lowered not in gates:
            gates.append(lowered)
    return gates


def classify_opportunity(candidate: dict, records: list[dict],
                         signals: list[dict]) -> str:
    """One of the plan's opportunity classes. Deterministic, labelled."""
    observed = [
        s for s in signals if s.get("classification") == "OBSERVED_DEMAND"
    ]
    cited_urls = set(candidate.get("sources") or [])
    cited = [r for r in records if r.get("source_url") in cited_urls] or records
    stamps = [r.get("published_at") for r in cited if r.get("published_at")]
    newest = None
    for stamp in stamps:
        try:
            moment = datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        except ValueError:
            continue
        newest = moment if newest is None or moment > newest else newest
    age_days = (
        (datetime.datetime.now(datetime.timezone.utc) - newest).days
        if newest else None
    )
    providers = {r.get("provider") for r in cited}
    title = (candidate.get("title") or "").lower()
    if observed and any(
        (s.get("subject") or "").lower()[:20] in title or title[:20] in (s.get("subject") or "").lower()
        for s in observed
    ):
        return "UNANSWERED_AUDIENCE_QUESTION"
    if _PROBLEM.search(candidate.get("angle") or "") or _PROBLEM.search(title):
        return "PRACTICAL_PROBLEM"
    if age_days is not None and age_days <= 3 and len(providers) >= 2:
        return "BREAKING_DEVELOPMENT"
    if age_days is not None and age_days <= 10 and len(providers) >= 2:
        return "EMERGING_TOPIC"
    if age_days is not None and age_days >= _EVERGREEN_DAYS:
        return "EVERGREEN_OPPORTUNITY"
    if len(cited) <= 6:
        return "CONTENT_GAP_HYPOTHESIS"
    return "EMERGING_TOPIC"


def _titles(existing) -> list[str]:
    """Titles from a list of titles or of idea/concept dicts."""
    out = []
    for item in existing or []:
        title = item.get("title") if isinstance(item, dict) else item
        if isinstance(title, str) and title.strip():
            out.append(title)
    return out


def _distinctiveness(candidate: dict, existing_titles: list) -> int:
    """0-4 originality against the channel's existing ideas. Heuristic."""
    tokens = _tokens(f"{candidate.get('title')} {candidate.get('angle')}")
    if not tokens:
        return 0
    best = 0.0
    for title in _titles(existing_titles):
        other = _tokens(title)
        if not other:
            continue
        overlap = len(tokens & other) / max(len(tokens), 1)
        best = max(best, overlap)
    if best >= 0.7:
        return 0
    if best >= 0.4:
        return 2
    if best >= 0.2:
        return 3
    return 4


def score(candidate: dict, records: list[dict], signals: list[dict],
          creator: dict | None, existing_titles: list) -> tuple[dict, dict]:
    """Return (editorial, qualification) for one candidate.

    Ratings are computed from evidence; `evidenced` is true only when the
    backing data exists. The weighted total stays in shared/editorial.py.
    The qualification block also carries the creative-quality read
    (``creative.assess``): opportunity lenses, the five transparent scores and
    every defect with its reason.

    ``existing_titles`` may hold bare titles or the channel's idea dicts
    (title, angle, promise, concept, sources). With dicts, the near-duplicate
    gate compares premise, demonstration, promise and payoff, not only the
    title (``creative.concept_similarity``).
    """
    from . import creative

    observed = [s for s in signals if s.get("classification") == "OBSERVED_DEMAND"]
    indirect = [s for s in signals if s.get("classification") == "INDIRECT_DEMAND_SIGNAL"]
    ratings = {dim: 0 for dim in DIMENSIONS}
    evidence = {dim: False for dim in DIMENSIONS}

    audience_text = _text((creator or {}).get("audience")).lower()
    niche = _text((creator or {}).get("niche")).lower()
    demand_match = any(
        (s.get("subject") or "").lower()[:20] in f"{candidate.get('title')} {candidate.get('angle')}".lower()
        for s in observed
    )
    if len(observed) >= 3 and demand_match:
        ratings["audience_relevance"] = 4
        evidence["audience_relevance"] = True
    elif observed and demand_match:
        ratings["audience_relevance"] = 3
        evidence["audience_relevance"] = True
    elif audience_text or niche:
        # Creator-supplied audience is real information, but it is not
        # *observed demand*; keep it unevidenced so coverage stays honest.
        ratings["audience_relevance"] = 2
    elif observed:
        ratings["audience_relevance"] = 2

    if len(observed) >= 3:
        ratings["verified_current_demand"] = 4
        evidence["verified_current_demand"] = True
    elif observed:
        ratings["verified_current_demand"] = 3
        evidence["verified_current_demand"] = True
    elif indirect:
        ratings["verified_current_demand"] = 2
        evidence["verified_current_demand"] = True
    elif records:
        ratings["verified_current_demand"] = 1
        evidence["verified_current_demand"] = True

    originality = _distinctiveness(candidate, existing_titles)
    ratings["originality_differentiation"] = originality
    evidence["originality_differentiation"] = bool(_titles(existing_titles)) or originality >= 3

    # Hook and payoff are subjective packaging judgements. Without a human or a
    # separate anchored review they stay unevidenced, however specific they look.
    hook = candidate.get("hook") or ""
    hook_rating = specificity(hook)
    # A hook that names a real problem earns a point; a trailing question mark
    # does not (owner directive: punctuation is not curiosity).
    if _PROBLEM.search(hook):
        hook_rating = min(hook_rating + 1, 4)
    ratings["hook_packaging_potential"] = hook_rating

    payoff = specificity(candidate.get("promise") or "")
    ratings["viewer_value_payoff"] = payoff

    expertise = set(_items((creator or {}).get("expertise")))
    format_pref = _text((creator or {}).get("format")) or None
    fit = 1
    if expertise:
        fit += 1
    if format_pref and candidate.get("platform") == format_pref:
        fit += 1
    if (creator or {}).get("production_resources"):
        fit += 1
    ratings["creator_production_fit"] = min(fit, 4)
    evidence["creator_production_fit"] = bool(expertise or format_pref)

    stamps = [r.get("published_at") for r in records if r.get("published_at")]
    if stamps:
        try:
            newest = max(
                datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
                for s in stamps
            )
            age = (datetime.datetime.now(datetime.timezone.utc) - newest).days
            ratings["timeliness"] = 4 if age <= 1 else 3 if age <= 7 else 2 if age <= 30 else 1
            evidence["timeliness"] = True
        except ValueError:
            pass

    providers = {r.get("provider") for r in records}
    if len(providers) >= 3:
        ratings["evidence_quality"] = 3
        evidence["evidence_quality"] = True
    elif len(providers) >= 2:
        ratings["evidence_quality"] = 2
        evidence["evidence_quality"] = True
    elif providers:
        ratings["evidence_quality"] = 1
        evidence["evidence_quality"] = True

    editorial = score_opportunity(ratings, evidence)
    gates = hard_gates(candidate, creator, records)
    unsupported = [
        c for c in (candidate.get("claims") or [])
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
    ]
    classification = classify_opportunity(candidate, records, signals)
    creative_quality = creative.assess(candidate, records, signals, creator,
                                       list(existing_titles or []))
    if creative_quality["near_duplicates"]:
        # "Research again" must bring a different premise, not a rewording of
        # an idea the channel already has or rejected.
        gates.append("near_duplicate_premise")
    qualification = {
        "algorithm_version": QUALIFICATION_VERSION,
        "classification": classification,
        "gates": gates,
        "deferred_reasons": ["unsupported_claims"] if unsupported else [],
        "demand": {
            "observed": len(observed),
            "indirect": len(indirect),
            "demand_match": demand_match,
        },
        "signals": [s.get("id") for s in signals[:12]],
        "specificity": {
            "title": specificity(candidate.get("title") or ""),
            "hook": specificity(hook),
            "payoff": payoff,
        },
        "opportunity_lens": creative_quality["primary_lens"],
        "creative_quality": creative_quality,
    }
    editorial["qualification"] = qualification
    return editorial, qualification
