"""Complete script generation and deterministic claim validation.

The model proposes a full, recordable script. Nothing here treats the model's
own words as evidence: every factual claim must cite stored evidence ids, and
the citation is checked against the retrieved text. A real citation that does
not support its claim is reported UNSUPPORTED, not waved through.
"""
from __future__ import annotations

import hashlib
import json
import re

from .ai import run_ai

CLAIM_STATUSES = (
    "SUPPORTED",
    "PARTIALLY_SUPPORTED",
    "DISPUTED",
    "UNSUPPORTED",
    "CREATOR_VERIFICATION_REQUIRED",
)

_STOP = {
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are",
    "was", "were", "will", "would", "could", "should", "that", "this", "with",
    "from", "about", "into", "over", "after", "before", "than", "then", "them",
    "they", "their", "its", "it", "as", "at", "by", "be", "been", "has", "have",
    "had", "not", "but", "if", "when", "what", "how", "why", "who", "which",
}

_NEGATION = re.compile(
    r"\b(no|not|never|false|debunk|myth|incorrect|untrue|deny|denies|refute[sd]?)\b",
    re.I,
)
_FIRST_PERSON = re.compile(r"\b(i|me|my|mine|we|our|us)\b", re.I)

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "minLength": 10, "maxLength": 120},
        "why_now": {"type": "string", "minLength": 20, "maxLength": 400},
        "audience": {"type": "string", "minLength": 5, "maxLength": 200},
        "angle": {"type": "string", "minLength": 20, "maxLength": 300},
        "hook": {"type": "string", "minLength": 8, "maxLength": 80},
        "alternative_hooks": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {"type": "string", "minLength": 8, "maxLength": 80},
        },
        "narrative": {
            "type": "array", "minItems": 4, "maxItems": 24,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "beat": {"type": "string", "minLength": 3, "maxLength": 120},
                    "narration": {"type": "string", "minLength": 20, "maxLength": 900},
                    "visual": {"type": "string", "minLength": 3, "maxLength": 200},
                    "duration_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                },
                "required": ["beat", "narration", "visual", "duration_seconds"],
            },
        },
        "payoff": {"type": "string", "minLength": 20, "maxLength": 400},
        "shot_list": {
            "type": "array", "minItems": 2, "maxItems": 20,
            "items": {"type": "string", "minLength": 5, "maxLength": 200},
        },
        "broll_requirements": {"type": "array", "items": {"type": "string", "maxLength": 200}},
        "demo_requirements": {"type": "array", "items": {"type": "string", "maxLength": 200}},
        "thumbnail_concept": {"type": "string", "minLength": 10, "maxLength": 300},
        "alternative_titles": {
            "type": "array", "minItems": 2, "maxItems": 5,
            "items": {"type": "string", "minLength": 10, "maxLength": 120},
        },
        "estimated_minutes": {"type": "integer", "minimum": 1, "maximum": 180},
        "production_effort": {"type": "string", "enum": ["low", "medium", "high"]},
        "claims": {
            "type": "array", "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string", "minLength": 8, "maxLength": 400},
                    "source_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
                },
                "required": ["text"],
            },
        },
    },
    "required": [
        "title", "why_now", "audience", "angle", "hook", "alternative_hooks",
        "narrative", "payoff", "shot_list", "thumbnail_concept",
        "alternative_titles", "estimated_minutes", "production_effort", "claims",
    ],
}

SYSTEM = (
    "You are a senior video producer writing a complete, recordable script for "
    "a creator. Use ONLY the supplied evidence; every factual claim must cite "
    "the exact evidence id it rests on. Never invent a personal experience, a "
    "statistic, a quote or a source. Write narration a person can actually say "
    "out loud, with one idea per beat and a concrete visual for each beat. The "
    "opening hook must be spoken in the first seconds. Return JSON only."
)


def idea_fingerprint(topic_id: str | None, title: str, angle: str) -> str:
    """Stable identity for one opportunity, so a resumed run never duplicates."""
    raw = f"{topic_id or ''}\n{title.strip().lower()}\n{angle.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _tokens(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(w) > 3 and w not in _STOP
    }


def _overlap(claim_tokens: set[str], evidence_tokens: set[str]) -> float:
    if not claim_tokens:
        return 0.0
    return len(claim_tokens & evidence_tokens) / len(claim_tokens)


def validate_claims(claims: list[dict], records: list[dict]) -> list[dict]:
    """Attach a status to every claim. Deterministic; a heuristic, labelled.

    SUPPORTED              cited evidence shares most of the claim's content words
    PARTIALLY_SUPPORTED    cited evidence touches some of the claim
    DISPUTED               cited sources conflict (negation vs assertion)
    UNSUPPORTED            no citation, unknown citation, or citation does not
                           support the claim
    CREATOR_VERIFICATION_REQUIRED
                           the claim asserts the creator's own experience; no
                           external source can verify it and none was invented
    """
    by_id = {r["id"]: r for r in records if r.get("id")}
    out: list[dict] = []
    for raw in claims or []:
        text = (raw.get("text") or "").strip()
        entry = dict(raw)
        entry["text"] = text
        cited_ids = [i for i in (raw.get("source_ids") or []) if i in by_id]
        entry["source_ids"] = cited_ids
        claim_tokens = _tokens(text)
        if not text:
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "empty claim"
            out.append(entry)
            continue
        if _FIRST_PERSON.search(text):
            entry["status"] = "CREATOR_VERIFICATION_REQUIRED"
            entry["reason"] = (
                "asserts a personal experience; the model may not invent one"
            )
            out.append(entry)
            continue
        if not cited_ids:
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "no stored evidence cited"
            out.append(entry)
            continue
        evidence_tokens: set[str] = set()
        disputing = False
        for cid in cited_ids:
            record = by_id[cid]
            record_tokens = _tokens(
                f"{record.get('title') or ''} {record.get('summary') or ''}"
            )
            evidence_tokens |= record_tokens
            if (
                _NEGATION.search(record.get("title") or "")
                and _overlap(claim_tokens, record_tokens) >= 0.3
            ):
                disputing = True
        ratio = _overlap(claim_tokens, evidence_tokens)
        if disputing:
            entry["status"] = "DISPUTED"
            entry["reason"] = "a cited source directly disputes the claim"
        elif ratio >= 0.5:
            entry["status"] = "SUPPORTED"
            entry["reason"] = f"cited evidence covers {ratio:.0%} of the claim terms"
        elif ratio > 0:
            entry["status"] = "PARTIALLY_SUPPORTED"
            entry["reason"] = "citation only partially covers the claim"
        else:
            # A real URL that does not support the sentence is still invalid.
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "cited evidence does not support this claim"
        entry["evidence_overlap"] = round(ratio, 3)
        out.append(entry)
    return out


def _labelled(records: list[dict]) -> list[dict]:
    """Evidence ids stay stable between ideation and scripting."""
    out = []
    # Keep the same e-ids the ideation prompt used (records[:40]) so a citation
    # the model already made is not silently dropped as unknown.
    for i, record in enumerate(records[:40]):
        out.append({
            "id": f"e{i + 1}",
            "provider": record.get("provider"),
            "title": record.get("title"),
            "url": record.get("source_url"),
            "published_at": record.get("published_at"),
            "summary": (record.get("summary") or "")[:240],
        })
    return out


def build_prompt(topic: dict, candidate: dict, records: list[dict],
                 creator: dict | None = None) -> str:
    context = ""
    if creator:
        context = (
            f"Creator expertise: {', '.join(creator.get('expertise') or []) or 'unspecified'}\n"
            f"Creator interests: {', '.join(creator.get('interests') or []) or 'unspecified'}\n"
            f"Audience: {creator.get('audience') or 'unspecified'}\n"
            f"Language: {creator.get('language') or topic.get('language') or 'en'}\n"
            f"Available production resources: "
            f"{json.dumps(creator.get('production_resources') or {}, ensure_ascii=False)}\n"
            f"Topics to avoid: {', '.join(creator.get('avoid_topics') or []) or 'none'}\n"
        )
    language = creator.get("language") if creator and creator.get("language") else (topic.get("language") or "en")
    return (
        f"{context}"
        f"Topic: {topic['name']}\n"
        f"Region: {topic.get('region') or 'unspecified'}\n"
        f"Target platform: {candidate.get('platform') or 'youtube_long'}\n"
        f"Requested language: {language}\n\n"
        f"Opportunity:\n{json.dumps(candidate, ensure_ascii=False)}\n\n"
        "Evidence (cite ids exactly):\n"
        + json.dumps(_labelled(records), ensure_ascii=False)
    )


def generate_script(user: dict, topic: dict, candidate: dict, records: list[dict],
                    creator: dict | None = None) -> tuple[dict | None, bool]:
    """Return (script, fallback). Every claim is validated before it is stored."""
    if not records:
        return None, True
    result, fallback = run_ai(
        user, "research", "video_script", SYSTEM,
        build_prompt(topic, candidate, records, creator), SCRIPT_SCHEMA,
    )
    if fallback or not result:
        return None, True
    # Candidate citations are the gate; a script may only rest on stored evidence.
    known = {f"e{i + 1}" for i in range(min(len(records), 40))}
    claims = []
    for claim in result.get("claims") or []:
        fixed = dict(claim)
        fixed["source_ids"] = [i for i in (fixed.get("source_ids") or []) if i in known]
        claims.append(fixed)
    result["claims"] = claims
    result["claim_validation"] = validate_claims(claims, _labelled(records))
    result["sources"] = sorted({i for c in claims for i in c["source_ids"]})
    return result, False


def unsupported_claims(script: dict | None) -> list[dict]:
    if not script:
        return []
    return [
        c for c in (script.get("claim_validation") or [])
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
    ]
