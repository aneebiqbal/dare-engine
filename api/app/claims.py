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
    r"talked\s+(?:to|with)|asked(?:\s+\d+)?|emailed|called|found|"
    # Past-tense construction of an unrun experiment (real script, 2026-12-06:
    # "I built a 'blind' detector…" on a PROPOSED_EXPERIMENT).
    r"built|wrote|coded|ran|tested|tried|rebuilt|measured|timed|benchmarked|"
    r"added|directed|extracted|created|made|caught|discovered)\b"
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
        if states_unrun_result(sentence):
            flags.append({"text": sentence, "source_ids": [],
                          "reason": "states the result of the video's own test "
                                    "before it has been run"})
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


# --- claim-level review -----------------------------------------------------
#
# What the creator reads before recording is one row per factual assertion of
# the CURRENT script: the exact sentence, the claim normalised, the source that
# supports or contradicts it with the excerpt that does, a status, why, and a
# correction. Sentences that are not factual assertions (a question, an
# opinion, a promise about the video, an instruction, a planned test, general
# framing) are classified and left out: the previous extractor flagged the hook
# question "Is video editing still worth pursuing as a career in 2026?" and
# every "You walk away with..." payoff as uncited facts, while a planned
# test's invented result ("The AI-graded version shows improved contrast")
# passed as a mere creator check. Measured on 129 real, hand-labelled claims:
# docs/claim-validation-evaluation.md (fixtures/claim_eval/real_labelled_v1.json,
# scripts/evaluate_claim_review.py).
#
# Deterministic; a heuristic, labelled as such. Figures, dates, versions and
# comparisons a relevant source does not state are UNSUPPORTED; a relevant
# source that confirms only part of a claim makes it PARTIALLY_SUPPORTED; a
# source that shares only the topic's name is never a support.

import hashlib as _hashlib
import re as _re

REVIEW_VERSION = "clipdesk-claim-review-1"
REVIEW_STATUSES = (
    "SUPPORTED", "PARTIALLY_SUPPORTED", "DISPUTED", "UNSUPPORTED",
    "CREATOR_VERIFICATION_REQUIRED", "NOT_YET_CHECKED",
)
BLOCKING_STATUSES = ("UNSUPPORTED", "DISPUTED")
# Sentence kinds. Only FACTUAL_KINDS become claims.
FACTUAL_KINDS = ("factual", "invented_outcome", "fabricated_interview",
                 "creator_experience")
NON_CLAIM_KINDS = ("question", "opinion", "creative_direction",
                   "proposed_experiment", "framing")
# Experiment statuses whose results may honestly be stated (creative.py).
_OUTCOME_OK = ("CREATOR_SUPPLIED_EXPERIENCE", "VERIFIED_COMPLETED_EXPERIMENT",
               "OBSERVED_EXTERNAL_RESULT")

_SPLIT = _re.compile(r"(?<=[.!?])[\"”’)]?\s+(?=[\"“'(]?[A-Z0-9¿¡])")
_EIDS = _re.compile(
    r"\s*\((?:e\d+(?:,\s*|\s+and\s+)?)+\)|\be\d+\b|\[(?:e|f)\d+\]", _re.I)
_LEAD = _re.compile(
    r"^(?:(?:so|and|but|now|then|next|first|second|third|finally|also|plus|"
    r"well|okay|ok|remember|in fact|in short|in conclusion|in summary|to sum up|"
    r"as a result|that's why|this is why|that is why|after all|"
    r"for example|for instance|meanwhile|however|today|here's the thing|"
    r"together|but fear not|fear not|because today|instead of [^,]{1,60})"
    r"[,:]?\s+)+", _re.I)
_HEDGE = _re.compile(
    r"\b(?:whether|if it|if they|if the|might|may|could|would|expect|predict|"
    r"hypothes\w+|let'?s see|we'?ll see|find out|to see|we'?ll find|"
    r"is supposed to|promises? to|claims? to)\b", _re.I)
_FUTURE_ACT = _re.compile(
    r"^(?:i|we|the creator|the host|this test|this experiment|we're|i'm)\b.{0,30}?"
    r"(?:'ll|\swill|\s(?:am|are|is)\s+going\s+to|'m\s+going\s+to|'re\s+going\s+to|"
    r"\splan\s+to|\sare\s+about\s+to|'m\s+about\s+to)\b"
    r"|^the creator (?:treats|uses|frames|approaches|sets up|picks|will)\b", _re.I)
_TESTING_NOW = _re.compile(
    r"^(?:i|we)(?:'m|'re| am| are)\s+(?:here\s+to\s+)?(?:testing|test|comparing|"
    r"trying|putting|running|timing|measuring|benchmarking|rebuilding|"
    r"recreating|editing|using|stepping up|taking (?:it|this|on)|diving into|"
    r"tackling)\b|^(?:that's why|this is why)\s+(?:i|we)(?:'m|'re| am| are)\s+"
    r"(?:here\s+to\s+)?(?:test|testing|compar)", _re.I)
_LETS = _re.compile(r"^(?:let'?s|let us|time to|here'?s how|here is how)\b", _re.I)
_VIEWER_PROMISE = _re.compile(
    r"^(?:you (?:can|could) (?!now\b)|you(?:'ll| will)?\s+(?:walk away|get|leave|learn|see|know|find out|"
    r"have|be able|end up|discover)|by the end|viewers? (?:will|can|get)|"
    r"the viewer (?:will|can|walks|gets|now)|in this (?:video|tutorial|episode)|"
    r"this (?:video|tutorial|episode|guide) (?:will|is for|shows|walks)|"
    r"this (?:gap )?(?:audit|setup|test|comparison|method|approach|workflow|"
    r"breakdown|walkthrough) (?:provides|gives|ensures|shows|helps|lets|means)|"
    r"here'?s (?:what|a|an|the|how|why)|here is (?:what|a|an|the)|"
    r"imagine\b|picture this|are you (?:ready|curious)|stay tuned|now that you(?:'ve| have)|"
    r"thank you for watching|thanks for watching|you now have\b|grab your\b|"
    r"sit back\b|watch as (?:i|we)\b|"
    r"(?:each|every|the) (?:row|column|table|chart|screen|cell|graph)s? (?:will )?show|"
    r"don'?t forget|if you(?:'re| are) one of|so,? if you(?:'re| are)|"
    r"if you(?:'re| are) (?:looking|struggling|tired)|"
    r"the table (?:will )?display|on screen|as you can see,? (?:the|this) "
    r"(?:table|chart|screen)|by (?:running|using|doing|following|comparing|"
    r"diffing)\b.{0,120}\byou can)", _re.I)
# A hypothetical viewer or persona the script imagines.
_SCENARIO = _re.compile(
    r"^(?:you (?:updated|upgraded|opened|open|installed|bought|spent|tried|"
    r"finally|just|have no idea|know the feeling|hit|drop)|"
    r"(?:a|an|say a|picture a) (?:[\w-]+ ){0,3}(?:editor|creator|artist|user|"
    r"youtuber|viewer|beginner|streamer|colou?rist|filmmaker|designer) "
    r"(?:who|drops|opens|updates|copies|tries|has|wants|needs))", _re.I)
_IMPERATIVE_STEP = _re.compile(
    r"^(?:(?:open|click|select|go to|drag|drop|add|set|type|choose|press|"
    r"import|export|connect|enable|disable|turn|pick|record|overlay|copy|"
    r"paste|apply|simply|just|start by|begin by|make sure|remember to|try|"
    r"use)\b|to (?:monitor|fix|do|get|set|start|open|use|make|avoid|check)\b"
    r".{0,60},)", _re.I)
_DEMO = _re.compile(
    r"\b(?:is|are) now (?:\w+ing)\b|\bwe start with\b|"
    r"^the (?:\w+ ){0,3}(?:tool|app|software|model|plugin) "
    r"(?:then )?(?:processes|generates|applies|renders|exports|analy[sz]es|"
    r"imports|loads|runs|creates)\b", _re.I)
_OPINION = _re.compile(
    r"\b(?:game[- ]?changer|exciting|impressive|amazing|incredible|great|"
    r"awesome|powerful|magic|revolutioni[sz]e|testament|seamless(?:ly)?|"
    r"overkill|frustrat\w+|worth (?:it|trying|the|grabbing)|"
    r"(?:a |the )?(?:great|good|better|best) (?:option|choice|way|value|"
    r"opportunity|solution)|prime example|clear example|critical|crucial|"
    r"essential|the key is|i think|i believe|in my (?:opinion|view)|"
    r"arguably|your mileage may vary|every minute counts|is everything|"
    r"matters? (?:most|more)|significant|practical|affordable|effortless|"
    r"rejoice|struggle|struggling|reality|possibility|comprehensive|reliable|"
    r"i hope|hopefully|thank you|thanks for watching|stressful|confusing|"
    r"overwhelming|daunting)\b",
    _re.I)
_COPULAR_OPINION = _re.compile(
    r"^(?:the |this |that |it )?[\w' -]{0,40}\b(?:is|are|was|feels|seems)\s+"
    r"(?:a |an |so |really |truly |just |not just |absolutely )?(?:game[- ]?changer|"
    r"exciting|impressive|amazing|powerful|magic|testament|overkill|reality)",
    _re.I)
_FRAMING = _re.compile(
    r"^(?:this|that|it|here) is (?:where|why|how|what|when)\b|^whether\b|"
    r"^the (?:only|best|easiest|simplest|real) way to (?:know|tell|fix|do|find|see|check)\b",
    _re.I)
_COMPARISON = _re.compile(
    r"\b(?:\w+er than|more \w+ than|less \w+ than|fewer \w+ than|"
    r"faster|slower|cheaper|quicker|outperform\w*|"
    r"(?:the )?(?:most|least|fastest|slowest|cheapest|best|worst|highest|"
    r"lowest|biggest|largest|smallest)\b|twice as|in half|by half|"
    r"(?:\d+(?:\.\d+)?\s?x)\b|compared (?:to|with)|versus|vs\.?)", _re.I)
_CAPABILITY = _re.compile(
    r"\b(?:can now|can|cannot|can't|lets you|allows?|supports?|includes?|"
    r"offers?|provides?|features?|is designed to|handles?|works with|"
    r"is compatible|requires?|costs?|is free|are free|free to)\b", _re.I)
_EVENT = _re.compile(
    r"\b(?:released|launched|announced|dropped|shipped|posted|reported|"
    r"published|ended|ending|discontinued|acquired|updated|patched|fixed in|"
    r"went viral|deprecated|raised|banned|added|removed|introduced|"
    r"confirmed|revealed|leaked|sunset|tried|asked|said|wrote|shared|"
    r"complained|indicates?|suggests?|mentioned|landed|went up|shows?|"
    r"recommended|is recommended)\b", _re.I)
# Absolute dates only. Relative hosting words ("today", "yesterday", "this
# week") cannot be checked against evidence, and counting them as a concrete
# specific pushed first-person intent ("I want to challenge that today") into
# the factual branch, where it was flagged as an unsupported claim.
_DATE_WORDS = _re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2}"
    r"|\d{4}-\d{2}-\d{2}\b", re.I)
_VERSION = _re.compile(r"\b(?:v\.?\s?)?\d+(?:\.\d+){1,3}\b")
_MONEY_PCT = _re.compile(r"[$€£¥₹]\s?(?!0\b)\d|\b\d[\d,.]*\s?(?:%|percent|dollars|usd|euros?)\b",
                         _re.I)
_NUM_TOKEN = _re.compile(r"(?<![$\w])\d+(?:[.,]\d+)*|(?<=\$)(?!0\b)\d+(?:[.,]\d+)*")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december")
_FIRST_PERSON_HABIT = _re.compile(
    r"^(?:i|we)(?:'ve| have)?\s+(?:use|used|been using|rely on|switched|own|"
    r"prefer|always|usually|normally|personally)\b|\bmy (?:setup|rig|workflow|"
    r"channel|audience|editor|laptop|machine)\b|\bin my (?:own )?(?:work|experience|"
    r"projects|edits|day-to-day)\b", _re.I)
# A fabricated interview, survey or conversation the evidence cannot contain.
_INTERVIEW = _re.compile(
    r"\b(?:i|we)\s+(?:interviewed|surveyed|polled|spoke\s+(?:to|with)|"
    r"talked\s+(?:to|with)|asked\s+(?:\d+|a\s+few|several|dozens)|emailed|"
    r"called|reached out to|sat down with|chatted with)\b"
    r"|\b(?:told|wrote to|messaged|emailed)\s+(?:me|us)\b"
    r"|\baccording to (?:an?|one|my|our) (?:editor|creator|colleague|friend|"
    r"viewer|subscriber|client|expert|insider|engineer|source)\b"
    r"|\b(?:an?|one) (?:editor|creator|colleague|engineer|insider|expert|"
    r"developer|viewer|subscriber)\s+(?:i|we)\s+(?:spoke|talked|interviewed)",
    _re.I)
# The result of the video's own test, stated as already found.
_ARM = _re.compile(
    r"\b(?:tool\s*\d|(?:the|this|our|my)\s+(?:ai|manual|new|old|first|second|"
    r"third|original|edited|graded|hand[- ]written|human[- ]made|free|paid|"
    r"\$?0|correct|wrong|single|one|\d+)[- ]?[\w-]*\s+(?:version|tool|title|"
    r"thumbnail|workflow|edit|cut|output|result|method|order|setup|approach|"
    r"render|grade|keyer|comp|video|rebuild|rebuilds|replacement|transition)|"
    r"the [\w-]+-(?:graded|generated|edited|"
    r"made|written) (?:version|title|thumbnail|video|edit|cut|output)|"
    r"(?:the|this|our) (?:results?|test|comparison|experiment|side[- ]by[- ]side)|"
    r"this example|both (?:versions|tools|workflows|edits)|the (?:correct|wrong) order|"
    r"(?:the )?(?:old|new) workflow|the ai (?:tool|title|version|edit)|"
    r"the processing time|the (?:[\w-]+ )?method|"
    r"the (?:[\w-]+ )?(?:rebuild|rebuilds|replacement|replica|recreation|remake))\b", _re.I)
_RESULT = _re.compile(
    r"\b(?:shows?|showed|looks?|looked|produced|produces|received|receives|"
    r"ranks?|ranked|performed|performs|outperform\w*|beats?|beat|wins?|won|"
    r"took|takes|saved|saves|cut|cuts|failed|fails|struggled|struggles|"
    r"couldn'?t|could not|lacks?|has a lot of|has (?:visible|noticeable|more|"
    r"fewer|less|no|a smoother|smoother)|offers the|is faster|was faster|"
    r"was (?:slightly |much )?(?:longer|shorter|slower|faster)|"
    r"is better|was better|improved|improves|reduced|reduces|seems to|feels|"
    r"did a|does a|came out|ended up|resulted|delivered|delivers|captured|"
    r"halved|doubled|spent|had (?:three|two|\d+)|got|skipped|looked identical|"
    r"looks identical|matched|matches the|is identical|was identical)\b", _re.I)
_PERSONAL_MEASURE = _re.compile(
    r"\b(?:took|take|takes)\s+(?:me|us)\b|\b(?:i|we)\s+(?:spent|saved|cut|"
    r"measured|timed|clocked|got|had|ended up|found|discovered|noticed)\b|"
    r"\bsaved\s+(?:me|us)\b|\bby the end of\b.{0,40}\b(?:i|we)\s+had\b|"
    r"\b(?:a|the) creator (?:timed|measured|rebuilt|tested|ran|compared|found|"
    r"reproduced|clocked)\b|\bwas (?:shown|reproducible|reproduced|measured|"
    r"timed) (?:at|on|in)\b|^after (?:comparing|testing|timing|running|trying)\b|"
    r"\b(?:occurred|happened|crashed) "
    r"(?:consistently )?at the \d", _re.I)
# The test narrated as already done: "I deleted the Dissolve and rebuilt it",
# "First, I picked three transitions" (real 14B script, 2026-12-03).
_NARRATED_ACT = _re.compile(
    r"^(?:i|we)\s+(?:(?:then|also|first|finally|carefully|quickly|just)\s+)?"
    r"(\w{2,}ed|took|made|built|did|spent|ran|played|opened|picked|tried|got|"
    r"found|saw|went|began|started|tackled|moved|set|put|cut|wrote|drew|chose|"
    r"left|kept|threw|broke|rebuilt|redid|re-?ran)\b", _re.I)
# Present-tense English words that happen to end in "ed". Without this,
# "I need a baseline" / "We need a scorecard" were misread as a narrated past
# action, the honesty gate rejected a perfectly future-tense script, and the
# writer retried the same job forever (measured 2026-12-07: three queued
# script_write.v2 jobs for one idea, all 503).
_PRESENT_TENSE_ED = frozenset({
    "need", "indeed", "seed", "feed", "heed", "speed", "bleed", "breed",
    "shed", "shred", "weed", "wed", "deed", "creed", "greed", "tweed",
    "inbred", "kneed",
})


def _narrated_past_verb(verb: str) -> bool:
    """True when the captured word is a past-tense narration verb."""
    w = (verb or "").lower()
    if w in _PRESENT_TENSE_ED:
        return False
    if not w.endswith("ed"):
        return True  # the explicit irregular list (took, made, built, ...)
    return len(w) - 2 >= 2
# The result of the video's own test stated without a recognisable arm noun:
# "the old phone still works", "it worked on the first try", "the numbers do
# not lie". The arm-noun rule misses a test artifact as subject, or a pronoun
# subject, plus an outcome verb. Future and hedged clauses are the plan.
_TEST_ARTIFACT = _re.compile(
    r"\b(?:phone|detector|rebuild|stream|guess(?:es|ed)?|crop|version|tool|"
    r"workflow|method|approach|render|output|scoreboard?|numbers?|results?|"
    r"test|experiment|comparison|setup|rig|benchmark|project|edit|grade|"
    r"title|thumbnail|video|replica|remake|recreation|transition|keyer|comp|"
    r"sensor)\b", _re.I)
_OUTCOME_VERB = _re.compile(
    r"\b(?:worked|works(?!\s+(?:with|in|on|for|like|because|when|if|than))|"
    r"worked out|succeeds?|succeeded|failed|fails?|won|lost|"
    r"came out on top|comes out on top|nailed|missed|never missed|"
    r"guess(?:es|ed)?\b.{0,20}\bcorrectly|speaks? for itself|"
    r"do(?:es)? not lie|total success|perfect match|clear win|paid off|"
    r"panned out|held up|fell apart|survived|degraded|regressed|"
    r"finished in|rendered in|completed in|came in under|improved|crashed|"
    r"broke|matched|identical|night and day|landed|gave it away|handled|"
    r"never dropped|without dropping|rings? through|saves?|"
    r"saved\s+(?:me|us|you|them)|"
    r"functions?(?!\s+(?:with|in|on|for|like|because|when|if|than))|"
    r"functioned)\b", _re.I)
_PRONOUN_SUBJECT = _re.compile(r"^(?:it|this|that)\b", _re.I)


def states_unrun_result(sentence: str) -> bool:
    """True when a sentence states the video's own test result as already found.

    Deterministic and labelled as a heuristic. It covers the free-prose results
    the arm-noun rule misses: a bare test artifact ("the old phone still
    works"), a pronoun subject ("it worked on the first try") and outcome
    phrases with no digit ("the numbers do not lie"). Future and hedged clauses
    describe the plan and are not results.
    """
    body = _LEAD.sub("", _EIDS.sub("", (sentence or "").strip()))
    for clause in _CLAUSE.split(body):
        clause = clause.strip()
        if (not clause or _HEDGE.search(clause)
                or _re.search(r"\b(?:will|'ll|going to|gonna)\b", clause, _re.I)):
            continue
        if ((_TEST_ARTIFACT.search(clause) or _PRONOUN_SUBJECT.match(clause))
                and _OUTCOME_VERB.search(clause)):
            return True
    return False


_PROMISED_RESULT = _re.compile(
    r"\bwhich \d+ [\w-]+(?: [\w-]+)? (?:produced|changed|broke|failed|"
    r"differ\w*|shifted|crashed|passed)\b", _re.I)
_NOTICE = _re.compile(r"^you(?:'ll| will)? (?:notice|see|find)\b(?! (?:how|whether|if|what|why))",
                      _re.I)
_WORD = _re.compile(r"[^\W_]+", _re.UNICODE)
_CLAUSE = _re.compile(r",\s+(?:but|while|whereas|and|so)\s+|;\s+|\s+[—–]\s+|,\s+(?=while\b)")
_ASSERTS = _re.compile(
    r"\b(?:is|are|was|were|has|have|had|shows?|says?|reports?|\w{3,}ed)\b|"
    r", an? (?:[\w-]+ ){0,2}(?:tool|feature|node|app|plugin|setting|effect|option) "
    r"(?:in|from|for|of)\b", _re.I)
_SCOPE = _re.compile(r"\b(?:all|every|always|never|none|no one|only)\b(?! (?:way|thing|you need|takes))",
                    _re.I)
_TECH_CAPABILITY = _re.compile(
    r"\b(?:ai|model|models|tool|tools|app|apps|software|feature|plugin|node|"
    r"update|version|agent|agents|chatbots?)\b.{0,30}\b(?:enables?|lets|allows?|"
    r"can|cannot|makes? [\w ]{0,20}(?:more|less|faster|easier|cheaper)|"
    r"(?:is|are) making|replaces?|automates?|improves?)\b", _re.I)
_DESIGNED = _re.compile(r"\b(?:is|are|was) designed to|\b(?:lets you|allows you to)\b", _re.I)
# Same event, different words: a source titled "release notes" supports
# "just dropped"; "changelog" is the release notes.
_SYNONYMS = {"dropped": "releas", "launch": "releas", "launched": "releas",
             "shipped": "releas", "changelog": "releas", "notes": "releas",
             "ending": "end", "ends": "end", "ended": "end", "sunset": "end"}
_SOCIAL_HOSTS = ("reddit.com", "x.com", "twitter.com", "facebook.com", "tiktok.com",
                 "instagram.com", "threads.net", "bsky.app")
_PLATFORM_NAMES = {"reddit": "reddit.com", "x": "x.com", "twitter": "x.com",
                   "youtube": "youtube.com", "tiktok": "tiktok.com"}
_STOP_REVIEW = scripts._STOP | {
    "just", "really", "very", "also", "still", "even", "only", "some", "more",
    "most", "many", "much", "each", "every", "your", "you", "our", "we", "now",
    "can", "will", "like", "make", "making", "new", "one", "two", "three",
    "here", "there", "these", "those", "same", "such", "into", "out", "get",
}


def _stems(text: str) -> set[str]:
    """Content words, cut to a 6-letter stem: 'released'/'release' match."""
    return {_SYNONYMS.get(w, w[:6]) for w in _WORD.findall((text or "").lower())
            if len(w) >= 3 and w not in _STOP_REVIEW}


def split_sentences(text: str) -> list[str]:
    clean = " ".join(str(text or "").split())
    return [s.strip() for s in _SPLIT.split(clean) if s.strip()]


def normalize_claim(sentence: str) -> str:
    """The assertion without its spoken framing: leading connectives, evidence
    ids, a trailing ``, making this ...`` aside."""
    text = _EIDS.sub("", sentence.strip())
    text = _LEAD.sub("", text)
    text = _re.sub(r",\s+(?:making|which makes|so) (?:this|it) .*$", ".", text, flags=_re.I)
    text = " ".join(text.split()).strip()
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    if text and text[-1] not in ".!?":
        text += "."
    return text


_COMMON_CAPS = {
    "i", "i'm", "i'll", "i've", "you", "we", "the", "a", "an", "this", "that",
    "it", "its", "and", "but", "or", "so", "if", "in", "on", "at", "to", "for",
    "ai", "ok", "okay", "tool", "step", "beat", "part", "version", "imagine",
    "enter", "with", "by", "from", "after", "before", "when", "while", "both",
    "all", "users", "many", "recent", "multiple", "one", "two", "three",
    "youtubers", "creators", "editors", "viewers", "solo", "most", "some",
}


def _proper_nouns(sentence: str) -> list[str]:
    words = _LEAD.sub("", _EIDS.sub("", sentence)).split()
    out = []
    for i, word in enumerate(words):
        token = word.strip("“”\"'(),.:;!?").removesuffix("'s").removesuffix("’s")
        if not token or token.lower() in _COMMON_CAPS or token.lower() in _MONTHS:
            continue
        acronym = bool(_re.search(r"[a-z][A-Z]|[A-Z]{2,}|\d[A-Za-z]|[A-Za-z]\d", token))
        if i == 0 and not acronym:
            continue  # a sentence-initial capital is grammar, not a name
        if token[0].isupper() or acronym:
            out.append(token)
    return out


def _numbers_in(text: str) -> set[str]:
    return {n.replace(",", "").replace(".", "") for n in _NUM_TOKEN.findall(text or "")}


def _specifics(sentence: str) -> dict:
    clean = _EIDS.sub("", sentence)
    return {
        "numbers": _numbers_in(clean),
        "versions": {v.lstrip("vV. ").replace(".", "") for v in _VERSION.findall(clean)},
        "years": set(scripts._YEAR.findall(clean)),
        "money_pct": bool(_MONEY_PCT.search(clean)),
        "dates": bool(_DATE_WORDS.search(clean)),
        "names": _proper_nouns(clean),
        "comparison": bool(_COMPARISON.search(clean)),
        "capability": bool(_CAPABILITY.search(clean)),
        "event": bool(_EVENT.search(clean)),
    }


def classify_sentence(sentence: str, outcome_supported: bool = False,
                      topic_name: str = "") -> tuple[str, str]:
    """(kind, why) for one spoken sentence. Kinds: question, opinion,
    creative_direction, proposed_experiment, framing (not claims) and factual,
    invented_outcome, fabricated_interview, creator_experience (claims)."""
    raw = _EIDS.sub("", sentence.strip())
    body = _LEAD.sub("", raw)
    if raw.rstrip("\"”'’) ").endswith("?"):
        return "question", "a question asks; it asserts nothing"
    if _INTERVIEW.search(raw):
        return "fabricated_interview", ("reports an interview, survey or "
                                        "conversation no source or creator supplied")
    hedged = bool(_HEDGE.search(body))
    # A hedge covers its own clause only: "X performed better, but your
    # mileage may vary" still states X's result.
    # ... and a future clause ("each row will show") describes the plan.
    firm = [c for c in _CLAUSE.split(body) if c.strip() and not _HEDGE.search(c)
            and not _re.search(r"\b(?:will|'ll|going to|gonna)\b", c, _re.I)]
    if not outcome_supported and not hedged:
        if _NOTICE.search(body) and _RESULT.search(body):
            return "invented_outcome", ("tells the viewer what the test shows "
                                        "before it has been run")
        if _PROMISED_RESULT.search(body):
            return "invented_outcome", ("promises a specific result of a test "
                                        "that has not been run")
    planned = bool(_FUTURE_ACT.search(body) or _TESTING_NOW.search(body)
                   or _TESTING_NOW.search(raw) or _LETS.search(body))
    if planned:
        return "proposed_experiment", "describes what the video will do, not a result"
    if not outcome_supported and firm:
        narrated = _NARRATED_ACT.search(body)
        if (narrated and _narrated_past_verb(narrated.group(1))
                and not _re.match(r"^(?:i|we)\s+(?:hope|think|believe|wanted|"
                                  r"decided to show|used to)\b", body, _re.I)):
            return "invented_outcome", ("narrates the test as already done; it has "
                                        "not been run")
        if any(_PERSONAL_MEASURE.search(c) for c in firm):
            return "invented_outcome", ("states a measurement or result of a "
                                        "test that has not been run")
        if any(_ARM.search(c) and _RESULT.search(c) for c in firm):
            return "invented_outcome", ("states the result of the video's own "
                                        "test before it has been run")
        if any(states_unrun_result(c) for c in firm):
            return "invented_outcome", ("states the result of the video's own "
                                        "test before it has been run")
    if not outcome_supported and not hedged:
        ratio = _RATIO_OUTCOME.search(raw)
        if ratio and (_ARM.search(raw) or _re.search(r"\b(?:i|we|my|our|us)\b", raw, _re.I)):
            return "invented_outcome", (f"states a measured result ('{ratio.group(0)}') "
                                        "of a test that has not been run")
    if _VIEWER_PROMISE.search(body) or _VIEWER_PROMISE.search(raw):
        return "creative_direction", "a promise about the video or a cue to the viewer"
    if _SCENARIO.search(body):
        return "creative_direction", "an imagined viewer scenario"
    if _IMPERATIVE_STEP.search(body):
        return "creative_direction", "an instruction the creator demonstrates on screen"
    if _DEMO.search(body):
        return "creative_direction", "narrates what is on screen during the demonstration"
    if _FRAMING.search(body):
        return "opinion", "framing or a method recommendation, not a checkable fact"
    spec = _specifics(body)
    concrete = (spec["numbers"] or spec["versions"] or spec["years"]
                or spec["money_pct"] or spec["dates"])
    if len(_re.findall(r"[A-Za-z]", body)) < len(body) * 0.4:
        # Not English: the sentence patterns above cannot read it, so it is
        # checked against the sources like any other assertion.
        return "factual", "checked against the sources (non-English sentence)"
    if _FIRST_PERSON_HABIT.search(body) and not concrete:
        return "creator_experience", "the creator's own practice; only they can confirm it"
    topic = _stems(topic_name)
    names = [n for n in spec["names"] if not (_stems(n) and _stems(n) <= topic)]
    if _re.match(r"^(?:i|we|my|our)\b", body, _re.I) and not concrete and not names:
        return "opinion", "the creator's own view or framing"
    if _COPULAR_OPINION.search(body) and not concrete:
        return "opinion", "an evaluation, not a checkable fact"
    if (_OPINION.search(body) and not concrete and not spec["comparison"]
            and not spec["event"] and not names
            and not (spec["names"] and _DESIGNED.search(body))):
        return "opinion", "an evaluation, not a checkable fact"
    if _SCOPE.search(body) and _ASSERTS.search(body):
        return "factual", "a claim about scope ('all', 'only', 'every') a source must support"
    if _TECH_CAPABILITY.search(body):
        return "factual", "a capability a source must confirm"
    if concrete or spec["event"] or spec["comparison"] or (
            names and (spec["capability"] or _ASSERTS.search(body))) or (
            spec["names"] and _DESIGNED.search(body)):
        return "factual", "asserts something a source can confirm or contradict"
    return "framing", "general framing without a checkable specific"


def _record_text(record: dict) -> str:
    url = str(record.get("url") or record.get("source_url") or "")
    title = str(record.get("title") or "")
    slug = ""
    if url:
        # A thread whose title was stored as its URL still says what it is
        # about in its slug ("davinci_resolve_2121_release_notes").
        slug = " ".join(_re.split(r"[/_\-?=&.:]+", url.split("://", 1)[-1]))
    if title.startswith("http"):
        title = ""
    published = str(record.get("published_at") or "")[:10]
    dated = ""
    if _re.match(r"\d{4}-\d{2}-\d{2}", published):
        year, month, day = published.split("-")
        dated = f"{published} {_MONTHS[int(month) - 1]} {int(day)} {year}"
    return f"{title} {record.get('summary') or ''} {slug} {dated}".strip()


def _excerpt(stems: set[str], text: str) -> str:
    best, score = "", -1.0
    for part in split_sentences(text) or [text]:
        s = len(_stems(part) & stems) / (len(stems) or 1)
        if s > score:
            best, score = part, s
    return best[:300]


def _authority(record: dict) -> str:
    """The stored authority class, except that a forum or social post is a
    social source whatever the collector labelled it."""
    url = str(record.get("url") or record.get("source_url") or "").lower()
    host = url.split("://", 1)[-1].split("/", 1)[0].removeprefix("www.").removeprefix("old.")
    if any(host == h or host.endswith("." + h) for h in _SOCIAL_HOSTS):
        return "social"
    return scripts._authority(record)


def _names_platform(sentence: str, record: dict) -> bool:
    """The claim is ABOUT a post on this platform ("a user on Reddit tried"),
    so the post itself is its primary source."""
    url = str(record.get("url") or record.get("source_url") or "").lower()
    words = set(_WORD.findall(sentence.lower()))
    return any(name in words and host in url for name, host in _PLATFORM_NAMES.items()
               if name != "x" or _re.search(r"\bon X\b|\bX posts?\b", sentence))


def _source_view(record: dict) -> dict:
    return {
        "id": record.get("id"), "title": (record.get("title") or "")[:200],
        "url": record.get("url") or record.get("source_url"),
        "authority": _authority(record),
        "published_at": record.get("published_at"),
    }


def _match(sentence: str, text: str, topic: set[str]) -> dict:
    """How a source text relates to one claim: shared content (beyond the
    topic's own name), which specifics it confirms, and contradictions."""
    clean = _EIDS.sub("", sentence)
    spec = _specifics(clean)
    claim_all = _stems(normalize_claim(clean))
    claim = claim_all - topic
    src = _stems(text)
    src_words = set(_WORD.findall(text.lower()))
    shared = claim & src
    src_nums = _numbers_in(text)
    claim_nums = spec["numbers"]
    small = {n for n in claim_nums if len(n) == 1}
    nums_ok = claim_nums & src_nums
    nums_missing = claim_nums - src_nums - (small if spec["versions"] else set())
    versions_ok = spec["versions"] & src_nums
    src_versions = {v.replace(".", "") for v in _VERSION.findall(text)}
    version_conflict = bool(spec["versions"]) and bool(src_versions) and not versions_ok
    src_years = set(scripts._YEAR.findall(text))
    year_conflict = bool(spec["years"]) and bool(src_years) and not (spec["years"] & src_years)
    names = spec["names"]
    found = [n for n in names
             if set(_WORD.findall(n.lower())) <= src_words
             or n.lower().replace(" ", "") in text.lower().replace(" ", "")]
    # A negation contradicts the claim only when it sits next to the words the
    # two share. Testing the whole source made any unrelated "not"/"never"
    # anywhere in a long article mark an exact-match claim as DISPUTED
    # (measured: a sentence quoted verbatim from the source, flagged opposite).
    window = text
    for stem in sorted(shared, key=len, reverse=True):
        idx = text.lower().find(stem.lower())
        if idx >= 0:
            window = text[max(0, idx - 120): idx + 120]
            break
    negated = bool(scripts._CLAIM_NEGATION.search(clean)) != bool(
        scripts._NEGATION.search(window))
    clauses = [c for c in _CLAUSE.split(normalize_claim(clean)) if c.strip()]
    clause_overlap = max(
        (len((_stems(c) - topic) & src) / (len(_stems(c) - topic) or 1) for c in clauses),
        default=0.0)
    return {
        "overlap": round(len(shared) / (len(claim) or 1), 3), "shared": len(shared),
        "clause_overlap": round(clause_overlap, 3),
        "shared_all": len(claim_all & src), "nums_ok": nums_ok,
        "nums_missing": nums_missing, "versions_ok": versions_ok,
        "version_conflict": version_conflict, "year_conflict": year_conflict,
        "names": names, "names_found": found,
        "names_specific": [n for n in found if not (_stems(n) and _stems(n) <= topic)],
        "negated": negated,
    }


def _relevant(m: dict) -> bool:
    """A source is about this claim only when it shares the claim's own
    content (not just the topic's name) or confirms one of its specifics."""
    return ((m["shared"] >= 2 and m["overlap"] >= 0.3)
            or bool(m["versions_ok"])
            or (bool(m["nums_ok"] - {n for n in m["nums_ok"] if len(n) == 1})
                and m["shared_all"] >= 1)
            or (bool(m["names_specific"]) and m["shared_all"] >= 1)
            or (bool(m["names_found"]) and m["shared_all"] >= 2))


def _correction(status: str, kind: str, sentence: str, excerpt: str) -> str:
    claim = normalize_claim(sentence)
    lowered = claim[0].lower() + claim[1:] if claim else claim
    if kind == "invented_outcome":
        return ("Say what the test will check instead of its result, e.g. "
                f"\"We'll see whether {lowered.rstrip('.')}.\" Once you have run "
                "it, record the real outcome.")
    if kind == "fabricated_interview":
        return ("Remove the interview, or replace it with a quote from a stored "
                "source; if you really spoke to this person, mark it creator-supplied.")
    if kind == "creator_experience":
        return "Confirm this is true for you, then mark it personally verified."
    if status == "SUPPORTED":
        return ""
    if status == "DISPUTED" and excerpt:
        return f"Match what the source says: \"{excerpt[:200]}\""
    if status == "PARTIALLY_SUPPORTED" and excerpt:
        return f"Keep to what the source states: \"{excerpt[:200]}\""
    if status == "PARTIALLY_SUPPORTED":
        return ("Only the source's link and date are stored: open it, confirm the "
                "part it does not show, or narrow the sentence to what it shows.")
    if status == "CREATOR_VERIFICATION_REQUIRED":
        return "Check it while recording and mark it personally verified, or attach a source."
    return ("Attach a source that states this, say it as your own view "
            "(\"In my experience…\"), or remove it.")


def claim_id(sentence: str, location: str = "") -> str:
    return "c" + _hashlib.sha1(f"{location}|{' '.join(sentence.split())}".encode()).hexdigest()[:10]


_AUTHORITY_RANK = {"official": 0, "authoritative": 1, "news": 2, "video": 3, "social": 4}


def review_sentence(sentence: str, records: list[dict], *, kind: str | None = None,
                    why: str = "", cited_ids: list[str] | None = None,
                    topic_name: str = "", outcome_supported: bool = False,
                    location: str = "") -> dict | None:
    """One claim row for ``sentence``, or None when it is not a claim."""
    if kind is None:
        kind, why = classify_sentence(sentence, outcome_supported, topic_name)
    if kind not in FACTUAL_KINDS:
        return None
    topic = _stems(topic_name)
    labelled = [r for r in records or [] if r.get("id")]
    cited = set(cited_ids or [])
    scored = []
    for record in labelled:
        text = _record_text(record)
        m = _match(sentence, text, topic)
        if _relevant(m):
            scored.append((record, text, m))
    scored.sort(key=lambda x: (
        -(len(x[2]["nums_ok"]) + len(x[2]["names_specific"]) + len(x[2]["versions_ok"])),
        -x[2]["overlap"], x[0]["id"] not in cited,
        _AUTHORITY_RANK.get(_authority(x[0]), 5)))
    spec = _specifics(sentence)
    status, explanation, best = "UNSUPPORTED", "", None
    if kind in ("invented_outcome", "fabricated_interview"):
        explanation = why
        scored = []
    elif kind == "creator_experience":
        status, explanation = "CREATOR_VERIFICATION_REQUIRED", why
    elif not scored:
        explanation = "no stored source states this"
        if spec["numbers"] or spec["money_pct"]:
            explanation = "no stored source states this figure"
        elif spec["versions"] or spec["years"] or spec["dates"]:
            explanation = "no stored source states this date or version"
        elif spec["comparison"]:
            explanation = "no stored source supports this comparison"
        elif spec["capability"]:
            explanation = "no stored source confirms this capability"
    else:
        best = scored[0]
        # Several sources may each confirm part: judge the claim against what
        # they say together, show the strongest one.
        union = " ".join(t for _r, t, _m in scored)
        m = _match(sentence, union, topic)
        authorities = {"news" if _names_platform(sentence, r) else _authority(r)
                       for r, _t, _m in scored}
        if m["negated"] and m["overlap"] >= 0.5:
            status, explanation = "DISPUTED", "the source states the opposite"
        elif m["version_conflict"] and m["shared"] >= 1:
            status, explanation = "DISPUTED", "the source names a different version"
        elif m["year_conflict"] and m["overlap"] >= 0.5:
            status, explanation = "DISPUTED", "the source gives a different year"
        elif m["nums_missing"] or (spec["money_pct"] and not m["nums_ok"]):
            status = "UNSUPPORTED"
            explanation = ("a source is about this, but none states "
                           f"{', '.join(sorted(m['nums_missing'])) or 'the figure'}")
        elif spec["comparison"] and m["overlap"] < 0.5:
            status, explanation = "UNSUPPORTED", "no source makes this comparison"
        elif m["clause_overlap"] < 0.25:
            # Only the name or the version matches: the source is about the
            # subject, not about what this sentence says of it.
            status = "UNSUPPORTED"
            explanation = ("a source mentions "
                           + (", ".join((m["names_found"] or sorted(m["versions_ok"]))[:2]) or "the subject")
                           + ", but not what this sentence says about it")
        elif [n for n in m["names"] if n not in m["names_found"]
              and not (_stems(n) and _stems(n) <= topic)]:
            missing = [n for n in m["names"] if n not in m["names_found"]]
            status = "UNSUPPORTED"
            explanation = f"no source names {', '.join(missing[:2])}"
        elif _SCOPE.search(sentence) and m["overlap"] < 0.8:
            status = "UNSUPPORTED"
            explanation = ("a claim about all/every/only needs a source that says "
                           f"so; the sources cover {m['overlap']:.0%} of it")
        elif m["overlap"] >= 0.6:
            status, explanation = "SUPPORTED", f"the source states this ({m['overlap']:.0%} of its terms)"
        else:
            status = "PARTIALLY_SUPPORTED"
            missing = [n for n in m["names"] if n not in m["names_found"]]
            explanation = (f"a source confirms part of it ({m['overlap']:.0%} of its terms"
                           + (f"; it does not name {', '.join(missing[:2])}" if missing else "")
                           + ")")
        if status == "SUPPORTED" and authorities <= {"video", "social"}:
            status = "PARTIALLY_SUPPORTED"
            explanation = ("only a video or social post says this; confirm it "
                           "against an official or news source")
        if status == "SUPPORTED" and scripts._CURRENT.search(sentence):
            age = scripts._age_days(scripts._parse_time(best[0].get("published_at")))
            if age is not None and age > scripts.FRESHNESS_DAYS:
                status = "UNSUPPORTED"
                explanation = f"the source is {age} days old; the claim says it is current"
    view, excerpt, others = None, "", []
    if best is not None:
        # The excerpt is what the source SAYS (title, summary), never the
        # URL slug used to match it; a link-only source has no excerpt.
        title = str(best[0].get("title") or "")
        said = f"{'' if title.startswith('http') else title}. {best[0].get('summary') or ''}".strip(" .")
        excerpt = _excerpt(_stems(sentence), said) if said else ""
        view = {**_source_view(best[0]),
                "relation": "contradicts" if status == "DISPUTED" else "supports"}
        others = [r["id"] for r, _t, _m in scored[1:4]]
    row = {
        "id": claim_id(sentence, location),
        "text": sentence, "sentence": sentence,
        "normalized": normalize_claim(sentence),
        "kind": kind, "location": location,
        "status": status, "reason": explanation, "explanation": explanation,
        "source": view, "excerpt": excerpt, "related_source_ids": others,
        "source_ids": ([view["id"]] + others) if view else [],
        "evidence_overlap": best[2]["overlap"] if best else 0.0,
        "source_authority": view["authority"] if view else None,
        "validator": REVIEW_VERSION,
    }
    row["correction"] = _correction(status, kind, sentence, excerpt)
    return row


def script_sentences(script: dict) -> list[tuple[str, str]]:
    """(location, sentence) for every spoken or stated sentence of a script."""
    out: list[tuple[str, str]] = []
    for field in ("hook", "why_now"):
        for s in split_sentences((script or {}).get(field) or ""):
            out.append((field, s))
    for i, beat in enumerate((script or {}).get("narrative") or []):
        for s in split_sentences((beat or {}).get("narration") or ""):
            out.append((f"beat:{i}", s))
    for s in split_sentences((script or {}).get("payoff") or ""):
        out.append(("payoff", s))
    return out


def _as_labelled(records: list[dict]) -> list[dict]:
    if records and all(r.get("id") for r in records):
        return records
    return scripts._labelled(records or [])


def review_script(script: dict, records: list[dict], *, topic_name: str = "",
                  concept: dict | None = None, plan: dict | None = None,
                  previous: list[dict] | None = None) -> dict:
    """Claim-level review of the whole current script.

    Returns ``{"claims": [...], "excluded": {kind: n}, "version"}``. A sentence
    reviewed before with the same text keeps its row (and the creator's
    decision on it); identical sentences are reviewed once. Plan facts a beat
    used are tried first as its sources."""
    concept = concept or {}
    outcome_ok = concept.get("experiment_status") in _OUTCOME_OK
    labelled = _as_labelled(records)
    keep = {(c.get("sentence") or c.get("text") or "").strip(): c
            for c in previous or [] if c.get("validator") == REVIEW_VERSION}
    beat_facts: dict[str, list[str]] = {}
    facts = (plan or {}).get("facts") or []
    for i, beat in enumerate((script or {}).get("structure") or []):
        ids: list[str] = []
        for fid in (beat or {}).get("fact_ids") or []:
            try:
                ids += facts[int(str(fid).lstrip("f")) - 1].get("source_ids") or []
            except (ValueError, IndexError):
                continue
        beat_facts[f"beat:{i}"] = ids
    claims: list[dict] = []
    excluded: dict[str, int] = {}
    seen: set[str] = set()
    for location, sentence in script_sentences(script):
        if sentence in seen:
            continue
        seen.add(sentence)
        if sentence in keep:
            claims.append({**keep[sentence], "location": location})
            continue
        kind, why = classify_sentence(sentence, outcome_ok, topic_name)
        if kind == "framing":
            sourced = review_sentence(sentence, labelled, kind="factual", why=why,
                                      cited_ids=beat_facts.get(location),
                                      topic_name=topic_name, location=location)
            if sourced and sourced["status"] == "SUPPORTED":
                claims.append(sourced)
                continue
        if kind not in FACTUAL_KINDS:
            excluded[kind] = excluded.get(kind, 0) + 1
            continue
        row = review_sentence(sentence, labelled, kind=kind, why=why,
                              cited_ids=beat_facts.get(location),
                              topic_name=topic_name, outcome_supported=outcome_ok,
                              location=location)
        if row:
            claims.append(row)
    return {"claims": claims, "excluded": excluded, "version": REVIEW_VERSION}


def revalidate_claim(claim: dict, records: list[dict], *, text: str | None = None,
                     evidence_ids: list[str] | None = None, topic_name: str = "",
                     concept: dict | None = None) -> dict:
    """Review ONE claim again, optionally with corrected text or extra cited
    evidence. A corrected sentence that is no longer a factual assertion
    comes back with ``not_a_claim: True`` so the caller can drop it."""
    sentence = (text or claim.get("sentence") or claim.get("text") or "").strip()
    outcome_ok = (concept or {}).get("experiment_status") in _OUTCOME_OK
    labelled = _as_labelled(records)
    cited = list(evidence_ids or []) + list(claim.get("source_ids") or [])
    kind, why = classify_sentence(sentence, outcome_ok, topic_name)
    if kind not in FACTUAL_KINDS:
        return {**claim, "id": claim.get("id") or claim_id(sentence),
                "text": sentence, "sentence": sentence,
                "normalized": normalize_claim(sentence), "kind": kind,
                "not_a_claim": True, "explanation": why, "reason": why,
                "validator": REVIEW_VERSION}
    if evidence_ids:
        # Attached evidence is checked like any other source; it is only
        # tried first, never trusted.
        labelled = sorted(labelled, key=lambda r: r.get("id") not in evidence_ids)
    row = review_sentence(sentence, labelled, kind=kind, why=why, cited_ids=cited,
                          topic_name=topic_name, outcome_supported=outcome_ok,
                          location=claim.get("location") or "")
    row["id"] = claim.get("id") or row["id"]
    return row
