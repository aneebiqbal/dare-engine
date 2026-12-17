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

# Scene-count bounds used by the stored-script schemas below. The full set of
# narration constants lives beside the generator; these two are needed early.
SHORT_MIN_BEATS = 3           # a 30-second idea does not need four scenes
MAX_SCRIPT_BEATS = 12         # a ten-minute script needs this many scenes

CLAIM_STATUSES = (
    "SUPPORTED",
    "PARTIALLY_SUPPORTED",
    "DISPUTED",
    "UNSUPPORTED",
    "CREATOR_VERIFICATION_REQUIRED",)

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
            "type": "array", "minItems": SHORT_MIN_BEATS, "maxItems": MAX_SCRIPT_BEATS,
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
    narrative = finish_narrative(raw.get("narrative") or [],
                                 face=_face_for(candidate, raw))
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
# A bracketed result block ("[RESULT: …]") is an invented outcome by
# construction: the creator has not run the experiment yet. A placeholder
# ("[RESULT: what the detector returned]") is not — it names what to fill in.
_RESULT_BLOCK = re.compile(r"\[RESULT:\s*([^\]]*)\]", re.I)
_RESULT_OUTCOME = re.compile(
    r"\b(succes\w*|fail\w*|work(?:ed|es)?|showed?|proven?|proved|demonstrat\w*|"
    r"result(?:ed)?|complete[dn]?|matched?|identical|passed|beat|moderniz\w*)\b",
    re.I,
)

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
            "type": "array", "minItems": SHORT_MIN_BEATS, "maxItems": MAX_SCRIPT_BEATS,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "beat": {"type": "string"},
                    "narration": {"type": "string"},
                    "visual": {"type": "string"},
                    "duration_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                    "role": {"type": "string", "enum": [
                        "curiosity", "setup", "discovery", "escalation",
                        "humor", "twist", "payoff",
                    ]},
                    "purpose": {"type": "string"},
                    "show": {"type": "string"},
                    "action": {"type": "string"},
                    "camera": {"type": "string"},
                    "broll": {"type": "string"},
                    "editing": {"type": "string"},
                    "sound": {"type": "string"},
                    "transition": {"type": "string"},
                    "on_screen": {"type": "string"},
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
    "You write spoken narration a real person can read aloud on camera — "
    "specific, conversational, and entertaining. Not a blog post. Not a press "
    "release. Not an AI assistant.\n"
    "Voice: short sentences mixed with longer ones; concrete observations; "
    "natural reactions; curiosity that escalates; a payoff the viewer can see. "
    "Open with an immediate hook in the first seconds. Every spoken line earns "
    "its place.\n"
    "Never sound like generated marketing copy. Do not write phrases such as "
    "'in today's rapidly evolving landscape', 'let's dive into', 'game-changer', "
    "'revolutionary', 'unlock the power', 'imagine a world', 'this isn't just "
    "about X, it's about Y', 'in conclusion', or forced inspirational endings. "
    "Avoid stacked rhetorical questions and generic three-item lists.\n"
    "Narration is only what the creator says. Camera directions, b-roll, "
    "editing notes, evidence summaries and model terminology stay out of "
    "spoken lines — put those in the visual / shot fields only.\n"
    "Factual statements may ONLY come from the supplied validated facts; list "
    "every id you used in used_fact_ids. Never invent a personal experience, "
    "statistic, date, quote or source. General framing without specific facts "
    "is allowed. For an unrun experiment, speak in future tense about what "
    "you will try and what to watch for — never invent observed results. "
    "Return JSON only."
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
            if cited_ids and all(_is_snippet(by_id[c]) for c in cited_ids):
                entry["status"] = "PARTIALLY_SUPPORTED"
                entry["reason"] = ("only a search snippet supports this; "
                                   "the page itself was not read")
            else:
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


SNIPPET_PROVIDERS = frozenset({"searxng", "brave", "exa", "tavily"})


def _is_snippet(record: dict) -> bool:
    """A search-result summary whose page body was never read.

    Only a page that was actually fetched (``has_content``/``passage``) can
    carry a factual claim; a 200-character snippet is a lead, not the source's
    statement. Unknown providers degrade to snippet (the honest default).
    """
    return (record.get("provider") in SNIPPET_PROVIDERS
            and not (record.get("has_content") or record.get("passage")))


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
            # Carried so claim validation can tell a read page from a snippet.
            "method": record.get("method"),
            "snippet_only": _is_snippet(record),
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


def _recording_block(creator: dict | None) -> str:
    """The creator's practical recording constraints, when they have stated any."""
    if not creator:
        return ""
    try:
        from . import creator_execution

        if not creator_execution._recording_block(creator):
            return ""
        return "\n" + creator_execution.prefs_prompt_block(
            creator_execution.normalize_prefs(creator)) + "\n"
    except Exception:  # noqa: BLE001 - preferences never break a script call
        return ""


def build_prompt(topic: dict, candidate: dict, records: list[dict],
                 creator: dict | None = None, plan: dict | None = None,
                 instructions: list[str] | None = None) -> str:
    context = ""
    if creator:
        def _join(key: str) -> str:
            value = creator.get(key) or []
            if isinstance(value, str):
                value = [value]
            return ", ".join(str(v) for v in value if str(v).strip()) or "unspecified"

        prefs = []
        for label, key in (
            ("Humor", "humor"), ("Humor", "humor_style"),
            ("Storytelling", "storytelling_style"),
            ("Technical depth", "technical_depth"),
            ("Energy", "energy"), ("Opening style", "opening_style"),
            ("Video length", "preferred_duration"),
        ):
            raw = creator.get(key)
            if raw:
                prefs.append(f"{label}: {raw if isinstance(raw, str) else _join(key)}")
        # Dedupe labels while keeping order.
        seen_labels: set[str] = set()
        pref_lines = []
        for line in prefs:
            label = line.split(":", 1)[0]
            if label in seen_labels:
                continue
            seen_labels.add(label)
            pref_lines.append(line)
        context = (
            f"Creator expertise: {_join('expertise')}\n"
            f"Creator interests: {_join('interests')}\n"
            f"Audience: {creator.get('audience') or 'unspecified'}\n"
            f"Language: {creator.get('language') or topic.get('language') or 'en'}\n"
            f"Available production resources: "
            f"{json.dumps(creator.get('production_resources') or {}, ensure_ascii=False)}\n"
            f"Topics to avoid: {_join('avoid_topics') if creator.get('avoid_topics') else 'none'}\n"
            + (("Creative preferences:\n" + "\n".join(f"- {p}" for p in pref_lines) + "\n")
               if pref_lines else "")
            + (f"Rejected creative mechanisms: {_join('rejected_mechanisms')}\n"
               if creator.get("rejected_mechanisms") else "")
            + _recording_block(creator)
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
    "winner, or 'I did X' / 'I built X' as if it already happened. Mark any "
    "line that depends on the recorded result as [RESULT: …] so the creator "
    "can drop the real outcome in after filming.")
_OUTCOME_OK_STATUSES = ("CREATOR_SUPPLIED_EXPERIENCE", "VERIFIED_COMPLETED_EXPERIMENT",
                        "OBSERVED_EXTERNAL_RESULT")


def unrun_test(candidate: dict) -> bool:
    concept = candidate.get("concept") or {}
    return (concept.get("experiment_status") or "PROPOSED_EXPERIMENT") not in _OUTCOME_OK_STATUSES


_FIRST_PAST = re.compile(
    r"\b(I|We)\s+(asked|tried|built|found|added|wrote|coded|ran|tested|"
    r"rebuilt|measured|timed|benchmarked|extracted|directed|caught|"
    r"discovered|created|made|used|forced|showed|fed|held|input|typed|"
    r"gave|sent|took|put|set|recorded|filmed|captured|uploaded|downloaded|"
    r"installed|trained|prompted|deleted|erased|swapped|replaced|"
    r"brought|clicked|bought|ordered|\w{2,}ed)\b",
    re.I,
)
_FIRST_PAST_FUTURE = {
    "asked": "will ask", "tried": "will try", "built": "will build",
    "found": "will look for", "added": "will add", "wrote": "will write",
    "coded": "will code", "ran": "will run", "tested": "will test",
    "rebuilt": "will rebuild", "measured": "will measure",
    "timed": "will time", "benchmarked": "will benchmark",
    "extracted": "will extract", "directed": "will direct",
    "caught": "will catch", "discovered": "will look for",
    "created": "will create", "made": "will make", "used": "will use",
    "forced": "will force", "showed": "will show", "fed": "will feed",
    "held": "will hold", "input": "will input", "typed": "will type",
    "gave": "will give", "sent": "will send", "took": "will take",
    "put": "will put", "set": "will set", "recorded": "will record",
    "filmed": "will film", "captured": "will capture",
    "uploaded": "will upload", "downloaded": "will download",
    "installed": "will install", "trained": "will train",
    "prompted": "will prompt", "deleted": "will delete",
    "erased": "will erase", "swapped": "will swap",
    "replaced": "will replace", "brought": "will bring",
    "clicked": "will click", "bought": "will buy", "ordered": "will order",
}


# Infinitives whose past tense is formed with a bare "d" (time -> timed,
# measure -> measured). Used to restore the silent "e" when repairing.
_SILENT_E_INFINITIVES = frozenset({
    "time", "measure", "use", "move", "place", "change", "force", "reduce",
    "produce", "decide", "divide", "provide", "include", "suppose", "cause",
    "pause", "release", "increase", "decrease", "close", "lose", "choose",
    "freeze", "breathe", "seethe", "wreathe", "sheathe", "smile", "dance",
    "raise", "praise", "gaze", "blaze", "sneeze", "size", "prize", "live",
    "love", "prove", "come", "become", "drive", "ride", "rise",
})


def _ed_infinitive(word: str) -> str:
    """Best-effort base form of a regular past-tense verb."""
    w = word.lower()
    if w.endswith("ied"):
        return w[:-3] + "y"
    if not w.endswith("ed") or len(w) <= 3:
        return w
    base = w[:-2]
    if len(base) >= 2 and base[-1] == base[-2] and base[-1] not in "aeiou":
        base = base[:-1]  # "stopped" -> "stop"
    if base + "e" in _SILENT_E_INFINITIVES:
        return base + "e"
    return base


def future_tense_unrun_text(text: str) -> str:
    """Rewrite first-hand past as planned action for an unrun experiment."""
    from . import claims

    def repl(match: re.Match) -> str:
        who = match.group(1)
        verb = match.group(2)
        fut = _FIRST_PAST_FUTURE.get(verb.lower())
        if fut:
            return f"{who} {fut}"
        if verb.lower().endswith("ed") and verb.lower() not in claims._PRESENT_TENSE_ED:
            return f"{who} will {_ed_infinitive(verb)}"
        return match.group(0)

    return _FIRST_PAST.sub(repl, text or "")


def deframe_unrun_result(text: str) -> str:
    """Turn a stated result of the video's own test into a plan.

    The local model writes "The experiment shows an old phone still works well"
    and "This project proves you can build privacy affordably" for a
    PROPOSED_EXPERIMENT. The claim classifier flags both. A deterministic
    rewrite keeps the subject and the complement and replaces only the result
    verb, so the sentence becomes something the creator will do or observe.
    """
    from . import claims

    subject = re.compile(
        r"\b(?:the|this|our|my)\s+(?:experiment|test|project|comparison|result|"
        r"side[- ]by[- ]side|attempt|build|prototype|version|tool|method|setup|"
        r"approach|example|video|workflow)\b", re.I)
    result_verb = re.compile(
        r"\b(?:shows?|showed|proves?|proved|demonstrates?|demonstrated|"
        r"confirms?|confirmed|produces?|produced|delivers?|delivered|"
        r"outperforms?|outperformed|beats?|beat|wins?|won|fails?|failed|"
        r"succeeds?|succeeded|works?|worked|functions?|functioned)\b", re.I)
    changed = False
    out_lines: list[str] = []
    for line in (text or "").splitlines():
        out: list[str] = []
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            stripped = sentence.strip()
            if not stripped:
                continue
            if subject.search(stripped) and result_verb.search(stripped):
                sentence = result_verb.sub("will test whether", sentence, count=1)
                changed = True
            out.append(sentence)
        out_lines.append(" ".join(out))
    return "\n".join(out_lines) if changed else text


_REPEATED_WORD = re.compile(
    r"\b(will|whether|the|a|an|is|are|was|were|that|it|to|of|and|in|on|for|"
    r"with|as|at|by|be|this|you|we|i|he|she|they|not|so|do|does|did|has|have|"
    r"had|can|could|would|should|may|might|must)\b(\s+\1\b)+", re.I)


def dedupe_words(text: str) -> str:
    """Collapse a model's stutter ("will will", "whether whether").

    Measured 2026-12-18 on two real scripts: the model repeated the same word
    across a line break. It is a wording defect, not a meaning change, so it is
    repaired deterministically before the completeness gate.
    """
    return _REPEATED_WORD.sub(r"\1", text or "")


def repair_unrun_narration(script: dict | None) -> dict:
    """Deterministic honesty repair before the completeness gate rejects.

    Models still slip into \"I built…\" on PROPOSED_EXPERIMENT concepts. Convert
    first-hand past to future tense so a complete script can ship without
    inventing the experiment's result. Always rewrite matching verbs for an
    unrun experiment — do not wait for the classifier to fire first.
    """
    body = dict(script or {})
    status = body.get("experiment_status") or "PROPOSED_EXPERIMENT"
    if status in _OUTCOME_OK_STATUSES:
        return body
    # A bracketed "[RESULT: …]" block states the experiment's outcome by
    # construction. It is replaced with the conditional the video will answer,
    # never deleted (an empty beat would fail the completeness gate).
    def _deframe_block(text: str) -> str:
        return _RESULT_BLOCK.sub(
            lambda m: (
                f"we will see whether {m.group(1).strip().lower()} — that is what this test is for"
                if _RESULT_OUTCOME.search(m.group(1)) else m.group(0)
            ),
            text or "",
        )
    raw_hook = str(body.get("hook") or "")
    hook = dedupe_words(raw_hook)
    framed_hook = _deframe_block(hook)
    changed = hook != raw_hook or framed_hook != hook
    new_hook = future_tense_unrun_text(framed_hook)
    if new_hook == framed_hook:
        new_hook = deframe_unrun_result(framed_hook)
    narrative = []
    changed = changed or new_hook != hook
    # The standalone `payoff` field is spoken narration too; a fabricated result
    # there is not caught by the hook/beat pass.
    raw_payoff = str(body.get("payoff") or "")
    payoff = dedupe_words(raw_payoff)
    changed = changed or payoff != raw_payoff
    framed_payoff = _deframe_block(payoff)
    new_payoff = future_tense_unrun_text(framed_payoff)
    if new_payoff == framed_payoff:
        new_payoff = deframe_unrun_result(framed_payoff)
    if new_payoff != payoff:
        changed = True
    for beat in body.get("narrative") or []:
        if not isinstance(beat, dict):
            narrative.append(beat)
            continue
        nxt = dict(beat)
        raw = str(nxt.get("narration") or "")
        deduped = dedupe_words(raw)
        changed = changed or deduped != raw
        narration = _deframe_block(deduped)
        if narration != deduped:
            changed = True
        fixed = future_tense_unrun_text(narration)
        if fixed == narration:
            fixed = deframe_unrun_result(narration)
        if fixed != narration:
            changed = True
        nxt["narration"] = fixed
        narrative.append(nxt)
    if not changed:
        return body
    body["hook"] = new_hook
    body["narrative"] = narrative
    if payoff.strip():
        body["payoff"] = new_payoff
    body["honesty_repaired"] = True
    return body


def condense_overlong_narration(script: dict | None, ceiling: int) -> dict:
    """Trim spoken words to the runtime's ceiling, whole lines, longest first.

    A model that writes 333 words for a 63-second script used to fail the
    completeness gate and the idea stayed ``failed``. The runtime is the
    creator's; filler that overruns it is trimmed, never padded. Whole lines
    are dropped, so the teleprompter's short lines survive (the earlier
    word-slice flattened a beat into one 132-word line and the gate rejected
    it).
    """
    body = dict(script or {})
    beats = [b for b in (body.get("narrative") or []) if isinstance(b, dict)]
    if not beats:
        return body

    def words(b: dict) -> int:
        return len(str(b.get("narration") or "").split())

    def total() -> int:
        return sum(words(b) for b in beats)

    if total() <= ceiling:
        return body
    per = max(MIN_BEAT_WORDS, ceiling // len(beats))
    for b in beats:
        if words(b) > per:
            lines = str(b.get("narration") or "").splitlines() or [""]
            kept: list[str] = []
            running = 0
            for line in lines:
                count = len(line.split())
                if kept and running + count > per:
                    break
                kept.append(line)
                running += count
            b["narration"] = "\n".join(kept)
    while total() > ceiling:
        longest = max(beats, key=words)
        lines = str(longest.get("narration") or "").splitlines()
        if len(lines) <= 1:
            # A single long line cannot be trimmed by dropping a whole line.
            # Split it at sentence boundaries and drop the longest sentence,
            # so one line of filler cannot fail the whole script. Words are
            # only removed; nothing is added.
            sentences = [s for s in re.split(r"(?<=[.!?])\s+", lines[0].strip()) if s]
            if len(sentences) <= 1:
                break
            index = max(range(len(sentences)),
                       key=lambda i: len(sentences[i].split()))
            sentences.pop(index)
            longest["narration"] = " ".join(sentences)
            continue
        index = max(range(len(lines)), key=lambda i: len(lines[i].split()))
        lines.pop(index)
        longest["narration"] = "\n".join(lines)
    body["condensed"] = True
    return body


def invented_unrun_narration(script: dict | None) -> str | None:
    """Why an unrun experiment's spoken words invent a finished result, or None.

    ``scripts.completeness`` used to ignore this and mark past-tense proposed
    experiments ``ready`` (measured 2026-12-06: "I built a blind detector…"
    shipped as a finished script). The claim classifier is the source of truth.
    """
    body = script or {}
    status = body.get("experiment_status") or "PROPOSED_EXPERIMENT"
    if status in _OUTCOME_OK_STATUSES:
        return None
    from . import claims

    # The payoff is spoken narration too; a fabricated result there is not
    # caught by the hook/beat scan (Mission 011's real script did exactly this).
    chunks = [str(body.get("hook") or ""), str(body.get("payoff") or "")]
    chunks.extend(str((b or {}).get("narration") or "")
                  for b in (body.get("narrative") or []) if isinstance(b, dict))
    for block in chunks:
        result_block = _RESULT_BLOCK.search(block or "")
        if result_block and _RESULT_OUTCOME.search(result_block.group(1)):
            return "a [RESULT: …] block states an outcome nobody has produced"
        for sentence in re.split(r"(?<=[.!?])\s+", block or ""):
            sentence = sentence.strip()
            if len(sentence) < 8:
                continue
            kind, why = claims.classify_sentence(sentence, outcome_supported=False)
            if kind == "invented_outcome":
                return why
            # Belt-and-braces: first-hand fabrication detector covers "I built…".
            flags = claims.detect_fabricated_outcomes(sentence, [])
            if flags:
                return flags[0].get("reason") or "invented first-hand result"
    return None


INVENTED_REPAIR_SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string", "minLength": 1},
        # The payoff is spoken narration too; a fabricated result there is not
        # caught by the hook/beat rewrite.
        "payoff": {"type": "string", "minLength": 1},
        "beats": {
            "type": "array", "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string", "minLength": 1},
                    "narration": {"type": "string", "minLength": 1},
                },
                "required": ["beat", "narration"],
            },
        },
    },
    "required": ["hook", "beats"],
}

INVENTED_REPAIR_SYSTEM = (
    "You rewrite spoken video narration so it never states the result of a test "
    "that has not been run. Describe what the creator will do and what the viewer "
    "will see, using future or conditional language. Keep every beat, keep the "
    "validated facts, and keep the length close to the original. Return JSON only."
)


def repair_invented_narration(user: dict, topic: dict, candidate: dict,
                              body: dict, creator: dict | None = None):
    """One bounded model pass over a body whose narration states an unrun result.

    The deterministic repair fixes first-person past ("I built"). The local model
    also writes third-person present ("The experiment shows…", "This project
    proves…"), which that pass cannot rewrite. One call rewrites the offending
    lines as planned/conditional; if the classifier still objects, the script
    fails honestly rather than shipping an invented result.
    """
    if not invented_unrun_narration(body):
        return body, False
    beats = [
        {"beat": b.get("beat"), "narration": b.get("narration")}
        for b in (body.get("narrative") or []) if isinstance(b, dict)
    ]
    prompt = (
        f"Title: {candidate.get('title')}\n"
        f"Language: {(creator or {}).get('language') or topic.get('language') or 'en'}\n"
        "Rewrite the hook and every beat so no result of the video's own test is "
        "stated as already found. Use 'I will', 'we will see whether', 'the test "
        "will show', or a conditional. Do not invent a result. Keep the same beat "
        "names and roughly the same number of spoken lines.\n\n"
        + json.dumps({"hook": body.get("hook"), "payoff": body.get("payoff"),
                      "beats": beats}, ensure_ascii=False)
    )
    schema = INVENTED_REPAIR_SCHEMA
    if str(body.get("payoff") or "").strip():
        schema = {**schema, "required": ["hook", "payoff", "beats"]}
    result, fallback = run_ai(
        user, "research", "video_script_repair", INVENTED_REPAIR_SYSTEM, prompt,
        schema, model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return body, False
    new_hook = str(result.get("hook") or "").strip() or str(body.get("hook") or "")
    new_payoff = str(result.get("payoff") or "").strip()
    written = [b for b in (result.get("beats") or []) if isinstance(b, dict)]
    by_name = {str(b.get("beat") or "").strip(): str(b.get("narration") or "").strip()
               for b in written}
    narrative = []
    for index, beat in enumerate(body.get("narrative") or []):
        if not isinstance(beat, dict):
            continue
        nxt = dict(beat)
        name = str(nxt.get("beat") or "").strip()
        text = by_name.get(name) or (
            str(written[index].get("narration") or "").strip()
            if index < len(written) else "")
        if text:
            # Shape here too: the repair returns raw model prose, and the
            # completeness gate reads the stored lines.
            nxt["narration"] = shape_spoken(text)
        narrative.append(nxt)
    fixed = {**body, "hook": new_hook, "narrative": narrative,
             "payoff": new_payoff or str(body.get("payoff") or ""),
             "honesty_repair_model": True}
    return fixed, True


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
        recording = _recording_block(creator).strip()
        if recording:
            lines.append(recording)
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

# A recordable script is several short spoken beats, not one essay.
SCRIPT_TARGET_WORDS = 180
SCRIPT_MIN_WORDS = 140        # floor only when a script declares no runtime
# Narration length follows the runtime the script's own scenes plan, at a
# natural spoken rate. There is no universal ceiling: a ten-minute script
# legitimately speaks four times the words of a two-minute one, and a 174-word
# body is not a ten-minute video. The floor scales with the plan; the ceiling
# stops a long plan being padded with filler.
NARRATION_WPM = 140           # spoken narration rate
MIN_SPOKEN_SECONDS = 20       # a recordable video is at least this long
NARRATION_FLOOR_RATIO = 0.8   # natural variation below the target
NARRATION_CEILING_RATIO = 1.3 # beyond this the runtime is being padded
SCRIPT_MIN_BEATS = 4
OUTLINE_BEATS = 6             # beats the outline is asked for by default
BEATS_PER_CALL = 3            # beats narrated in one call
LINES_PER_BEAT = 3            # spoken lines written for one beat by default
TOP_UP_EXTRA_LINES = 2        # one top-up may ask for a few more lines
MAX_LINE_WORDS = 22           # one spoken line, readable on a teleprompter
MAX_BEAT_LINES = 10           # one beat stays one screen
MAX_BEAT_WORDS = 140
_DURATION_RANGE = re.compile(
    r"(\d+)\s*(?:to|\-|–|until)\s*(\d+)\s*(minutes?|mins?|seconds?|secs?|s)\b", re.I)
_DURATION_ONE = re.compile(r"(\d+)\s*(minutes?|mins?|seconds?|secs?|s)\b", re.I)
SHORT_PLATFORMS = frozenset({
    "youtube_shorts", "youtube_short", "shorts", "tiktok", "instagram_reels",
    "reels", "short",
})
SCENE_ROLES = (
    "curiosity", "setup", "discovery", "escalation", "humor", "twist", "payoff",
)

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
            "type": "array", "minItems": SHORT_MIN_BEATS, "maxItems": MAX_SCRIPT_BEATS,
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

OUTLINE_INSTRUCTION = (
    "\n\nPLAN THE SCRIPT FIRST. Do not write the narration yet.\n"
    "- Use this order when the idea supports it, and skip a step the idea does "
    "not need: curiosity, setup, discovery, escalation, twist, payoff. Add a "
    "humor beat only when the idea has a real joke. Do not force every label "
    "onto a short idea.\n"
    "- For each beat give `beat` (a short name), `point` (one sentence: the "
    "single thing this beat establishes, using a validated fact where one "
    "applies), `fact_ids` (the validated facts it uses), `visual` (what the "
    "viewer sees, at most 12 words: a chart, a document, a screen or a worked "
    "example, never 'b-roll of money') and `duration_seconds`.\n"
    "- `hook` is the first sentence the creator says. `payoff` is what the "
    "viewer can now do or understand. Neither states a result the test has "
    "not produced.\n"
    "- `why_now` says why this is worth making for this audience. Claim recency "
    "only when a dated fact supports it.\n"
    "- Use only the validated facts; list every id you relied on in "
    "used_fact_ids.\n"
)


def narration_shape(seconds: float) -> tuple[int, int, int]:
    """(beats, spoken lines per beat, minimum beats) for a runtime.

    Longer runtimes need more scenes and more lines per scene; a 30-second
    idea stays a handful of beats. The word target is ``seconds`` at
    ``NARRATION_WPM``, so the shape and the completeness floor agree."""
    if seconds <= 60:
        return 3, 2, SHORT_MIN_BEATS
    if seconds <= 120:
        return 4, 3, SHORT_MIN_BEATS
    if seconds <= 240:
        return 6, 5, SCRIPT_MIN_BEATS
    if seconds <= 480:
        return 9, 7, SCRIPT_MIN_BEATS
    return MAX_SCRIPT_BEATS, 8, SCRIPT_MIN_BEATS


def target_seconds(creator: dict | None = None,
                   candidate: dict | None = None) -> float:
    """The runtime the channel's declared format asks for, in seconds.

    The persona's ``preferred_duration`` is the creator's own statement of
    intent ('6 to 10 minutes'); a short platform overrides it. The recording
    preference ``preferred_video_length`` (Mission 013) is the creator's
    practical statement and wins when present. Nothing is invented: an unstated
    duration falls back to a six-minute long-form plan."""
    platform = str((candidate or {}).get("platform") or "").lower()
    if platform in SHORT_PLATFORMS:
        return 45.0
    for key in ("preferred_duration", "format"):
        seconds = _parse_duration((creator or {}).get(key))
        if seconds > 0:
            return seconds
    try:
        from . import creator_execution

        # Only an explicitly stated recording preference changes the runtime;
        # an absent block keeps the long-form plan every existing caller expects.
        if creator_execution._recording_block(creator):
            seconds = creator_execution.target_runtime(
                creator_execution.normalize_prefs(creator))
            if seconds > 0:
                return seconds
    except Exception:  # noqa: BLE001 - the old path still works without prefs
        pass
    return 6 * 60.0


def _parse_duration(raw) -> float:
    text = " ".join(str(raw or "").split())
    if not text:
        return 0.0
    match = _DURATION_RANGE.search(text)
    if match:
        low, high = int(match.group(1)), int(match.group(2))
        unit = match.group(3).lower()
        return ((low + high) / 2) * (60 if unit.startswith("min") else 1)
    match = _DURATION_ONE.search(text)
    if match:
        unit = match.group(2).lower()
        return int(match.group(1)) * (60 if unit.startswith("min") else 1)
    return 0.0


def outline_instruction(seconds: float) -> str:
    """The runtime-specific plan instruction appended to the outline call."""
    beats, lines, _minimum = narration_shape(seconds)
    target = max(1, int(round(seconds * NARRATION_WPM / 60)))
    minutes = round(seconds / 60, 1)
    return (
        f"{OUTLINE_INSTRUCTION}"
        f"- Target runtime: {minutes} minutes ({int(seconds)} seconds). Speak "
        f"about {target} words across the whole script.\n"
        f"- Plan exactly {beats} beats and give each about {lines} spoken "
        "lines. Fill the runtime; do not pad it and do not leave it thin.\n"
    )

NARRATION_SCHEMA = {
    "type": "object",
    "properties": {
        "beats": {
            "type": "array", "minItems": 1, "maxItems": BEATS_PER_CALL + 1,
            "items": {
                "type": "object",
                "properties": {
                    # ``beat`` is advisory only: ``_narrate`` matches the reply to
                    # the requested chunk by position, so a small model echoing the
                    # beat's index ("3") instead of its name must not discard the
                    # whole part. Measured 2026-12-17 on qwen3:4b: every part failed
                    # with "schema mismatch: '3' is too short" and no script could
                    # be written at all.
                    "beat": {"type": "string"},
                    # One spoken sentence per item. Asked for a word count the
                    # model writes forty words and stops; asked for ten
                    # sentences it writes ten.
                    "sentences": {
                        # The local model writes one or two sentences more than
                        # asked; a cap of 8 rejected the whole part ("schema
                        # mismatch: … is too long") and no script could be
                        # written. ``shape_spoken`` still caps the stored beat.
                        # A single sentence is a valid short beat: requiring two
                        # rejected a real 4B reply (one line per beat) outright,
                        # and the MIN_BEAT_WORDS repair already handles a short
                        # beat better than discarding the part.
                        "type": "array", "minItems": 1, "maxItems": 12,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
                "required": ["sentences"],
            },
        },
    },
    "required": ["beats"],
}

NARRATION_SYSTEM = (
    "You write the words a creator says on camera to one person: specific, "
    "conversational, with natural sentence rhythm. For each beat write "
    "`sentences`: one spoken line per array item, 8 to 18 words, one idea, "
    "easy to read once and say. Sound curious and concrete — not a brochure. "
    "Do not write a paragraph. Do not put camera, b-roll, editing or sound "
    "notes in the lines. Skip AI filler ('let's dive in', 'game-changer', "
    "'in today's landscape', 'unlock the power', 'in conclusion'). Factual "
    "statements may ONLY come from the validated facts: never add a number, "
    "date, quote, named person or source that is not in them, and never invent "
    "a personal experience or a result. If the test has not been run, say what "
    "you will do, not what already happened. Do not greet the viewer again or "
    "repeat an earlier beat. Return JSON only."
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


def spoken_lines_of(text: str) -> list[str]:
    """Non-empty lines of a narration. A block with no line break is one line."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    return lines or ([str(text).strip()] if str(text or "").strip() else [])


def beat_length_problem(text: str) -> str | None:
    """Why this narration is not a short spoken beat, or None when it is."""
    lines = spoken_lines_of(text)
    for line in lines:
        count = len(line.split())
        if count > MAX_LINE_WORDS:
            return (f"a spoken line is {count} words; keep each line to "
                    f"{MAX_LINE_WORDS}")
    words = len(str(text or "").split())
    if words > MAX_BEAT_WORDS:
        return f"a beat is {words} words; keep each beat to {MAX_BEAT_WORDS}"
    return None


def narration_problem(script: dict | None) -> str | None:
    """The first beat a creator cannot read as short lines, or None."""
    for beat in (script or {}).get("narrative") or []:
        if not isinstance(beat, dict):
            continue
        problem = beat_length_problem(str(beat.get("narration") or ""))
        if problem:
            name = beat.get("beat") or "a beat"
            return f"{name}: {problem}"
    return None


def scene_roles(count: int) -> list[str]:
    """Progression for `count` scenes. Humor is used only when a beat is spare.

    The ends stay curiosity and payoff. The middle is setup, discovery and
    escalation. A twist sits before the payoff once there are five scenes.
    A humor beat is inserted only at seven or more, so a short idea is not
    forced to tell a joke.
    """
    count = max(0, int(count))
    if count == 0:
        return []
    if count == 1:
        return ["payoff"]
    if count == 2:
        return ["curiosity", "payoff"]
    if count == 3:
        return ["curiosity", "discovery", "payoff"]
    head = ["curiosity", "setup"]
    tail = ["twist", "payoff"] if count >= 5 else ["payoff"]
    if count >= 7:
        tail = ["humor", "twist", "payoff"]
    middle_n = count - len(head) - len(tail)
    cycle = ("discovery", "escalation")
    middle = [cycle[i % 2] for i in range(max(0, middle_n))]
    return head + middle + tail


_ROLE_NOTES = {
    "curiosity": {
        "action": "Ask the question to the lens and stop.",
        "camera": "Close-up. Eyes to the lens, then the object.",
        "editing": "Cut before the answer.",
        "sound": "Room tone. No music under the question.",
        "transition": "Hard cut to the setup.",
    },
    "setup": {
        "action": "Show the setup you will use. Name it in one line.",
        "camera": "Medium shot, then the setup filling the frame.",
        "editing": "One setup shot. No montage.",
        "sound": "Light room tone.",
        "transition": "Cut to the first discovery.",
    },
    "discovery": {
        "action": "Do the step on camera. Let the result appear on screen.",
        "camera": "Screen or hands, large enough to read.",
        "editing": "Cut on the action. Hold on what appears.",
        "sound": "Keep the room. No whoosh.",
        "transition": "Cut to the next step.",
    },
    "escalation": {
        "action": "Do the harder step. Stay with the difficulty.",
        "camera": "Tighter on the problem, then the attempt.",
        "editing": "Shorter cuts. Hold when something almost fails.",
        "sound": "Drop any music under this step.",
        "transition": "Cut into the turn.",
    },
    "humor": {
        "action": "One dry aside, then back to the point.",
        "camera": "Same frame as the previous shot.",
        "editing": "Leave the pause. Cut any explanation of the joke.",
        "sound": "Humor cue. One dry aside, then silence.",
        "transition": "Cut back to the point.",
    },
    "twist": {
        "action": "Say the turn in one line. Show the thing that changes it.",
        "camera": "The reveal fills the frame.",
        "editing": "Hold the reveal. No cutaway during the line.",
        "sound": "Quiet under the turn.",
        "transition": "Cut to the payoff.",
    },
    "payoff": {
        "action": "State what the viewer can do now. Show it once.",
        "camera": "You and the result in one frame.",
        "editing": "End on the result, not on a goodbye.",
        "sound": "Let the last line sit. No button sting.",
        "transition": "End.",
    },
}


# A screen-only demonstration must not be told to look into the lens. These are
# the same beats, written for a face that is not in the frame (Mission 025).
_SCREEN_ROLE_NOTES = {
    "curiosity": {
        "action": "Show the before state on screen, then stop.",
        "camera": "Full screen. Hold the before state long enough to read.",
        "editing": "Cut before the answer.",
        "sound": "Room tone. No music under the question.",
        "transition": "Hard cut to the setup.",
    },
    "setup": {
        "action": "Open the thing you will use. Name it in one line.",
        "camera": "Full screen, the setup filling the frame.",
        "editing": "One setup shot. No montage.",
        "sound": "Light room tone.",
        "transition": "Cut to the first discovery.",
    },
    "discovery": {
        "action": "Do the step on screen. Let the result appear.",
        "camera": "The screen, large enough to read.",
        "editing": "Cut on the action. Hold on what appears.",
        "sound": "Keep the room. No whoosh.",
        "transition": "Cut to the next step.",
    },
    "escalation": {
        "action": "Do the harder step. Stay with the difficulty.",
        "camera": "Tighter on the problem, then the attempt.",
        "editing": "Shorter cuts. Hold when something almost fails.",
        "sound": "Drop any music under this step.",
        "transition": "Cut into the turn.",
    },
    "humor": {
        "action": "One dry aside, then back to the point.",
        "camera": "Same frame as the previous shot.",
        "editing": "Leave the pause. Cut any explanation of the joke.",
        "sound": "Humor cue. One dry aside, then silence.",
        "transition": "Cut back to the point.",
    },
    "twist": {
        "action": "Show the thing that changes it. Say the turn in one line.",
        "camera": "The reveal fills the frame.",
        "editing": "Hold the reveal. No cutaway during the line.",
        "sound": "Quiet under the turn.",
        "transition": "Cut to the payoff.",
    },
    "payoff": {
        "action": "Show what the viewer can do now. Show it once.",
        "camera": "The result fills the frame.",
        "editing": "End on the result, not on a goodbye.",
        "sound": "Let the last line sit. No button sting.",
        "transition": "End.",
    },
}


def _clean_line(value) -> str:
    return " ".join(str(value or "").split())


def _on_screen_text(beat: dict) -> str:
    for key in ("on_screen", "on_screen_text", "overlay"):
        text = _clean_line(beat.get(key))
        if text:
            return text
    # The treatment model often folds the overlay into the show note
    # ("Creator speaks to camera, text overlay: 'Free = ?'"). Recover it so the
    # "On screen" column is not an em dash for every scene.
    show = _clean_line(beat.get("show") or beat.get("visual"))
    if show:
        match = re.search(r"(?:text overlay|on[- ]screen|overlay)\s*:\s*(.+)$", show, re.I)
        if match:
            return _clean_line(match.group(1))
    return ""


def scene_direction(beat: dict, index: int, total: int, role: str | None = None,
                    face: str = "optional") -> dict:
    """Production card for one scene. Spoken narration is not copied onto it.

    ``face`` is the concept's face-camera state. A screen-only demonstration is
    never told to look into the lens.
    """
    beat = beat or {}
    roles = scene_roles(total)
    chosen = _clean_line(role or beat.get("role"))
    if chosen not in _ROLE_NOTES:
        chosen = roles[index] if 0 <= index < len(roles) else "payoff"
    notes = (_SCREEN_ROLE_NOTES if face == "not_needed" else _ROLE_NOTES)[chosen]
    visual = _clean_line(beat.get("show") or beat.get("visual"))
    purpose = _clean_line(beat.get("purpose") or beat.get("point") or beat.get("beat"))
    return {
        "beat": beat.get("beat") or purpose or f"Scene {index + 1}",
        "role": chosen,
        "purpose": purpose,
        "duration_seconds": beat.get("duration_seconds"),
        "show": visual,
        "visual": visual,
        "action": _clean_line(beat.get("action")) or notes["action"],
        "camera": _clean_line(beat.get("camera")) or notes["camera"],
        "on_screen": _on_screen_text(beat),
        "broll": _clean_line(beat.get("broll")) or (
            f"Capture this. {visual}" if visual else "No separate B-roll. Stay on the action."
        ),
        "editing": _clean_line(beat.get("editing")) or notes["editing"],
        "sound": _clean_line(beat.get("sound") or beat.get("humor_cue")) or notes["sound"],
        "transition": _clean_line(beat.get("transition")) or notes["transition"],
    }


def fit_beat_durations(script: dict | None, seconds: float) -> dict:
    """Scale the scene durations so they plan the runtime the narration uses.

    The outline's per-scene durations are the model's guess. When they sum to a
    fraction of the channel's planned runtime, ``declared_seconds`` read the
    shorter total and the completeness gate judged a correctly-paced narration
    as padding (measured: nine scenes planning 63 s under a 360 s plan). The
    narration is written to ``narration_shape(seconds)``, so the scenes must
    plan the same total.
    """
    beats = [b for b in (script or {}).get("narrative") or [] if isinstance(b, dict)]
    if not beats or seconds <= 0:
        return script or {}
    total = sum(float(b.get("duration_seconds") or 0) for b in beats)
    if total <= 0 or abs(total - seconds) <= max(5.0, seconds * 0.1):
        return script or {}
    scale = seconds / total
    body = dict(script or {})
    body["narrative"] = [
        {**b, "duration_seconds": max(1.0, round(float(b.get("duration_seconds") or 0) * scale))}
        if isinstance(b, dict) else b
        for b in (script or {}).get("narrative") or []
    ]
    return body


def declared_seconds(script: dict | None) -> float:
    """The runtime the script's own scenes plan for, in seconds.

    The scene durations are the real commitment; an `estimated_minutes` far
    longer than the scenes is the model over-promising, not a reason to demand
    more narration. Whichever is shorter is the plan.
    """
    beats = [b for b in (script or {}).get("narrative") or [] if isinstance(b, dict)]
    beat_total = sum(float(b.get("duration_seconds") or 0) for b in beats)
    try:
        planned = float((script or {}).get("estimated_minutes") or 0) * 60
    except (TypeError, ValueError):
        planned = 0.0
    if planned > 0 and beat_total > 0:
        return min(planned, beat_total)
    return planned or beat_total


def narration_floor(script: dict | None) -> int:
    """Spoken words a script needs for the runtime it plans.

    A one-minute script legitimately speaks fewer words than a ten-minute one;
    the floor scales with the plan and only the no-plan case keeps the old
    absolute minimum."""
    seconds = declared_seconds(script)
    if seconds <= 0:
        return SCRIPT_MIN_WORDS
    return max(MIN_SPOKEN_SECONDS,
               int(seconds * NARRATION_WPM * NARRATION_FLOOR_RATIO / 60))


def narration_ceiling(script: dict | None) -> int:
    """Spoken words a script can carry before it is padding for its runtime."""
    seconds = declared_seconds(script)
    if seconds <= 0:
        return SCRIPT_MIN_WORDS * 2
    return max(MIN_SPOKEN_SECONDS,
               int(seconds * NARRATION_WPM * NARRATION_CEILING_RATIO / 60))


def min_beats(script: dict | None) -> int:
    """Scenes a script needs: a short idea does not need four."""
    return SHORT_MIN_BEATS if 0 < declared_seconds(script) <= 60 else SCRIPT_MIN_BEATS


def completeness(script: dict | None) -> tuple[bool, str | None]:
    """(complete, reason). A script the creator cannot record is not complete."""
    beats = (script or {}).get("narrative") or []
    minimum = min_beats(script)
    if len(beats) < minimum:
        return False, f"only {len(beats)} beat(s); a script needs {minimum}"
    # Honesty first: a script that narrates an unrun experiment as done is not
    # salvageable by padding, so it must not be reported as a length problem.
    invented = invented_unrun_narration(script)
    if invented:
        return False, (f"proposed experiment narrated as already done: {invented}")
    thin = [b.get("beat") or str(i + 1) for i, b in enumerate(beats)
            if isinstance(b, dict) and _beat_words(b) < MIN_BEAT_WORDS]
    if thin:
        return False, f"beat(s) without full narration: {', '.join(map(str, thin[:4]))}"
    words = word_count(script)
    floor = narration_floor(script)
    if words < floor:
        return False, (f"the script has {words} spoken words; a "
                       f"{int(declared_seconds(script))} second script needs at least {floor}")
    ceiling = narration_ceiling(script)
    if words > ceiling:
        return False, (f"the script has {words} spoken words; a "
                       f"{int(declared_seconds(script))} second script carries about "
                       f"{floor} to {ceiling} — this is padding, not narration")
    problem = narration_problem(script)
    if problem:
        return False, problem
    if not str((script or {}).get("hook") or "").strip():
        return False, "the script has no hook"
    return True, None


def script_state(complete: bool, run_status: str | None = None,
                 marker: str | None = None) -> str:
    """none | generating | ready | failed — the one canonical derivation.

    `complete` is `scripts.completeness(script)[0]`; a marker or a run status
    can only *lower* a complete script to "ready", never raise an incomplete
    body to it. Every surface (dashboard SQL, idea detail, teleprompter, PDF)
    calls this, so they cannot disagree.
    """
    marker = (marker or "").strip().lower()
    if complete:
        return "ready"
    if marker in ("generating", "pending", "queued", "running"):
        return "generating"
    if marker in ("failed", "error"):
        return "failed"
    if run_status in ("running", "waiting"):
        return "generating"
    if run_status == "failed":
        return "failed"
    return "none"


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


def shape_spoken(source) -> str:
    """Spoken lines a creator can read. One idea per line, capped per beat.

    A model paragraph is split on sentence boundaries and then on word count.
    Lines already within the cap are unchanged, so shaping twice is a no-op.
    """
    if isinstance(source, (list, tuple)):
        raw = "\n".join(str(part) for part in source if str(part).strip())
    else:
        raw = str(source or "")
    lines: list[str] = []
    for block in raw.splitlines() or [""]:
        pieces = _sentences(block) or ([block.strip()] if block.strip() else [])
        for piece in pieces:
            words = piece.split()
            while words and len(lines) < MAX_BEAT_LINES:
                chunk = words[:MAX_LINE_WORDS]
                words = words[MAX_LINE_WORDS:]
                if chunk:
                    lines.append(" ".join(chunk))
            if len(lines) >= MAX_BEAT_LINES:
                break
        if len(lines) >= MAX_BEAT_LINES:
            break
    kept: list[str] = []
    total = 0
    for line in lines:
        count = len(line.split())
        if kept and total + count > MAX_BEAT_WORDS:
            break
        kept.append(line)
        total += count
    return "\n".join(kept)


def _face_for(candidate: dict | None, script: dict | None = None) -> str:
    from . import creator_execution

    candidate = candidate or {}
    prefs = creator_execution.normalize_prefs(candidate.get("persona") or {})
    body = script if script is not None else (candidate.get("script") or {})
    return creator_execution.face_state(candidate, prefs, body)


def finish_narrative(beats: list[dict], face: str = "optional") -> list[dict]:
    """Spoken lines plus the production card. Narration stays out of the card."""
    usable = [b for b in beats or [] if isinstance(b, dict)]
    total = len(usable)
    roles = scene_roles(total)
    out = []
    for index, beat in enumerate(usable):
        narration = shape_spoken(beat.get("narration") or "")
        card = scene_direction(beat, index, total, role=roles[index], face=face)
        row = {
            "beat": beat.get("beat") or card["beat"],
            "narration": narration,
            "visual": card["visual"],
            "duration_seconds": beat.get("duration_seconds") or 30,
            "role": card["role"],
            "purpose": card["purpose"],
            "show": card["show"],
            "action": card["action"],
            "camera": card["camera"],
            "broll": card["broll"],
            "editing": card["editing"],
            "sound": card["sound"],
            "transition": card["transition"],
        }
        if card["on_screen"]:
            row["on_screen"] = card["on_screen"]
        out.append(row)
    return out


def _short_from(beats, start: int | None = None) -> dict | None:
    """A Short cut from consecutive spoken lines the script already says.

    Pass one beat dict, or a list of beats plus the index to start at. A short
    beat continues into the next beat until the cut is long enough. Nothing is
    written that those beats do not already say.
    """
    if isinstance(beats, dict):
        beats = [beats]
        start = 0
    beats = list(beats or [])
    if start is None:
        start = 0
    if start < 0 or start >= len(beats):
        return None
    picked: list[str] = []
    words = 0
    for beat in beats[start:start + 3]:
        for sentence in _sentences((beat or {}).get("narration") or ""):
            count = len(sentence.split())
            if not count:
                continue
            if words and words + count > SHORT_MAX_WORDS:
                break
            picked.append(sentence)
            words += count
            if words >= SHORT_MIN_WORDS:
                break
        if words >= SHORT_MIN_WORDS or (words and words + 1 > SHORT_MAX_WORDS):
            break
    if words < SHORT_MIN_WORDS or not picked:
        return None
    origin = beats[start]
    point = str(origin.get("point") or origin.get("beat") or "").strip()
    return {
        "title": (point or picked[0])[:90],
        "hook": picked[0],
        "from_beat": origin.get("beat") or "",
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
        range(1, len(narrative)) or range(len(narrative)),
        key=lambda i: (
            bool(narrative[i].get("fact_ids")),
            len(str(narrative[i].get("narration") or "").split()),
        ),
        reverse=True,
    )
    if not ranked:
        ranked = list(range(len(narrative)))
    shorts: list[dict] = []
    for index in ranked:
        cut = _short_from(narrative, index)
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
                      context: str | None = None,
                      words: tuple[int, int] = (8, 18)) -> tuple[str, str]:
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
    try:
        from . import creator_execution

        prefs = creator_execution.normalize_prefs(creator)
        beginner = bool(creator_execution._recording_block(creator)
                        and prefs.get("mode") == "beginner")
    except Exception:  # noqa: BLE001 - preferences never break a script call
        beginner = False
    line_rule = (
        "Each line is one short thought of 7 to 14 words; let the visuals carry "
        "the rest. No jargon, no long explanations." if beginner else
        f"Each sentence is one spoken line of {words[0]} to {words[1]} words."
    )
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
        "with the same `beat` names. " + line_rule + " No camera or edit notes in the lines."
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
    if beginner:
        system = (system or NARRATION_SYSTEM) + (
            "\nBEGINNER RECORDING MODE: one short line per thought, plain words, "
            "no lectures. If a fact is hard to say, show it on screen instead.")
    return system, prompt


def raise_if_deadline_spent(kind: str) -> None:
    """A call that failed because the run's deadline passed is not a model
    failure: raise, so the caller hands the written parts to a continuation
    instead of "repairing" beats with no time left (the simulated replay of
    run 014ee5e4 failed a script as "no narration was written" this way)."""
    from .ai import current_research_deadline
    from .remote_inference import RunBudgetSpent

    # Effective deadline includes queue credit: time spent waiting for the
    # Mac must not look like the generation budget ran out.
    deadline = current_research_deadline()
    if deadline is not None and time.time() >= deadline - 1:
        raise RunBudgetSpent(
            f"the run's execution budget ran out during the '{kind}' call")


def compact_narration() -> bool:
    return os.environ.get("SCRIPT_COMPACT_PROMPT", "1") != "0"


def _narrate(user: dict, topic: dict, candidate: dict, outline: dict,
             beats: list[dict], chunk: list[int], per_beat: int,
             facts: list[dict], creator: dict | None,
             context: str | None = None,
             words: tuple[int, int] = (8, 18)) -> bool:
    """Write the spoken sentences for ``chunk`` (beat indexes). In place."""
    system, prompt = narration_request(topic, candidate, outline, beats, chunk,
                                       per_beat, facts, creator, context, words)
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
        narration = shape_spoken(sentences)
        # A retry only ever replaces a beat with a longer one.
        if len(narration.split()) > len((beats[index].get("narration") or "").split()):
            beats[index]["narration"] = narration
    return True


# A beat shorter than this after its part was written is treated as broken and
# repaired on its own (a dropped or truncated item in the part's reply).
# A usable beat is a few short lines, so the floor is one line, not a paragraph.
MIN_BEAT_WORDS = 12
# Extra narration calls per script beyond one per part: repairs of failed or
# broken parts. Bounded, and every call is still clamped by the run deadline.
MAX_EXTRA_NARRATION_CALLS = 2
# A long plan can come back well under its floor (measured: a 360 s script at
# 461 words against a 672-word floor). The top-up has its own budget, separate
# from repairs, and re-checks the floor after each call.
MAX_TOP_UP_NARRATION_CALLS = 4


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


FULL_SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "why_now": {"type": "string"},
        "audience": {"type": "string"},
        "angle": {"type": "string"},
        "hook": {"type": "string"},
        "beats": {
            "type": "array", "minItems": SHORT_MIN_BEATS, "maxItems": MAX_SCRIPT_BEATS,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string"},
                    "point": {"type": "string"},
                    "visual": {"type": "string"},
                    # The whole point of the single pass: the spoken lines come
                    # with the plan, so no second and third call are needed.
                    "narration": {"type": "string"},
                    "duration_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                    "fact_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["beat", "point", "narration"],
            },
        },
        "payoff": {"type": "string"},
        "estimated_minutes": {"type": "integer", "minimum": 1, "maximum": 180},
        "used_fact_ids": {"type": "array", "maxItems": 16,
                          "items": {"type": "string", "minLength": 1}},
    },
    "required": ["beats"],
}

SINGLE_PASS_INSTRUCTION = (
    "\n\nWRITE THE COMPLETE SCRIPT IN THIS ONE REPLY: the hook and every beat's "
    "spoken narration together. The narration is spoken aloud — one or two "
    "sentences per line, no headings, no commentary. Keep every field short: a "
    "long field costs the script its budget."
)


def single_pass_instruction(seconds: float) -> str:
    beats, lines, _minimum = narration_shape(seconds)
    target = max(1, int(round(seconds * NARRATION_WPM / 60)))
    return (
        f"{SINGLE_PASS_INSTRUCTION}\n"
        f"Plan exactly {beats} beats and speak about {lines} short lines of "
        f"narration for each, about {target} spoken words in total for the "
        f"{round(seconds / 60, 1)} minute runtime."
    )


def single_pass_script(user: dict, topic: dict, candidate: dict,
                       context: str, seconds: float) -> dict | None:
    """One heavyweight call for outline + narration. ``None`` means "fall back".

    The caller only accepts the result when every beat already carries enough
    spoken words, so a short or malformed reply costs one call and then takes the
    proven chunked path — the single pass can save calls, never completeness.
    """
    result, fallback = run_ai(
        user, "research", "video_script", SYSTEM,
        context + single_pass_instruction(seconds), FULL_SCRIPT_SCHEMA,
        model=settings.script_model or None, durable=True,
    )
    if fallback or not result:
        return None
    beats = [dict(b) for b in (result.get("beats") or [])]
    if len(beats) < min_beats({"narrative": beats,
                               "estimated_minutes": seconds / 60}):
        return None
    if any(_beat_words(b) < MIN_BEAT_WORDS for b in beats):
        return None
    result["beats"] = beats
    return result


MAX_OUTLINE_REPAIRS = 1


# --- concise recording package --------------------------------------------
#
# A simple visual experiment does not need a nine-beat, three-minute
# traditional script. Measured 2026-12-17 on the local 4B: the full-length
# contract failed repeatedly — a 130 s plan demanding 242 spoken words produced
# 184, then 229; a 156 s plan produced beats of 102 words that the package
# contract then refused. The subject was a five-minute explanation, not a
# filmable demonstration. A concise package is the appropriate production
# format: one hook, three short spoken beats, a real payoff, a future-tense
# plan for an unrun experiment. It is labelled ``concise`` so no surface
# pretends it is a long-form script.
CONCISE_TARGET_SECONDS = 45.0
CONCISE_BEAT_SECONDS = 15.0

CONCISE_SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string", "minLength": 8},
        "payoff": {"type": "string", "minLength": 8},
        "beats": {
            "type": "array", "minItems": 3, "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "string", "minLength": 1},
                    "narration": {"type": "string", "minLength": 20},
                },
                "required": ["beat", "narration"],
            },
        },
    },
    "required": ["hook", "payoff", "beats"],
}

CONCISE_SYSTEM = (
    "You write the spoken words for a SHORT demonstration video of about one "
    "minute: a hook, three short beats and a payoff the viewer can see. This is "
    "not an essay and not a tutorial. Each beat is two or three short spoken "
    "lines of 8 to 16 words, easy to read off a teleprompter.\n"
    "The creator has NOT run this yet. Speak in the future or conditional: 'I'm "
    "going to…', 'we'll see whether…', 'the test will show…'. Never state a "
    "result as already found, and never write 'I built', 'I tested', 'the "
    "experiment shows'.\n"
    "Never invent a number, date, name or source. Return JSON only."
)


def concise_prompt(topic: dict, candidate: dict, creator: dict | None,
                   plan: dict | None) -> str:
    concept = candidate.get("concept") or {}
    facts = plan.get("facts") or [] if isinstance(plan, dict) else []
    return (
        f"Title: {candidate.get('title') or ''}\n"
        f"Topic: {topic.get('name') or ''}\n"
        f"Audience: {candidate.get('audience') or ''}\n"
        f"Premise: {concept.get('premise') or candidate.get('angle') or ''}\n"
        f"What happens on screen: {concept.get('demonstration') or ''}\n"
        f"What the viewer sees: {concept.get('visible_result') or ''}\n"
        f"Experiment status: {concept.get('experiment_status') or 'PROPOSED_EXPERIMENT'}\n"
        + ("Validated facts you may use:\n"
           + "\n".join(f"{f.get('id')}: {f.get('text')}" for f in facts[:6]) + "\n"
           if facts else "No validated facts: state no specific facts.\n")
        + "\nWrite ONE hook, THREE beats and ONE payoff for a 45-second video. "
          "Each beat: a short name and two or three short spoken lines."
    )


def _concise_package(script: dict, candidate: dict) -> dict:
    """The deterministic production fields for a concise script.

    The package contract requires at least one hook and two titles. A short
    concept can leave the derived list empty, which used to fail the final
    schema validation after a whole script had been written.
    """
    package = deterministic_package(script, candidate)
    title = str(script.get("title") or candidate.get("title") or "").strip()
    hook = str(script.get("hook") or candidate.get("hook") or "").strip()
    if not package.get("alternative_hooks"):
        package["alternative_hooks"] = [hook or title]
    titles = [t for t in (package.get("alternative_titles") or []) if t]
    for extra in (title, hook, candidate.get("promise") or ""):
        if len(titles) >= 2:
            break
        if extra and extra not in titles:
            titles.append(extra)
    package["alternative_titles"] = titles[:3] or [title or "Untitled"]
    return package


def _concise_problem(result: dict) -> str | None:
    beats = [b for b in (result.get("beats") or []) if isinstance(b, dict)]
    if len(beats) < 3:
        return f"it had only {len(beats)} beat(s); three are needed"
    for beat in beats:
        if len(str(beat.get("narration") or "").split()) < MIN_BEAT_WORDS:
            return (f"the beat '{beat.get('beat')}' has fewer than "
                    f"{MIN_BEAT_WORDS} spoken words")
    return None


def generate_concise_script(user: dict, topic: dict, candidate: dict,
                            records: list[dict], creator: dict | None = None,
                            plan: dict | None = None,
                            max_attempts: int = 2) -> tuple[dict | None, str | None]:
    """A short recording package, or a real reason.

    One bounded call, a deterministic honesty repair, and at most one top-up for
    a body below its floor. The result is validated against the same
    ``SCRIPT_SCHEMA`` and ``completeness`` as a full script, so a concise
    package is never a weaker artifact — only a shorter one.
    """
    if not records:
        return None, "no evidence to write from"
    prompt = concise_prompt(topic, candidate, creator, plan)
    result = None
    problem = None
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        ask = prompt
        if problem:
            ask += ("\n\nYOUR LAST REPLY WAS NOT USABLE: " + problem +
                    ". Return the full JSON again.")
        result, fallback = run_ai(
            user, "research", "video_script_concise", CONCISE_SYSTEM, ask,
            CONCISE_SCRIPT_SCHEMA, model=settings.script_model or None,
            durable=True, max_tokens=900,
        )
        if fallback or not result:
            return None, "the model returned no valid concise script"
        problem = _concise_problem(result)
        if problem is None:
            break
    if problem is not None:
        return None, problem
    beats = []
    for index, raw in enumerate((result.get("beats") or [])[:4]):
        beats.append({
            "beat": str(raw.get("beat") or f"Beat {index + 1}"),
            "narration": shape_spoken(raw.get("narration") or ""),
            "duration_seconds": CONCISE_BEAT_SECONDS,
            "point": str(raw.get("beat") or f"Beat {index + 1}"),
        })
    if len(beats) < 3:
        return None, f"the concise script has only {len(beats)} beat(s)"
    body = {
        "title": candidate.get("title") or "",
        "why_now": candidate.get("why_now") or "",
        "audience": candidate.get("audience") or "",
        "angle": candidate.get("angle") or "",
        "hook": shape_spoken(result.get("hook") or "") or result.get("hook") or "",
        "narrative": finish_narrative(beats, face=_face_for(candidate)),
        "experiment_status": ((candidate.get("concept") or {}).get("experiment_status")
                              or "PROPOSED_EXPERIMENT"),
        "payoff": shape_spoken(result.get("payoff") or "") or result.get("payoff") or "",
        "estimated_minutes": 1,
        "used_fact_ids": [],
        "concise": True,
        "target_seconds": CONCISE_TARGET_SECONDS,
        **_concise_package({
            "title": candidate.get("title") or "",
            "hook": result.get("hook") or "",
            "narrative": beats,
            "payoff": result.get("payoff") or "",
        }, candidate),
    }
    body = repair_unrun_narration(body)
    if invented_unrun_narration(body):
        repaired, ran = repair_invented_narration(user, topic, candidate, body, creator)
        if ran:
            body = repaired
    top_ups = 0
    while (word_count(body) < narration_floor(body)
           and top_ups < MAX_TOP_UP_NARRATION_CALLS):
        top_ups += 1
        extra, fallback = run_ai(
            user, "research", "video_script_concise_topup", CONCISE_SYSTEM,
            concise_prompt(topic, candidate, creator, plan)
            + "\n\nMake every beat longer: each beat must be at least 16 spoken "
              "words (two or three full short lines), keeping the future tense "
              "and the same JSON shape.",
            CONCISE_SCRIPT_SCHEMA, model=settings.script_model or None,
            durable=True, max_tokens=900,
        )
        if fallback or not extra:
            break
        for index, raw in enumerate((extra.get("beats") or [])[:len(beats)]):
            text = shape_spoken(raw.get("narration") or "")
            if len(text.split()) > len(str(beats[index].get("narration") or "").split()):
                beats[index]["narration"] = text
        body["narrative"] = finish_narrative(beats, face=_face_for(candidate))
        body = repair_unrun_narration(body)
    # A concise demonstration is "about a minute": its exact runtime is not a
    # commitment. When the bounded top-up cannot reach the floor for 45 s, the
    # plan must follow the narration that was actually written (measured: 76
    # spoken words against an 84-word floor for a 45 s plan) rather than fail
    # the only recordable format the small model can produce.
    if word_count(body) < narration_floor(body):
        spoken = max(MIN_SPOKEN_SECONDS,
                     round(word_count(body) * 60.0 / NARRATION_WPM, 1))
        body = fit_beat_durations(body, spoken)
    ok, reason = completeness(body)
    if not ok:
        return None, f"the concise script is not recordable: {reason}"
    try:
        jsonschema.validate(body, SCRIPT_SCHEMA)
    except jsonschema.ValidationError as exc:
        return None, f"the concise script does not match the contract: {exc.message[:200]}"
    body["word_count"] = word_count(body)
    return body, None


def _outline_problem(outline, fallback: bool, seconds: float) -> str | None:
    """Why an outline cannot be used, or None when it can."""
    if fallback or not isinstance(outline, dict):
        return "the reply was not a valid outline"
    beats = [b for b in (outline.get("beats") or []) if isinstance(b, dict)]
    minimum = min_beats({"narrative": beats, "estimated_minutes": seconds / 60})
    if len(beats) < minimum:
        return f"it had only {len(beats)} beat(s); {minimum} are needed"
    return None


def generate_full_script(user: dict, topic: dict, candidate: dict,
                         records: list[dict], creator: dict | None = None,
                         plan: dict | None = None,
                         instructions: list[str] | None = None,
                         defer_package: bool | None = None,
                         progress: dict | None = None,
                         resume: dict | None = None,
                         on_progress=None) -> tuple[dict | None, str | None]:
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

    def _persist() -> None:
        # Persist every finished stage as it lands: a process that dies or a
        # device that disappears mid-script must not throw away the outline and
        # the beats already narrated.
        if on_progress is None:
            return
        try:
            on_progress(progress)
        except Exception:  # noqa: BLE001 - persistence never fails the write
            pass

    slim = {k: candidate.get(k) for k in (
        "title", "angle", "audience", "why_now", "hook", "promise", "platform")}
    slim["concept"] = candidate.get("concept") or {}
    seconds = target_seconds(creator, candidate)
    beats_target, per_beat, _minimum = narration_shape(seconds)
    if compact_narration():
        context = compact_prompt(topic, slim, creator, plan, instructions)
    else:
        context = build_prompt(topic, slim, records, creator, plan, instructions)
    calls = 0
    outline = resume.get("outline") if isinstance(resume.get("outline"), dict) else None
    if outline and len(outline.get("beats") or []) >= min_beats(
            {"narrative": outline.get("beats") or [],
             "estimated_minutes": seconds / 60}):
        progress["resumed_outline"] = True
    else:
        if getattr(settings, "script_single_pass", True):
            one = single_pass_script(user, topic, candidate, context, seconds)
            if one is not None:
                outline = one
                calls += 1
                progress["single_pass"] = True
        if outline is None:
            # One corrective retry: a reply that was invalid or too short gets
            # a second, specific ask before the script fails. This is the
            # bounded recovery for "the model returned no valid script outline".
            problem = None
            for attempt in range(MAX_OUTLINE_REPAIRS + 1):
                prompt = context + outline_instruction(seconds)
                if problem:
                    prompt += (
                        f"\n\nYOUR LAST OUTLINE WAS NOT USABLE: {problem}. "
                        "Return the full number of beats asked for, each with "
                        "`beat`, `point`, `visual` and `duration_seconds`.")
                outline, fallback = run_ai(
                    user, "research", "video_script", SYSTEM, prompt,
                    OUTLINE_SCHEMA, model=settings.script_model or None,
                    durable=True,
                )
                calls += 1
                problem = _outline_problem(outline, fallback, seconds)
                if problem is None:
                    break
                if attempt < MAX_OUTLINE_REPAIRS:
                    raise_if_deadline_spent("video_script")
            if problem is not None:
                raise_if_deadline_spent("video_script")
                from . import ai as _ai
                detail = (_ai.last_error() or "").strip() or problem
                return None, ("the model returned no valid script outline "
                              f"({detail[:160]})")
    # The scenes must plan the same runtime the narration is written to.
    outline = fit_beat_durations(outline, seconds)
    progress["outline"] = outline
    _persist()
    shared = context if settings.script_shared_prefix else None
    beats = [dict(b) for b in (outline.get("beats") or [])[:beats_target]]
    if len(beats) < min_beats({"narrative": beats,
                               "estimated_minutes": seconds / 60}):
        return None, f"the outline has only {len(beats)} beat(s)"
    # Beats a previous attempt already narrated are kept as they are.
    for i, done in enumerate(resume.get("beats") or []):
        if i < len(beats) and isinstance(done, dict) and _beat_words(done) >= MIN_BEAT_WORDS:
            beats[i]["narration"] = done.get("narration")
    progress["beats"] = beats
    _persist()
    facts = [
        {"id": f"f{i + 1}", "text": fact.get("text")}
        for i, fact in enumerate((plan or {}).get("facts") or [])
    ]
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
        _persist()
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
    hook = shape_spoken(hook) or hook
    # Validate what is actually stored: finish_narrative shapes each narration
    # into teleprompter lines. The single-pass reply is used verbatim, so
    # checking the raw beats rejected a whole script over one 30-word line that
    # the stored script would have wrapped (measured: the GitHub Free Tier idea
    # failed 15 times on "a spoken line is 30 words").
    experiment_status = (
        (candidate.get("concept") or {}).get("experiment_status")
        or "PROPOSED_EXPERIMENT"
    )
    body = {**outline, "hook": hook,
            "narrative": finish_narrative(beats, face=_face_for(candidate, outline)),
            "experiment_status": experiment_status}
    missing = [b.get("beat") for b in beats if not (b.get("narration") or "").strip()]
    if missing:
        # A missing beat is a failed part, not a short script: topping up the
        # others would spend calls on a body that cannot be recordable.
        return None, ("no narration was written for: "
                      f"{', '.join(map(str, missing))} (after {extra} repair call(s))")
    topped_up = False
    # A top-up only when the script is below the floor for the runtime it plans.
    # A short declared script is already recordable, and the extra call used to
    # run for every one. One call was not enough for a long plan (measured: a
    # 360 s script came back at 461 words against a 672-word floor, and the
    # single top-up was skipped entirely once two repair calls were spent), so
    # the top-up has its own bounded budget and re-checks the floor each time.
    top_ups = 0
    while (word_count(body) < narration_floor(body)
           and top_ups < MAX_TOP_UP_NARRATION_CALLS):
        shortest = min(chunks, key=lambda c: sum(_beat_words(beats[i]) for i in c))
        top_ups += 1
        calls += 1
        # The reply schema and ``shape_spoken`` both cap a beat at
        # ``MAX_BEAT_LINES`` lines, so asking for more than that made the whole
        # part invalid ("schema mismatch: … is too long") and the top-up never
        # landed. Raise the sentence count only to the cap and ask for longer
        # lines, which is what actually closes the word gap.
        topped_up = _narrate(
            user, topic, candidate, outline, beats, shortest,
            min(per_beat + TOP_UP_EXTRA_LINES * top_ups, MAX_BEAT_LINES),
            facts, creator, shared, words=(14, 18)) or topped_up
        body["narrative"] = finish_narrative(beats, face=_face_for(candidate, body))
        body = repair_unrun_narration(body)
    body = repair_unrun_narration(body)
    if invented_unrun_narration(body):
        # Third-person present ("The experiment shows…") is not a first-person
        # past the deterministic pass can rewrite. One bounded model pass turns
        # it into planned/conditional narration; if the classifier still
        # objects, the completeness gate fails the script honestly.
        repaired_body, repair_ran = repair_invented_narration(
            user, topic, candidate, body, creator)
        if repair_ran:
            body = repaired_body
            calls += 1
            progress["honesty_repair_model"] = True
    body = condense_overlong_narration(body, narration_ceiling(body))
    # Every repair above can introduce raw model prose; the completeness gate
    # reads the stored lines, so shape once more before it judges.
    body = {**body, "narrative": finish_narrative(body.get("narrative") or [])}
    hook = str(body.get("hook") or hook)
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
        "narrative": finish_narrative(beats),
        "experiment_status": experiment_status,
        # The narrative structure at a glance: what each beat establishes and
        # the validated facts it rests on (claim review tries those first).
        "structure": [{"beat": b.get("beat"), "point": b.get("point"),
                       "fact_ids": [str(f) for f in b.get("fact_ids") or []]}
                      for b in beats],
        "payoff": shape_spoken(outline.get("payoff") or candidate.get("promise") or "")
        or outline.get("payoff") or candidate.get("promise") or "",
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
