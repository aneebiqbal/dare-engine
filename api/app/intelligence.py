"""General-purpose creator intelligence.

The pipeline is deterministic where determinism is possible: destination
validation, provenance, deduplication, clustering, evidence storage and scoring
live here. Only the language model proposes angles; every angle must cite
stored evidence and receives a deterministic evidence-based score.

Stages: plan -> retrieve -> verify -> cluster -> qualify -> ideate -> validate
-> save. Counters are written to ``research_runs.counters`` as the run moves.
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time

from . import connectors, db, platform_rules
from .ai import run_ai
from .editorial import ALGORITHM_VERSION, classify_lifecycle, score_opportunity
from .users import audit

RESEARCH_WINDOW_DAYS = 14
STAGES = (
    "plan", "retrieve", "verify", "cluster", "qualify", "ideate", "validate", "save",
)

SYSTEM = (
    "You are a creator-intelligence editor. From the evidence below you write "
    "specific, recordable video opportunities for this topic and audience. Every "
    "candidate must cite at least one evidence id exactly. Never invent a source, "
    "a statistic or a quote. Reject vague topics. Return JSON only."
)

CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string", "minLength": 10, "maxLength": 120},
                    "angle": {"type": "string", "minLength": 20, "maxLength": 300},
                    "audience": {"type": "string", "minLength": 5, "maxLength": 200},
                    "why_now": {"type": "string", "minLength": 10, "maxLength": 300},
                    "hook": {"type": "string", "minLength": 5, "maxLength": 60},
                    "promise": {"type": "string", "minLength": 5, "maxLength": 200},
                    "source_ids": {
                        "type": "array", "minItems": 1, "maxItems": 4,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
                "required": [
                    "title", "angle", "audience", "why_now", "hook", "promise", "source_ids",
                ],
            },
            "maxItems": 7,
        }
    },
    "required": ["candidates"],
}


# --- topics ---------------------------------------------------------------

def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:80] or "topic"


def create_topic(actor_id: str | None, name: str, categories=None, keywords=None,
                 region=None, language=None) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO topics (slug, name, categories, keywords, region, language) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name "
                "RETURNING id, slug, name, categories, keywords, region, language, enabled",
                (_slug(name), name, list(categories or []), list(keywords or []),
                 region, language),
            )
            row = cur.fetchone()
    topic = _serialize(row)
    audit(actor_id, "topic.create", "topic", topic["id"], {"name": name})
    return topic


def _serialize(row) -> dict:
    return {
        "id": str(row[0]), "slug": row[1], "name": row[2],
        "categories": row[3] or [], "keywords": row[4] or [],
        "region": row[5], "language": row[6],
        "enabled": row[7] if len(row) > 7 else True,
    }


def get_topic(topic_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, slug, name, categories, keywords, region, language, enabled "
                "FROM topics WHERE id = %s", (topic_id,),
            )
            row = cur.fetchone()
    return _serialize(row) if row else None


def list_topics(only_enabled: bool = False) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, slug, name, categories, keywords, region, language, enabled "
                "FROM topics " + ("WHERE enabled = true " if only_enabled else "")
                + "ORDER BY name"
            )
            rows = cur.fetchall()
    return [_serialize(r) for r in rows]


def update_topic(topic_id: str, **fields) -> dict | None:
    allowed = {"name", "categories", "keywords", "region", "language", "enabled"}
    sets = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not sets:
        return get_topic(topic_id)
    assignments = ", ".join(f"{k} = %s" for k in sets)
    values = list(sets.values())
    if "name" in sets:
        assignments += ", slug = %s"
        values.append(_slug(sets["name"]))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE topics SET {assignments} WHERE id = %s", values + [topic_id]
            )
    return get_topic(topic_id)


# --- retrieval ------------------------------------------------------------

def _queries(topic: dict) -> list[str]:
    seen = []
    for term in [topic["name"], *(topic.get("keywords") or [])]:
        term = term.strip()
        if term and term.lower() not in [q.lower() for q in seen]:
            seen.append(term)
    return seen[:4]


def collect_evidence(topic: dict) -> tuple[list[dict], dict]:
    """Fetch, validate and deduplicate. Returns (records, counters)."""
    after = (
        datetime.datetime.now(datetime.timezone.utc)
        - datetime.timedelta(days=RESEARCH_WINDOW_DAYS)
    ).isoformat()
    raw: list[dict] = []
    attempts: dict[str, int] = {}
    req_counts: dict[str, int] = {}
    for query in _queries(topic):
        for name, fetch in (
            ("youtube", lambda q: connectors.youtube_search(q, published_after=after)),
            ("hackernews", lambda q: connectors.hackernews_search(q, since_days=RESEARCH_WINDOW_DAYS)),
            ("gdelt", connectors.gdelt_articles),
        ):
            attempts[name] = attempts.get(name, 0) + 1
            req_counts[name] = req_counts.get(name, 0) + 1
            try:
                raw.extend(fetch(query) or [])
            except connectors.UnsafeDestination:
                continue
        for category, url in connectors.curated_for(topic.get("categories") or []):
            attempts[f"rss:{category}"] = attempts.get(f"rss:{category}", 0) + 1
            req_counts["rss"] = req_counts.get("rss", 0) + 1
            try:
                raw.extend(connectors.feed_items(url, keywords=[topic["name"]]) or [])
            except connectors.UnsafeDestination:
                continue
    unique, duplicates = connectors.dedupe(raw)
    counts: dict[str, int] = {}
    for record in unique:
        counts[record["provider"]] = counts.get(record["provider"], 0) + 1
    counters = {
        "queries": len(_queries(topic)),
        "requests": sum(attempts.values()),
        "retrieved": len(raw),
        "duplicates_removed": duplicates,
        "evidence": len(unique),
        "providers": counts,
        "requests_by_provider": req_counts,
    }
    return unique, counters


def record_usage(counters: dict) -> None:
    """Ledger every permitted request. YouTube search.list costs 100 units."""
    reqs = counters.get("requests_by_provider", {})
    with db.session() as conn:
        with conn.cursor() as cur:
            for provider, requests in reqs.items():
                units = requests * 100 if provider == "youtube" else 0
                cur.execute(
                    "INSERT INTO provider_usage (provider, day, requests, units) "
                    "VALUES (%s, current_date, %s, %s) "
                    "ON CONFLICT (provider, day) DO UPDATE SET "
                    "requests = provider_usage.requests + EXCLUDED.requests, "
                    "units = provider_usage.units + EXCLUDED.units",
                    (provider, requests, units),
                )


def store_evidence(cur, topic_id: str, records: list[dict]) -> int:
    stored = 0
    for record in records:
        cur.execute(
            "INSERT INTO evidence_items (topic_id, provider, method, source_url, "
            "external_id, title, summary, published_at, fingerprint) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (fingerprint) DO NOTHING",
            (
                topic_id, record["provider"], record["method"], record["source_url"],
                record.get("external_id"), record["title"], record.get("summary"),
                record.get("published_at"), record["fingerprint"],
            ),
        )
        stored += cur.rowcount
    return stored


# --- deterministic interpretation ----------------------------------------

_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are", "how", "what", "why"}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 3 and w not in _STOP}


def cluster_records(records: list[dict]) -> list[dict]:
    """Greedy title-similarity clusters. A heuristic, labelled as such."""
    clusters: list[dict] = []
    for record in sorted(records, key=lambda r: r.get("published_at") or ""):
        tokens = _tokens(record["title"])
        best = None
        for cluster in clusters:
            overlap = len(tokens & cluster["tokens"])
            if overlap >= 2 or (tokens and overlap / max(len(tokens), 1) >= 0.4):
                best = cluster
                break
        if best is None:
            clusters.append({
                "key": f"c{len(clusters) + 1}",
                "tokens": tokens,
                "titles": [],
                "providers": set(),
                "newest": None,
            })
            best = clusters[-1]
        best["titles"].append(record["title"])
        best["providers"].add(record["provider"])
        published = record.get("published_at")
        if published and (best["newest"] is None or published > best["newest"]):
            best["newest"] = published
    return [
        {
            "key": c["key"],
            "title": (sorted(c["titles"], key=len) or [""])[0],
            "members": len(c["titles"]),
            "providers": sorted(c["providers"]),
            "newest": c["newest"],
        }
        for c in clusters
    ]


def _observations(topic_id: str) -> list[tuple[datetime.datetime, float]]:
    """Comparable daily observations from past runs: evidence volume per day."""
    out = []
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT created_at::date, counters->>'evidence' FROM research_runs "
                "WHERE topic_id = %s AND status IN ('done', 'partially_completed') "
                "ORDER BY created_at",
                (topic_id,),
            )
            for day, count in cur.fetchall():
                out.append((
                    datetime.datetime(day.year, day.month, day.day,
                                      tzinfo=datetime.timezone.utc),
                    float(count or 0),
                ))
    return out


def qualify(topic_id: str) -> dict:
    lifecycle = classify_lifecycle(_observations(topic_id))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*), count(DISTINCT provider) FROM evidence_items "
                "WHERE topic_id = %s AND retrieved_at > now() - interval '14 days'",
                (topic_id,),
            )
            total, providers = cur.fetchone()
    lifecycle.update({
        "fresh_evidence": int(total or 0),
        "fresh_providers": int(providers or 0),
        "algorithm_version": ALGORITHM_VERSION,
    })
    return lifecycle


# --- ideation -------------------------------------------------------------

def generate_with_user(user: dict, topic: dict, records: list[dict]) -> tuple[list[dict], bool]:
    """Return (candidates, fallback). Every candidate cites stored evidence."""
    if not records:
        return [], True
    labelled = [
        {
            "id": f"e{i + 1}",
            "provider": r["provider"],
            "title": r["title"],
            "url": r["source_url"],
            "published_at": r.get("published_at"),
        }
        for i, r in enumerate(records[:40])
    ]
    prompt = (
        f"Topic: {topic['name']}\nRegion: {topic.get('region') or 'unspecified'}\n"
        f"Language: {topic.get('language') or 'unspecified'}\n\n"
        "Evidence (cite ids exactly):\n" + json.dumps(labelled, ensure_ascii=False)
    )
    result, fallback = run_ai(user, "topics", "topic_candidates", SYSTEM, prompt, CANDIDATE_SCHEMA)
    # A provider that answers with an unexpected shape is a failure, not an
    # empty idea list presented as success.
    if fallback or not result or "candidates" not in result:
        return [], True
    known = {item["id"]: item for item in labelled}
    out = []
    for raw in result.get("candidates", []):
        raw = dict(raw)
        cited = [i for i in raw.pop("source_ids", []) if i in known]
        if not cited:
            continue  # an uncited angle is never shown
        out.append({**raw, "sources": [known[i]["url"] for i in cited]})
    return out, False


def score_candidate(candidate: dict, records: list[dict]) -> dict:
    """Deterministic evidence-only score for a generated angle."""
    cited = {url for url in candidate.get("sources", [])}
    cited_records = [r for r in records if r["source_url"] in cited]
    stamps = [r["published_at"] for r in cited_records if r.get("published_at")]
    ratings = {dim: 0 for dim in (
        "audience_relevance", "verified_current_demand", "originality_differentiation",
        "hook_packaging_potential", "viewer_value_payoff", "creator_production_fit",
        "timeliness", "evidence_quality",
    )}
    evidence = {dim: False for dim in ratings}
    if stamps:
        newest = max(stamps)
        age = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.datetime.fromisoformat(newest)).total_seconds() / 86400
        ratings["timeliness"] = 3 if age <= 1 else 2 if age <= 7 else 1 if age <= 30 else 0
        evidence["timeliness"] = True
    providers = {r["provider"] for r in cited_records}
    ratings["evidence_quality"] = 3 if len(providers) >= 3 else 2 if providers else 0
    evidence["evidence_quality"] = bool(providers)
    if len(cited_records) >= 3:
        ratings["verified_current_demand"] = 2
        evidence["verified_current_demand"] = True
    return score_opportunity(ratings, evidence)


# --- runs -----------------------------------------------------------------

def _set_stage(run_id: str, stage: str, detail: str, counters: dict | None = None) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET stage = %s, detail = %s, counters = %s "
                "WHERE id = %s",
                (stage, detail, json.dumps(counters or {}), run_id),
            )


def _start_run(topic_id: str) -> str:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO research_runs (topic_id, status, stage, detail) "
                "VALUES (%s, 'running', 'queued', 'Waiting for a worker…') RETURNING id",
                (topic_id,),
            )
            return str(cur.fetchone()[0])


def execute_topic_run(run_id: str, topic_id: str, user: dict) -> dict:
    topic = get_topic(topic_id)
    if topic is None:
        raise ValueError("topic not found")
    started = time.monotonic()
    counters: dict = {}
    source_fallback = False
    ai_fallback = False
    try:
        _set_stage(run_id, "plan", f"Planning research for {topic['name']}…", counters)
        _set_stage(run_id, "retrieve", "Fetching permitted sources…", counters)
        records, counters = collect_evidence(topic)
        _set_stage(run_id, "verify",
                   f"{counters['evidence']} records from {len(counters['providers'])} providers; "
                   f"{counters['duplicates_removed']} duplicates removed", counters)
        record_usage(counters)
        with db.session() as conn:
            with conn.cursor() as cur:
                counters["stored"] = store_evidence(cur, topic_id, records)
        _set_stage(run_id, "cluster", "Finding related subjects…", counters)
        clusters = cluster_records(records)
        counters["clusters"] = len(clusters)
        _set_stage(run_id, "qualify", "Qualifying opportunities…", counters)
        lifecycle = qualify(topic_id)
        _set_stage(run_id, "ideate", "Asking the model for original angles…", counters)
        candidates, ai_fallback = generate_with_user(user, topic, records)
        scored = []
        for candidate in candidates:
            entry = dict(candidate)
            entry["editorial"] = score_candidate(candidate, records)
            # Record the exact published rule versions actually applied, so a
            # recommendation can be reproduced later.
            applied = platform_rules.evaluate(
                "topic_candidate", candidate.get("title")
            )
            entry["rules_applied"] = [
                {"slug": v["slug"], "version": v["version"]} for v in applied
            ]
            scored.append(entry)
        scored.sort(key=lambda c: c["editorial"]["score"], reverse=True)
        counters["candidates"] = len(scored)
        _set_stage(run_id, "validate", "Checking citations…", counters)
        valid = [c for c in scored if c.get("sources")]
        _set_stage(run_id, "save", f"Saving {len(valid)} validated idea(s)…", counters)
        result = {
            "topic_id": topic_id,
            "topic_name": topic["name"],
            "counters": counters,
            "lifecycle": lifecycle,
            "clusters": clusters,
            "candidates": valid,
            "source_fallback": source_fallback,
            "ai_fallback": ai_fallback,
            "algorithm_version": ALGORITHM_VERSION,
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = %s, stage = 'save', "
                    "source_counts = %s, ideas_count = %s, fallback = %s, "
                    "source_fallback = %s, ai_fallback = %s, counters = %s, "
                    "result = %s, finished_at = now() WHERE id = %s",
                    (
                        "done" if valid else "partially_completed",
                        json.dumps(counters.get("providers", {})), len(valid),
                        source_fallback or ai_fallback, source_fallback, ai_fallback,
                        json.dumps(counters), json.dumps(result), run_id,
                    ),
                )
        audit(user["id"], "research.topic", "topic", topic_id,
              {"candidates": len(valid), "providers": counters.get("providers")})
        return result
    except Exception as exc:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_runs SET status = 'failed', error = %s, "
                    "finished_at = now(), counters = %s WHERE id = %s",
                    (str(exc)[-2000:], json.dumps(counters), run_id),
                )
        raise


def should_dedupe(status: str) -> bool:
    """A brief is one-per-day while running or delivered; failures may retry."""
    return status in ("running", "done", "partially_completed")


def start_topic_run(topic_id: str, user: dict) -> dict:
    if get_topic(topic_id) is None:
        raise ValueError("topic not found")
    # Idempotency: one brief per topic per day. A still-running run is returned,
    # never duplicated by a second click.
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status FROM research_runs "
                "WHERE topic_id = %s AND created_at::date = current_date "
                "ORDER BY created_at DESC LIMIT 1",
                (topic_id,),
            )
            existing = cur.fetchone()
    if existing and should_dedupe(existing[1]):
        # Never duplicate a brief in progress or already delivered today.
        return {
            "run_id": str(existing[0]),
            "status": existing[1],
            "stage": None,
            "duplicate": True,
        }
    # A failed run (including one marked failed at boot) may be retried.
    run_id = _start_run(topic_id)
    threading.Thread(
        target=execute_topic_run, args=(run_id, topic_id, user),
        name=f"topic-research-{run_id}", daemon=True,
    ).start()
    return {"run_id": run_id, "status": "running", "stage": "queued"}


def _serialize_run(row) -> dict:
    return {
        "id": str(row[0]),
        "topic_id": str(row[1]) if row[1] else None,
        "status": row[2],
        "stage": row[3],
        "detail": row[4],
        "counters": row[5],
        "source_counts": row[6],
        "ideas_count": row[7],
        "fallback": row[8],
        "source_fallback": row[9],
        "ai_fallback": row[10],
        "error": row[11],
        "result": row[12],
        "created_at": row[13].isoformat() if row[13] else None,
        "finished_at": row[14].isoformat() if row[14] else None,
    }


RUN_SELECT = (
    "r.id, r.topic_id, r.status, r.stage, r.detail, r.counters, r.source_counts, "
    "r.ideas_count, r.fallback, r.source_fallback, r.ai_fallback, r.error, "
    "r.result, r.created_at, r.finished_at"
)


def get_run(run_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {RUN_SELECT} FROM research_runs r WHERE r.id = %s", (run_id,)
            )
            row = cur.fetchone()
    return _serialize_run(row) if row else None


def recent_runs(topic_id: str | None = None, limit: int = 10) -> list[dict]:
    query = f"SELECT {RUN_SELECT} FROM research_runs r"
    params: tuple = ()
    if topic_id:
        query += " WHERE r.topic_id = %s"
        params += (topic_id,)
    query += " ORDER BY r.created_at DESC LIMIT %s"
    params += (limit,)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return [_serialize_run(r) for r in rows]


def evidence_for(topic_id: str, limit: int = 50) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT provider, method, source_url, external_id, title, summary, "
                "published_at, retrieved_at, allowed_usage, fingerprint "
                "FROM evidence_items WHERE topic_id = %s ORDER BY retrieved_at DESC LIMIT %s",
                (topic_id, limit),
            )
            rows = cur.fetchall()
    return [
        {
            "provider": r[0], "method": r[1], "source_url": r[2], "external_id": r[3],
            "title": r[4], "summary": r[5],
            "published_at": r[6].isoformat() if r[6] else None,
            "retrieved_at": r[7].isoformat() if r[7] else None,
            "allowed_usage": r[8], "fingerprint": r[9],
        }
        for r in rows
    ]
