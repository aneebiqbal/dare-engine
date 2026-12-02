"""Evidence-gap follow-up rounds.

After the first retrieval, the pipeline states what it still needs to know and
asks a bounded number of targeted questions. Every follow-up has a purpose and a
recorded gap; nothing is an unbounded agent loop.
"""
from __future__ import annotations

import datetime
import re

from . import connectors, db

# One bounded round: follow-ups only reach search providers (video), which
# answer "what does the audience already watch", never a factual question.
# Three searches keep the YouTube quota and the run time predictable.
MAX_ROUNDS = 1
MAX_QUERIES_PER_ROUND = 3
MAX_NEW_RECORDS = 20
# What the pipeline is trying to learn, and the query shapes that answer it.
_PURPOSES = (
    ("audience_need", "{t} problem"),
    ("existing_coverage", "{t} tutorial"),
    ("originality", "{t} alternative"),
    ("feasibility", "{t} how to"),
)


def _clean(text: str) -> str:
    return " ".join((text or "").split())[:80]


def _subject(title: str) -> str:
    """A short, searchable subject. Full titles make queries that match nothing."""
    cleaned = re.sub(r"^(show|ask|tell)\s*hn:\s*", "", _clean(title), flags=re.I)
    words = cleaned.split()
    return " ".join(words[:5])


def plan_followups(clusters: list[dict], existing_queries: list[str],
                   limit: int = MAX_QUERIES_PER_ROUND) -> list[dict]:
    """Deterministic, purpose-tagged follow-up questions from the clusters."""
    planned: list[dict] = []
    seen = {q.lower() for q in existing_queries}
    for cluster in clusters[:8]:
        title = _subject(cluster.get("title") or "")
        if not title:
            continue
        for purpose, shape in _PURPOSES:
            query = _clean(shape.format(t=title))
            if not query or query.lower() in seen:
                continue
            seen.add(query.lower())
            planned.append({
                "query": query,
                "purpose": purpose,
                "subject": title,
                "cluster": cluster.get("key"),
            })
            if len(planned) >= limit:
                return planned
    return planned


# With no YouTube key the only other follow-up source is GDELT, which allows one
# call per 5.5 s; it is used as a small, capped substitute and never unbounded.
MAX_GDELT_FOLLOWUPS = 1


def followup_sources() -> list[str]:
    """The sources a follow-up may ask. Hacker News is never one of them."""
    try:
        from .keys import resolve

        if resolve("youtube"):
            return ["youtube"]
    except Exception:
        pass
    return ["gdelt"]


def _search(query: str, timeout: int, sources: list[str] | None = None) -> list[dict]:
    """Ask the permitted follow-up sources; keep whatever answers."""
    out: list[dict] = []
    registry = {
        "youtube": lambda: connectors.youtube_search(query, timeout=timeout),
        "gdelt": lambda: connectors.gdelt_articles(query, max_records=20,
                                                   timeout=timeout),
    }
    for name in (sources if sources is not None else followup_sources()):
        fn = registry.get(name)
        if fn is None:
            continue
        try:
            out.extend(fn() or [])
        except Exception:
            continue
    return out


def run_rounds(topic: dict, records: list[dict], clusters: list[dict],
               run_id: str, user: dict, channel_id: str | None = None) -> tuple[list[dict], list[dict]]:
    """Run bounded gap rounds. Returns (all_records, trace).

    The trace records each gap, its purpose and how many records it added, so
    the research is auditable and a reviewer can see what was still missing.
    """
    trace: list[dict] = []
    known = {r["source_url"] for r in records}
    queries = [topic.get("name"), *(topic.get("keywords") or [])]
    sources = followup_sources()
    gdelt_budget = MAX_GDELT_FOLLOWUPS
    for _ in range(MAX_ROUNDS):
        followups = plan_followups(clusters, queries)
        if not followups:
            break
        added = 0
        round_record = {
            "round": len(trace) + 1,
            "gaps": [],
            "sources": list(sources),
            "added": 0,
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        for gap in followups:
            if sources == ["gdelt"]:
                if gdelt_budget <= 0:
                    break
                gdelt_budget -= 1
            found = _search(gap["query"], 10, sources)
            new = [r for r in found if r["source_url"] not in known]
            for record in new:
                known.add(record["source_url"])
            records.extend(new)
            added += len(new)
            round_record["gaps"].append({
                "query": gap["query"],
                "purpose": gap["purpose"],
                "subject": gap["subject"],
                "added": len(new),
            })
            _record_gap(run_id, len(trace) + 1, gap, len(new))
            if added >= MAX_NEW_RECORDS:
                break
        round_record["added"] = added
        trace.append(round_record)
        queries.extend(g["query"] for g in followups)
        if added == 0:
            break
    return records, trace


def _record_gap(run_id: str, round_number: int, gap: dict, added: int) -> None:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO research_gaps (run_id, round, question, purpose, status) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (run_id, round_number, gap["query"], gap["purpose"],
                     "answered" if added else "open"),
                )
    except Exception:
        pass
