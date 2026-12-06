"""Complete script generation and deterministic claim validation.

The model proposes a full, recordable script. Nothing here treats the model's
own words as evidence: every factual claim must cite stored evidence ids, and
the citation is checked against the retrieved text. A real citation that does
not support its claim is reported UNSUPPORTED, not waved through.
"""
from __future__ import annotations

import hashlib
import json
import time
import re
import datetime

import contextvars
import os

import jsonschema

from . import connectors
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
        "title": {"type": "string"},
        "why_now": {"type": "string"},
        "audience": {"type": "string"},
        "angle": {"type": "string"},
        "hook": {"type": "string"},
        "alternative_hooks": {
            "type": "array", "minItems": 1, "maxItems": 5,
            "items": {"type": "string"},
        },
        "narrative": {
            "type": "array", "minItems": 4, "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "beat": {"type": "string"},
                    "narration": {"type": "string"},
                    "visual": {"type": "string"},
                    "duration_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                },
                "required": ["beat", "narration"],
            },
        },
        "payoff": {"type": "string"},
        "shot_list": {
            "type": "array", "minItems": 2, "maxItems": 20,
            "items": {"type": "string"},
        },
        "broll_requirements": {"type": "array", "items": {"type": "string"}},
        "demo_requirements": {"type": "array", "items": {"type": "string"}},
        "thumbnail_concept": {"type": "string"},
        "alternative_titles": {
            "type": "array", "minItems": 2, "maxItems": 5,
            "items": {"type": "string"},
        },
        "estimated_minutes": {"type": "integer", "minimum": 1, "maximum": 180},
        "production_effort": {"type": "string", "enum": ["low", "medium", "high"]},
        "used_fact_ids": {
            "type": "array", "maxItems": 12,
            "items": {"type": "string"},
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


def _authority(record: dict) -> str:
    return record.get("authority") or connectors.authority_class(
        record.get("provider"), record.get("url") or record.get("source_url"))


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
    better_available = any(
        _authority(r) in ("official", "authoritative", "news") for r in records
    )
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
        # Where the support comes from matters as much as whether the words
        # match. A video or a discussion thread shows what an audience asks; it
        # is not a source for a fact. The best class cited is always recorded,
        # and when the evidence pack held a primary or news source the claim
        # could have cited instead, video-only support is downgraded.
        classes = [_authority(by_id[cid]) for cid in cited_ids]
        entry["source_authority"] = next(
            (k for k in connectors.AUTHORITY_CLASSES if k in classes), None)
        if classes and all(k in ("video", "social") for k in classes):
            entry["needs_authoritative_source"] = True
            # No social provider is collected any more; rows that remain are
            # history and keep the status they were validated with.
            if (entry["status"] == "SUPPORTED" and better_available
                    and all(k == "video" for k in classes)):
                entry["status"] = "PARTIALLY_SUPPORTED"
                entry["reason"] = (
                    "supported only by a video or social source; confirm it "
                    "against an official, research or news source"
                )
        out.append(entry)
    return out


def _labelled(records: list[dict]) -> list[dict]:
    """Evidence ids stay stable between ideation and scripting."""
    out = []
    # Keep the same e-ids the ideation prompt used (records[:40]) so a citation
    # the model already made is not silently dropped as unknown.
    for i, record in enumerate(records[:40]):
        authority = record.get("authority") or connectors.authority_class(
            record.get("provider"), record.get("source_url"))
        out.append({
            "id": f"e{i + 1}",
            "provider": record.get("provider"),
            "title": record.get("title"),
            "url": record.get("source_url"),
            "published_at": record.get("published_at"),
            # A claim is checked against this text, so a source keeps enough of
            # what it says to be checked against; a video description does not
            # need more than its opening line.
            "summary": (record.get("summary") or "")[
                :160 if authority in ("video", "social") else 500],
            "authority": authority,
        })
    return out


# --- the evidence plan without a model call --------------------------------
#
# The model plan (claims.plan_evidence) reads the whole evidence pack and
# writes up to ten facts, ~44 s on the 14B per script (run e8fe7bf2: 1,794
# prompt tokens, 521 completion tokens, first token 14.8 s). Most of what it
# reads cannot become a fact: a `video` or `social` item is dropped by rule,
# and in the measured runs 13 of 14 items were videos. A sentence that an
# official, authoritative or news source states verbatim is the strongest
# support a fact can have, so the plan is first built from those sentences,
# with the chosen concept's own citations first. Every fact still goes through
# ``validate_claims``; the model call remains the fallback when the sources
# do not yield enough self-contained sentences.

PLAN_FACT_LIMIT = 10          # claims.PLAN_SCHEMA maxItems
PLAN_FACTS_PER_SOURCE = 3
PLAN_MIN_FACTS = 3            # fewer than this from usable sources: ask the model
VERBATIM_PLAN_VERSION = "verbatim-plan-1"

_SENTENCE_END = re.compile(r"(?<=[.!])\s+(?=[\"“'(]?[A-Z0-9])")
_NOT_A_FACT = re.compile(
    r"https?://|www\.|@\w|#\w|\b(subscribe|click|sign up|newsletter|cookies?|"
    r"advertis\w*|sponsored|affiliate|follow us|read more|share this|"
    r"editor['’]s (?:note|update)|all rights reserved|terms of use|"
    r"privacy policy)\b",
    re.I,
)
# A sentence that leans on the one before it is not self-contained.
_DANGLING = re.compile(
    r"^(?:it|its|this|that|these|those|they|them|their|he|she|his|her|here|"
    r"there|such|also|but|and|or|so|which|then|however|meanwhile)\b",
    re.I,
)
_SOURCE_VOICE = re.compile(r"\b(?:you|your|you're|we'll|we've|i'm|i've)\b", re.I)
# An instruction to the reader ("Take advantage of…", "See 150+ deals…") is
# promotion, not a statement about the world.
_IMPERATIVE = re.compile(
    r"^(?:take|see|get|learn|try|shop|buy|save|find|discover|check|read|watch|"
    r"join|start|download|grab|don'?t|do not|make sure|remember|imagine)\b",
    re.I,
)


def fact_sentences(text: str) -> list[str]:
    """Complete, self-contained declarative sentences of a source's text.

    A summary is cut at a fixed length, so a fragment without a closing full
    stop is the truncated tail, never a fact; questions, promotion, first- or
    second-person voice and sentences that depend on a previous one are left
    out. Deterministic; a heuristic, labelled as such."""
    clean = " ".join(str(text or "").split())
    out = []
    for raw in _SENTENCE_END.split(clean):
        sentence = raw.strip()
        if not sentence or sentence[-1] not in ".!":
            continue
        words = sentence.split()
        if not 8 <= len(words) <= 45:
            continue
        if (_NOT_A_FACT.search(sentence) or _DANGLING.match(sentence)
                or _IMPERATIVE.match(sentence)
                or _FIRST_PERSON.search(sentence) or _SOURCE_VOICE.search(sentence)):
            continue
        out.append(sentence)
    return out


FACT_TEXT_MIN_CHARS = 40


def fact_sources(candidate: dict, records: list[dict],
                 limit: int | None = None) -> tuple[list[dict], list[dict]]:
    """(labelled, usable): the positional evidence and, in citation order, the
    items a fact may come from.

    Usable means a primary, authoritative or news item with text to quote: a
    video or social item is never a source of a fact, and an item with no
    summary (a bare link) supports nothing a reader could check (the model
    plan wrote only UNSUPPORTED facts from those, runs 2aa4ac9b, a6de0088,
    fad5a8e1). The concept's own citations come first."""
    labelled = _labelled(records[: limit or len(records)])
    by_id = {item["id"]: item for item in labelled}
    cited = [ref.get("id") for ref in (candidate.get("evidence_refs") or [])
             if isinstance(ref, dict) and ref.get("id") in by_id]
    order = list(dict.fromkeys(cited + [item["id"] for item in labelled]))
    usable = [by_id[i] for i in order
              if _authority(by_id[i]) not in ("video", "social")
              and len((by_id[i].get("summary") or "").strip()) >= FACT_TEXT_MIN_CHARS]
    return labelled, usable


def verbatim_plan(candidate: dict, records: list[dict],
                  limit: int | None = None) -> dict:
    """The evidence plan from sentences the sources state verbatim. No model.

    Ids are the positional ``e{n}`` the model plan and the ideation prompt use
    (``records[:limit]``), so a citation resolves to the same record. The
    concept's own cited sources come first; video and social items are never a
    source of a fact (the same rule the model plan enforces after the fact).
    Returns the plan shape ``claims.plan_evidence`` returns, plus
    ``plan_source`` and ``usable_sources``."""
    labelled, usable = fact_sources(candidate, records, limit)
    facts: list[dict] = []
    seen: list[set[str]] = []
    for item in usable:
        taken = 0
        for sentence in fact_sentences(item.get("summary")):
            tokens = _tokens(sentence)
            if not tokens or any(len(tokens & other) / len(tokens) >= 0.7 for other in seen):
                continue
            seen.append(tokens)
            facts.append({
                "text": sentence, "source_ids": [item["id"]],
                # Quoted from the source itself: the source confirms it says this.
                "certainty": "CONFIRMED",
                "verification_note": f"quoted verbatim from {item['id']}",
            })
            taken += 1
            if taken >= PLAN_FACTS_PER_SOURCE or len(facts) >= PLAN_FACT_LIMIT:
                break
        if len(facts) >= PLAN_FACT_LIMIT:
            break
    validated = validate_claims(facts, labelled)
    must_verify = [
        f for f in validated
        if f.get("status") in ("PARTIALLY_SUPPORTED", "UNSUPPORTED", "DISPUTED")
    ]
    quoted = {i for f in validated if f.get("status") == "SUPPORTED"
              for i in f.get("source_ids") or []}
    return {
        "facts": validated, "must_verify": must_verify,
        "dropped_non_authoritative": 0, "fallback": False,
        "plan_source": VERBATIM_PLAN_VERSION, "usable_sources": len(usable),
        "unquoted_sources": [item["id"] for item in usable if item["id"] not in quoted],
    }


def verbatim_plan_is_enough(plan: dict) -> bool:
    """Use the verbatim plan without a model call when

    * it holds ``PLAN_MIN_FACTS`` supported facts, or
    * every usable source already gave at least one supported sentence (a
      model reading the same summaries has nothing left but their truncated
      tails), or
    * the evidence holds no source a fact may come from (the model plan then
      drops, or fails validation on, every fact it writes)."""
    supported = [f for f in plan.get("facts") or [] if f.get("status") == "SUPPORTED"]
    if len(supported) >= PLAN_MIN_FACTS or plan.get("usable_sources", 0) == 0:
        return True
    return bool(supported) and not plan.get("unquoted_sources")


def build_prompt(topic: dict, candidate: dict, records: list[dict],
                 creator: dict | None = None, plan: dict | None = None,
                 instructions: list[str] | None = None) -> str:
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
    instruction_block = ""
    if instructions:
        instruction_block = (
            "\nCREATOR INSTRUCTIONS for this script — apply them going forward "
            "(a preference, not an override of factual integrity):\n"
            + "\n".join(f"- {t}" for t in instructions)
            + "\n"
        )
    return (
        f"{context}"
        f"Topic: {topic['name']}\n"
        f"Region: {topic.get('region') or 'unspecified'}\n"
        f"Target platform: {candidate.get('platform') or 'youtube_long'}\n"
        f"Requested language: {language}\n\n"
        f"Opportunity:\n{json.dumps(candidate, ensure_ascii=False)}\n\n"
        + evidence_block
        + instruction_block
    )


# The compact evidence packet the complete-script writer sends (measured on
# the real calls stored 2026-12-02/03: outline prompts median 1,276 tokens,
# narration parts 865). The opportunity was a JSON dump of every candidate
# field, each fact carried its status/certainty keys, and the creator block
# repeated empty fields; each narration part re-sent every fact. Now: labelled
# lines, the concept fields the writer uses, one line per fact, and a part
# gets only the facts its beats cite. Nothing about grounding changes: the
# writer still sees every validated fact it may use and no other.
CONCEPT_PROMPT_FIELDS = ("premise", "demonstration", "visible_result",
                         "experiment_status", "unique_contribution")
FACT_PROMPT_CHARS = 260
# A proposed test has not been run. The real 14B script of 2026-12-03 narrated
# one as done ("I deleted the Dissolve...", "It took me about 20 minutes"):
# every such sentence is an invented outcome the claim review then blocks.
UNRUN_TEST_RULE = (
    "THE TEST IN THIS VIDEO HAS NOT BEEN RUN YET. Write what the creator WILL "
    "do and what the viewer should watch for, in the future tense ('I'll time "
    "each rebuild', 'we'll see whether'). Never state its result, a timing, a "
    "winner, or 'I did X' as if it already happened.")
_OUTCOME_OK_STATUSES = ("CREATOR_SUPPLIED_EXPERIENCE", "VERIFIED_COMPLETED_EXPERIMENT",
                        "OBSERVED_EXTERNAL_RESULT")


def unrun_test(candidate: dict) -> bool:
    concept = candidate.get("concept") or {}
    return (concept.get("experiment_status") or "PROPOSED_EXPERIMENT") not in _OUTCOME_OK_STATUSES


def fact_lines(facts: list[dict], ids: list[str] | None = None) -> str:
    """``f3: text`` per validated fact (only ``ids`` when given)."""
    out = []
    for i, fact in enumerate(facts or []):
        fid = f"f{i + 1}"
        if ids is not None and fid not in ids:
            continue
        text = " ".join(str(fact.get("text") or "").split())[:FACT_PROMPT_CHARS]
        if text:
            out.append(f"{fid}: {text}")
    return "\n".join(out)


def compact_prompt(topic: dict, candidate: dict, creator: dict | None = None,
                   plan: dict | None = None,
                   instructions: list[str] | None = None) -> str:
    """The outline call's prompt: what ``build_prompt`` says, in fewer tokens."""
    lines = []
    if creator:
        for label, value in (
            ("Creator expertise", ", ".join(creator.get("expertise") or [])),
            ("Creator interests", ", ".join(creator.get("interests") or [])),
            ("Audience", creator.get("audience")),
            ("Avoid", ", ".join(creator.get("avoid_topics") or [])),
        ):
            if value:
                lines.append(f"{label}: {str(value)[:200]}")
        resources = {k: v for k, v in (creator.get("production_resources") or {}).items() if v}
        if resources:
            lines.append("Production resources: "
                         + json.dumps(resources, ensure_ascii=False, separators=(",", ":"))[:240])
    language = (creator or {}).get("language") or topic.get("language") or "en"
    lines += [f"Topic: {topic['name']}", f"Language: {language}",
              f"Platform: {candidate.get('platform') or 'youtube_long'}"]
    for key in ("title", "angle", "audience", "promise", "hook", "why_now"):
        value = " ".join(str(candidate.get(key) or "").split())
        if value:
            lines.append(f"{key.replace('_', ' ').capitalize()}: {value[:300]}")
    concept = candidate.get("concept") or {}
    for key in CONCEPT_PROMPT_FIELDS:
        value = " ".join(str(concept.get(key) or "").split())
        if value:
            lines.append(f"Concept {key.replace('_', ' ')}: {value[:300]}")
    facts = (plan or {}).get("facts") or []
    if facts:
        lines.append("\nVALIDATED FACTS - the only factual statements you may use; "
                     "list every id you rely on in used_fact_ids (general framing "
                     "without specific facts is allowed):\n" + fact_lines(facts))
    else:
        lines.append("\nNo validated facts: write framing only; no specific facts, "
                     "numbers, dates or named entities.")
    if unrun_test(candidate):
        lines.append(UNRUN_TEST_RULE)
    if instructions:
        lines.append("CREATOR INSTRUCTIONS (a preference, never an override of "
                     "factual integrity):\n" + "\n".join(f"- {t}" for t in instructions))
    return "\n".join(lines)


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


# --- complete long-form script -------------------------------------------
#
# Measured on the local 14B model: whatever length is asked for, one reply
# stops near 950 tokens, so a script written in one call is 150–450 spoken
# words — an outline, not something to record. A complete script is therefore
# assembled from bounded calls that each fit comfortably in one reply:
#
#   1. outline   hook, beats (name, point, visual), payoff, facts used
#   2. narration the spoken sentences, three beats per call
#   3. package   how to shoot it (prep, shots, b-roll, thumbnail, Shorts)
#
# Every reply stays far below the local worker's bounded payload. A body that
# is still not a complete script is a failure with the reason, never a
# "complete" idea.

SCRIPT_TARGET_WORDS = 600     # what a long-form script is asked for
SCRIPT_MIN_WORDS = 520        # below this the script is incomplete: failed
SCRIPT_MIN_BEATS = 4
OUTLINE_BEATS = 6             # beats the outline is asked for (and capped at)
BEATS_PER_CALL = 3            # beats narrated in one call
TARGET_SENTENCES = 60         # spoken sentences across the script (~11 words each)

OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        # Prose length is judged by the deterministic completeness gate, not
        # here: one short field in one beat must not discard the whole script.
        "why_now": {"type": "string"},
        "audience": {"type": "string"},
        "angle": {"type": "string"},
        "hook": {"type": "string"},
        "beats": {
            # Lenient on the count: the shape is asked for in the prompt and a
            # reply with five beats is still a usable outline.
            "type": "array", "minItems": SCRIPT_MIN_BEATS, "maxItems": 9,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string"},
                    "point": {"type": "string"},
                    "visual": {"type": "string"},
                    "duration_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                    "fact_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["beat", "point"],
            },
        },
        "payoff": {"type": "string"},
        "estimated_minutes": {"type": "integer", "minimum": 1, "maximum": 180},
        "used_fact_ids": {"type": "array", "maxItems": 16,
                          "items": {"type": "string", "minLength": 1}},
    },
    "required": ["beats"],
}

LEGACY_OUTLINE_INSTRUCTION = (
    "\n\nPLAN THE SCRIPT FIRST. Do not write the narration yet.\n"
    f"- Plan exactly {OUTLINE_BEATS} beats: a cold-open hook, the question and "
    "why it matters to this viewer, three body beats that each establish one "
    "point, and a payoff that answers the title.\n"
    "- For each beat give `beat` (a short name), `point` (one sentence: the "
    "single thing this beat establishes, using a validated fact where one "
    "applies), `fact_ids` (the validated facts it uses), `visual` (one concrete "
    "instruction of at most 20 words: a chart, a document, a map or a worked "
    "example on screen, never 'b-roll of money') and `duration_seconds`.\n"
    "- `hook` is the first sentence the creator says. `payoff` is what the "
    "viewer can now do or understand.\n"
    "- `why_now` says why this is worth making for this audience. Claim recency "
    "only when a dated fact supports it.\n"
    "- Use only the validated facts; list every id you relied on in "
    "used_fact_ids.\n"
)

NARRATION_SCHEMA = {
    "type": "object",
    "properties": {
        "beats": {
            "type": "array", "minItems": 1, "maxItems": BEATS_PER_CALL + 1,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string", "minLength": 3},
                    # One spoken sentence per item. Asked for a word count the
                    # model writes forty words and stops; asked for ten
                    # sentences it writes ten.
                    "sentences": {
                        "type": "array", "minItems": 2, "maxItems": 20,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
                "required": ["beat", "sentences"],
            },
        },
    },
    "required": ["beats"],
}

NARRATION_SYSTEM = (
    "You are a senior video producer writing the words a creator will say on "
    "camera. You are given the plan of a video and told which beats to write "
    "now. For each of those beats write the full spoken narration as "
    "`sentences`, one sentence per array item: complete, natural sentences of "
    "15 to 22 words that a person can say out loud. Explain the mechanism in "
    "plain language, give a plain example, and lead into the next beat. Not "
    "notes, not bullets, not a summary of what to say. Factual statements may "
    "ONLY come from the validated facts: never add a number, date, quote, named "
    "person or source that is not in them, and never invent a personal "
    "experience. Do not greet the viewer again or repeat an earlier beat. "
    "Return JSON only."
)


PACKAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "alternative_titles": {
            "type": "array", "minItems": 2, "maxItems": 4,
            "items": {"type": "string", "minLength": 10},
        },
        "alternative_hooks": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {"type": "string", "minLength": 8},
        },
        "thumbnail_concept": {"type": "string", "minLength": 10},
        "shot_list": {
            "type": "array", "minItems": 3, "maxItems": 12,
            "items": {"type": "string", "minLength": 5},
        },
        "broll_requirements": {
            "type": "array", "minItems": 1, "maxItems": 8,
            "items": {"type": "string", "minLength": 3},
        },
        "demo_requirements": {
            "type": "array", "maxItems": 6,
            "items": {"type": "string", "minLength": 3},
        },
        "recording_prep": {
            "type": "array", "minItems": 2, "maxItems": 8,
            "items": {"type": "string", "minLength": 5},
        },
        "shorts": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 8},
                    "hook": {"type": "string", "minLength": 8},
                    "from_beat": {"type": "string"},
                    "script": {"type": "string", "minLength": 40},
                },
                "required": ["title", "hook", "script"],
            },
        },
        "production_effort": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["alternative_titles", "alternative_hooks", "thumbnail_concept",
                 "shot_list", "broll_requirements", "recording_prep", "shorts",
                 "production_effort"],
}

PACKAGE_SYSTEM = (
    "You are a producer preparing a shoot from a finished script. Write the "
    "production package for it: what to prepare before recording, the shots, "
    "the b-roll, anything that must be demonstrated on screen, the thumbnail, "
    "alternative titles and hooks, and up to three Shorts cut from this script. "
    "Be concrete and brief: one line per item. A Short reuses statements the "
    "script already makes, in 45 to 70 spoken words; never add a new fact, "
    "number or name. Titles must stay true to what the script delivers. "
    "Prepare only what this script actually shows: do not add interviews, "
    "guests, locations or props the script does not contain. Return JSON only."
)


def word_count(script: dict | None) -> int:
    """Spoken words in the script body (the narration only)."""
    return sum(
        len(str((beat or {}).get("narration") or "").split())
        for beat in ((script or {}).get("narrative") or [])
    )


def completeness(script: dict | None) -> tuple[bool, str | None]:
    """(complete, reason). A script the creator cannot record is not complete."""
    beats = (script or {}).get("narrative") or []
    if len(beats) < SCRIPT_MIN_BEATS:
        return False, f"only {len(beats)} beat(s); a script needs {SCRIPT_MIN_BEATS}"
    words = word_count(script)
    if words < SCRIPT_MIN_WORDS:
        return False, (f"the script has {words} spoken words; a long-form script "
                       f"needs at least {SCRIPT_MIN_WORDS}")
    if not str((script or {}).get("hook") or "").strip():
        return False, "the script has no hook"
    return True, None


def _beats_outline(script: dict, limit: int = 260) -> str:
    return json.dumps(
        [
            {"beat": b.get("beat"), "narration": (b.get("narration") or "")[:limit],
             "visual": b.get("visual")}
            for b in script.get("narrative") or []
        ],
        ensure_ascii=False,
    )


# Measured: one package call on the local 14B model is ~35 s (900 tokens at
# ~28 tok/s). Below this much remaining run time it is derived instead.
PACKAGE_MIN_SECONDS = 75


def derived_package(script: dict, candidate: dict) -> dict:
    """The production fields the script itself already determines.

    Used only when the package call fails: nothing is written that the script
    does not contain, and what could not be derived stays empty and is named in
    ``package_missing`` instead of being filled with stock text."""
    title = candidate.get("title") or script.get("title") or ""
    hook = script.get("hook") or candidate.get("hook") or ""
    visuals = [b.get("visual", "") for b in script.get("narrative") or []
               if len(b.get("visual") or "") >= 5]
    titles = [t for t in dict.fromkeys([title, candidate.get("promise") or "", hook])
              if len(t or "") >= 10]
    return {
        "alternative_titles": titles[:3],
        "alternative_hooks": [h for h in dict.fromkeys(
            [hook, candidate.get("hook") or hook]) if len(h or "") >= 8],
        "thumbnail_concept": visuals[0] if visuals else title,
        "shot_list": visuals,
        "broll_requirements": [],
        "demo_requirements": [],
        "recording_prep": [],
        "shorts": [],
        "production_effort": "medium",
        "package_source": "derived_from_script",
        "package_missing": ["broll_requirements", "demo_requirements",
                            "recording_prep", "shorts"],
    }


# --- the production package: deterministic first, one bounded fill after ----
#
# Measured 2026-12-03: the whole package as one 14B call was 794 completion
# tokens and a 57 s job, and the creator waited for it before "script ready".
# Most of it is already determined by the script: the shot list and b-roll are
# the beat visuals, the demonstration is in the concept, and a Short is a run
# of sentences the script already says. Those are assembled here with no model
# call. Only the packaging that needs judgement (thumbnail concept, alternative
# titles, publishing description, production effort) goes to ONE small call,
# made after the script is saved. Until it lands those fields are named in
# ``package_pending`` (and in ``package_missing``), never silently absent.

PACKAGE_FILL_FIELDS = ("thumbnail_concept", "alternative_titles",
                       "publishing_description", "production_effort")
# Below this much remaining run time the fill call is not started; the fields
# stay pending with the reason (measured shape: ~250 completion tokens at
# ~27 tok/s plus prompt evaluation, ~15-20 s on the owner's Mac).
PACKAGE_FILL_MIN_SECONDS = 40
SHORT_MIN_WORDS = 45
SHORT_MAX_WORDS = 70
MAX_SHORTS = 2

PACKAGE_FILL_SCHEMA = {
    "type": "object",
    "properties": {
        "thumbnail_concept": {"type": "string", "minLength": 10},
        "alternative_titles": {
            "type": "array", "minItems": 2, "maxItems": 3,
            "items": {"type": "string", "minLength": 10},
        },
        "publishing_description": {"type": "string", "minLength": 40},
        "production_effort": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": list(PACKAGE_FILL_FIELDS),
}

PACKAGE_FILL_SYSTEM = (
    "You package a finished video script for publishing. Write: one thumbnail "
    "concept (what is literally on screen, at most 20 words); two or three "
    "alternative titles that stay true to what the script delivers; a publishing "
    "description of two or three plain sentences; and the production effort. "
    "Use only what the script says: never add a number, date, name, result or "
    "claim it does not contain, and never state a result the video only "
    "proposes to test. No 'guide', 'explained', 'ultimate' or 'you won't "
    "believe' packaging, no hashtags. Return JSON only."
)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def _short_from(beat: dict) -> dict | None:
    """A Short cut from one beat: consecutive sentences it already says."""
    picked: list[str] = []
    words = 0
    for sentence in _sentences(beat.get("narration") or ""):
        n = len(sentence.split())
        if words + n > SHORT_MAX_WORDS and words >= SHORT_MIN_WORDS:
            break
        picked.append(sentence)
        words += n
        if words >= SHORT_MAX_WORDS:
            break
    if words < SHORT_MIN_WORDS or not picked:
        return None
    point = str(beat.get("point") or beat.get("beat") or "").strip()
    return {
        "title": (point or picked[0])[:90],
        "hook": picked[0],
        "from_beat": beat.get("beat") or "",
        "script": " ".join(picked),
        "source": "script_excerpt",
    }


def deterministic_package(script: dict, candidate: dict) -> dict:
    """Every production field the script and concept already determine.

    No model call and no stock text: the shot list and b-roll are the beat
    visuals, recording prep and demo requirements come from the concept's
    demonstration, Shorts are verbatim runs of the strongest beats. Thumbnail
    and titles get a provisional value taken from the script itself and are
    listed in ``package_pending`` until the fill call replaces them."""
    concept = candidate.get("concept") or {}
    title = candidate.get("title") or script.get("title") or ""
    hook = script.get("hook") or candidate.get("hook") or ""
    narrative = script.get("narrative") or []
    visuals = [str(b.get("visual") or "").strip() for b in narrative]
    shot_list = [
        f"{b.get('beat') or f'Beat {i + 1}'}: {v}" if v else
        f"{b.get('beat') or f'Beat {i + 1}'}: {str(b.get('point') or '')[:120]}"
        for i, (b, v) in enumerate(zip(narrative, visuals))
    ]
    shot_list = [s for s in shot_list if len(s) >= 5]
    broll = list(dict.fromkeys(v for v in visuals if len(v) >= 5))[:8]
    demonstration = str(concept.get("demonstration") or "").strip()
    visible = str(concept.get("visible_result") or "").strip()
    prep: list[str] = []
    if demonstration:
        prep.append(f"Set up and rehearse the demonstration: {demonstration}")
    if visible:
        prep.append(f"Make sure the end result is captured on camera: {visible}")
    if broll:
        prep.append("Prepare the on-screen visuals in order: " + "; ".join(broll[:4]))
    if hook:
        prep.append(f"Rehearse the opening line: {hook}")
    # The strongest beats: the ones carrying validated facts, then the longest.
    ranked = sorted(
        (b for b in narrative[1:] or narrative),
        key=lambda b: (bool(b.get("fact_ids")), len(str(b.get("narration") or "").split())),
        reverse=True,
    )
    shorts: list[dict] = []
    for beat in ranked:
        cut = _short_from(beat)
        if cut:
            shorts.append(cut)
        if len(shorts) >= MAX_SHORTS:
            break
    provisional_titles = [t for t in dict.fromkeys(
        str(x or "").strip() for x in (title, hook, candidate.get("promise"),
                                       script.get("angle"), script.get("payoff"))
    ) if len(t) >= 10][:3]
    if len(provisional_titles) < 2:
        provisional_titles += [str(b.get("point") or "").strip() for b in narrative
                               if len(str(b.get("point") or "").strip()) >= 10]
        provisional_titles = list(dict.fromkeys(provisional_titles))[:3]
    package = {
        "alternative_titles": provisional_titles,
        "alternative_hooks": [h for h in dict.fromkeys(
            [hook, candidate.get("hook") or hook]) if len(h or "") >= 8],
        "thumbnail_concept": visible or next((v for v in visuals if v), "") or title,
        "publishing_description": "",
        "shot_list": shot_list,
        "broll_requirements": broll,
        "demo_requirements": [demonstration] if demonstration else [],
        "recording_prep": prep,
        "shorts": shorts,
        "production_effort": "medium",
        "package_source": "deterministic",
        "package_pending": list(PACKAGE_FILL_FIELDS),
    }
    missing = list(PACKAGE_FILL_FIELDS)
    for key in ("shot_list", "broll_requirements", "recording_prep", "shorts"):
        if not package[key]:
            missing.append(key)
    package["package_missing"] = missing
    return package


def _fill_prompt(topic: dict, candidate: dict, script: dict) -> str:
    concept = candidate.get("concept") or {}
    structure = [
        {"beat": b.get("beat"), "point": b.get("point")}
        for b in (script.get("structure") or script.get("narrative") or [])
    ]
    return (
        f"Topic: {topic.get('name')}\nTitle: {candidate.get('title') or script.get('title')}\n"
        f"Audience: {script.get('audience') or candidate.get('audience')}\n"
        f"Hook: {script.get('hook')}\n"
        f"Demonstration: {concept.get('demonstration') or 'unspecified'}\n"
        f"Visible result: {concept.get('visible_result') or 'unspecified'}\n"
        f"Experiment status: {concept.get('experiment_status') or 'unspecified'}\n"
        f"Payoff: {script.get('payoff')}\n"
        f"Beats: {json.dumps(structure, ensure_ascii=False)}"
    )


def fill_package(user: dict, topic: dict, candidate: dict,
                 script: dict) -> tuple[dict | None, str | None]:
    """ONE bounded model call for the packaging that needs judgement.

    Returns (fields, error). It is not started when the run has less than
    ``PACKAGE_FILL_MIN_SECONDS`` left: the deadline stays real, and the
    fields stay pending with the reason instead."""
    from .ai import current_research_deadline

    deadline = current_research_deadline()
    if deadline is not None and deadline - time.time() < PACKAGE_FILL_MIN_SECONDS:
        return None, ("not enough run time left for the packaging call; "
                      "thumbnail, titles and description are still pending")
    result, fallback = run_ai(
        user, "research", "production_package_fill", PACKAGE_FILL_SYSTEM,
        _fill_prompt(topic, candidate, script), PACKAGE_FILL_SCHEMA,
        model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return None, "the packaging call failed; thumbnail, titles and description are still pending"
    titles = [t.strip() for t in result.get("alternative_titles") or [] if len(str(t).strip()) >= 10]
    fields = {
        "thumbnail_concept": str(result.get("thumbnail_concept") or "").strip(),
        "alternative_titles": list(dict.fromkeys(titles))[:3],
        "publishing_description": str(result.get("publishing_description") or "").strip(),
        "production_effort": result.get("production_effort") or "medium",
    }
    if len(fields["alternative_titles"]) < 2 or len(fields["thumbnail_concept"]) < 10:
        return None, "the packaging call returned unusable titles or thumbnail"
    return fields, None


def package_patch(script: dict, fields: dict) -> dict:
    """The keys to merge into a saved script once the fill call has landed."""
    pending = [k for k in (script.get("package_pending") or []) if k not in fields]
    missing = [k for k in (script.get("package_missing") or []) if k not in fields]
    return {
        **fields,
        "package_pending": pending,
        "package_missing": missing,
        "package_source": "deterministic+model",
        "package_error": None,
    }


def generate_package(user: dict, topic: dict, candidate: dict,
                     script: dict) -> tuple[dict, str | None]:
    """Return (package, error). On failure the package is the derived one.

    Inside a research run whose deadline leaves less than
    ``PACKAGE_MIN_SECONDS``, the package is derived from the script instead of
    asking the model: the complete spoken script is what the creator waits
    for, and a ~35 s packaging call must not push it past the run's ceiling.
    """
    from .ai import current_research_deadline

    deadline = current_research_deadline()
    if deadline is not None and deadline - time.time() < PACKAGE_MIN_SECONDS:
        return derived_package(script, candidate), None
    concept = candidate.get("concept") or {}
    prompt = (
        f"Topic: {topic.get('name')}\nTitle: {candidate.get('title')}\n"
        f"Audience: {script.get('audience') or candidate.get('audience')}\n"
        f"Hook: {script.get('hook')}\n"
        f"Demonstration planned: {concept.get('demonstration') or 'unspecified'}\n"
        f"Payoff: {script.get('payoff')}\n\n"
        "Script beats:\n" + _beats_outline(script)
    )
    result, fallback = run_ai(
        user, "research", "production_package", PACKAGE_SYSTEM, prompt,
        PACKAGE_SCHEMA, model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return derived_package(script, candidate), "the production package call failed"
    package = {k: result.get(k) for k in PACKAGE_SCHEMA["properties"]}
    package["demo_requirements"] = package.get("demo_requirements") or []
    package["package_source"] = "model"
    return package, None


def narration_request(topic: dict, candidate: dict, outline: dict,
                      beats: list[dict], chunk: list[int], per_beat: int,
                      facts: list[dict], creator: dict | None,
                      context: str | None = None) -> tuple[str, str]:
    """(system, prompt) for the narration of ``chunk`` (beat indexes).

    With ``context`` (the outline call's leading block, see
    ``settings.script_shared_prefix``, off by default) the call opens with the
    outline's system prompt and that same block, so the device's prompt cache
    can serve it. Measured on the 14B (docs/model-benchmark-2026-12-03.md):
    the cache works (a call whose first ~520 tokens matched the previous one
    evaluated in 1.1 s instead of ~3 s), but this longer prompt saved no time
    and the same beats came back shorter, so the default prompt is unchanged."""
    plan_lines = [
        {"n": i + 1, "beat": b.get("beat"), "point": b.get("point"),
         **({"fact_ids": b["fact_ids"]} if b.get("fact_ids") else {})}
        for i, b in enumerate(beats)
    ]
    cited = {str(f) for i in chunk for f in (beats[i].get("fact_ids") or [])}
    if compact_narration():
        # A part only needs the facts its own beats cite.
        facts = [f for f in facts if f.get("id") in cited]
    previous = ""
    if chunk[0] > 0:
        previous = (beats[chunk[0] - 1].get("narration") or "")[-400:]
    language = (creator or {}).get("language") or topic.get("language") or "en"
    tail = (
        f"Opening line (already written): {outline.get('hook')}\n"
        f"Payoff the video ends on: {outline.get('payoff')}\n\n"
    )
    plan_block = (
        (UNRUN_TEST_RULE + "\n\n" if compact_narration() and unrun_test(candidate) else "")
        + f"Plan of the whole video: {json.dumps(plan_lines, ensure_ascii=False)}\n\n"
        + (f"The previous beat ended: “…{previous}”\n\n" if previous else "")
        + "WRITE NOW beats "
        + ", ".join(str(i + 1) for i in chunk)
        + f". Give each of them exactly {per_beat} sentences, in this order, "
        "with the same `beat` names."
    )
    if context is not None:
        # Same system prompt and leading block as the outline call: the
        # facts, creator lines and concept are already in ``context``.
        system = SYSTEM
        prompt = (
            context
            + "\n\nTHE PLAN IS WRITTEN; NOW WRITE THE SPOKEN NARRATION. "
            + NARRATION_SYSTEM + "\n\n"
            + f"Audience: {outline.get('audience') or candidate.get('audience')}\n"
            + f"Angle: {outline.get('angle') or candidate.get('angle')}\n"
            + tail + plan_block
        )
    else:
        system = NARRATION_SYSTEM
        prompt = (
            f"Title: {candidate.get('title')}\n"
            f"Audience: {outline.get('audience') or candidate.get('audience')}\n"
            f"Angle: {outline.get('angle') or candidate.get('angle')}\n"
            f"Language: {language}\n"
            + tail
            + ("Validated facts for these beats:\n"
               + "\n".join(f"{f['id']}: {f['text']}" for f in facts)
               if compact_narration() else
               f"Validated facts: {json.dumps(facts, ensure_ascii=False)}")
            + ("\n\n" if facts or not compact_narration() else
               "No validated facts for these beats: state no specific facts.\n\n")
            + plan_block
        )
    return system, prompt


def raise_if_deadline_spent(kind: str) -> None:
    """A call that failed because the run's deadline passed is not a model
    failure: raise, so the caller hands the written parts to a continuation
    instead of "repairing" beats with no time left (the simulated replay of
    run 014ee5e4 failed a script as "no narration was written" this way)."""
    from .ai import _research_deadline
    from .remote_inference import RunBudgetSpent

    # The base deadline, without queue credit: a job refused on arrival
    # ("its deadline passed before a device could start it") falls back
    # while the credited deadline still looks open.
    deadline = _research_deadline.get()
    if deadline is not None and time.time() >= deadline - 1:
        raise RunBudgetSpent(
            f"the run's execution budget ran out during the '{kind}' call")


def compact_narration() -> bool:
    return os.environ.get("SCRIPT_COMPACT_PROMPT", "1") != "0"


def _narrate(user: dict, topic: dict, candidate: dict, outline: dict,
             beats: list[dict], chunk: list[int], per_beat: int,
             facts: list[dict], creator: dict | None,
             context: str | None = None) -> bool:
    """Write the spoken sentences for ``chunk`` (beat indexes). In place."""
    system, prompt = narration_request(topic, candidate, outline, beats, chunk,
                                       per_beat, facts, creator, context)
    result, fallback = run_ai(
        user, "research", "video_script_part", system, prompt,
        NARRATION_SCHEMA, model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        raise_if_deadline_spent("video_script_part")
        return False
    written = result.get("beats") or []
    for position, index in enumerate(chunk):
        if position >= len(written):
            break
        sentences = [str(x).strip() for x in written[position].get("sentences") or []
                     if str(x).strip()]
        narration = " ".join(sentences)
        # A retry only ever replaces a beat with a longer one.
        if len(narration.split()) > len((beats[index].get("narration") or "").split()):
            beats[index]["narration"] = narration
    return True


# A beat shorter than this after its part was written is treated as broken and
# repaired on its own (a dropped or truncated item in the part's reply).
MIN_BEAT_WORDS = 25
# Extra narration calls per script beyond one per part: repairs of failed or
# broken parts plus the one top-up. Bounded, and every call is still clamped
# by the run deadline.
MAX_EXTRA_NARRATION_CALLS = 2


def _beat_words(beat: dict) -> int:
    return len(str(beat.get("narration") or "").split())


# Set by a research run for its own duration: the run saves each script first
# and fills its package afterwards (see intelligence.execute_topic_run), so the
# fill call is not on the path to "script ready". Elsewhere (a regeneration)
# the fill runs inline. A context variable, like the run deadline, so the
# writer's signature (and every caller's) stays the same.
_package_deferred: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_package_deferred", default=False)


# Where generate_full_script reports the parts it has written (outline,
# narrated beats, calls) when the caller passes no ``progress`` dict: the
# research run sets it around each script so a deadline that interrupts the
# script mid-call hands the written parts to the continuation.
_progress_sink: contextvars.ContextVar = contextvars.ContextVar(
    "clipdesk_script_progress", default=None)


def set_progress_sink(progress: dict | None):
    return _progress_sink.set(progress)


def reset_progress_sink(token) -> None:
    _progress_sink.reset(token)


def set_package_deferred(deferred: bool):
    """Defer the package fill for this context; returns the reset token."""
    return _package_deferred.set(bool(deferred))


def reset_package_deferred(token) -> None:
    _package_deferred.reset(token)


def first_sentence(text: str) -> str:
    parts = _sentences(text)
    return parts[0] if parts else ""


def repair_hook(outline: dict, candidate: dict, beats: list[dict]) -> tuple[str, str | None]:
    """(hook, how) without a model call. The outline schema leaves ``hook``
    optional and the 14B sometimes omits it; three real scripts failed with
    "the script has no hook" (ideas cb6d969c, 0372ebd1, c0c75f62) although
    the concept itself carried one, because completeness was judged on the
    outline before the concept's hook was applied. Order: the outline's hook,
    the concept's hook, the first spoken sentence."""
    hook = " ".join(str(outline.get("hook") or "").split())
    if hook:
        return hook, None
    hook = " ".join(str(candidate.get("hook") or "").split())
    if hook:
        return hook, "concept_hook"
    for beat in beats:
        hook = first_sentence(beat.get("narration") or "")
        if hook:
            return hook, "first_sentence"
    return "", None


# --- scene-based scripts (round 4, contract #5) --------------------------------
#
# The same bounded call pattern as above (one plan call, then the spoken
# words a few units per call, bounded repairs), but the unit is a SCENE: the
# plan call writes every production direction (show, action, camera, b-roll,
# edit, sound, humor, transition) and the line calls write only what the
# creator says, as short spoken lines. Narration and production stay
# separate. ``narrative`` beats are still produced (one per scene) for the
# code in production that reads them. ``SCRIPT_SCENES=0`` restores the
# beat-narration path; an outline that comes back as ``beats`` (a resumed
# pre-scene continuation) also takes that path.

from . import script_scenes  # noqa: E402

SCENES_PER_CALL = 3
SCENE_COUNT = 6               # asked for; 4-8 accepted


def scenes_enabled() -> bool:
    return os.environ.get("SCRIPT_SCENES", "1") != "0"


SCENE_OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "why_now": {"type": "string"},
        "audience": {"type": "string"},
        "angle": {"type": "string"},
        "hook": {"type": "string"},
        "payoff": {"type": "string"},
        "scenes": {
            "type": "array", "minItems": SCRIPT_MIN_BEATS, "maxItems": 9,
            "items": {
                "type": "object",
                "properties": {
                    "purpose": {"type": "string"},
                    "point": {"type": "string"},
                    "show": {"type": "string"},
                    "action": {"type": "string"},
                    "camera": {"type": "string"},
                    "broll": {"type": "array", "items": {"type": "string"}},
                    "edit": {"type": "string"},
                    "sound_cue": {"type": "string"},
                    "humor_cue": {"type": "string"},
                    "transition": {"type": "string"},
                    "duration_s": {"type": "number"},
                    "fact_ids": {"type": "array", "items": {"type": "string"}},
                    "depends_on_real_result": {"type": "boolean"},
                    "result_placeholder": {"type": "string"},
                },
                "required": ["purpose", "point", "show"],
            },
        },
        "used_fact_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["hook", "scenes"],
}

OUTLINE_INSTRUCTION = (
    "\n\nPLAN THE VIDEO AS SCENES. Do not write the spoken lines yet.\n"
    f"- Plan {SCENE_COUNT} scenes (4 to 8 if this video needs it), adapting this "
    "progression: hook (immediate curiosity; delivers the title/thumbnail promise "
    "in the first seconds) -> setup (only what the viewer needs, no lecture) -> "
    "first_discovery -> escalation -> surprise (a humor or surprise moment) -> "
    "twist -> payoff (satisfying, answers the title). Merge or skip stages this "
    "video does not need; never explain what the viewer already sees.\n"
    "- Per scene: `purpose` (one of hook, setup, first_discovery, escalation, "
    "surprise, twist, payoff), `point` (one sentence: what changes for the "
    "viewer), `show` (exactly what is on screen), `action` (what the creator "
    "physically does), `camera` (framing or screen capture), `broll` (0-3 "
    "items), `edit` (cut, zoom, caption or speed instruction), `sound_cue`, "
    "`humor_cue` (a specific joke beat, or \"\"), `transition` (how it hands to "
    "the next scene), `duration_s` (all scenes together about "
    f"{script_scenes.TARGET_SECONDS}), `fact_ids`.\n"
    "- `depends_on_real_result`: true when the scene shows the outcome of a test "
    "the creator has not run yet; then `result_placeholder` says what the creator "
    "fills in after recording (e.g. \"[export time of version B]\").\n"
    "- Every direction field is concrete and at most 14 words.\n"
    "- `hook` is the first line the creator says: at most 15 words, specific to "
    "this video, never 'Have you ever', 'Did you know' or 'In this video'. "
    "`payoff` is what the viewer walks away with.\n"
    "- Use only the validated facts; list every id you relied on in used_fact_ids.\n"
)

SCENE_LINES_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array", "minItems": 1, "maxItems": SCENES_PER_CALL + 1,
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "say": {"type": "array", "minItems": 1, "maxItems": 20,
                            "items": {"type": "string", "minLength": 1}},
                },
                "required": ["say"],
            },
        },
    },
    "required": ["scenes"],
}

SCENE_LINES_SYSTEM = (
    "You write the exact words a creator says on camera, scene by scene. Sound "
    "like a real, curious, funny person talking to one friend: not an essay, "
    "not a report, not a lecture. One thought per line; lines of 4 to 14 "
    "words; contractions; plain words; react to what is on screen instead of "
    "describing it; questions and asides are welcome. No greeting after the "
    "first scene; never repeat the title. Never write: 'in this video', "
    "'let's dive in', 'game-changer', 'revolutionize', 'furthermore', "
    "'moreover', 'in conclusion', 'it's essential', 'it's crucial', "
    "'seamless', 'unlock', 'delve', 'whether you're a beginner'. Factual "
    "statements ONLY from the validated facts. Never invent a result, a "
    "number, a reaction ('I was shocked'), a viewer comment, an interview or a "
    "personal story. In a scene marked RESULT PENDING write only the setup and "
    "the moment right before the reveal, then stop: the creator records the "
    "real result. Return JSON only."
)


def _artifact(candidate: dict) -> dict:
    """The idea artifact fields (contract #4), wherever the idea keeps them."""
    concept = candidate.get("concept") or {}
    out = {}
    for key in ("premise_sentence", "reason_to_watch", "original_contribution",
                "mechanism", "humor_mechanism", "twist", "visual_direction",
                "viewer_payoff", "target_audience"):
        value = candidate.get(key) or concept.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = " ".join(value.split())[:240]
    packaging = candidate.get("packaging") or concept.get("packaging") or []
    if isinstance(packaging, list) and packaging:
        title = str(candidate.get("title") or "").strip().lower()
        chosen = next((p for p in packaging if isinstance(p, dict)
                       and str(p.get("title") or "").strip().lower() == title), None)
        index = candidate.get("selected_packaging")
        if chosen is None and isinstance(index, int) and 0 <= index < len(packaging):
            chosen = packaging[index]
        chosen = chosen or packaging[0]
        if isinstance(chosen, dict):
            out["packaging"] = chosen
            out["packaging_all"] = [p for p in packaging if isinstance(p, dict)][:3]
    return out


def thumbnail_text(packaging: dict | None) -> str:
    thumb = (packaging or {}).get("thumbnail") or {}
    if isinstance(thumb, str):
        return thumb
    return " ".join(str(thumb.get(k) or "") for k in
                    ("composition", "focal_point", "text", "curiosity")).strip()


def persona_brief(channel_id: str | None) -> dict:
    """Contract #1 (owner B). Missing module or channel: no brief."""
    if not channel_id:
        return {}
    try:
        from . import channel_profile

        brief = channel_profile.creative_brief(str(channel_id))
        return brief if isinstance(brief, dict) else {}
    except (ImportError, AttributeError, KeyError):
        return {}
    except Exception:  # noqa: BLE001 - a persona read never blocks a script
        return {}


def recent_openings(channel_id: str | None, limit: int = 8) -> list[str]:
    """The channel's most recent script openings (read-only), so a new script
    does not open the same way."""
    if not channel_id:
        return []
    try:
        from . import db

        rows = db.read(
            "SELECT COALESCE(script->'scenes'->0->'say'->>0, script->>'hook') "
            "FROM video_ideas WHERE channel_id = %s AND script ? 'hook' "
            "ORDER BY created_at DESC LIMIT %s",
            (str(channel_id), int(limit)),
        )
    except Exception:  # noqa: BLE001 - no history is not an error
        return []
    return [str(r[0]) for r in rows or [] if r and r[0]]


def _brief_value(brief: dict, key: str):
    value = brief.get(key)
    if isinstance(value, list):
        value = ", ".join(str(v.get("name") if isinstance(v, dict) else v) for v in value[:5])
    return " ".join(str(value or "").split())[:200]


def scene_language(topic: dict, creator: dict | None, brief: dict) -> str:
    return (brief.get("language") or (creator or {}).get("language")
            or topic.get("language") or "en")


def scene_brief_block(topic: dict, candidate: dict, creator: dict | None,
                      brief: dict, openings: list[str]) -> str:
    """Voice, idea artifact, packaging promise and openings to avoid, in a few
    labelled lines appended to the shared context."""
    lines = []
    provenance = brief.get("provenance") or {}
    for key, label in (("narration_style", "Narration style"),
                       ("humor_style", "Humor style"), ("personality", "Personality"),
                       ("storytelling", "Storytelling"), ("boundaries", "Never"),
                       ("dislikes", "Avoid")):
        value = _brief_value(brief, key)
        if value:
            hint = " (inferred, a hint)" if provenance.get(key) == "inferred" else ""
            lines.append(f"{label}{hint}: {value}")
    art = _artifact(candidate)
    for key, label in (("premise_sentence", "Premise"), ("reason_to_watch", "Why watch"),
                       ("humor_mechanism", "Humor mechanism"), ("twist", "Twist"),
                       ("visual_direction", "Visual direction"),
                       ("viewer_payoff", "Viewer payoff")):
        if art.get(key):
            lines.append(f"{label}: {art[key]}")
    packaging = art.get("packaging")
    thumb = thumbnail_text(packaging)
    lines.append(f"Selected title: {candidate.get('title') or ''}"
                 + (f" | thumbnail: {thumb[:200]}" if thumb else "")
                 + " — the first scene must deliver exactly this promise.")
    lines.append(script_scenes.language_instruction(scene_language(topic, creator, brief)))
    if openings:
        lines.append("Recent openings on this channel (open differently): "
                     + " | ".join(o[:90] for o in openings[:5]))
    return "\n" + "\n".join(lines)


def scene_lines_request(topic: dict, candidate: dict, outline: dict,
                        scenes: list[dict], chunk: list[int], counts: dict[int, int],
                        facts: list[dict], language: str, voice: str = "") -> tuple[str, str]:
    """(system, prompt) for the spoken lines of ``chunk`` (scene indexes)."""
    plan = [{"n": s["n"], "purpose": s["purpose"], "point": s.get("point"),
             "show": s.get("show"),
             **({"humor": s["humor_cue"]} if s.get("humor_cue") else {}),
             **({"RESULT_PENDING": True} if s.get("depends_on_real_result") else {})}
            for s in scenes]
    cited = {str(f) for i in chunk for f in (scenes[i].get("fact_ids") or [])}
    chunk_facts = [f for f in facts if f.get("id") in cited]
    previous = ""
    if chunk[0] > 0:
        previous = " / ".join((scenes[chunk[0] - 1].get("say") or [])[-2:])
    asks = []
    for i in chunk:
        scene = scenes[i]
        ask = f"scene {scene['n']}: exactly {counts[i]} lines"
        if i == 0:
            ask += f", the first line is the hook word for word"
        if scene.get("depends_on_real_result"):
            ask += ", RESULT PENDING: stop right before the reveal"
        asks.append(ask)
    prompt = (
        f"Title: {candidate.get('title')}\n"
        f"Audience: {outline.get('audience') or candidate.get('audience')}\n"
        + script_scenes.language_instruction(language) + "\n"
        + (voice + "\n" if voice else "")
        + f"Hook (first line of scene 1): {outline.get('hook')}\n"
        f"Payoff the video ends on: {outline.get('payoff') or candidate.get('promise') or ''}\n"
        + (UNRUN_TEST_RULE + "\n" if unrun_test(candidate) else "")
        + ("Validated facts for these scenes:\n"
           + "\n".join(f"{f['id']}: {f['text']}" for f in chunk_facts) + "\n"
           if chunk_facts else "No validated facts for these scenes: state no specific facts.\n")
        + f"\nScene plan: {json.dumps(plan, ensure_ascii=False)}\n"
        + (f"The previous scene ended: “…{previous}”\n" if previous else "")
        + "\nWRITE NOW the `say` lines for " + "; ".join(asks)
        + ". Return them as `scenes` with their `n`."
    )
    return SCENE_LINES_SYSTEM, prompt


def _voice_line(brief: dict) -> str:
    parts = [_brief_value(brief, k) for k in ("narration_style", "humor_style")]
    parts = [p for p in parts if p]
    return ("Creator voice: " + " | ".join(parts)) if parts else ""


def _write_scene_lines(user: dict, topic: dict, candidate: dict, outline: dict,
                       scenes: list[dict], chunk: list[int], counts: dict[int, int],
                       facts: list[dict], language: str, voice: str) -> bool:
    """One call: the spoken lines of ``chunk``. In place; a retry only ever
    replaces a scene with a longer one."""
    system, prompt = scene_lines_request(topic, candidate, outline, scenes, chunk,
                                         counts, facts, language, voice)
    result, fallback = run_ai(
        user, "research", "video_script_part", system, prompt,
        SCENE_LINES_SCHEMA, model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        raise_if_deadline_spent("video_script_part")
        return False
    written = [w for w in result.get("scenes") or [] if isinstance(w, dict)]
    by_n = {}
    for w in written:
        try:
            by_n[int(w.get("n"))] = w
        except (TypeError, ValueError):
            continue
    for position, index in enumerate(chunk):
        reply = by_n.get(scenes[index]["n"])
        if reply is None and position < len(written) and not by_n:
            reply = written[position]
        if reply is None:
            continue
        lines = script_scenes.to_lines(reply.get("say") or [], language)
        if script_scenes.spoken_words([{"say": lines}]) > script_scenes.spoken_words(
                [scenes[index]]):
            scenes[index]["say"] = lines
    return True


def _scene_short(scene: dict) -> bool:
    lines = scene.get("say") or []
    need = 2 if scene.get("depends_on_real_result") else script_scenes.MIN_SCENE_LINES
    return len(lines) < need


def scene_package(body: dict, candidate: dict, scenes: list[dict]) -> dict:
    """The deterministic package, sharpened by what the scenes direct, and
    the selected packaging (contract #4) used as given instead of guessed."""
    package = deterministic_package(body, candidate)
    package["shot_list"] = [
        f"{s['n']}. {script_scenes.stage_label(s['purpose'])}: {s.get('show') or s.get('point')}"
        + (f" ({s['camera']})" if s.get("camera") else "")
        for s in scenes if (s.get("show") or s.get("point"))
    ]
    broll = [b for s in scenes for b in s.get("broll") or []]
    if broll:
        package["broll_requirements"] = list(dict.fromkeys(broll))[:10]
    actions = [f"Scene {s['n']}: {s['action']}" for s in scenes if s.get("action")]
    if actions:
        package["demo_requirements"] = list(dict.fromkeys(
            (package.get("demo_requirements") or []) + actions))[:8]
    pending = [s for s in scenes if s.get("depends_on_real_result")]
    if pending:
        package["recording_prep"] = [
            "Run the test before recording scenes "
            + ", ".join(str(s["n"]) for s in pending)
            + ": they wait for your real result, not a scripted one"
        ] + list(package.get("recording_prep") or [])
    art = _artifact(candidate)
    if art.get("packaging_all"):
        titles = [str(p.get("title") or "").strip() for p in art["packaging_all"]]
        titles = [t for t in dict.fromkeys(titles) if len(t) >= 10]
        thumb = thumbnail_text(art.get("packaging"))
        filled = []
        if len(titles) >= 2:
            package["alternative_titles"] = titles[:3]
            filled.append("alternative_titles")
        if len(thumb) >= 10:
            package["thumbnail_concept"] = thumb[:240]
            filled.append("thumbnail_concept")
        package["package_pending"] = [k for k in package.get("package_pending") or []
                                      if k not in filled]
        package["package_missing"] = [k for k in package.get("package_missing") or []
                                      if k not in filled]
        package["packaging_source"] = "idea_artifact"
    for key in ("shot_list", "broll_requirements", "recording_prep"):
        if package.get(key) and key in (package.get("package_missing") or []):
            package["package_missing"].remove(key)
    return package


def scene_completeness(scenes: list[dict]) -> tuple[bool, str | None]:
    if len(scenes) < SCRIPT_MIN_BEATS:
        return False, f"only {len(scenes)} scene(s); a script needs {SCRIPT_MIN_BEATS}"
    words_now = script_scenes.spoken_words(scenes)
    credit = script_scenes.result_credit(scenes)
    if words_now + credit < SCRIPT_MIN_WORDS:
        return False, (f"the script has {words_now} spoken words"
                       + (f" (+{credit} reserved for real results)" if credit else "")
                       + f"; a long-form script needs at least {SCRIPT_MIN_WORDS}")
    silent = [s["n"] for s in scenes if not s.get("say") and not s.get("result_placeholder")]
    if silent:
        return False, f"scene(s) {silent} have nothing to say"
    return True, None


def _generate_scene_script(user: dict, topic: dict, candidate: dict, outline: dict,
                           plan: dict | None, creator: dict | None, brief: dict,
                           openings: list[str], progress: dict, resume: dict,
                           calls: int, defer_package: bool | None
                           ) -> tuple[dict | None, str | None]:
    """The scene path of ``generate_full_script`` after the plan call."""
    outcome_ok = not unrun_test(candidate)
    language = scene_language(topic, creator, brief)
    scenes = script_scenes.normalise_plan(outline.get("scenes") or [],
                                          outcome_supported=outcome_ok)
    if len(scenes) < SCRIPT_MIN_BEATS:
        return None, f"the scene plan has only {len(scenes)} scene(s)"
    scenes = scenes[:8]
    for i, done in enumerate(resume.get("beats") or []):
        if i < len(scenes) and isinstance(done, dict) and done.get("say") \
                and not _scene_short(done):
            scenes[i]["say"] = list(done["say"])
    progress["beats"] = scenes
    facts = [{"id": f"f{i + 1}", "text": fact.get("text")}
             for i, fact in enumerate((plan or {}).get("facts") or [])]
    voice = _voice_line(brief)
    counts = {i: script_scenes.lines_for(s) for i, s in enumerate(scenes)}
    chunks = [list(range(i, min(i + SCENES_PER_CALL, len(scenes))))
              for i in range(0, len(scenes), SCENES_PER_CALL)]
    for chunk in chunks:
        todo = [i for i in chunk if _scene_short(scenes[i])]
        if todo:
            _write_scene_lines(user, topic, candidate, outline, scenes, todo, counts,
                               facts, language, voice)
            calls += 1
    fixes: list[dict] = []

    def polish() -> None:
        seen: set[str] = set()
        for scene in scenes:
            _, found = script_scenes.polish_scene(
                scene, language=language, outcome_supported=outcome_ok,
                topic_name=topic.get("name") or "", seen=seen)
            fixes.extend(found)

    polish()
    extra = 0
    repaired: list[int] = []
    broken = [i for i, s in enumerate(scenes) if _scene_short(s)]
    for start in range(0, len(broken), SCENES_PER_CALL):
        if extra >= MAX_EXTRA_NARRATION_CALLS:
            break
        part = broken[start:start + SCENES_PER_CALL]
        extra += 1
        calls += 1
        if _write_scene_lines(user, topic, candidate, outline, scenes, part, counts,
                              facts, language, voice):
            repaired += part
    polish()
    topped_up = False
    ok, _reason = scene_completeness(scenes)
    if not ok and extra < MAX_EXTRA_NARRATION_CALLS:
        shortest = min(chunks, key=lambda c: script_scenes.spoken_words(
            [scenes[i] for i in c]))
        more = {i: min(script_scenes.MAX_SCENE_LINES + 4, counts[i] + 4) for i in counts}
        extra += 1
        calls += 1
        topped_up = _write_scene_lines(user, topic, candidate, outline, scenes, shortest,
                                       more, facts, language, voice)
        polish()
    progress["calls"] = progress.get("calls", 0) + calls
    hook = " ".join(str(outline.get("hook") or "").split())
    hook_repair = None
    if not hook:
        hook = " ".join(str(candidate.get("hook") or "").split())
        hook_repair = "concept_hook" if hook else None
    if not hook:
        hook = next((s["say"][0] for s in scenes if s.get("say")), "")
        hook_repair = "first_sentence" if hook else None
    if hook and scenes and script_scenes._norm(hook) not in {
            script_scenes._norm(x) for x in scenes[0].get("say") or []}:
        scenes[0]["say"] = script_scenes.to_lines(hook, language) + list(scenes[0].get("say") or [])
    ok, reason = scene_completeness(scenes)
    if not ok:
        return None, reason
    narrative = script_scenes.narrative_from_scenes(scenes)
    body = {**outline, "hook": hook, "narrative": narrative}
    package = scene_package(body, candidate, scenes)
    repaired_sections = []
    if hook_repair:
        repaired_sections.append(f"hook:{hook_repair}")
    if resume.get("outline"):
        repaired_sections.append("resumed")
    seconds = sum(int(s["duration_s"]) for s in scenes)
    script = {
        "title": candidate.get("title") or "",
        "why_now": outline.get("why_now") or candidate.get("why_now") or "",
        "audience": outline.get("audience") or candidate.get("audience") or "",
        "angle": outline.get("angle") or candidate.get("angle") or "",
        "hook": hook,
        "narrative": narrative,
        "structure": script_scenes.structure_from_scenes(scenes),
        "scenes": [script_scenes.public_scene(s) for s in scenes],
        "scenes_version": script_scenes.SCENES_VERSION,
        "language": language,
        "honesty_fixes": fixes,
        "payoff": outline.get("payoff") or candidate.get("promise") or "",
        "estimated_minutes": max(1, round(seconds / 60)),
        "used_fact_ids": [str(f) for f in outline.get("used_fact_ids") or []],
        **package,
        "word_count": script_scenes.spoken_words(scenes),
        "topped_up": bool(topped_up),
        "repaired_beats": [narrative[i]["beat"] for i in sorted(set(repaired))],
        "repaired_sections": repaired_sections,
        "model_calls": progress["calls"],
        "persona_brief_version": brief.get("version") if brief else None,
    }
    art = _artifact(candidate)
    script["quality"] = script_scenes.quality(
        script, recent_openings=openings, language=language,
        title=candidate.get("title") or "", thumbnail=thumbnail_text(art.get("packaging")))
    if defer_package is None:
        defer_package = _package_deferred.get()
    if not defer_package and script.get("package_pending"):
        fields, package_error = fill_package(user, topic, candidate, script)
        if fields:
            script.update(package_patch(script, fields))
        else:
            script["package_error"] = package_error
    script["plan_bound"] = bool(plan and plan.get("facts"))
    try:
        jsonschema.validate(script, SCRIPT_SCHEMA)
    except jsonschema.ValidationError as exc:
        return None, f"the script does not match the contract: {exc.message[:200]}"
    return script, None


def generate_full_script(user: dict, topic: dict, candidate: dict,
                         records: list[dict], creator: dict | None = None,
                         plan: dict | None = None,
                         instructions: list[str] | None = None,
                         defer_package: bool | None = None,
                         progress: dict | None = None,
                         resume: dict | None = None) -> tuple[dict | None, str | None]:
    """Return (script, error). A complete long-form script, or a real reason.

    Bounded calls: one outline, the narration three beats at a time (two calls
    for six beats), then at most ``MAX_EXTRA_NARRATION_CALLS`` more: a part
    whose call failed, or a beat that came back missing or short, is written
    again on its own (never the whole script), and a script still below the
    completeness bar is topped up once. The production package is assembled
    from the script with no model call; its judgement fields are filled by ONE
    small call, here or (``defer_package=True``) by the caller after the
    script is saved, and are listed in ``package_pending`` until then.

    ``progress`` (a dict the caller owns) receives the outline and the
    narrated beats as each call lands, so a run that runs out of time
    mid-script hands what is done to a continuation; ``resume`` is such a
    progress dict: its outline is reused and only beats without full
    narration are written (targeted repair, nothing successful is redone).
    A missing hook is repaired from the concept or the first spoken sentence
    instead of failing the script.
    """
    if not records:
        return None, "no evidence to write from"
    if progress is None:
        progress = _progress_sink.get()
    progress = progress if progress is not None else {}
    resume = resume or {}
    slim = {k: candidate.get(k) for k in (
        "title", "angle", "audience", "why_now", "hook", "promise", "platform")}
    slim["concept"] = candidate.get("concept") or {}
    if compact_narration():
        context = compact_prompt(topic, slim, creator, plan, instructions)
    else:
        context = build_prompt(topic, slim, records, creator, plan, instructions)
    calls = 0
    use_scenes = scenes_enabled()
    channel_id = topic.get("channel_id") or candidate.get("channel_id")
    brief = persona_brief(channel_id) if use_scenes else {}
    openings = recent_openings(channel_id) if use_scenes else []
    if use_scenes:
        context += scene_brief_block(topic, candidate, creator, brief, openings)
    outline = resume.get("outline") if isinstance(resume.get("outline"), dict) else None
    if outline and (len(outline.get("beats") or []) >= SCRIPT_MIN_BEATS
                    or len(outline.get("scenes") or []) >= SCRIPT_MIN_BEATS):
        progress["resumed_outline"] = True
    else:
        outline, fallback = run_ai(
            user, "research", "video_script", SYSTEM,
            context + (OUTLINE_INSTRUCTION if use_scenes else LEGACY_OUTLINE_INSTRUCTION),
            SCENE_OUTLINE_SCHEMA if use_scenes else OUTLINE_SCHEMA,
            model=settings.script_model or None, durable=True,
        )
        calls += 1
        if fallback or not outline:
            raise_if_deadline_spent("video_script")
            return None, "the model returned no valid script outline"
    progress["outline"] = outline
    if outline.get("scenes") and not outline.get("beats"):
        return _generate_scene_script(user, topic, candidate, outline, plan, creator,
                                      brief, openings, progress, resume, calls,
                                      defer_package)
    shared = context if settings.script_shared_prefix else None
    beats = [dict(b) for b in (outline.get("beats") or [])[:OUTLINE_BEATS]]
    if len(beats) < SCRIPT_MIN_BEATS:
        return None, f"the outline has only {len(beats)} beat(s)"
    # Beats a previous attempt already narrated are kept as they are.
    for i, done in enumerate(resume.get("beats") or []):
        if i < len(beats) and isinstance(done, dict) and _beat_words(done) >= MIN_BEAT_WORDS:
            beats[i]["narration"] = done.get("narration")
    progress["beats"] = beats
    facts = [
        {"id": f"f{i + 1}", "text": fact.get("text")}
        for i, fact in enumerate((plan or {}).get("facts") or [])
    ]
    per_beat = max(8, -(-TARGET_SENTENCES // len(beats)))
    chunks = [list(range(i, min(i + BEATS_PER_CALL, len(beats))))
              for i in range(0, len(beats), BEATS_PER_CALL)]
    for chunk in chunks:
        todo = [i for i in chunk if _beat_words(beats[i]) < MIN_BEAT_WORDS]
        if not todo:
            continue
        # A failed part is not the end of the script: it is repaired below.
        _narrate(user, topic, candidate, outline, beats, todo, per_beat,
                 facts, creator, shared)
        calls += 1
    extra = 0
    repaired: list[int] = []
    # Repair only what is broken: the beats with no (or almost no) narration,
    # up to three per call, in script order.
    broken = [i for i, b in enumerate(beats) if _beat_words(b) < MIN_BEAT_WORDS]
    for start in range(0, len(broken), BEATS_PER_CALL):
        if extra >= MAX_EXTRA_NARRATION_CALLS:
            break
        part = broken[start:start + BEATS_PER_CALL]
        extra += 1
        calls += 1
        if _narrate(user, topic, candidate, outline, beats, part, per_beat,
                    facts, creator, shared):
            repaired += part
    hook, hook_repair = repair_hook(outline, candidate, beats)
    body = {**outline, "hook": hook, "narrative": beats}
    topped_up = False
    # A top-up only when the script is below the completeness bar: a script
    # of 520-600 words is complete and recordable, and the extra ~30 s call
    # used to run for every one of them.
    if word_count(body) < SCRIPT_MIN_WORDS and extra < MAX_EXTRA_NARRATION_CALLS:
        shortest = min(chunks, key=lambda c: sum(_beat_words(beats[i]) for i in c))
        extra += 1
        calls += 1
        topped_up = _narrate(user, topic, candidate, outline, beats, shortest,
                             per_beat + 4, facts, creator, shared)
    progress["calls"] = progress.get("calls", 0) + calls
    missing = [b.get("beat") for b in beats if not (b.get("narration") or "").strip()]
    if missing:
        return None, ("no narration was written for: "
                      f"{', '.join(map(str, missing))} (after {extra} repair call(s))")
    ok, reason = completeness(body)
    if not ok:
        return None, reason
    package = deterministic_package(body, candidate)
    repaired_sections = []
    if hook_repair:
        repaired_sections.append(f"hook:{hook_repair}")
    if resume.get("outline"):
        repaired_sections.append("resumed")
    script = {
        "title": candidate.get("title") or "",
        "why_now": outline.get("why_now") or candidate.get("why_now") or "",
        "audience": outline.get("audience") or candidate.get("audience") or "",
        "angle": outline.get("angle") or candidate.get("angle") or "",
        "hook": hook,
        "narrative": [
            {"beat": b.get("beat"), "narration": b.get("narration"),
             "visual": b.get("visual") or "",
             "duration_seconds": b.get("duration_seconds") or 30}
            for b in beats
        ],
        # The narrative structure at a glance: what each beat establishes and
        # the validated facts it rests on (claim review tries those first).
        "structure": [{"beat": b.get("beat"), "point": b.get("point"),
                       "fact_ids": [str(f) for f in b.get("fact_ids") or []]}
                      for b in beats],
        "payoff": outline.get("payoff") or candidate.get("promise") or "",
        "estimated_minutes": outline.get("estimated_minutes") or 6,
        "used_fact_ids": outline.get("used_fact_ids") or [],
        **package,
        "word_count": word_count(body),
        "topped_up": bool(topped_up),
        "repaired_beats": [beats[i].get("beat") for i in sorted(set(repaired))],
        "repaired_sections": repaired_sections,
        "model_calls": progress["calls"],
    }
    if defer_package is None:
        defer_package = _package_deferred.get()
    if not defer_package:
        fields, package_error = fill_package(user, topic, candidate, script)
        if fields:
            script.update(package_patch(script, fields))
        else:
            script["package_error"] = package_error
    script["plan_bound"] = bool(plan and plan.get("facts"))
    try:
        jsonschema.validate(script, SCRIPT_SCHEMA)
    except jsonschema.ValidationError as exc:
        return None, f"the script does not match the contract: {exc.message[:200]}"
    return script, None


def unsupported_claims(claims: list[dict] | None) -> list[dict]:
    return [
        c for c in (claims or [])
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
    ]
