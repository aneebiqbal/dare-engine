"""Audience demand signals.

Relevance is not demand. An article *about* Python does not prove that anyone
wants another Python tutorial. A demand signal is an observed audience question
or problem, retrieved from a permitted source, with full provenance and an
honest classification:

    OBSERVED_DEMAND          a person explicitly asked for help or knowledge
    INDIRECT_DEMAND_SIGNAL   a reported change/problem that implies an unmet need
    EDITORIAL_HYPOTHESIS     the pipeline's own inference (not from a source)
    INSUFFICIENT_EVIDENCE    too weak to use; counted, never turned into demand

Extraction is deterministic. A single unrelated article never becomes demand.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re

from . import connectors, db

# Question-shaped queries. A topic search returns tutorials and news; these ask
# the sources for the audience's own words. ("{topic} problem" was dropped: on
# YouTube it matched songs titled "Problem", observed 2026-12-03.)
QUESTION_QUERIES = (
    '"how do I" {topic}',
    "{topic} not working",
    "{topic} question",
    "{topic} help",
)

# A direct request for help or knowledge. These are audience questions, not
# news headlines. ``how to`` is included: a "How to play the N64 on a new TV"
# title is a viewer asking a question, and the old pattern (which required
# "how do I") missed most real question-shaped titles. Off-topic questions are
# dropped by ``is_relevant`` before they can become a signal.
_QUESTION = re.compile(
    r"\b(ask hn|tell hn|how (do|can|to) (i|you)|how to\b|how do you|"
    r"why (is|are|does|do|did|can't|cannot)|"
    r"what (is|are|should|happens|happened) .{0,40}\?|looking for|anyone know|"
    r"help (me|with)|struggling with|problem with|issue with|should i\b|"
    r"can (i|you|we)\b|is it (possible|safe|legal|worth|normal)\b)\b",
    re.I,
)
# A reported change, failure or friction that implies someone needs a solution.
_INDIRECT = re.compile(
    r"\b(deprecat|breaking change|break(s|ing)? .{0,20}\b|no longer|"
    r"shut(ting| down)|end of life|eol|migration|"
    r"replac(e|ed|ing) .{0,30}\b|workaround|bugs?|crash(es|ed|ing)?|freez(e|es|ing)|"
    r"error (code|message|when|on|after)|broken|not working|fails? to|"
    r"feature request|add support for|"
    r"outage|limitation|does not work|doesn't work|alternative to)\b",
    re.I,
)
# A question mark in a short title is a weak but real signal.
_QUESTION_MARK = re.compile(r"\?\s*$")

SIGNAL_LIMIT = 24


def classify(record: dict) -> str:
    """Classify one retrieved record. Deterministic; a labelled heuristic."""
    title = record.get("title") or ""
    summary = record.get("summary") or ""
    text = f"{title} {summary}"
    if _QUESTION.search(text):
        return "OBSERVED_DEMAND"
    if _QUESTION_MARK.search(title) and len(title) < 140:
        return "OBSERVED_DEMAND"
    if _INDIRECT.search(text):
        return "INDIRECT_DEMAND_SIGNAL"
    return "INSUFFICIENT_EVIDENCE"


def subject_of(record: dict) -> str:
    return (record.get("title") or "").strip()[:200]


def question_of(record: dict) -> str | None:
    title = (record.get("title") or "").strip()
    if _QUESTION_MARK.search(title):
        return title
    match = _QUESTION.search(f"{title} {record.get('summary') or ''}")
    if match:
        return title
    return None


def topic_terms(topic) -> set[str]:
    """Stemmed subject words of a topic (dict with name/keywords, or text)."""
    from .trending import content_stems

    if isinstance(topic, dict):
        texts = [topic.get("name") or "", *(topic.get("keywords") or [])]
    else:
        texts = [str(topic or "")]
    terms: set[str] = set()
    for text in texts:
        if isinstance(text, str):
            terms |= content_stems(text)
    return terms


def is_relevant(record: dict, terms: set[str]) -> bool:
    """The record names the subject: it shares a stemmed subject word with the
    topic. A question about something else is not demand for this topic."""
    if not terms:
        return True
    from .trending import content_stems

    text = f"{record.get('title') or ''} {record.get('summary') or ''}"
    return bool(content_stems(text) & terms)


SOURCE_LABELS = {
    "youtube": "YouTube title",
    "youtube_comments": "YouTube comment under a top video",
    "reddit": "Reddit (official API)",
    "quora_indexed": "Quora (indexed via Brave; not an official Quora API)",
    "github_issues": "GitHub issue (public search)",
    "brave": "Web (Brave Search)",
}


def extract(records: list[dict], topic=None) -> list[dict]:
    """Turn retrieved records into classified demand signals.

    INSUFFICIENT_EVIDENCE records are counted by the caller but not stored: they
    are the honest denominator, not content. With ``topic`` (a topic dict or
    its name), a record that does not name the subject is not demand for it.
    """
    signals = []
    seen = set()
    terms = topic_terms(topic) if topic else set()
    for record in records:
        if terms and not is_relevant(record, terms):
            continue
        classification = classify(record)
        if classification == "INSUFFICIENT_EVIDENCE":
            continue
        url = record.get("source_url") or ""
        fp = hashlib.sha256(f"demand:{url}".encode()).hexdigest()
        if fp in seen:
            continue
        seen.add(fp)
        signals.append({
            "provider": record.get("provider"),
            "method": record.get("method"),
            "source_url": url,
            "subject": subject_of(record),
            "question": question_of(record),
            "audience_relevance": None,
            "classification": classification,
            "evidence": {
                "title": record.get("title"),
                "summary": (record.get("summary") or "")[:400],
                "published_at": record.get("published_at"),
                # The ORIGINAL retrieval time (a reused record keeps its own).
                "retrieved_at": record.get("retrieved_at"),
                "reused": bool(record.get("reused")) or None,
                "source_label": SOURCE_LABELS.get(record.get("provider") or ""),
                # Engagement the source reported; absent means not reported.
                **{
                    dst: record[src]
                    for src, dst in (
                        ("views", "views"), ("view_count", "views"),
                        ("likes", "likes"), ("like_count", "likes"),
                        ("comments", "comments"), ("comment_count", "comments"),
                        ("reactions", "reactions"),
                    )
                    if isinstance(record.get(src), int)
                },
            },
            "limitations": (
                "a single source; not corroborated"
                if classification == "INDIRECT_DEMAND_SIGNAL"
                else None
            ),
            "fingerprint": fp,
        })
        if len(signals) >= SIGNAL_LIMIT:
            break
    return signals


def retrieve(topic: dict, timeout: int = 10) -> list[dict]:
    """Ask the permitted sources for audience questions, then classify them."""
    records: list[dict] = []
    seen: set[str] = set()
    for shape in QUESTION_QUERIES:
        query = shape.format(topic=(topic.get("name") or "").strip())
        if not query.strip() or query in seen:
            continue
        seen.add(query)
        # YouTube only. Hacker News was removed from every research path by
        # owner decision; a disabled provider is never asked, not even here.
        try:
            records.extend(connectors.youtube_search(query, timeout=timeout) or [])
        except Exception:
            continue
    return extract(records, topic)


# --- hidden-opportunity discovery ------------------------------------------------
# Free first, bounded, labelled. Each lane runs only when it can answer:
#   titles            question-shaped titles among records already retrieved (free)
#   youtube_comments  questions under the top 2 retrieved YouTube videos
#                     (commentThreads.list, 1 unit each; no author kept)
#   reddit            Reddit search, when app credentials are configured
#   quora_indexed     Quora questions through Brave's index, when Brave is keyed
#   github_issues     GitHub issue search (keyless) for software/tool topics only
# No lane spends a YouTube search (100 units). Hacker News is never asked.

COMMENT_VIDEOS = 2
DISCOVER_SECONDS = 20.0


def _question_query(name: str) -> str:
    return f"how to {name}"


def discover(topic: dict, records: list[dict] | None = None, *, timeout: int = 8,
             budget_seconds: float = DISCOVER_SECONDS, allow_youtube: bool = True) -> dict:
    """Audience questions and problems for ``topic`` from every permitted lane.

    ``allow_youtube=False`` (YouTube already failed this run) skips the
    comment lane; titles already retrieved are still read.

    Returns ``{"signals": [...], "sources": [{source, label, outcome, found,
    detail}]}``. Lanes run side by side and are waited for at most
    ``budget_seconds``; a late lane is reported, never waited on."""
    from concurrent.futures import ThreadPoolExecutor, wait

    from .keys import resolve_many

    name = " ".join(re.sub(r"[?!\"“”]", " ", topic.get("name") or "").split())
    records = list(records or [])
    sources: list[dict] = []
    if not name:
        return {"signals": [], "sources": sources}
    try:
        keys = resolve_many(("youtube", "reddit_client", "reddit_secret", "brave"))
    except Exception:  # noqa: BLE001 - a key store problem means "not configured"
        keys = {}

    lanes: dict[str, object] = {}
    videos = [r for r in records if r.get("provider") == "youtube" and r.get("external_id")]
    videos.sort(key=lambda r: -(r.get("views") or 0))
    if allow_youtube and videos[:COMMENT_VIDEOS] and keys.get("youtube") and \
            connectors.youtube_available(keys.get("youtube")):
        def comments():
            out: list[dict] = []
            for video in videos[:COMMENT_VIDEOS]:
                out.extend(connectors.youtube_comment_questions(
                    video["external_id"], timeout=timeout))
            return out
        lanes["youtube_comments"] = comments
    else:
        sources.append({"source": "youtube_comments", "outcome": "skipped",
                        "detail": "no retrieved YouTube video, or YouTube unavailable"})
    if keys.get("reddit_client") and keys.get("reddit_secret"):
        lanes["reddit"] = lambda: connectors.reddit_search(
            _question_query(name), max_results=10, timeout=timeout)
    else:
        sources.append({"source": "reddit", "outcome": "skipped",
                        "detail": "no Reddit app credentials configured"})
    if keys.get("brave"):
        lanes["quora_indexed"] = lambda: connectors.quora_discovery(
            name, max_results=8, timeout=timeout)
    else:
        sources.append({"source": "quora_indexed", "outcome": "skipped",
                        "detail": "needs a Brave Search key (Quora has no official API)"})
    if connectors.is_software_topic(name, *(topic.get("keywords") or [])):
        lanes["github_issues"] = lambda: connectors.github_issues_search(
            name, max_results=10, timeout=timeout)
    else:
        sources.append({"source": "github_issues", "outcome": "skipped",
                        "detail": "not a software or tool topic"})

    found = list(records)
    sources.insert(0, {"source": "titles", "outcome": "ok", "found": len(records),
                       "detail": "question-shaped titles among retrieved records"})
    if lanes:
        pool = ThreadPoolExecutor(max_workers=len(lanes))
        try:
            futures = {pool.submit(fn): lane for lane, fn in lanes.items()}
            done, _late = wait(list(futures), timeout=budget_seconds)
            for future, lane in futures.items():
                if future not in done:
                    sources.append({"source": lane, "outcome": "timeout",
                                    "detail": f"no answer within {budget_seconds:.0f}s"})
                    continue
                try:
                    got = future.result() or []
                except Exception as exc:  # noqa: BLE001 - rate limit, network
                    sources.append({"source": lane, "outcome": "error",
                                    "detail": f"{type(exc).__name__}: {exc}"[:160]})
                    continue
                found.extend(got)
                sources.append({"source": lane, "outcome": "ok" if got else "empty",
                                "found": len(got)})
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    for entry in sources:
        entry["label"] = SOURCE_LABELS.get(entry["source"], "Retrieved titles"
                                           if entry["source"] == "titles" else entry["source"])
    return {"signals": extract(found, topic), "sources": sources}


def store(cur, topic_id: str, channel_id: str | None,
          signals: list[dict]) -> list[str]:
    ids: list[str] = []
    for signal in signals:
        cur.execute(
            "INSERT INTO demand_signals (topic_id, channel_id, provider, method, "
            "source_url, subject, question, audience_relevance, classification, "
            "evidence, limitations, fingerprint) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (fingerprint) DO UPDATE SET "
            "classification = EXCLUDED.classification, "
            "question = EXCLUDED.question RETURNING id",
            (
                topic_id, channel_id, signal["provider"], signal["method"],
                signal["source_url"], signal["subject"], signal["question"],
                signal.get("audience_relevance"), signal["classification"],
                json.dumps(signal.get("evidence") or {}),
                signal.get("limitations"), signal["fingerprint"],
            ),
        )
        ids.append(str(cur.fetchone()[0]))
    return ids


def for_topic(topic_id: str, channel_id: str | None = None,
              limit: int = 50) -> list[dict]:
    query = (
        "SELECT id, provider, source_url, subject, question, classification, "
        "evidence, limitations, retrieved_at FROM demand_signals "
        "WHERE topic_id = %s"
    )
    params: list = [topic_id]
    if channel_id:
        query += " AND channel_id = %s"
        params.append(channel_id)
    query += " ORDER BY classification, retrieved_at DESC LIMIT %s"
    params.append(limit)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return [
        {
            "id": str(r[0]), "provider": r[1], "source_url": r[2],
            "subject": r[3], "question": r[4], "classification": r[5],
            "evidence": r[6] or {}, "limitations": r[7],
            "retrieved_at": r[8].isoformat() if r[8] else None,
        }
        for r in rows
    ]


def counts(topic_id: str) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT classification, count(*) FROM demand_signals "
                "WHERE topic_id = %s GROUP BY classification",
                (topic_id,),
            )
            rows = cur.fetchall()
    return {r[0]: int(r[1]) for r in rows}


def signal_ids(topic_id: str, channel_id: str | None = None) -> list[str]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM demand_signals WHERE topic_id = %s "
                "AND classification IN ('OBSERVED_DEMAND','INDIRECT_DEMAND_SIGNAL') "
                + ("AND channel_id = %s " if channel_id else "")
                + "ORDER BY retrieved_at DESC LIMIT 50",
                (topic_id, channel_id) if channel_id else (topic_id,),
            )
            return [str(r[0]) for r in cur.fetchall()]
