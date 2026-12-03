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


# --- competitor coverage -> gaps ---------------------------------------------------
# What the top videos already cover, and which audience questions none of them
# answer. Title-level and deterministic: a question counts as covered when a
# retrieved video title shares most of its subject words. Labelled as such:
# a title is not the whole video, so "uncovered" means "no top video names it
# in its title", never "nobody has ever made this".

COVERED_PHRASES = 8
MAX_GAPS = 6
COVERED_SHARE = 0.5   # a question is covered when a title shares this much of it
GAP_METHOD = ("title-level: an audience question is a gap when no retrieved video "
              "title shares at least half of its subject words")


def _same_ask(a: set[str], b: set[str]) -> bool:
    """Two questions ask the same thing when they share at least half (rounded
    up) of the shorter one's subject words."""
    shared = len(a & b)
    return shared >= 1 and shared * 2 >= min(len(a), len(b))


def coverage_gaps(topic: dict, records: list[dict], signals: list[dict],
                  limit: int = MAX_GAPS) -> dict:
    """``{"covered": [...], "gaps": [...], "videos_considered", "method"}``.

    ``covered``: recurring 2-3 word angles across the retrieved videos (what
    the competition already makes), with how many videos and channels use it.
    ``gaps``: observed audience questions (``demand`` signals) that no
    retrieved video title covers, grouped when they ask the same thing."""
    from . import demand
    from .trending import content_stems, phrases

    videos = [r for r in records
              if connectors.authority_class(r.get("provider"), r.get("source_url")) == "video"]
    topic_words = demand.topic_terms(topic)
    title_stems = [content_stems(v.get("title") or "") for v in videos]

    counts: dict[str, dict] = {}
    for v in videos:
        for p in phrases(v.get("title") or ""):
            slot = counts.setdefault(p, {"videos": set(), "channels": set()})
            slot["videos"].add(v.get("source_url"))
            if v.get("author") or v.get("channel"):
                slot["channels"].add(v.get("author") or v.get("channel"))
    covered = []
    taken: list[set[str]] = []
    for phrase, slot in sorted(counts.items(),
                               key=lambda kv: (-len(kv[1]["videos"]), kv[0])):
        if len(slot["videos"]) < 2:
            break
        words = content_stems(phrase)
        if not words or words <= topic_words or any(words <= t for t in taken):
            continue
        taken.append(words)
        covered.append({"angle": phrase, "videos": len(slot["videos"]),
                        "channels": len(slot["channels"]) or None})
        if len(covered) >= COVERED_PHRASES:
            break

    groups: list[dict] = []
    for signal in signals:
        if signal.get("classification") not in ("OBSERVED_DEMAND", "INDIRECT_DEMAND_SIGNAL"):
            continue
        text = signal.get("question") or signal.get("subject") or ""
        asks = content_stems(text) - topic_words
        if not asks:
            continue  # restates the topic: nothing specific to cover
        best = max((len(asks & stems) / len(asks) for stems in title_stems), default=0.0)
        if best >= COVERED_SHARE:
            continue
        group = next((g for g in groups if _same_ask(g["_asks"], asks)), None)
        evidence = {"url": signal.get("source_url"), "provider": signal.get("provider"),
                    "retrieved_at": (signal.get("evidence") or {}).get("retrieved_at")}
        if group is None:
            groups.append({"question": text[:200], "_asks": set(asks), "asked": 1,
                           "sources": {signal.get("provider")}, "evidence": [evidence],
                           "best_title_overlap": round(best, 2),
                           "classification": signal.get("classification")})
        else:
            group["asked"] += 1
            group["_asks"] |= asks
            group["sources"].add(signal.get("provider"))
            if len(group["evidence"]) < 4:
                group["evidence"].append(evidence)
    groups.sort(key=lambda g: (-g["asked"], -len(g["sources"]), g["best_title_overlap"]))
    gaps = [{
        "question": g["question"],
        "asked": g["asked"],
        "sources": sorted(s for s in g["sources"] if s),
        "evidence": g["evidence"],
        "best_title_overlap": g["best_title_overlap"],
        "classification": "COVERAGE_GAP",
        "demand": g["classification"],
        "label": "audience question no retrieved top video names in its title",
    } for g in groups[:limit]]
    return {"covered": covered, "gaps": gaps, "videos_considered": len(videos),
            "method": GAP_METHOD}
