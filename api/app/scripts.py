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
import datetime

import jsonschema

from .ai import run_ai
from .config import settings

CLAIM_STATUSES = (
    "SUPPORTED",
    "PARTIALLY_SUPPORTED",
    "DISPUTED",
    "UNSUPPORTED",
    "CREATOR_VERIFICATION_REQUIRED",
)

# Every stored validation names the deterministic validator that produced it.
CLAIM_VALIDATOR_VERSION = "clipdesk-claim-validator-3"

# Compact generation contract: the model writes the spoken/creative payload;
# deterministic packaging fields are assembled in code instead of generated.
COMPACT_SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "why_now": {"type": "string"},
        "audience": {"type": "string"},
        "angle": {"type": "string"},
        "hook": {"type": "string"},
        "narrative": {
            "type": "array", "minItems": 4, "maxItems": 12,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string"},
                    "narration": {"type": "string"},
                    "visual": {"type": "string"},
                    "duration_seconds": {"type": "number"},
                },
                "required": ["beat", "narration", "visual", "duration_seconds"],
            },
        },
        "payoff": {"type": "string"},
        "estimated_minutes": {"type": "integer"},
        "production_effort": {"type": "string", "enum": ["low", "medium", "high"]},
        "used_fact_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["why_now", "audience", "angle", "hook", "narrative", "payoff",
                 "estimated_minutes", "production_effort", "used_fact_ids"],
}

_EFFORT_ALIASES = {"moderate": "medium", "high": "high", "low": "low"}


def assemble_compact_script(raw: dict, candidate: dict | None = None) -> dict:
    """Deterministically complete a compact script into the full domain shape."""
    candidate = candidate or {}
    title = candidate.get("title") or raw.get("title") or ""
    hook = raw.get("hook") or ""
    angle = raw.get("angle") or ""
    narrative = raw.get("narrative") or []
    effort = str(raw.get("production_effort") or "").strip().lower()
    # Packaging is assembled deterministically, but it is still specific to this
    # opportunity: a hardcoded thumbnail or "a practical guide" title would be
    # the generic fallback the editorial contract rejects.
    return {
        "title": title,
        "why_now": raw.get("why_now"),
        "audience": raw.get("audience"),
        "angle": angle,
        "hook": hook,
        "alternative_hooks": [hook, candidate.get("hook") or hook],
        "narrative": narrative,
        "payoff": raw.get("payoff"),
        "shot_list": [b.get("visual", "") for b in narrative],
        "broll_requirements": [],
        "demo_requirements": [],
        "thumbnail_concept": (
            f"Title card “{title}” over the video's key moment"
            if title else "The video's key moment, framed as a title card"
        ),
        "alternative_titles": [title, hook] if hook and hook != title else [title],
        "estimated_minutes": raw.get("estimated_minutes"),
        "production_effort": _EFFORT_ALIASES.get(effort, effort),
        "used_fact_ids": raw.get("used_fact_ids") or [],
    }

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
_CLAIM_NEGATION = re.compile(
    r"\b(not|never|no longer|did not|does not|do not|is not|are not|was not|were not|"
    r"cannot|can't|won't|didn't|doesn't|isn't|aren't)\b",
    re.I,
)
_FIRST_PERSON = re.compile(r"\b(i|me|my|mine|we|our|us)\b", re.I)

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "minLength": 10},
        "why_now": {"type": "string", "minLength": 20},
        "audience": {"type": "string", "minLength": 5},
        "angle": {"type": "string", "minLength": 20},
        "hook": {"type": "string", "minLength": 8},
        "alternative_hooks": {
            "type": "array", "minItems": 1, "maxItems": 5,
            "items": {"type": "string", "minLength": 8},
        },
        "narrative": {
            "type": "array", "minItems": 4, "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "beat": {"type": "string", "minLength": 3},
                    "narration": {"type": "string", "minLength": 20},
                    "visual": {"type": "string", "minLength": 3},
                    "duration_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                },
                "required": ["beat", "narration", "visual", "duration_seconds"],
            },
        },
        "payoff": {"type": "string", "minLength": 20},
        "shot_list": {
            "type": "array", "minItems": 2, "maxItems": 20,
            "items": {"type": "string", "minLength": 5},
        },
        "broll_requirements": {"type": "array", "items": {"type": "string"}},
        "demo_requirements": {"type": "array", "items": {"type": "string"}},
        "thumbnail_concept": {"type": "string", "minLength": 10},
        "alternative_titles": {
            "type": "array", "minItems": 2, "maxItems": 5,
            "items": {"type": "string", "minLength": 10},
        },
        "estimated_minutes": {"type": "integer", "minimum": 1, "maximum": 180},
        "production_effort": {"type": "string", "enum": ["low", "medium", "high"]},
        "used_fact_ids": {
            "type": "array", "maxItems": 12,
            "items": {"type": "string", "minLength": 1},
        },
    },
    "required": [
        "title", "why_now", "audience", "angle", "hook", "alternative_hooks",
        "narrative", "payoff", "shot_list", "thumbnail_concept",
        "alternative_titles", "estimated_minutes", "production_effort",
        "used_fact_ids",
    ],
}

SYSTEM = (
    "You are a senior video producer writing a complete, recordable script for "
    "a creator. Factual statements may ONLY come from the supplied validated "
    "facts, and you must list the ids you used in used_fact_ids. Never invent a "
    "personal experience, a statistic, a date, a quote or a source. General "
    "framing without specific facts is allowed. Write narration a person can "
    "actually say out loud, with one idea per beat and a concrete visual for "
    "each beat. The opening hook must be spoken in the first seconds. Return "
    "JSON only."
)


def idea_fingerprint(topic_id: str | None, title: str, angle: str) -> str:
    """Stable identity for one opportunity, so a resumed run never duplicates."""
    raw = f"{topic_id or ''}\n{title.strip().lower()}\n{angle.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _tokens(text: str) -> set[str]:
    # Unicode letters and digits: Urdu/Arabic script must compare like English,
    # otherwise every non-Latin claim looks unsupported.
    return {
        w for w in re.findall(r"[^\W_]+", (text or "").lower(), re.UNICODE)
        if len(w) > 3 and w not in _STOP
    }


def _overlap(claim_tokens: set[str], evidence_tokens: set[str]) -> float:
    if not claim_tokens:
        return 0.0
    return len(claim_tokens & evidence_tokens) / len(claim_tokens)


_NUMBER = re.compile(r"\b\d[\d,.]*\s?%?\b")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_ENTITY = re.compile(r"\b[A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+)+\b")
# A claim about "all/every" needs full citation coverage; a "this week" claim may
# not rest on evidence older than the freshness window.
_UNIVERSAL = re.compile(
    r"\b(all|every|always|none|never|(?<!not )\bonly)\b", re.I
)
_CURRENT = re.compile(
    r"\b(today|this week|this month|just released|recently|latest)\b", re.I
)
FRESHNESS_DAYS = 14


def _numbers(text: str) -> set[str]:
    # "13 . 5 %" and "13.5%" are the same number; punctuation spacing from
    # transcript formatting must not create a false mismatch.
    normalised = re.sub(r"\s+([,.])\s+", r"\1", text or "")
    return {re.sub(r"[,.]", "", match) for match in _NUMBER.findall(normalised)}


def _parse_time(value) -> datetime.datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed


def _age_days(moment: datetime.datetime | None) -> int | None:
    if moment is None:
        return None
    return (datetime.datetime.now(datetime.timezone.utc) - moment).days


def validate_claims(claims: list[dict], records: list[dict]) -> list[dict]:
    """Attach a status to every claim. Deterministic; a heuristic, labelled.

    SUPPORTED              cited evidence shares most of the claim's content words
    PARTIALLY_SUPPORTED    cited evidence touches some of the claim
    DISPUTED               cited sources conflict (negation vs assertion)
    UNSUPPORTED            no citation, unknown citation, a number/date/entity
                           absent from the citation, or a citation that does not
                           support the claim
    CREATOR_VERIFICATION_REQUIRED
                           the claim asserts the creator's own experience; no
                           external source can verify it and none was invented
    """
    by_id = {r["id"]: r for r in records if r.get("id")}
    out: list[dict] = []
    validated_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for raw in claims or []:
        text = (raw.get("text") or "").strip()
        entry = dict(raw)
        entry["text"] = text
        entry["validator"] = CLAIM_VALIDATOR_VERSION
        entry["validated_at"] = validated_at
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
        evidence_text = ""
        cited_dates: list[datetime.datetime] = []
        disputing = False
        for cid in cited_ids:
            record = by_id[cid]
            if record.get("published_at"):
                parsed = _parse_time(record["published_at"])
                if parsed:
                    cited_dates.append(parsed)
            record_tokens = _tokens(
                f"{record.get('title') or ''} {record.get('summary') or ''}"
            )
            evidence_tokens |= record_tokens
            evidence_text += f" {record.get('title') or ''} {record.get('summary') or ''}"
            if (
                _NEGATION.search(record.get("title") or "")
                and _overlap(claim_tokens, record_tokens) >= 0.3
            ):
                disputing = True
        ratio = _overlap(claim_tokens, evidence_tokens)

        claim_numbers = _numbers(text)
        evidence_numbers = _numbers(evidence_text)
        claim_years = set(_YEAR.findall(text))
        evidence_years = set(_YEAR.findall(evidence_text))
        claim_entities = _ENTITY.findall(text)
        entity_absent = bool(claim_entities) and not any(
            entity.lower() in evidence_text.lower() for entity in claim_entities
        )

        if claim_numbers and evidence_numbers and not (claim_numbers & evidence_numbers):
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "the claim's number does not appear in the cited evidence"
        elif claim_years and evidence_years and not (claim_years & evidence_years):
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "the claim's date does not appear in the cited evidence"
        elif claim_numbers and not evidence_numbers:
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "the claim contains a statistic the citation does not contain"
        elif entity_absent:
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = "the named entity is absent from the cited evidence"
        elif (
            _CLAIM_NEGATION.search(text)
            and not _NEGATION.search(evidence_text)
            and ratio >= 0.5
        ):
            # The claim denies what the cited source affirms.
            entry["status"] = "DISPUTED"
            entry["reason"] = "the claim negates an assertion the source makes"
        elif disputing:
            entry["status"] = "DISPUTED"
            entry["reason"] = "a cited source directly disputes the claim"
        elif _UNIVERSAL.search(text) and ratio < 0.8:
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = (
                "a universal claim needs near-complete citation coverage "
                f"({ratio:.0%} of its terms)"
            )
        elif _CURRENT.search(text) and cited_dates and all(
            _age_days(d) is not None and _age_days(d) > FRESHNESS_DAYS
            for d in cited_dates
        ):
            entry["status"] = "UNSUPPORTED"
            entry["reason"] = (
                f"the cited evidence is older than {FRESHNESS_DAYS} days"
            )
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
            "summary": (record.get("summary") or "")[:160],
        })
    return out


def build_prompt(topic: dict, candidate: dict, records: list[dict],
                 creator: dict | None = None, plan: dict | None = None) -> str:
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
    facts = plan.get("facts") if plan else None
    if facts:
        fact_lines = json.dumps(
            [
                {
                    "id": f"f{i + 1}", "text": fact.get("text"),
                    "status": fact.get("status"), "certainty": fact.get("certainty"),
                }
                for i, fact in enumerate(facts)
            ],
            ensure_ascii=False,
        )
        evidence_block = (
            "VALIDATED FACTS — the only factual statements you may use. "
            "List every id you relied on in used_fact_ids; never state a fact "
            "outside this list (general framing without specific facts is allowed):\n"
            + fact_lines
        )
    else:
        # Plan-bound generation is the normal path; without a plan the script is
        # explicitly marked as not plan-bound and its claims stay gated.
        evidence_block = (
            "No validated fact plan was produced. Write framing only; do not "
            "assert specific facts, numbers, dates or named entities."
        )
    return (
        f"{context}"
        f"Topic: {topic['name']}\n"
        f"Region: {topic.get('region') or 'unspecified'}\n"
        f"Target platform: {candidate.get('platform') or 'youtube_long'}\n"
        f"Requested language: {language}\n\n"
        f"Opportunity:\n{json.dumps(candidate, ensure_ascii=False)}\n\n"
        + evidence_block
    )


def generate_script(user: dict, topic: dict, candidate: dict, records: list[dict],
                    creator: dict | None = None,
                    plan: dict | None = None,
                    compact: bool | None = None) -> tuple[dict | None, bool]:
    """Return (script, fallback). The script is written from a validated plan.

    `compact` uses the measured compact payload (model writes the creative body;
    packaging fields are assembled deterministically). It defaults to the
    `script_compact` setting and never weakens grounding or editability.
    """
    if not records:
        return None, True
    use_compact = settings.script_compact if compact is None else compact
    schema = COMPACT_SCRIPT_SCHEMA if use_compact else SCRIPT_SCHEMA
    result, fallback = run_ai(
        user, "research", "video_script", SYSTEM,
        build_prompt(topic, candidate, records, creator, plan), schema,
        model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return None, True
    if use_compact:
        try:
            result = assemble_compact_script(result, candidate)
            jsonschema.validate(result, SCRIPT_SCHEMA)
        except jsonschema.ValidationError as exc:
            return None, True
    result["plan_bound"] = bool(plan and plan.get("facts"))
    result.pop("claims", None)
    return result, False


def unsupported_claims(claims: list[dict] | None) -> list[dict]:
    return [
        c for c in (claims or [])
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
    ]
