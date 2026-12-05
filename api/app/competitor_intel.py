"""Competitor editorial intelligence from stored evidence only.

A competitor is a ``reference_channels`` row the creator added. Its profile is
derived deterministically from the creator's own reference notes and from
stored ``evidence_items`` rows that match the reference's videos by URL or
title. Nothing here estimates CTR, views, retention, revenue or audience
overlap — those are private analytics the product never holds — so they are
emitted as null with the reason in ``uncertainty``.

``POST /intel/competitors/refresh`` enqueues one bounded research run on the
same ``jobs`` queue research_worker uses (same table, same deployment/contract
stamps, its own kind). It gathers fresh evidence for the channel's topics and
reference channels; the profile endpoint then reads that stored evidence.
"""
from __future__ import annotations

import json
import re
import threading
import time
import traceback
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import connectors, db, intelligence, research_worker
from .config import settings
from .references import _owned
from .users import audit, current_user

router = APIRouter(tags=["intel"])

# research_worker's runner claims only its own KINDS and must not be modified,
# so this module claims and runs its own kind on the same queue contract.
KIND = f"intel_competitors.v{research_worker.JOB_CONTRACT_VERSION}"
CAPABILITY = research_worker.CAPABILITY
MAX_TOPICS_PER_RUN = 3
MAX_EVIDENCE = 200
MAX_EVIDENCE_IDS = 12
WORKER_POLL_SECONDS = 2.0

# Title cue -> observed format. A labelled heuristic, not a genre taxonomy.
_FORMAT_CUES = (
    ("tutorial", r"\b(how to|tutorial|walkthrough|step[- ]by[- ]step|explained|guide)\b"),
    ("review", r"\b(review|first impressions?|worth it|vs\.?|versus|comparison|compared)\b"),
    ("list", r"\b(\d+\s+(ways|tips|things|tools|myths|facts|mistakes|best)|top \d+)\b"),
    ("vlog", r"\b(vlog|day in the life)\b"),
    ("challenge", r"\b(challenge|24 hours?|for a week|i tried|trying)\b"),
    ("interview", r"\b(interview|podcast|conversation|q&a|ama)\b"),
    ("short", r"\b(shorts?|#shorts|reels?|60 seconds)\b"),
    ("news", r"\b(news|breaking|update|announcement)\b"),
    ("explainer", r"\b(what is|why .+ (happens|matters)|science of|how .+ works)\b"),
)

_TITLE_PATTERNS = (
    ("question", lambda t: t.endswith("?") or bool(re.match(
        r"^(who|what|why|how|when|where|does|do|is|are|can|should)\b", t, re.I))),
    ("how-to", lambda t: t.lower().startswith("how to")),
    ("numbered list", lambda t: bool(re.match(r"^\d+\s", t)) or bool(re.search(
        r"\b\d+\s+(ways|tips|things|tools|myths|facts|mistakes)\b", t, re.I))),
    ("comparison", lambda t: bool(re.search(r"\bvs\.?\b|\bversus\b|\bcompared\b", t, re.I))),
    ("first person", lambda t: bool(re.match(r"^(i|we)\b", t, re.I))),
    ("superlative", lambda t: bool(re.search(
        r"\b(best|worst|cheapest|fastest|easiest|hardest|most)\b", t, re.I))),
    ("urgency", lambda t: bool(re.search(
        r"\b(stop|never|always|secret|nobody|everyone|warning)\b", t, re.I))),
    ("colon structure", lambda t: ":" in t),
    ("short title", lambda t: len(t) <= 40),
    ("long title", lambda t: len(t) >= 80),
)

_HOOK_PATTERNS = (
    ("question opener", lambda t, s: t.endswith("?") or bool(re.match(
        r"^(who|what|why|how|when|where)\b", t, re.I))),
    ("numbered promise", lambda t, s: bool(re.match(r"^\d+\s", t))),
    ("bold claim", lambda t, s: bool(re.search(
        r"\b(best|worst|never|always|secret|proves?|truth)\b", f"{t} {s}", re.I))),
    ("first person", lambda t, s: bool(re.match(r"^(i|we|my)\b", t, re.I))),
    ("curiosity gap", lambda t, s: bool(re.search(
        r"\b(why|what happens|the truth|nobody|you won't believe|here's why)\b",
        f"{t} {s}", re.I))),
    ("direct address", lambda t, s: bool(re.search(r"\byou\b", t, re.I))),
    ("negative hook", lambda t, s: bool(re.search(
        r"\b(stop|don't|never|mistake|avoid|fail)\b", f"{t} {s}", re.I))),
    ("before/after", lambda t, s: bool(re.search(
        r"\b(before|after|results?|transformed|changed)\b", f"{t} {s}", re.I))),
)

_PRODUCTION_HIGH = (r"\b(animation|motion graphics|green screen|drone|vfx|visual effects|"
                    r"color grad|sound design|multi[- ]camera|studio|timelapse|b[- ]roll|"
                    r"after effects)\b")
_PRODUCTION_MEDIUM = (r"\b(screen record|slides?|face ?cam|voice ?over|interview|camera|"
                      r"thumbnail|edit)\b")
_PRODUCTION_LOW = r"\b(single take|phone|no edit|talking head|unedited)\b"

_REFERENCE_COLUMNS = (
    "id, display_name, resolved_handle, ref, resolved_id, why_relevant, "
    "video_formats, observations, notes"
)


# --- deterministic derivation ---------------------------------------------

def _normalize(text) -> str:
    return " ".join(str(text or "").lower().split())


def _words(text) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2}


def _matched_evidence(evidence, videos):
    """Stored records whose URL or normalized title equals a reference video."""
    urls = {v.get("source_url") for v in videos if v.get("source_url")}
    titles = {_normalize(v.get("title")) for v in videos if v.get("title")}
    out = []
    for item in evidence:
        if item.get("source_url") in urls:
            out.append(item)
        elif _normalize(item.get("title")) in titles:
            out.append(item)
    return out


def _formats_observed(titles, summaries, declared):
    counts: dict[str, int] = {}
    for label in declared or []:
        label = str(label).strip().lower()
        if label:
            counts[label] = counts.get(label, 0) + 1
    for text in [*titles, *summaries]:
        low = str(text or "").lower()
        for label, pattern in _FORMAT_CUES:
            if re.search(pattern, low):
                counts[label] = counts.get(label, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [label for label, _ in ordered]


def _count_labels(counts, total):
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [f"{label} ({n}/{total})" for label, n in ordered]


def _title_patterns(titles):
    counts = {}
    for title in titles:
        for label, test in _TITLE_PATTERNS:
            if test(title):
                counts[label] = counts.get(label, 0) + 1
    return _count_labels(counts, len(titles))


def _hook_patterns(pairs):
    """Each (title, summary) pair is one observed video, so hooks stay aligned."""
    counts = {}
    for title, summary in pairs:
        for label, test in _HOOK_PATTERNS:
            if test(title, summary):
                counts[label] = counts.get(label, 0) + 1
    return _count_labels(counts, len(pairs))


def _production_complexity(titles, summaries, observations):
    """low | medium | high from production cues, or None when nothing is seen."""
    if not titles:
        return None
    text = " ".join([*titles, *summaries, observations or ""]).lower()
    high = len(re.findall(_PRODUCTION_HIGH, text))
    medium = len(re.findall(_PRODUCTION_MEDIUM, text))
    low = len(re.findall(_PRODUCTION_LOW, text))
    if high >= 2:
        return "high"
    if high >= 1 or medium >= 2:
        return "medium"
    if medium >= 1 or low >= 1:
        return "low"
    return None


def _confidence(reference, matched, videos):
    score = 0.2
    if reference.get("why_relevant"):
        score += 0.2
    if reference.get("video_formats"):
        score += 0.15
    if videos:
        score += 0.15
    if len(matched) >= 1:
        score += 0.15
    if len(matched) >= 5:
        score += 0.15
    return round(min(1.0, score), 2)


def _uncertainty(reference, matched, videos, complexity):
    out = ["CTR, views, retention, revenue and audience overlap are private "
           "analytics; they are never stored or estimated"]
    if not reference.get("why_relevant"):
        out.append("why_relevant was not supplied by the creator")
    if not videos and not matched:
        out.append("no reference videos or stored evidence matched this channel "
                   "yet; run POST /intel/competitors/refresh")
    if matched:
        out.append("evidence_ids are the stored records whose source_url or "
                   "normalized title matched a reference video")
    if complexity:
        out.append("production_complexity is inferred from production cues in "
                   "titles, summaries and the creator's observations, not measured")
    return out


def build_profiles(references, evidence, videos_by_ref=None):
    """Editorial profiles for each reference row. Deterministic for its input."""
    videos_by_ref = videos_by_ref or {}
    profiles = []
    for reference in references or []:
        videos = videos_by_ref.get(str(reference.get("id")), []) or []
        matched = _matched_evidence(evidence, videos)
        pairs, seen_titles = [], set()
        for item in matched:
            title = item.get("title")
            key = _normalize(title)
            if title and key not in seen_titles:
                seen_titles.add(key)
                pairs.append((title, item.get("summary") or ""))
        for video in videos:
            title = video.get("title")
            key = _normalize(title)
            if title and key not in seen_titles:
                seen_titles.add(key)
                pairs.append((title, ""))
        titles = [title for title, _ in pairs]
        summaries = [summary for _, summary in pairs]
        complexity = _production_complexity(titles, summaries, reference.get("observations"))
        ids, seen = [], set()
        for item in matched:
            fingerprint = item.get("fingerprint")
            if fingerprint and fingerprint not in seen:
                seen.add(fingerprint)
                ids.append(fingerprint)
        profiles.append({
            "creator_name": (reference.get("display_name")
                             or reference.get("resolved_handle") or reference.get("ref")),
            "why_relevant": reference.get("why_relevant"),
            "formats_observed": _formats_observed(titles, summaries,
                                                  reference.get("video_formats")),
            "title_patterns": _title_patterns(titles),
            "hook_patterns": _hook_patterns(pairs),
            "production_complexity": complexity,
            "evidence_ids": ids[:MAX_EVIDENCE_IDS],
            "confidence": _confidence(reference, matched, videos),
            "uncertainty": _uncertainty(reference, matched, videos, complexity),
            "audience_overlap": None,
        })
    return profiles


# --- stored data ----------------------------------------------------------

def _reference(row):
    return {
        "id": str(row[0]), "display_name": row[1], "resolved_handle": row[2],
        "ref": row[3], "resolved_id": row[4], "why_relevant": row[5],
        "video_formats": row[6] or [], "observations": row[7], "notes": row[8],
    }


def evidence_records(rows):
    """Serialize stored evidence rows (shared with audience_problems)."""
    return [_evidence(row) for row in rows]


def _evidence(row):
    return {
        "provider": row[0], "method": row[1], "source_url": row[2], "external_id": row[3],
        "title": row[4], "summary": row[5],
        "published_at": row[6].isoformat() if row[6] else None,
        "retrieved_at": row[7].isoformat() if row[7] else None,
        "fingerprint": connectors.logical_fingerprint(row[8]),
        "authority": connectors.authority_class(row[0], row[2]),
    }


def load_references(channel_id):
    rows = db.read(
        f"SELECT {_REFERENCE_COLUMNS} FROM reference_channels "
        "WHERE channel_id = %s AND archived = false ORDER BY created_at DESC LIMIT 20",
        (channel_id,),
    )
    return [_reference(r) for r in rows]


def load_reference_videos(reference_ids):
    if not reference_ids:
        return {}
    rows = db.read(
        "SELECT reference_channel_id, id, source_url, title FROM reference_videos "
        "WHERE reference_channel_id = ANY(%s) AND title IS NOT NULL "
        "ORDER BY created_at DESC LIMIT 200",
        (list(reference_ids),),
    )
    out = {}
    for ref_id, video_id, url, title in rows:
        out.setdefault(str(ref_id), []).append(
            {"id": str(video_id), "source_url": url, "title": title})
    return out


def load_channel_evidence(channel_id, limit=MAX_EVIDENCE):
    rows = db.read(
        "SELECT e.provider, e.method, e.source_url, e.external_id, e.title, e.summary, "
        "e.published_at, e.retrieved_at, e.fingerprint FROM evidence_items e "
        "JOIN topics t ON t.id = e.topic_id WHERE t.channel_id = %s "
        "ORDER BY e.retrieved_at DESC LIMIT %s",
        (channel_id, limit),
    )
    return evidence_records(rows)


# --- endpoints ------------------------------------------------------------

@router.get("/intel/competitors")
def competitors(request: Request, channel_id: str | None = None):
    user = current_user(request)
    if not channel_id:
        raise HTTPException(422, "channel_id is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
    references = load_references(channel_id)
    videos = load_reference_videos([r["id"] for r in references])
    evidence = load_channel_evidence(channel_id)
    return {"items": build_profiles(references, evidence, videos)}


@router.post("/intel/competitors/refresh")
def refresh(request: Request, payload: dict | None = None):
    user = current_user(request)
    payload = payload or {}
    channel_id = payload.get("channel_id")
    topic = payload.get("topic")
    if not channel_id and not topic:
        raise HTTPException(422, "channel_id or topic is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            if channel_id and not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            if topic:
                cur.execute("SELECT channel_id FROM topics WHERE id = %s", (topic,))
                row = cur.fetchone()
                if row is None:
                    raise HTTPException(404, "topic not found")
                topic_channel = str(row[0]) if row[0] else None
                if topic_channel:
                    if not _owned(cur, user["id"], topic_channel):
                        raise HTTPException(404, "topic not found")
                elif user["role"] != "admin":
                    # A global topic's evidence is admin-managed; a creator may
                    # only research a topic their own channel owns.
                    raise HTTPException(403, "admin role required")
                channel_id = channel_id or topic_channel
            job_id = _enqueue(cur, channel_id, user["id"], topic)
    audit(user["id"], "intel.competitors.refresh", "creator_channel",
          channel_id or "", {"job_id": job_id, "topic": topic})
    start_worker()
    return {"job_id": job_id, "kind": KIND, "state": "queued"}


# --- bounded refresh run on the research queue ----------------------------

def _enqueue(cur, channel_id, user_id, topic=None) -> str:
    body = {"channel_id": channel_id, "user_id": user_id, "topic": topic}
    cur.execute(
        "INSERT INTO jobs (kind, capability, payload, idempotency_key) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (KIND, CAPABILITY, json.dumps(research_worker.stamp(body)),
         f"intel_competitors:{channel_id or ''}:{topic or ''}:{uuid.uuid4()}"),
    )
    return str(cur.fetchone()[0])


def _topics_for(channel_id, topic_id=None):
    if topic_id:
        topic = intelligence.get_topic(topic_id)
        return [topic] if topic else []
    if not channel_id:
        return []
    rows = db.read(
        "SELECT id, slug, name, categories, keywords, region, language, enabled "
        "FROM topics WHERE channel_id = %s AND enabled = true "
        "ORDER BY name LIMIT %s",
        (channel_id, MAX_TOPICS_PER_RUN),
    )
    return [{
        "id": str(r[0]), "slug": r[1], "name": r[2], "categories": r[3] or [],
        "keywords": r[4] or [], "region": r[5], "language": r[6],
        "enabled": r[7] if len(r) > 7 else True,
    } for r in rows]


def run_refresh(payload):
    """One bounded research run: fresh stored evidence for the channel."""
    channel_id = payload.get("channel_id")
    topic_id = payload.get("topic")
    references = load_references(channel_id) if channel_id else []
    refs = [{"name": r["display_name"] or r["resolved_handle"] or r["ref"],
             "resolved_id": r["resolved_id"]} for r in references]
    deadline = float(getattr(settings, "intel_refresh_deadline_seconds", 45) or 45)
    for topic in _topics_for(channel_id, topic_id):
        plan = intelligence.source_plan(topic, references=refs)
        records, _counters = intelligence.collect_evidence(
            topic, plan, deadline=deadline, user_id=payload.get("user_id"))
        with db.session() as conn:
            with conn.cursor() as cur:
                intelligence.store_evidence(cur, topic["id"], records)
    return True


_started = False
_WORKER_LOCK = threading.Lock()


def start_worker() -> None:
    """Start the bounded runner once per process (idempotent)."""
    global _started
    with _WORKER_LOCK:
        if _started:
            return
        _started = True
    threading.Thread(target=_loop, name="intel-competitors", daemon=True).start()


def _loop() -> None:
    while True:
        try:
            ran = run_once()
        except Exception:  # noqa: BLE001 - one bad job must not kill the loop
            traceback.print_exc()
            ran = False
        if not ran:
            time.sleep(WORKER_POLL_SECONDS)


_CLAIM_SQL = """
    UPDATE jobs
       SET state = 'running', locked_by = %s, attempts = attempts + 1,
           attempt_id = gen_random_uuid(), updated_at = now()
     WHERE id = (
         SELECT j.id FROM jobs j
          WHERE j.kind = %s AND j.state = 'queued' AND j.available_at <= now()
            AND j.payload->>'deployment_id' = %s
            AND j.payload->>'contract' = %s
            AND j.attempts < %s
          ORDER BY j.available_at, j.id
          FOR UPDATE OF j SKIP LOCKED LIMIT 1
     )
    RETURNING id, payload, attempt_id
"""

_fence = threading.local()
_FENCE = " AND (%s::uuid IS NULL OR attempt_id = %s::uuid)"
# Complete constant statements: the lease fence is part of the SQL literal, so
# no statement is assembled at the call and no untrusted text can reach it.
_FAILED_SQL = (
    "UPDATE jobs SET state = 'failed', error = %s, locked_by = NULL, "
    "updated_at = now() WHERE id = %s" + _FENCE + " RETURNING id")
_DONE_SQL = (
    "UPDATE jobs SET state = 'done', error = NULL, locked_by = NULL, "
    "updated_at = now() WHERE id = %s" + _FENCE + " RETURNING id")


def _hold(job_id: str, attempt_id) -> None:
    held = getattr(_fence, "held", None)
    if held is None:
        held = _fence.held = {}
    if attempt_id:
        held[job_id] = str(attempt_id)
    else:
        held.pop(job_id, None)


def _held(job_id: str) -> str | None:
    return (getattr(_fence, "held", None) or {}).get(job_id)


def _fenced_write(sql: str, params: tuple, job_id: str) -> None:
    """Run one complete constant statement while still holding the job lease."""
    aid = _held(job_id)
    try:
        with db.session(direct=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (*params, aid, aid))
                cur.fetchone()
            conn.commit()
    except Exception:  # noqa: BLE001 - loop must survive a write failure
        traceback.print_exc()


def run_once() -> bool:
    """Claim one deployment-owned intel job. Other deployments never match."""
    with db.session(direct=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                _CLAIM_SQL,
                ("intel-competitors", KIND, research_worker.deployment_id(),
                 str(research_worker.JOB_CONTRACT_VERSION),
                 research_worker.POISON_ATTEMPTS),
            )
            row = cur.fetchone()
    if row is None:
        return False
    job_id, payload = str(row[0]), row[1]
    _hold(job_id, row[2] if len(row) > 2 else None)
    try:
        try:
            run_refresh(payload or {})
        except Exception as exc:  # noqa: BLE001 - the job records the real failure
            traceback.print_exc()
            _fenced_write(
                _FAILED_SQL,
                (f"{type(exc).__name__}: {exc}"[:2000], job_id), job_id)
        else:
            _fenced_write(_DONE_SQL, (job_id,), job_id)
        return True
    finally:
        _hold(job_id, None)
