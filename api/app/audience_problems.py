"""Audience problem map, extracted deterministically from stored evidence.

The map groups the problem language audiences actually use — verbatim phrases
from titles and summary sentences — into problems, counts how often each is
raised, and says whether stored factual coverage answers it. One optional,
bounded model pass may rephrase the creative opportunity; if it fails the
deterministic phrasing is kept, and no problem or metric is ever fabricated.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request

from . import db
from .ai import run_ai
from .competitor_intel import evidence_records
from .config import settings
from .references import _owned
from .users import current_user

router = APIRouter(tags=["intel"])

MAX_EVIDENCE = 200
MAX_PROBLEMS = 12
MAX_LANGUAGE = 5
MAX_EVIDENCE_IDS = 12

# Providers whose records are audience observation, not publisher fact.
_AUDIENCE_PROVIDERS = frozenset({
    "reddit", "stackexchange", "github_issues", "quora", "quora_indexed",
    "socialcrawl", "youtube_comments", "x", "tiktok", "instagram",
})
_PROBLEM_CUE = re.compile(
    r"\b(i can't|i cannot|i'm struggling|i am struggling|struggling with|"
    r"how do i|how can i|how do we|is there a way|anyone know|anyone else|"
    r"looking for|i need|i want to|why does|why is|why do|help me|please help|"
    r"doesn't work|not working|failed to|error|issue with|problem with|"
    r"stuck on|confused about|no idea|where can i|what's the best|which is better|"
    r"can someone explain|explain like i'm)\b", re.I)
_FIRST_PERSON = re.compile(r"\b(i|me|my|we|our)\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")

PHRASE_SCHEMA = {
    "type": "object",
    "properties": {
        "opportunities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "problem": {"type": "string", "minLength": 1},
                    "opportunity": {"type": "string", "minLength": 1},
                },
                "required": ["problem", "opportunity"],
            },
        },
    },
    "required": ["opportunities"],
}
_PHRASE_SYSTEM = (
    "You are a creator-intelligence editor. Rephrase each audience problem as "
    "one concrete creative opportunity for a short video. Use only the problem "
    "given; invent no metric, source or quote. Return JSON only."
)


# --- deterministic extraction ---------------------------------------------

def _normalize(text) -> str:
    return " ".join(str(text or "").lower().split())


def _words(text) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2}


def _candidates(record):
    """Verbatim problem phrases from one record's title and summary."""
    out = []
    title = str(record.get("title") or "").strip()
    if title and (title.endswith("?") or _PROBLEM_CUE.search(title)):
        out.append(title)
    summary = str(record.get("summary") or "").strip()
    for sentence in _SENTENCE.split(summary):
        sentence = sentence.strip()
        if 8 <= len(sentence) <= 240 and (
                _PROBLEM_CUE.search(sentence)
                or ("?" in sentence and _FIRST_PERSON.search(sentence))):
            out.append(sentence)
    return out[:4]


def _cluster(candidates):
    """Greedy token-overlap clusters. A heuristic, labelled as such."""
    clusters = []
    for cand in sorted(candidates,
                       key=lambda c: (c.get("published_at") or "", c["text"])):
        tokens = _words(cand["text"])
        best = None
        for cluster in clusters:
            overlap = len(tokens & cluster["tokens"])
            if overlap >= 2 or (tokens and overlap / max(len(tokens), 1) >= 0.5):
                best = cluster
                break
        if best is None:
            best = {"tokens": set(), "items": []}
            clusters.append(best)
        best["tokens"] |= tokens
        best["items"].append(cand)
    return clusters


def _coverage(tokens, evidence):
    """How many stored official/authoritative/news records answer a problem."""
    if not tokens:
        return 0
    covered = 0
    for item in evidence:
        if item.get("authority") not in ("official", "authoritative", "news"):
            continue
        text = f"{item.get('title') or ''} {item.get('summary') or ''}"
        overlap = len(tokens & _words(text))
        if overlap >= 2 or overlap / len(tokens) >= 0.5:
            covered += 1
    return covered


def _language(items):
    out, seen = [], set()
    for item in sorted(items,
                       key=lambda i: (i.get("published_at") or "", i["text"]),
                       reverse=True):
        text = item["text"]
        if text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= MAX_LANGUAGE:
            break
    return out


def _opportunity(statement, mentions, covered):
    if covered:
        return (f'Make "{statement}" the whole video: {mentions} audience item(s) '
                f"raised it and {covered} stored source(s) already address it.")
    return (f'Answer "{statement}" directly: {mentions} audience item(s) raised it '
            "and no stored factual source covers it yet.")


def _apply_phrasing(problems, phrasing):
    if not phrasing:
        return problems
    for problem in problems:
        text = phrasing.get(_normalize(problem["problem"]))
        if text:
            problem["creative_opportunity"] = text
    return problems


def build_problem_map(evidence, phrasing=None):
    """Group audience problem language into a deterministic problem map."""
    evidence = list(evidence or [])
    candidates = []
    for record in evidence:
        if (record.get("provider") not in _AUDIENCE_PROVIDERS
                and not _PROBLEM_CUE.search(str(record.get("title") or ""))
                and not _PROBLEM_CUE.search(str(record.get("summary") or ""))):
            continue
        for text in _candidates(record):
            candidates.append({
                "text": text, "evidence_id": record.get("fingerprint"),
                "provider": record.get("provider"),
                "source_url": record.get("source_url"),
                "published_at": record.get("published_at"),
            })
    problems = []
    for cluster in _cluster(candidates)[:MAX_PROBLEMS]:
        items = cluster["items"]
        statement = min((i["text"] for i in items), key=lambda t: (len(t), t))
        covered = _coverage(cluster["tokens"], evidence)
        ids, seen = [], set()
        for item in items:
            evidence_id = item.get("evidence_id")
            if evidence_id and evidence_id not in seen:
                seen.add(evidence_id)
                ids.append(evidence_id)
        problems.append({
            "problem": statement,
            "evidence_ids": ids[:MAX_EVIDENCE_IDS],
            "frequency_signal": {
                "mentions": len(items),
                "evidence_items": len(ids),
                "providers": sorted({i["provider"] for i in items if i.get("provider")}),
                "distinct_sources": len({i.get("source_url") for i in items
                                         if i.get("source_url")}),
            },
            "audience_language": _language(items),
            "underserved": len(ids) >= 2 and covered == 0,
            "creative_opportunity": _opportunity(statement, len(items), covered),
        })
    return _apply_phrasing(problems, phrasing) if phrasing else problems


# --- optional bounded phrasing pass ---------------------------------------

def phrase_opportunities(user, problems, topic_name=None):
    """One bounded model call; None on any failure (never raises)."""
    if not problems:
        return None
    lines = "\n".join(f"- {problem['problem']}" for problem in problems)
    context = f" for the topic \"{topic_name}\"" if topic_name else ""
    prompt = ("Audience problems extracted from stored evidence:\n" + lines
              + f"\nRephrase each as one concrete creative opportunity for a short "
              f"video{context}.")
    try:
        result, fallback = run_ai(
            user, "intel", "audience_opportunity", _PHRASE_SYSTEM, prompt,
            PHRASE_SCHEMA, model=settings.creative_model or settings.script_model or None)
    except Exception:  # noqa: BLE001 - a model failure degrades, never fabricates
        return None
    if fallback or not isinstance(result, dict):
        return None
    out = {}
    for item in result.get("opportunities") or []:
        if not isinstance(item, dict):
            continue
        key = _normalize(item.get("problem"))
        text = str(item.get("opportunity") or "").strip()
        if key and text:
            out[key] = text[:400]
    return out or None


# --- stored data ----------------------------------------------------------

def load_topic_evidence(topic_id, limit=MAX_EVIDENCE):
    rows = db.read(
        "SELECT provider, method, source_url, external_id, title, summary, published_at, "
        "retrieved_at, fingerprint FROM evidence_items WHERE topic_id = %s "
        "ORDER BY retrieved_at DESC LIMIT %s",
        (topic_id, limit),
    )
    return evidence_records(rows)


# --- endpoint -------------------------------------------------------------

@router.get("/intel/audience-problems")
def audience_problems(request: Request, topic_id: str | None = None,
                       rewrite: bool = False):
    user = current_user(request)
    if not topic_id:
        raise HTTPException(422, "topic_id is required")
    row = db.read("SELECT name, channel_id FROM topics WHERE id = %s", (topic_id,))
    if not row:
        raise HTTPException(404, "topic not found")
    topic_name = row[0][0]
    topic_channel = str(row[0][1]) if row[0][1] else None
    if topic_channel:
        with db.session() as conn:
            with conn.cursor() as cur:
                if not _owned(cur, user["id"], topic_channel):
                    raise HTTPException(404, "topic not found")
    elif user["role"] != "admin":
        raise HTTPException(403, "admin role required")
    problems = build_problem_map(load_topic_evidence(topic_id))
    if rewrite:
        problems = _apply_phrasing(
            problems,
            phrase_opportunities({"id": user["id"]}, problems, topic_name))
    return {"topic_id": topic_id, "items": problems}
