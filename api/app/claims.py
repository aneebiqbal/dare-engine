"""Evidence planning and hybrid claim verification.

Generation is plan-bound: before a script is written, the model extracts only
statements the supplied evidence directly supports. A script may then use those
validated facts; it cannot invent a citation. Deterministic checks (numbers,
dates, named entities, negation, textual overlap) always take precedence over a
model verdict, so a local model cannot override contradictory evidence.
"""
from __future__ import annotations

import re

from . import scripts
from .ai import run_ai
from .config import settings

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            # A 4-8 beat script uses at most ~8 facts; 16 cost a minute of
            # generation on the local 14B model for facts nobody cited.
            "maxItems": 10,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string", "minLength": 10},
                    "source_ids": {
                        "type": "array", "minItems": 1, "maxItems": 3,
                        "items": {"type": "string", "minLength": 1},
                    },
                    "certainty": {"type": "string", "enum": ["CONFIRMED", "UNCERTAIN", "DISPUTED"]},
                    "verification_note": {"type": "string", "x-optional": True},
                },
                "required": ["text", "source_ids", "certainty"],
            },
        }
    },
    "required": ["facts"],
}

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "maxItems": 24,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "claim_id": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": ["SUPPORTED", "PARTIALLY_SUPPORTED", "DISPUTED", "UNSUPPORTED"],
                    },
                    "rationale": {"type": "string"},
                },
                "required": ["claim_id", "status", "rationale"],
            },
        }
    },
    "required": ["verdicts"],
}

PLAN_SYSTEM = (
    "You extract facts that retrieved evidence directly supports. Write ONLY "
    "statements that a careful reader could verify from the cited evidence ids. "
    "Never add outside knowledge, statistics, dates or interpretations. If a "
    "source is thin, mark certainty UNCERTAIN; if sources conflict, mark "
    "DISPUTED and say so in verification_note. Each evidence item carries an "
    "`authority`: official, authoritative and news items are sources for "
    "facts; a `video` or `social` item only shows what an audience watches or "
    "asks, so never extract a fact from one. Prefer official and authoritative "
    "items, quote their figures and names exactly, and write up to 14 short, "
    "self-contained facts. Return JSON only."
)

VERIFY_SYSTEM = (
    "You check claims against retrieved evidence only. For each claim decide "
    "whether the cited evidence supports it. A claim with a number, date or "
    "named entity absent from the evidence is UNSUPPORTED. Conflicting sources "
    "are DISPUTED. Never use outside knowledge. Return JSON only."
)

_NUM = re.compile(r"\b\d[\d,.]*\s?%?\b")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_ENTITY = re.compile(r"\b[A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+)+\b")


def labelled(records: list[dict]) -> list[dict]:
    return scripts._labelled(records)


def plan_evidence(user: dict, topic: dict, candidate: dict, records: list[dict],
                  creator: dict | None = None) -> tuple[dict, bool]:
    """Return (plan, fallback). Facts carry deterministic validation statuses."""
    if not records:
        return {"facts": [], "must_verify": []}, True
    labelled = scripts._labelled(records[: settings.research_evidence_limit])
    context = ""
    if creator:
        context = (
            f"Creator expertise: {', '.join(creator.get('expertise') or []) or 'unspecified'}; "
            f"interests: {', '.join(creator.get('interests') or []) or 'unspecified'}; "
            f"audience: {creator.get('audience') or 'unspecified'}.\n"
        )
    prompt = (
        f"{context}Topic: {topic['name']}\nOpportunity: {candidate.get('title')}\n"
        f"Angle: {candidate.get('angle')}\n\n"
        "Evidence (cite ids exactly):\n" + _compact_evidence(labelled)
    )
    result, fallback = run_ai(
        user, "research", "evidence_plan", PLAN_SYSTEM, prompt, PLAN_SCHEMA,
        model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return {"facts": [], "must_verify": []}, True
    known = {item["id"]: item for item in labelled}
    facts = []
    dropped = 0
    for raw in result.get("facts") or []:
        fixed = dict(raw)
        fixed["source_ids"] = [i for i in (fixed.get("source_ids") or []) if i in known]
        if not fixed["source_ids"]:
            continue
        # A video or a discussion thread is an audience signal, not a source: a
        # "fact" that rests on nothing else never reaches the script.
        if all(scripts._authority(known[i]) in ("video", "social")
               for i in fixed["source_ids"]):
            dropped += 1
            continue
        fixed["certainty"] = fixed.get("certainty", "UNCERTAIN")
        facts.append(fixed)
    validated = scripts.validate_claims(facts, labelled)
    must_verify = [
        f for f in validated
        if f.get("certainty") in ("UNCERTAIN", "DISPUTED")
        or f.get("status") in ("PARTIALLY_SUPPORTED", "UNSUPPORTED", "DISPUTED")
    ]
    return {
        "facts": validated,
        "must_verify": must_verify,
        "dropped_non_authoritative": dropped,
        "fallback": False,
    }, False


def _compact_evidence(labelled: list[dict]) -> str:
    import json

    return json.dumps(
        [
            {
                "id": item["id"], "authority": item.get("authority"),
                "title": item["title"],
                # A primary source earns room for what it actually says; a video
                # description is mostly promotion and stays short.
                "summary": (item.get("summary") or "")[
                    :100 if item.get("authority") in ("video", "social") else 420],
                "published_at": item.get("published_at"),
            }
            for item in labelled
        ],
        ensure_ascii=False,
    )


# A measured result stated without a digit: "cuts editing time in half",
# "twice as fast" (script f286dd35, run 2aa4ac9b; script 7a899ca9, run 4adbf106).
_RATIO_OUTCOME = re.compile(
    r"\b(?:in half|by half|twice as (?:fast|quick|much|many|long)|"
    r"(?:double|triple|quadruple|halve)[sd]?\b(?! (?:click|check|tap|space|quote))|"
    r"(?:ten|two|three|four|five)(?:-| )?fold|"
    r"(?:\d+(?:\.\d+)?\s?x|several times|many times) (?:faster|slower|quicker|cheaper|"
    r"better|more|less))",
    re.I,
)
# A first-hand experience, interview or survey the evidence cannot contain.
_FIRST_HAND = re.compile(
    r"\b(?:i|we)\s+(?:interviewed|surveyed|polled|spoke\s+(?:to|with)|"
    r"talked\s+(?:to|with)|asked\s+\d+|emailed|called)\b"
    r"|\b(?:in|from|during)\s+(?:my|our)\s+(?:own\s+)?(?:testing|tests|experience|"
    r"experiments?|benchmarks?|interviews?|survey)\b"
    r"|\b(?:after|in)\s+(?:my|our)\s+\d+\s+(?:years?|months?)\b"
    r"|\b(?:a|one|my)\s+(?:viewer|subscriber|client|follower|colleague|"
    r"student)s?\s+(?:told|sent|asked|showed|emailed)\s+(?:me|us)\b"
    r"|\b(?:took|takes)\s+(?:me|us)\s+(?:only\s+|just\s+|about\s+)?\d+",
    re.I,
)


def detect_fabricated_outcomes(text: str, covered_texts: list[str]) -> list[dict]:
    """Sentences that state a measured result or a first-hand experience the
    evidence does not contain, even when there is no digit to catch.

    A ratio ("cuts editing time in half", "twice as fast") is a statistic; an
    interview, a survey or "it took me 15 minutes" is an experience nobody
    supplied. Each is flagged so claim validation marks it UNSUPPORTED or
    CREATOR_VERIFICATION_REQUIRED. A phrase the evidence itself uses passes.
    A heuristic, labelled as such.
    """
    covered = " ".join(covered_texts).lower()
    flags: list[dict] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
        sentence = sentence.strip()
        if len(sentence) < 12:
            continue
        ratio = _RATIO_OUTCOME.search(sentence)
        if ratio and ratio.group(0).lower() not in covered:
            flags.append({"text": sentence, "source_ids": [],
                          "reason": f"states a measured result ('{ratio.group(0)}') "
                                    "absent from the evidence"})
            continue
        first_hand = _FIRST_HAND.search(sentence)
        if first_hand:
            flags.append({"text": sentence, "source_ids": [],
                          "reason": "reports a first-hand experience, interview or "
                                    f"measurement ('{first_hand.group(0)}') that "
                                    "no evidence or creator supplied"})
    return flags


def detect_uncited_specifics(text: str, covered_texts: list[str]) -> list[dict]:
    """Sentences with a number, year or named entity absent from the evidence,
    and sentences that state a result or experience nobody produced.

    Conservative and deterministic: it only fires on concrete specifics, never
    on general framing. A heuristic, labelled as such.
    """
    covered = " ".join(covered_texts).lower()
    covered_numbers = set(_NUM.findall(covered))
    covered_years = set(_YEAR.findall(covered))
    framing = re.compile(
        r"^\s*(let'?s|next|now|today|in this video|in this video,|we'?ll|we will|"
        r"first|second|third|finally|by the way|so,|but|and)\b",
        re.I,
    )
    flags: list[dict] = detect_fabricated_outcomes(text, covered_texts)
    already = {f["text"] for f in flags}
    for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
        sentence = sentence.strip()
        if sentence in already:
            continue
        if len(sentence) < 12 or framing.match(sentence):
            # Transitions and hosting language are not factual claims.
            continue
        numbers = _NUM.findall(sentence)
        if numbers and not any(number in covered_numbers for number in numbers):
            flags.append({"text": sentence, "source_ids": [],
                          "reason": "contains a number absent from the evidence"})
            continue
        years = _YEAR.findall(sentence)
        if years and covered_years and not any(year in covered_years for year in years):
            flags.append({"text": sentence, "source_ids": [],
                          "reason": "contains a date absent from the evidence"})
            continue
        entities = _ENTITY.findall(sentence)
        if entities and not any(entity.lower() in covered for entity in entities):
            flags.append({"text": sentence, "source_ids": [],
                          "reason": "names an entity absent from the evidence"})
    return flags


def script_claims(script: dict, plan: dict, records: list[dict]) -> list[dict]:
    """The script's factual claims are the validated plan facts it used, plus any
    concrete sentence the plan cannot cover. Nothing is invented after the fact."""
    used = [f"f{i + 1}" for i in range(len(plan.get("facts") or []))]
    used_ids = [i for i in (script.get("used_fact_ids") or []) if i in used]
    facts = plan.get("facts") or []
    by_id = {f"f{i + 1}": fact for i, fact in enumerate(facts)}
    claims = []
    for fact_id in used_ids:
        fact = by_id[fact_id]
        claims.append({
            "text": fact["text"],
            "source_ids": fact.get("source_ids") or [],
            "certainty": fact.get("certainty"),
        })
    covered = []
    for fact in facts:
        for sid in fact.get("source_ids") or []:
            for record in scripts._labelled(records):
                if record["id"] == sid:
                    covered.append(f"{record.get('title') or ''} {record.get('summary') or ''}")
    text = " ".join(
        [script.get("hook") or "", script.get("why_now") or "", script.get("payoff") or ""]
        + [beat.get("narration", "") for beat in (script.get("narrative") or [])]
    )
    claims.extend(detect_uncited_specifics(text, covered))
    return scripts.validate_claims(claims, scripts._labelled(records))


def verify_claims_batch(user: dict, claims: list[dict], records: list[dict]) -> list[dict]:
    """Optional local-model semantic check. Deterministic status always wins.

    Returns claims with `model_status`/`model_rationale` attached; the stored
    status is only changed when the deterministic checks found no problem.
    """
    if not claims or not records:
        return claims
    labelled = scripts._labelled(records)
    claim_map = {f"c{i + 1}": claim for i, claim in enumerate(claims)}
    prompt = (
        "Claims:\n" + "\n".join(
            f"c{i + 1}: {claim.get('text')} [cites {', '.join(claim.get('source_ids') or []) or 'none'}]"
            for i, claim in enumerate(claims)
        )
        + "\n\nEvidence:\n" + _compact_evidence(labelled)
    )
    result, fallback = run_ai(
        user, "research", "claim_verify", VERIFY_SYSTEM, prompt, VERIFY_SCHEMA,
        model=settings.verify_model or settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return claims
    by_id = {v.get("claim_id"): v for v in result.get("verdicts") or []}
    out = []
    for index, claim in enumerate(claims):
        entry = dict(claim)
        verdict = by_id.get(f"c{index + 1}")
        if not verdict:
            out.append(entry)
            continue
        entry["model_status"] = verdict.get("status")
        entry["model_rationale"] = verdict.get("rationale")
        # A deterministic failure is never overridden by the model.
        if entry.get("status") in (None, "PARTIALLY_SUPPORTED") and verdict.get("status") in (
            "SUPPORTED", "UNSUPPORTED", "DISPUTED"
        ):
            entry["status"] = verdict["status"]
            entry["reason"] = f"model verdict: {verdict.get('rationale')}"
        out.append(entry)
    return out
