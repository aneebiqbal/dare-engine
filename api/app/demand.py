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
# the sources for the audience's own words.
QUESTION_QUERIES = (
    '"how do I" {topic}',
    "{topic} problem",
    "{topic} question",
    "{topic} help",
)

# A direct request for help or knowledge. These are audience questions, not
# news headlines.
_QUESTION = re.compile(
    r"\b(ask hn|tell hn|how (do|can|to) i|how do you|why does|why do|"
    r"what (is|are|should) .{0,40}\?|looking for|anyone know|"
    r"help (me|with)|struggling with|problem with|issue with)\b",
    re.I,
)
# A reported change, failure or friction that implies someone needs a solution.
_INDIRECT = re.compile(
    r"\b(deprecat|breaking change|break(s|ing)? .{0,20}\b|no longer|"
    r"shut(ting| down)|end of life|eol|migration|"
    r"replac(e|ed|ing) .{0,30}\b|workaround|bug|crash|"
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


def extract(records: list[dict]) -> list[dict]:
    """Turn retrieved records into classified demand signals.

    INSUFFICIENT_EVIDENCE records are counted by the caller but not stored: they
    are the honest denominator, not content.
    """
    signals = []
    seen = set()
    for record in records:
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
    return extract(records)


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
