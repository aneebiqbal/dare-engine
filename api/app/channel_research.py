"""Channel interests and one-click channel research.

A creator lists what a channel should be researched for (a broad subject or a
specific question) and starts research with one click. Nothing here is a second
engine: each interest maps to a ``topics`` row and runs through
``intelligence.start_topic_run`` on the existing durable job queue.

Everything is owner-scoped: a signed-in creator may only read and research a
channel they own. Query derivation is deterministic and bounded; no model call
is made in a request.
"""
from __future__ import annotations

import json
import re
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import connectors, db, intelligence, video_discovery
from .users import audit, current_user

router = APIRouter()

MODES = intelligence.RESEARCH_MODES
STATUSES = ("active", "paused")
MAX_INTERESTS = 30          # per channel
MAX_ITEMS_PER_POST = 20
MAX_RUNS_PER_REQUEST = 25   # "research everything" never fans out further
MAX_ACTIVE_RUNS = 6         # running or waiting, per channel
MAX_LABEL = 120
MAX_QUESTION = 300
MAX_SUGGESTIONS = 8

_COLUMNS = (
    "id, channel_id, label, question, research_questions, priority, status, "
    "source, topic_id, last_researched_at, created_at, updated_at"
)
# Words that carry no search meaning in a creator's question.
_QUESTION_WORDS = {
    "who", "what", "why", "how", "when", "where", "which", "whose", "does",
    "do", "did", "is", "are", "was", "were", "can", "could", "should", "would",
    "will", "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "my",
    "our", "your", "i", "we", "you", "it", "this", "that", "there", "about",
    "really", "actually", "be", "has", "have", "with", "from", "by", "at",
}


def _norm(text: str) -> str:
    return " ".join((re.sub(r"[^\w\s&'\-]", " ", text or "", flags=re.UNICODE).lower()).split())


def _clean_topic(text: str, limit: int = 90) -> str:
    """Readable topic label: drop hashtags/emoji/punctuation noise."""
    text = re.sub(r"#\S+", " ", text or "")
    text = " ".join(re.sub(r"[^\w\s&'\-]", " ", text, flags=re.UNICODE).split())
    return text.strip(" -|:")[:limit].rstrip()


def _existing_topics(channel_id: str) -> set[str]:
    rows = db.read(
        "SELECT name FROM topics WHERE channel_id = %s "
        "UNION SELECT label FROM channel_interests WHERE channel_id = %s "
        "UNION SELECT title FROM video_ideas WHERE channel_id = %s",
        (channel_id, channel_id, channel_id),
    )
    return {_norm(r[0]) for r in rows if r[0]}


def suggest_topics(channel_id: str, limit: int = MAX_SUGGESTIONS) -> list[dict]:
    """Unique topic suggestions mined from this channel's own research.

    Deterministic and model-free: candidates come from observed audience
    questions and stored evidence titles for the channel's topics, minus
    anything the channel already has. Each carries its observation class and
    source, so a suggestion is never presented as invented.
    """
    taken = _existing_topics(channel_id)
    out: list[dict] = []
    seen: set[str] = set()

    def add(label, question, source, classification):
        label = _clean_topic(label)
        key = _norm(label)
        if not label or len(key) < 4 or key in taken or key in seen:
            return
        seen.add(key)
        out.append({
            "label": label,
            "question": (question or label)[:MAX_QUESTION],
            "source": source,
            "classification": classification,
        })

    rows = db.read(
        "SELECT d.subject, d.question, d.classification FROM demand_signals d "
        "WHERE d.channel_id = %s AND coalesce(d.subject,'') <> '' "
        "ORDER BY d.created_at DESC LIMIT 300",
        (channel_id,),
    )
    for subject, question, classification in rows:
        add(subject, question, "observed_audience_question", classification)
    ev = db.read(
        "SELECT e.title FROM evidence_items e "
        "JOIN topics t ON t.id = e.topic_id "
        "WHERE t.channel_id = %s AND coalesce(e.title,'') <> '' "
        "ORDER BY e.retrieved_at DESC LIMIT 200",
        (channel_id,),
    )
    for (title,) in ev:
        add(title, None, "research_evidence", "RESEARCH_SUPPORTED")
    return out[:limit]


# --- helpers ----------------------------------------------------------------

def _uuid(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError):
        raise HTTPException(404, f"{what} not found")


def _own(channel_id: str, user: dict) -> str:
    channel_id = _uuid(channel_id, "channel")
    if not intelligence._channel_owned(channel_id, user["id"]):
        raise HTTPException(404, "channel not found")
    return channel_id


def _serialize(row) -> dict:
    return {
        "id": str(row[0]),
        "channel_id": str(row[1]),
        "label": row[2],
        "question": row[3],
        "research_questions": row[4] if isinstance(row[4], list) else [],
        "priority": row[5],
        "status": row[6],
        "source": row[7],
        "topic_id": str(row[8]) if row[8] else None,
        "last_researched_at": row[9].isoformat() if row[9] else None,
        "created_at": row[10].isoformat() if row[10] else None,
        "updated_at": row[11].isoformat() if row[11] else None,
    }


def _list(channel_id: str, only_active: bool = False) -> list[dict]:
    query = f"SELECT {_COLUMNS} FROM channel_interests WHERE channel_id = %s"
    if only_active:
        query += " AND status = 'active'"
    query += " ORDER BY priority DESC, created_at, id"
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (channel_id,))
            return [_serialize(r) for r in cur.fetchall()]


def _get(channel_id: str, interest_id: str) -> dict:
    interest_id = _uuid(interest_id, "interest")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_COLUMNS} FROM channel_interests "
                "WHERE id = %s AND channel_id = %s", (interest_id, channel_id),
            )
            row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "interest not found")
    return _serialize(row)


def _text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _questions(value) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HTTPException(422, "research_questions must be a list")
    out = []
    for item in value[:6]:
        text = _text(item, MAX_QUESTION)
        if text and text not in out:
            out.append(text)
    return out


def _channel_brief(channel_id: str) -> dict:
    """Category, niches and persona of a channel. Missing columns read as empty
    so this works before the channel-metadata migration is applied."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT to_jsonb(c) FROM creator_channels c WHERE c.id = %s",
                (channel_id,),
            )
            row = cur.fetchone()
    data = (row[0] if row else None) or {}
    persona = data.get("persona") if isinstance(data.get("persona"), dict) else {}
    strategy = data.get("strategy") if isinstance(data.get("strategy"), dict) else {}
    niches = data.get("niches") if isinstance(data.get("niches"), list) else []
    return {
        "category": data.get("category") or None,
        "niches": [str(n) for n in niches if n],
        "persona": persona,
        "strategy": strategy,
    }


# --- deterministic query derivation -----------------------------------------

def core_terms(text: str, limit: int = 6) -> str:
    """The searchable words of a subject or question, in their original order."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'&+.-]*", text or "")
    kept = [w for w in words if w.lower() not in _QUESTION_WORDS]
    return " ".join(kept[:limit])


def derive_keywords(label: str, question: str | None = None,
                    research_questions: list[str] | None = None) -> list[str]:
    """Up to three extra search queries for an interest.

    Together with the label (the topic name) this gives the three or four
    bounded queries ``intelligence._queries`` runs. A specific question is
    reduced to its searchable words; a broad subject gains an explanatory and
    an analytical variant. Deterministic: the same interest always yields the
    same queries.
    """
    label_core = core_terms(label)
    out: list[str] = []

    def add(value: str) -> None:
        value = _text(value, 80)
        if (value and value.lower() != (label or "").strip().lower()
                and value.lower() not in [o.lower() for o in out]):
            out.append(value)

    if question:
        add(core_terms(question))
    for extra in research_questions or []:
        add(core_terms(extra))
    add(label_core)
    if label_core:
        add(f"{label_core} explained")
        add(f"{label_core} analysis")
    return out[:intelligence.MAX_QUERIES - 1]


def derive_categories(label: str, question: str | None, brief: dict) -> list[str]:
    """Feed categories: the channel's own category leads, the interest adds.

    A cooking channel therefore reads food feeds, and gains finance feeds only
    when the interest itself is about money. No match means no curated feed.
    """
    persona = brief.get("persona") or {}
    channel = connectors.categories_for_text(
        str(brief.get("category") or ""), " ".join(brief.get("niches") or []),
        str(persona.get("niche") or ""), limit=2,
    )
    interest = connectors.categories_for_text(label or "", question or "")
    merged: list[str] = []
    for category in [*channel, *interest]:
        if category not in merged:
            merged.append(category)
    return merged[:3]


def _scoped_slug(label: str, channel_id: str) -> str:
    return f"{intelligence._slug(label)[:60]}-ch{channel_id.replace('-', '')[:8]}"


def ensure_topic(interest: dict, channel_id: str, actor_id: str) -> str:
    """The ``topics`` row an interest researches through.

    Topics are channel-owned. A channel-less or other-channel topic with a
    similar name is never reused (that produced orphan scheduler spam). New
    topics are created disabled so the daily schedule cannot pick them up for
    every creator — channel research starts them explicitly.
    """
    if interest.get("topic_id"):
        return str(interest["topic_id"])
    brief = _channel_brief(channel_id)
    persona = brief.get("persona") or {}
    keywords = derive_keywords(
        interest["label"], interest.get("question"),
        interest.get("research_questions"),
    )
    categories = derive_categories(interest["label"], interest.get("question"), brief)
    slug = _scoped_slug(interest["label"], channel_id)
    created = False
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM topics WHERE channel_id = %s "
                "AND lower(name) = lower(%s) ORDER BY created_at LIMIT 1",
                (channel_id, interest["label"]),
            )
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    "INSERT INTO topics (slug, name, categories, keywords, region, "
                    "language, enabled, channel_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, false, %s) "
                    "ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, "
                    "categories = EXCLUDED.categories, keywords = EXCLUDED.keywords, "
                    "channel_id = COALESCE(topics.channel_id, EXCLUDED.channel_id) "
                    "RETURNING id, (xmax = 0)",
                    (slug, interest["label"], categories, keywords,
                     persona.get("region") if isinstance(persona.get("region"), str) else None,
                     persona.get("language") if isinstance(persona.get("language"), str) else None,
                     channel_id),
                )
                row = cur.fetchone()
                created = bool(row[1])
            topic_id = str(row[0])
            cur.execute(
                "UPDATE channel_interests SET topic_id = %s, updated_at = now() "
                "WHERE id = %s AND topic_id IS DISTINCT FROM %s",
                (topic_id, interest["id"], topic_id),
            )
    if created:
        audit(actor_id, "topic.create", "topic", topic_id,
              {"name": interest["label"], "source": "channel_interest",
               "channel_id": channel_id})
    return topic_id


def _worker_online(user_id: str) -> bool | None:
    """Whether one of the user's paired devices was seen recently."""
    try:
        from .worker_protocol import ONLINE_WINDOW_SECONDS

        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM worker_devices WHERE user_id = %s "
                    "AND status = 'paired' AND last_seen_at > now() - "
                    "make_interval(secs => %s) LIMIT 1",
                    (user_id, ONLINE_WINDOW_SECONDS),
                )
                return cur.fetchone() is not None
    except Exception:
        return None


def _waiting_for_worker(user_id: str) -> bool:
    from .execution import is_remote

    return bool(is_remote() and _worker_online(user_id) is False)


# --- interests ---------------------------------------------------------------

@router.get("/me/channels/{channel_id}/interests")
def list_interests(channel_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    return {"items": _list(channel_id)}


@router.post("/me/channels/{channel_id}/interests")
def add_interests(channel_id: str, request: Request, payload: dict):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    raw = payload.get("items") if isinstance(payload.get("items"), list) else [payload]
    if len(raw) > MAX_ITEMS_PER_POST:
        raise HTTPException(422, f"at most {MAX_ITEMS_PER_POST} interests per request")
    cleaned = []
    for item in raw:
        if not isinstance(item, dict):
            raise HTTPException(422, "each interest must be an object")
        question = _text(item.get("question"), MAX_QUESTION) or None
        # A bare question is a valid interest: it becomes its own label.
        label = _text(item.get("label"), MAX_LABEL) or _text(question, MAX_LABEL)
        if not label:
            raise HTTPException(422, "label required")
        cleaned.append((
            label, question, _questions(item.get("research_questions")),
            _text(item.get("source"), 40) or "user",
        ))
    existing = {i["label"].lower() for i in _list(channel_id)}
    new_labels = {c[0].lower() for c in cleaned} - existing
    if len(existing) + len(new_labels) > MAX_INTERESTS:
        raise HTTPException(422, f"a channel can hold at most {MAX_INTERESTS} interests")
    with db.session() as conn:
        with conn.cursor() as cur:
            for label, question, questions, source in cleaned:
                cur.execute(
                    "INSERT INTO channel_interests (channel_id, label, question, "
                    "research_questions, source) VALUES (%s, %s, %s, %s, %s) "
                    "ON CONFLICT (channel_id, lower(label)) DO UPDATE SET "
                    "question = COALESCE(EXCLUDED.question, channel_interests.question), "
                    "updated_at = now()",
                    (channel_id, label, question, json.dumps(questions), source),
                )
    audit(user["id"], "channel.interests.add", "creator_channel", channel_id,
          {"count": len(cleaned)})
    return {"items": _list(channel_id)}


@router.patch("/me/channels/{channel_id}/interests/{interest_id}")
def patch_interest(channel_id: str, interest_id: str, request: Request,
                   payload: dict):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    current = _get(channel_id, interest_id)
    sets: list[str] = []
    params: list = []
    requery = False
    if "label" in payload:
        label = _text(payload.get("label"), MAX_LABEL)
        if not label:
            raise HTTPException(422, "label required")
        if label != current["label"]:
            requery = True
        sets.append("label = %s")
        params.append(label)
    if "question" in payload:
        question = _text(payload.get("question"), MAX_QUESTION) or None
        if question != current["question"]:
            requery = True
        sets.append("question = %s")
        params.append(question)
    if "research_questions" in payload:
        sets.append("research_questions = %s")
        params.append(json.dumps(_questions(payload.get("research_questions"))))
        requery = True
    if "priority" in payload:
        try:
            priority = int(payload.get("priority"))
        except (TypeError, ValueError):
            raise HTTPException(422, "priority must be an integer")
        sets.append("priority = %s")
        params.append(max(-1000, min(1000, priority)))
    if "status" in payload:
        if payload.get("status") not in STATUSES:
            raise HTTPException(422, "status must be active or paused")
        sets.append("status = %s")
        params.append(payload["status"])
    if not sets:
        return current
    if requery:
        # The topic is resolved again at the next research so the new wording
        # drives the queries. Earlier runs keep pointing at their own topic.
        sets.append("topic_id = NULL")
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE channel_interests SET {', '.join(sets)}, updated_at = now() "
                    "WHERE id = %s AND channel_id = %s",
                    params + [current["id"], channel_id],
                )
    except Exception as exc:
        if "channel_interests_label_idx" in str(exc):
            raise HTTPException(409, "this channel already has that interest")
        raise
    return _get(channel_id, current["id"])


@router.delete("/me/channels/{channel_id}/interests/{interest_id}")
def delete_interest(channel_id: str, interest_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    current = _get(channel_id, interest_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM channel_interests WHERE id = %s AND channel_id = %s",
                (current["id"], channel_id),
            )
    audit(user["id"], "channel.interests.delete", "creator_channel", channel_id,
          {"label": current["label"]})
    return {"deleted": True}


@router.post("/me/channels/{channel_id}/interests/suggest")
def suggest_interests(channel_id: str, request: Request):
    """Unique, research-backed starting points for this channel.

    Prefers topics mined from the channel's own audience questions and stored
    evidence (never a repeat of what it already has); falls back to the
    channel's stated pillars only when there is no research history yet.
    """
    user = current_user(request)
    channel_id = _own(channel_id, user)
    mined = suggest_topics(channel_id)
    if mined:
        return {"source": "research_mined", "job_id": None, "items": mined}
    brief = _channel_brief(channel_id)
    persona, strategy = brief["persona"], brief["strategy"]
    pools = [
        persona.get("content_pillars"), strategy.get("content_pillars"),
        persona.get("interests"), brief.get("niches"),
        [persona.get("niche")] if persona.get("niche") else [],
    ]
    existing = {i["label"].lower() for i in _list(channel_id)}
    items: list[dict] = []
    for pool in pools:
        # Wizard-saved persona fields carry provenance: {"value": ..., "provenance": ...}.
        # Iterating that dict yielded the labels "value" and "provenance".
        if isinstance(pool, dict):
            pool = pool.get("value")
        if isinstance(pool, str):
            pool = [pool]
        for value in pool or []:
            if isinstance(value, dict):
                value = value.get("value") or value.get("label")
            if not isinstance(value, str):
                continue
            label = _text(value, MAX_LABEL)
            if not label or label.lower() in existing:
                continue
            existing.add(label.lower())
            items.append({"label": label, "question": None})
            if len(items) >= MAX_SUGGESTIONS:
                break
        if len(items) >= MAX_SUGGESTIONS:
            break
    return {"source": "curated", "job_id": None, "items": items}


@router.post("/me/channels/{channel_id}/interests/trending")
def trending_interests(channel_id: str, request: Request):
    """Topics trending in this channel's niche right now, from real YouTube
    views and upload dates over the last two weeks. No model call: seconds,
    not minutes. Each item carries its evidence and a plain "why now"."""
    from . import trending

    user = current_user(request)
    channel_id = _own(channel_id, user)
    allowed, wait = trending.allow_request(user["id"])
    if not allowed:
        # Each uncached check costs shared YouTube quota; one per user per 20 s.
        raise HTTPException(429, f"checked moments ago; try again in {int(wait) + 1}s")
    brief = _channel_brief(channel_id)
    interests = [i["label"] for i in _list(channel_id, only_active=True)]
    seeds = trending.seeds_for(brief, interests)
    # Relevance context (niche, pillars, interests, educational or not) and the
    # caller's own quota share.
    result = trending.trending_for(
        seeds, _existing_topics(channel_id),
        context=trending.context_for(brief, interests), user_id=user["id"],
    )
    audit(user["id"], "channel.interests.trending", "creator_channel", channel_id,
          {"seeds": result.get("seeds"), "status": result.get("status"),
           "items": len(result.get("items") or [])})
    return result


# --- daily topic discovery: today's topics for this channel (Agent C) ---------------
# Contract (web/components/topic-suggestions.tsx):
#   GET  /me/channels/{id}/topic-suggestions?tz=Area/City
#        -> today's stored suggestions at once (<1 s); a background refresh starts
#           when there are none for the channel's local day or they are stale.
#   POST /me/channels/{id}/topic-suggestions/refresh {tz?, wait?}
#        -> wait=true runs one scan now (hard deadline 25 s) and returns it.
#   POST /me/channels/{id}/topic-suggestions/actions
#        {action: research|save|dismiss|customize|explore, ids?: [...], all?: bool,
#         label?, question?, mode?}
#        research with ids = "Research selected", with all = "Research all".

SUGGESTION_ACTIONS = ("research", "save", "dismiss", "customize", "explore")


def _discovery_inputs(channel_id: str, tz_name: str | None):
    from . import topic_discovery as td

    brief = _channel_brief(channel_id)
    interests = [i["label"] for i in _list(channel_id, only_active=True)]
    context = td.channel_context(brief, interests)
    # The channel's own day: its persona timezone, else the owner's research
    # timezone (Settings), else the viewer's browser zone, else UTC. The
    # profile default 'UTC' does not override a browser zone.
    zone = context.get("timezone")
    if not zone:
        try:
            rows = db.read(
                "SELECT p.research_timezone FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id WHERE c.id = %s",
                (channel_id,))
            stored = rows[0][0] if rows else None
            zone = stored if stored and (stored != "UTC" or not tz_name) else None
        except Exception:  # noqa: BLE001 - before the column existed
            zone = None
    tz = td.resolve_timezone(zone or tz_name)
    return td, context, tz


def _with_actions(view: dict) -> dict:
    view["actions"] = list(SUGGESTION_ACTIONS)
    view["max_research_per_request"] = MAX_RUNS_PER_REQUEST
    return view


@router.get("/me/channels/{channel_id}/topic-suggestions")
def topic_suggestions(channel_id: str, request: Request, tz: str | None = None):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    td, context, zone = _discovery_inputs(channel_id, tz)
    view = td.cached_view(channel_id, context, tz=zone, user_id=user["id"],
                          existing=_existing_topics(channel_id))
    return _with_actions(view)


@router.post("/me/channels/{channel_id}/topic-suggestions/refresh")
def refresh_topic_suggestions(channel_id: str, request: Request, payload: dict | None = None):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    payload = payload or {}
    allowed, wait_s = _refresh_allowed(user["id"])
    if not allowed:
        raise HTTPException(429, f"refreshed moments ago; try again in {int(wait_s) + 1}s")
    td, context, zone = _discovery_inputs(channel_id, payload.get("tz"))
    existing = _existing_topics(channel_id)
    if payload.get("wait"):
        result = td.refresh(channel_id, context, tz=zone, user_id=user["id"],
                            existing=existing, background=False)
        if result is None:
            view = td.cached_view(channel_id, context, tz=zone, user_id=user["id"],
                                  existing=existing)
            view["status"] = "refreshing"
            return _with_actions(view)
        audit(user["id"], "channel.topic_suggestions.scan", "creator_channel", channel_id,
              {"items": len(result.get("items") or []), "status": result.get("status"),
               "elapsed": result.get("elapsed_seconds")})
        return _with_actions({**result, "refreshing": False})
    td.refresh(channel_id, context, tz=zone, user_id=user["id"], existing=existing)
    view = td.cached_view(channel_id, context, tz=zone, user_id=user["id"], existing=existing)
    view["refreshing"] = True
    return _with_actions(view)


_refresh_last: dict[str, float] = {}
REFRESH_COOLDOWN_SECONDS = 15


def _refresh_allowed(user_id: str) -> tuple[bool, float]:
    import time as _time

    now = _time.monotonic()
    last = _refresh_last.get(user_id)
    if last is not None and now - last < REFRESH_COOLDOWN_SECONDS:
        return False, REFRESH_COOLDOWN_SECONDS - (now - last)
    if len(_refresh_last) > 5000:
        _refresh_last.clear()
    _refresh_last[user_id] = now
    return True, 0.0


def _suggestion_rows(channel_id: str, ids: list[str] | None, all_new: bool) -> list[dict]:
    if all_new:
        rows = db.read(
            "SELECT id, key, payload, state, interest_id FROM topic_suggestions "
            "WHERE channel_id = %s AND state IN ('new', 'saved') "
            "AND local_day >= current_date - 1 "
            "ORDER BY (payload->>'score')::float DESC NULLS LAST LIMIT %s",
            (channel_id, MAX_RUNS_PER_REQUEST),
        )
    else:
        clean = [_uuid(i, "suggestion") for i in dict.fromkeys(str(i) for i in ids or [])]
        if not clean:
            raise HTTPException(422, "select at least one suggestion, or pass all")
        rows = db.read(
            "SELECT id, key, payload, state, interest_id FROM topic_suggestions "
            "WHERE channel_id = %s AND id = ANY(%s::uuid[])",
            (channel_id, clean),
        )
        if len(rows) != len(clean):
            raise HTTPException(404, "suggestion not found")
    return [{"id": str(r[0]), "key": r[1], "payload": r[2] or {}, "state": r[3],
             "interest_id": str(r[4]) if r[4] else None} for r in rows]


def _seed_evidence(topic_id: str, payload: dict) -> int:
    """Store a suggestion's sources as evidence on its topic (dated, with
    their ORIGINAL retrieval time)."""
    import hashlib

    records = []
    for src in payload.get("sources") or []:
        url, title = src.get("url"), src.get("title")
        if not (url and title):
            continue
        provider = src.get("provider") or "rss"
        records.append({
            "provider": provider, "method": "topic_discovery.source", "source_url": url,
            "external_id": None, "title": f"{payload.get('topic')}: {title}"[:400]
            if payload.get("kind") == "release" else title,
            "summary": payload.get("why_today"), "published_at": src.get("published_at"),
            "retrieved_at": src.get("retrieved_at"),
            "fingerprint": hashlib.sha256(f"{provider}:{url.strip()}".encode()).hexdigest(),
        })
    if not records:
        return 0
    with db.session() as conn:
        with conn.cursor() as cur:
            return intelligence.store_evidence(cur, topic_id, records)


def _set_state(ids: list[str], state: str, interest_ids: dict[str, str] | None = None) -> None:
    interest_ids = interest_ids or {}
    with db.session() as conn:
        with conn.cursor() as cur:
            for sid in ids:
                cur.execute(
                    "UPDATE topic_suggestions SET state = %s, updated_at = now(), "
                    "interest_id = COALESCE(%s::uuid, interest_id) WHERE id = %s",
                    (state, interest_ids.get(sid), sid),
                )


def _interest_for(channel_id: str, label: str, question: str | None) -> dict:
    """The channel interest for a suggestion: created (source
    'daily_discovery') or the existing one with the same label."""
    label = _text(label, MAX_LABEL)
    if not label:
        raise HTTPException(422, "label required")
    existing = {i["label"].lower(): i for i in _list(channel_id)}
    if label.lower() not in existing and len(existing) >= MAX_INTERESTS:
        raise HTTPException(422, f"a channel can hold at most {MAX_INTERESTS} interests")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO channel_interests (channel_id, label, question, "
                "research_questions, source) VALUES (%s, %s, %s, %s, 'daily_discovery') "
                "ON CONFLICT (channel_id, lower(label)) DO UPDATE SET "
                "question = COALESCE(EXCLUDED.question, channel_interests.question), "
                "updated_at = now() RETURNING id",
                (channel_id, label, _text(question, MAX_QUESTION) or None, json.dumps([])),
            )
            interest_id = str(cur.fetchone()[0])
    return _get(channel_id, interest_id)


@router.post("/me/channels/{channel_id}/topic-suggestions/actions")
def topic_suggestion_actions(channel_id: str, request: Request, payload: dict | None = None):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    payload = payload or {}
    action = payload.get("action")
    if action not in SUGGESTION_ACTIONS:
        raise HTTPException(422, f"action must be one of {', '.join(SUGGESTION_ACTIONS)}")
    ids = payload.get("ids") if isinstance(payload.get("ids"), list) else None
    all_new = bool(payload.get("all")) and action == "research"
    if ids and len(ids) > MAX_RUNS_PER_REQUEST and action == "research":
        raise HTTPException(422, f"select at most {MAX_RUNS_PER_REQUEST} suggestions at once")
    if ids and len(ids) > MAX_ITEMS_PER_POST:
        raise HTTPException(422, f"at most {MAX_ITEMS_PER_POST} suggestions per request")
    rows = _suggestion_rows(channel_id, ids, all_new)
    if not rows:
        raise HTTPException(422, "no suggestion is waiting to be researched")
    if action == "dismiss":
        _set_state([r["id"] for r in rows], "dismissed")
        audit(user["id"], "channel.topic_suggestions.dismiss", "creator_channel", channel_id,
              {"count": len(rows)})
        return {"action": action, "items": [{"id": r["id"], "state": "dismissed"} for r in rows]}
    if action == "explore":
        from . import topic_discovery as td

        target = rows[0]["payload"]
        pool = db.read(
            "SELECT id, payload FROM topic_suggestions WHERE channel_id = %s "
            "AND state <> 'dismissed' AND local_day >= current_date - 2", (channel_id,))
        candidates = [{**(p or {}), "id": str(i)} for i, p in pool]
        return {"action": action, "id": rows[0]["id"],
                "related": td.related(target, candidates),
                "queries": [target.get("topic"), *(target.get("angles") or [])][:4]}
    if action == "customize":
        if len(rows) != 1:
            raise HTTPException(422, "customize one suggestion at a time")
        label = payload.get("label") or rows[0]["payload"].get("topic")
        question = payload.get("question") or rows[0]["payload"].get("research_question")
        interest = _interest_for(channel_id, label, question)
        _set_state([rows[0]["id"]], "saved", {rows[0]["id"]: interest["id"]})
        return {"action": action, "items": [{"id": rows[0]["id"], "state": "saved",
                                             "interest": interest}]}
    interests: dict[str, dict] = {}
    for r in rows:
        p = r["payload"]
        interests[r["id"]] = _interest_for(channel_id, p.get("topic") or "",
                                           p.get("research_question"))
    if action == "save":
        _set_state(list(interests), "saved", {k: v["id"] for k, v in interests.items()})
        audit(user["id"], "channel.topic_suggestions.save", "creator_channel", channel_id,
              {"count": len(rows)})
        return {"action": action, "items": [{"id": k, "state": "saved", "interest": v}
                                            for k, v in interests.items()]}
    # research: "Research" (one), "Research selected" (ids) or "Research all" (all)
    from .user_limits import enforce

    enforce(user, "research")
    mode = intelligence.normalise_mode(payload.get("mode") or "standard")
    if mode not in MODES:
        raise HTTPException(422, "mode must be one of " + ", ".join(MODES))
    active = _active_runs(channel_id)
    runs, started_ids = [], {}
    rows_by_id = {r["id"]: r for r in rows}
    for sid, interest in interests.items():
        # The scan's own dated sources become the topic's first evidence, so
        # the run can write from the release notes or article that made the
        # topic news today even when its broad sources have nothing on it.
        try:
            topic_id = ensure_topic(interest, channel_id, user["id"])
            interest = {**interest, "topic_id": topic_id}
            _seed_evidence(topic_id, rows_by_id[sid]["payload"])
        except Exception:  # noqa: BLE001 - seeding is a head start, never a blocker
            pass
        result = _queue_interest(user, channel_id, interest, mode, False, active)
        if result.get("run_id") and not result.get("duplicate"):
            active += 1
        if result.get("run_id"):
            started_ids[sid] = interest["id"]
        runs.append({**result, "suggestion_id": sid})
    if started_ids:
        _set_state(list(started_ids), "researched", started_ids)
    audit(user["id"], "channel.topic_suggestions.research", "creator_channel", channel_id,
          {"requested": len(rows), "started": len(started_ids), "all": all_new})
    return {"action": action, "runs": runs,
            "started": sum(1 for r in runs if r.get("run_id") and not r.get("duplicate")),
            "waiting_for_worker": _waiting_for_worker(user["id"])}


# --- research ----------------------------------------------------------------

def _active_runs(channel_id: str) -> int:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM research_runs WHERE channel_id = %s "
                "AND status IN ('running', 'waiting')", (channel_id,),
            )
            return int(cur.fetchone()[0])


@router.post("/me/channels/{channel_id}/research")
def start_research(channel_id: str, request: Request, payload: dict | None = None):
    user = current_user(request)
    from .user_limits import enforce

    enforce(user, "research")
    channel_id = _own(channel_id, user)
    payload = payload or {}
    mode = intelligence.normalise_mode(payload.get("mode") or "standard")
    if mode not in MODES:
        raise HTTPException(422, "mode must be one of " + ", ".join(MODES))
    more = bool(payload.get("more"))
    codes = payload.get("feedback") or []
    if not isinstance(codes, list) or any(
        c not in intelligence.FEEDBACK_CODES for c in codes
    ):
        raise HTTPException(422, "unknown feedback code")
    note = _text(payload.get("note"), 300) or None
    feedback = None
    if more or codes or note:
        feedback = {"codes": list(dict.fromkeys(codes)), "note": note, "more": more}

    if payload.get("interest_id"):
        interests = [_get(channel_id, payload["interest_id"])]
    else:
        interests = _list(channel_id, only_active=True)[:MAX_RUNS_PER_REQUEST]
    if not interests:
        raise HTTPException(422, "add an interest to this channel before researching")
    active = _active_runs(channel_id)
    # With no specific interest this is "research every direction", the same
    # intent as the batch path: each direction gets its own durable run and the
    # research pool bounds real concurrency. A single chosen direction keeps
    # the one-live-run-per-channel guard.
    queue_all = not bool(payload.get("interest_id"))

    runs: list[dict] = []
    for interest in interests:
        if more and active >= MAX_ACTIVE_RUNS:
            # A bounded budget: "research more" cannot stack runs without limit.
            runs.append({
                "run_id": None, "job_id": None, "interest_id": interest["id"],
                "topic_id": interest.get("topic_id"), "status": "not_started",
                "duplicate": False,
                "reason": f"{MAX_ACTIVE_RUNS} runs are already active for this channel",
            })
            continue
        topic_id = ensure_topic(interest, channel_id, user["id"])
        try:
            started = intelligence.start_topic_run(
                topic_id, user, channel_id, mode, force=more,
                interest_id=interest["id"], feedback=feedback,
                queue=queue_all,
            )
        except ValueError as exc:
            raise HTTPException(404 if "not found" in str(exc) else 422, str(exc))
        duplicate = bool(started.get("duplicate"))
        if not duplicate:
            active += 1
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE channel_interests SET last_researched_at = now() "
                        "WHERE id = %s", (interest["id"],),
                    )
            # The creator just asked for this brief, so it gets the computer:
            # checkpoint the scheduled (daily) runs and let them resume when
            # this drains. Nothing is lost — they stop at their next checkpoint.
            try:
                intelligence.defer_active_research(
                    autonomous_only=True,
                    reason=("Deferred: your research is using the computer. "
                            "Resumes automatically when it is done."))
            except Exception:  # noqa: BLE001 - deferral is an optimisation
                pass
        runs.append({
            "run_id": started.get("run_id"), "job_id": started.get("job_id"),
            "interest_id": interest["id"], "topic_id": topic_id,
            "status": started.get("status"), "duplicate": duplicate,
        })
    audit(user["id"], "channel.research.start", "creator_channel", channel_id,
          {"runs": len([r for r in runs if r["run_id"] and not r["duplicate"]]),
           "mode": mode, "more": more, "feedback": (feedback or {}).get("codes")})
    return {"runs": runs, "waiting_for_worker": _waiting_for_worker(user["id"])}


# The stored result carries full candidates, clusters and scripts' inputs; a
# list of runs only needs what a compact row shows.
_RESULT_KEYS = (
    "topic_name", "idea_ids", "ai_fallback", "no_new_opportunities",
    "no_new_reason", "steer", "script_failures", "latency_ms", "recovery_pending",
    "outcome",
)


def _compact_result(result: dict | None) -> dict:
    result = result or {}
    out = {k: result[k] for k in _RESULT_KEYS if k in result}
    out["candidates"] = [
        {"title": c.get("title"), "angle": c.get("angle")}
        for c in (result.get("candidates") or []) if isinstance(c, dict)
    ]
    out["rejected"] = [
        {"title": r.get("title"), "gates": r.get("gates"),
         "creative_defects": r.get("creative_defects"),
         "stage": r.get("stage"), "similar_to": r.get("similar_to")}
        for r in (result.get("rejected") or []) if isinstance(r, dict)
    ]
    return out


def _failures(run: dict) -> list[dict]:
    """Source failures and script failures of a run, as recorded. Never guessed."""
    counters = run.get("counters") or {}
    out = [
        {"source": key, "reason": info.get("reason"),
         "detail": info.get("detail"), "count": info.get("count")}
        for key, info in (counters.get("failures") or {}).items()
        if isinstance(info, dict)
    ]
    for failure in (run.get("result") or {}).get("script_failures") or []:
        out.append({"source": "script", "reason": failure.get("reason"),
                    "detail": failure.get("title"), "count": 1})
    if run.get("error") and run.get("status") == "failed":
        out.append({"source": "run", "reason": "failed",
                    "detail": str(run["error"])[:300], "count": 1})
    return out


@router.get("/me/channels/{channel_id}/research")
def channel_runs(channel_id: str, request: Request, limit: int = 20,
                 full: bool = False):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    limit = max(1, min(int(limit), 50))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {intelligence.RUN_SELECT}, to_jsonb(r)->>'interest_id', "
                "to_jsonb(r)->'source_plan', to_jsonb(r)->'feedback', t.name "
                "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
                "WHERE r.channel_id = %s ORDER BY r.created_at DESC LIMIT %s",
                (channel_id, limit),
            )
            rows = cur.fetchall()
    labels = {i["id"]: i["label"] for i in _list(channel_id)}
    runs = []
    for row in rows:
        run = intelligence._serialize_run(row[:20])
        interest_id, plan, feedback, topic_name = row[20], row[21], row[22], row[23]
        counters = run.get("counters") or {}
        run["failures"] = _failures(run)
        if not full:
            run["result"] = _compact_result(run.get("result"))
        run["interest_id"] = interest_id
        # A deleted interest leaves its runs; the topic name is what was researched.
        run["interest_label"] = labels.get(interest_id) or topic_name
        run["topic_name"] = topic_name
        run["source_plan"] = (
            plan if isinstance(plan, list) else counters.get("source_plan") or []
        )
        run["sources_skipped"] = counters.get("sources_skipped") or []
        # What was actually asked and what came back, per source; how much of
        # the evidence is primary, news or video; and each idea of the run with
        # its script state, as it lands. Absent on runs older than these fields.
        run["sources_queried"] = counters.get("sources_queried") or []
        run["queried"] = [
            q.get("source") for q in run["sources_queried"]
            if isinstance(q, dict) and q.get("requests")
        ] or [k for k, n in (counters.get("requests_by_provider") or {}).items() if n]
        run["evidence_by_source"] = counters.get("evidence_by_source") or {}
        run["coverage"] = counters.get("coverage")
        run["missing_credentials"] = counters.get("missing_credentials") or []
        run["ideas"] = counters.get("idea_progress") or []
        run["feedback"] = feedback if isinstance(feedback, dict) else None
        run["waiting_for_worker"] = run.get("status") == "waiting"
        runs.append(run)
    return {"runs": runs}


@router.get("/me/channels/{channel_id}/discovery")
def channel_discovery(channel_id: str, request: Request, limit: int = 50,
                      topic_id: str | None = None):
    """The real videos and channels this channel's research has discovered.

    Video-first evidence (mandate §6): every reference carries the query family
    that found it, the channel it came from and the public metadata needed to
    reason about it. No predicted metrics, no invented references.
    """
    user = current_user(request)
    channel_id = _own(channel_id, user)
    limit = max(1, min(int(limit), 200))
    params: list = [channel_id]
    topic_filter = ""
    if topic_id:
        topic_filter = " AND t.id = %s"
        params.append(_uuid(topic_id, "topic"))
    params.append(limit)
    with db.session() as conn:
        with conn.cursor() as cur:
            # One video can be discovered under two topics of the same channel
            # (a re-run, a second interest). The store allows that; the screen
            # must not render the same reference twice, so pick the most recent
            # topic per video id before ordering and limiting.
            cur.execute(
                "SELECT video_id, url, title, summary, channel_title, "
                "youtube_channel_id, thumbnail_url, published_at, "
                "duration_seconds, view_count, like_count, comment_count, "
                "format, families, strategy, matched_terms, retrieved_at, "
                "name, topic_id "
                "FROM ("
                "  SELECT DISTINCT ON (v.video_id) "
                "         v.video_id, v.url, v.title, v.summary, v.channel_title, "
                "         v.youtube_channel_id, v.thumbnail_url, v.published_at, "
                "         v.duration_seconds, v.view_count, v.like_count, "
                "         v.comment_count, v.format, v.families, v.strategy, "
                "         v.matched_terms, v.retrieved_at, t.name, t.id AS topic_id "
                "  FROM discovered_videos v JOIN topics t ON t.id = v.topic_id "
                f"  WHERE t.channel_id = %s{topic_filter} "
                "  ORDER BY v.video_id, v.published_at DESC NULLS LAST, "
                "            v.retrieved_at DESC"
                ") AS picked "
                "ORDER BY published_at DESC NULLS LAST, retrieved_at DESC "
                "LIMIT %s",
                tuple(params),
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT b.topic_id, t.name, b.payload, b.counts, b.updated_at::text "
                "FROM research_briefs b JOIN topics t ON t.id = b.topic_id "
                "WHERE t.channel_id = %s ORDER BY b.updated_at DESC LIMIT 12",
                (channel_id,))
            brief_rows = cur.fetchall()
    videos = [{
        "video_id": r[0], "url": r[1], "title": r[2], "summary": r[3],
        "channel_title": r[4], "channel_id": r[5], "thumbnail": r[6],
        "published_at": r[7].isoformat() if r[7] else None,
        "duration_seconds": r[8], "view_count": r[9], "like_count": r[10],
        "comment_count": r[11], "format": r[12], "families": r[13] or [],
        "strategy": r[14], "matched_terms": r[15] or [],
        "retrieved_at": r[16].isoformat() if r[16] else None,
        "topic_name": r[17], "topic_id": str(r[18]),
    } for r in rows]
    landscape: dict[str, dict] = {}
    for video in videos:
        key = video["channel_id"] or (video["channel_title"] or "").lower()
        if not key:
            continue
        group = landscape.setdefault(key, {
            "channel_id": video["channel_id"], "channel_title": video["channel_title"],
            "videos": 0, "families": set(), "latest": None,
        })
        group["videos"] += 1
        group["families"].update(video["families"])
        published = video["published_at"] or ""
        if published and (group["latest"] is None or published > group["latest"]):
            group["latest"] = published
    channels = sorted(
        ({"channel_id": g["channel_id"], "channel_title": g["channel_title"],
          "videos": g["videos"], "families": sorted(g["families"]),
          "latest": g["latest"]} for g in landscape.values()),
        key=lambda c: (-c["videos"], str(c["channel_title"] or "")),
    )
    used = connectors.youtube_units_today()
    allowed, remaining = video_discovery.search_budget(used)
    briefs = [{
        "topic_id": str(r[0]), "topic_name": r[1], "brief": r[2],
        "counts": r[3] or {}, "updated_at": r[4],
    } for r in brief_rows]
    return {
        "videos": videos, "channels": channels, "count": len(videos),
        "briefs": briefs,
        "quota": {
            "used_units": used, "remaining_units": remaining,
            "reserved_units": video_discovery.RESERVED_SEARCH_UNITS,
            "daily_units": video_discovery.DEFAULT_DAILY_SEARCH_UNITS,
            "units_per_query": video_discovery.SEARCH_UNITS_PER_QUERY,
            "allowed_queries": allowed,
            "note": ("units are the project's documented 10,000/day; verify in "
                     "Google Cloud Console"),
        },
    }


@router.get("/me/channels/{channel_id}/candidates")
def channel_candidates(channel_id: str, request: Request, stage: str | None = None,
                        validation: str | None = None, limit: int = 100):
    """Every stored creative candidate for this channel, with its provenance.

    Premises and concepts are written the moment the model returns them, so a
    run that stops later still leaves its useful output inspectable. Nothing
    here is presented as a verified recommendation: the validation field says
    exactly what was checked.
    """
    user = current_user(request)
    channel_id = _own(channel_id, user)
    limit = max(1, min(int(limit), 200))
    topics = db.read("SELECT id FROM topics WHERE channel_id = %s", (channel_id,)) or []
    if not topics:
        return {"items": [], "count": 0}
    ids = [str(t[0]) for t in topics]
    placeholders = ",".join(["%s"] * len(ids))
    sql = (f"SELECT id, topic_id, stage, title, premise, archetype, effort, angle, "
           f"hook, source_ids, validation, validation_reason, rank, created_at::text "
           f"FROM creative_candidates WHERE topic_id IN ({placeholders})")
    params: list = list(ids)
    if stage:
        sql += " AND stage = %s"
        params.append(stage)
    if validation:
        sql += " AND validation = %s"
        params.append(validation)
    sql += " ORDER BY created_at DESC, rank NULLS LAST LIMIT %s"
    params.append(limit)
    rows = db.read(sql, tuple(params)) or []
    return {
        "items": [{
            "id": r[0], "topic_id": str(r[1]), "stage": r[2], "title": r[3],
            "premise": r[4], "archetype": r[5], "effort": r[6], "angle": r[7],
            "hook": r[8], "source_ids": r[9] or [], "validation": r[10],
            "validation_reason": r[11], "rank": r[12], "created_at": r[13],
        } for r in rows],
        "count": len(rows),
    }


def _owned_run(run_id: str, user: dict) -> dict:
    run = intelligence.get_run(_uuid(run_id, "run"))
    if (run is None or not run.get("channel_id")
            or not intelligence._channel_owned(run["channel_id"], user["id"])):
        raise HTTPException(404, "run not found")
    return run


@router.get("/me/research-runs/{run_id}/events")
def research_run_events(run_id: str, request: Request):
    """Incremental execution timeline for one research pipeline."""
    from . import research_events

    user = current_user(request)
    run = _owned_run(run_id, user)
    after = request.query_params.get("after")
    try:
        limit = int(request.query_params.get("limit", 100))
    except ValueError:
        limit = 100
    items = research_events.list_events(run["id"], after_id=after, limit=limit)
    return {"run_id": run["id"], "items": items}


@router.get("/me/research-runs/{run_id}/events/stream")
async def research_run_events_stream(run_id: str, request: Request):
    """SSE of new execution events; reconnect with Last-Event-ID or ?after=."""
    import asyncio

    from fastapi.responses import StreamingResponse

    from . import research_events

    user = current_user(request)
    run = _owned_run(run_id, user)
    after = request.query_params.get("after") or request.headers.get("last-event-id")

    async def gen():
        nonlocal after
        # Initial backlog, then poll the same table every second.
        while True:
            if await request.is_disconnected():
                break
            try:
                # A blocking DB read inside this async generator would stall the
                # event loop for every connected viewer; run it in a thread.
                items = await asyncio.to_thread(
                    research_events.list_events, run["id"], after_id=after, limit=50,
                )
            except Exception:
                items = []
            for item in items:
                after = item["id"]
                payload = json.dumps(item, default=str)
                yield f"id: {item['id']}\nevent: execution\ndata: {payload}\n\n"
            await asyncio.sleep(1.0)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _controls_changed(user: dict) -> None:
    """A run control changed state: drop cached views so the next read shows it."""
    try:
        from . import dashboard, execution_center

        execution_center.invalidate(user["id"])
        dashboard.invalidate(user["id"])
    except Exception:  # noqa: BLE001 - caches expire within seconds anyway
        pass


@router.post("/me/research-runs/{run_id}/cancel")
def cancel_run(run_id: str, request: Request):
    """Stop a running, waiting or paused run. Everything already finished is
    kept. D5: a paused run used to be refused ("Nothing to stop") and lingered;
    nothing executes a paused run, so it is finalized at once."""
    from . import execution_center

    user = current_user(request)
    run = _owned_run(run_id, user)
    if run["status"] == "paused":
        execution_center.cancel_paused(run["id"], user)
        _controls_changed(user)
        return {"ok": True, "status": "cancelled"}
    if run["status"] not in ("running", "waiting"):
        return {"ok": False, "status": run["status"]}
    result = intelligence.cancel_topic_run(run["id"], user)
    _controls_changed(user)
    return {"ok": True, "status": "cancelled" if result.get("stopped") else "cancelling"}


@router.post("/me/research-runs/{run_id}/pause")
def pause_run(run_id: str, request: Request):
    """Pause at a safe checkpoint. The pipeline finishes whatever stage it is
    already in, then stops before the next one; it does not kill an in-flight
    model call. D4: a run parked waiting for a device never reaches a
    checkpoint, so it is paused at once (status ``paused``); the queued model
    call is kept for Resume."""
    from . import execution_center

    user = current_user(request)
    run = _owned_run(run_id, user)
    if run["status"] not in ("running", "waiting"):
        return {"ok": False, "status": run["status"]}
    intelligence.pause_topic_run(run["id"], user)
    landed = execution_center.pause_parked([run["id"]]) if run["status"] == "waiting" else []
    _controls_changed(user)
    return {"ok": True, "status": "paused" if landed else "pause_requested"}


@router.post("/me/research-runs/{run_id}/resume")
def resume_run(run_id: str, request: Request):
    """Continue a paused/failed/interrupted run from its last checkpoint.
    Never repeats a stage that already completed."""
    user = current_user(request)
    run = _owned_run(run_id, user)
    try:
        result = intelligence.resume_topic_run(run["id"], user)
    except ValueError as exc:
        if "not found" in str(exc):
            raise HTTPException(404, str(exc))
        raise HTTPException(409, str(exc))
    _controls_changed(user)
    return result


@router.post("/me/research-runs/{run_id}/instructions")
def add_instruction(run_id: str, request: Request, payload: dict | None = None):
    """Live guidance for a running pipeline — a preference applied at the
    next safe checkpoint, never an override of the hard rules.

    D10: guidance for a run that already ended is not an input error. It
    answers ``{"ok": false, "status": ...}`` like pause and cancel do (it used
    to be a 422 that surfaced as a console error)."""
    user = current_user(request)
    run = _owned_run(run_id, user)
    text = ((payload or {}).get("text") or "").strip()
    if not text:
        raise HTTPException(422, "instruction text is required")
    if run["status"] not in ("running", "waiting", "paused"):
        return {"ok": False, "status": run["status"]}
    try:
        out = intelligence.add_run_instruction(run["id"], user["id"], text)
    except ValueError as exc:
        if "live run" in str(exc):  # it ended between the two reads
            return {"ok": False, "status": (intelligence.get_run(run["id"]) or {}).get("status")}
        raise HTTPException(422, str(exc))
    return {"ok": True, **out}


@router.get("/research/sources")
def research_sources(request: Request):
    """Every source the product knows, with its honest state."""
    current_user(request)
    return {"sources": connectors.source_status()}


@router.get("/me/channels/{channel_id}/automation")
def get_automation(channel_id: str, request: Request):
    """This channel's trend-radar settings: a bounded, staged, opt-in scan —
    never a full research-and-script pipeline on a timer. See
    ``trend_radar.py``."""
    from . import trend_radar

    user = current_user(request)
    channel_id = _own(channel_id, user)
    return trend_radar.get_settings(channel_id)


@router.put("/me/channels/{channel_id}/automation")
def save_automation(channel_id: str, request: Request, payload: dict | None = None):
    from . import trend_radar

    user = current_user(request)
    channel_id = _own(channel_id, user)
    payload = payload or {}
    try:
        return trend_radar.save_settings(
            channel_id,
            enabled=bool(payload.get("enabled")),
            interval_minutes=int(payload.get("interval_minutes") or 60),
            max_new_opportunities=int(payload.get("max_new_opportunities") or 1),
        )
    except (TypeError, ValueError):
        raise HTTPException(422, "interval_minutes and max_new_opportunities must be numbers")


# --- batch research: selected / all / again --------------------------------------

def _topic_run_now(channel_id: str, topic_id: str):
    """The topic's live run, else today's latest run, else None."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, status, stage FROM research_runs WHERE channel_id = %s "
                "AND topic_id = %s AND (status IN ('running', 'waiting') "
                "OR created_at::date = current_date) "
                "ORDER BY (status IN ('running', 'waiting')) DESC, created_at DESC LIMIT 1",
                (channel_id, topic_id),
            )
            return cur.fetchone()


def _queue_interest(user: dict, channel_id: str, interest: dict, mode: str,
                    again: bool, active: int, queue: bool = False) -> dict:
    """Queue one interest's research behind the queue's own concurrency cap.

    Unlike the single-run path, another topic running for the channel does
    not block this one: the runs queue and the research worker runs them one
    (or ``RESEARCH_CONCURRENCY``) at a time. Per topic it still never stacks
    a second live run, and a topic researched today is only redone when the
    creator asks to research it again.

    ``queue`` is the batch path: it enqueues the run instead of refusing once
    ``MAX_ACTIVE_RUNS`` is reached, so every selected topic gets a durable,
    resumable run and the research pool bounds real concurrency.
    """
    base = {"interest_id": interest["id"], "label": interest["label"],
            "run_id": None, "job_id": None, "topic_id": interest.get("topic_id"),
            "duplicate": False}
    if interest.get("status") != "active":
        return {**base, "status": "not_started", "reason": "the interest is paused"}
    topic_id = ensure_topic(interest, channel_id, user["id"])
    base["topic_id"] = topic_id
    current = _topic_run_now(channel_id, topic_id)
    if current and current[1] in ("running", "waiting"):
        return {**base, "run_id": str(current[0]), "status": current[1], "duplicate": True,
                "reason": "already researching this topic"}
    if current and not again and intelligence.should_dedupe(current[1]):
        return {**base, "run_id": str(current[0]), "status": current[1], "duplicate": True,
                "reason": "researched today; use Research again for a new pass"}
    if active >= MAX_ACTIVE_RUNS and not queue:
        return {**base, "status": "not_started",
                "reason": f"{MAX_ACTIVE_RUNS} runs are already active for this channel"}
    feedback = {"codes": [], "note": None, "more": True} if again else None
    try:
        started = intelligence.start_topic_run(
            topic_id, user, channel_id, mode, force=True,
            interest_id=interest["id"], feedback=feedback, queue=queue,
        )
    except ValueError as exc:
        return {**base, "status": "not_started", "reason": str(exc)[:200]}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE channel_interests SET last_researched_at = now() "
                        "WHERE id = %s", (interest["id"],))
    return {**base, "run_id": started.get("run_id"), "job_id": started.get("job_id"),
            "status": started.get("status") or "running"}


@router.post("/me/channels/{channel_id}/research/batch")
def research_batch(channel_id: str, request: Request, payload: dict | None = None):
    """"Research selected topics", "Research all" and "Research again".

    ``interest_ids``: the selected interests (at most ``MAX_RUNS_PER_REQUEST``);
    ``all``: every active interest (first ``MAX_RUNS_PER_REQUEST`` by priority);
    ``again``: a new pass even for a topic researched today.
    """
    user = current_user(request)
    from .user_limits import enforce

    enforce(user, "research")
    channel_id = _own(channel_id, user)
    payload = payload or {}
    mode = intelligence.normalise_mode(payload.get("mode") or "standard")
    if mode not in MODES:
        raise HTTPException(422, "mode must be one of " + ", ".join(MODES))
    again = bool(payload.get("again"))
    if payload.get("all"):
        # Every active interest, not the first five: a 13-topic channel must be
        # able to research all 13 (mandate §8).
        interests = _list(channel_id, only_active=True)[:MAX_RUNS_PER_REQUEST]
    else:
        ids = payload.get("interest_ids")
        if not isinstance(ids, list) or not ids:
            raise HTTPException(422, "select at least one interest, or pass all")
        ids = list(dict.fromkeys(str(i) for i in ids))
        if len(ids) > MAX_RUNS_PER_REQUEST:
            raise HTTPException(422, f"select at most {MAX_RUNS_PER_REQUEST} interests at once")
        interests = [_get(channel_id, i) for i in ids]
    if not interests:
        raise HTTPException(422, "add an interest to this channel before researching")
    active = _active_runs(channel_id)
    runs = []
    for interest in interests:
        result = _queue_interest(user, channel_id, interest, mode, again, active,
                                 queue=True)
        if result.get("run_id") and not result.get("duplicate"):
            active += 1
        runs.append(result)
    started = [r for r in runs if r.get("run_id") and not r.get("duplicate")]
    audit(user["id"], "channel.research.batch", "creator_channel", channel_id,
          {"requested": len(interests), "started": len(started), "again": again,
           "mode": mode, "all": bool(payload.get("all"))})
    return {"runs": runs, "started": len(started),
            "waiting_for_worker": _waiting_for_worker(user["id"])}


# --- channel context: cancel the audit, read the memory --------------------------

@router.post("/me/channels/{channel_id}/context/cancel")
def cancel_context_audit(channel_id: str, request: Request):
    from . import channel_context

    user = current_user(request)
    channel_id = _own(channel_id, user)
    out = channel_context.cancel_audit(user["id"], channel_id)
    audit(user["id"], "channel.context.cancel", "creator_channel", channel_id,
          {"ok": bool(out.get("ok"))})
    return {"audit": out}


@router.get("/me/channels/{channel_id}/memory")
def channel_memory(channel_id: str, request: Request, task: str = "audit",
                   topic: str | None = None):
    """What the channel has accumulated (findings, rejections, feedback,
    outcomes), dated and sourced, as the slice a task would see."""
    from . import channel_context

    user = current_user(request)
    channel_id = _own(channel_id, user)
    if task not in ("audit", "ideation", "topic", "selection"):
        raise HTTPException(422, "task must be audit, ideation, topic or selection")
    try:
        rows = channel_context.load_memory(channel_id)
        migrated = True
    except Exception:
        rows, migrated = [], False
    sliced = channel_context.select_memory(rows, task, _text(topic, MAX_LABEL) or None)
    return {"migrated": migrated, "summary": channel_context.memory_summary(rows),
            "slice": {"task": task, "text": sliced.get("text"),
                      "items": sliced.get("items") or []}}


# --- daily intelligence pipeline ---------------------------------------------------

def _pipeline_view(channel_id: str) -> dict:
    from . import daily_pipeline

    settings = daily_pipeline.get_settings(channel_id)
    try:
        reports = daily_pipeline.latest(channel_id, 6)
    except Exception:
        reports = []
    active = next((r for r in reports if r and r["state"] in daily_pipeline.ACTIVE), None)
    local = daily_pipeline.local_now(settings)
    has_today = any(r and r["trigger"] == "scheduled"
                    and r["report_date"] == local.date().isoformat() for r in reports)
    due, why = daily_pipeline.is_due(settings, has_today)
    return {"settings": settings, "reports": reports, "active": active,
            "schedule": {"due": due, "reason": why, "local_time": local.isoformat()},
            "limits": {"max_manual_per_day": daily_pipeline.MAX_MANUAL_PER_DAY,
                       "queue_limit": daily_pipeline.QUEUE_LIMIT,
                       "parallel": daily_pipeline._parallel()}}


@router.get("/me/channels/{channel_id}/daily")
def daily_status(channel_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    return _pipeline_view(channel_id)


@router.put("/me/channels/{channel_id}/daily/settings")
def daily_settings(channel_id: str, request: Request, payload: dict | None = None):
    from . import daily_pipeline

    user = current_user(request)
    channel_id = _own(channel_id, user)
    try:
        saved = daily_pipeline.save_settings(channel_id, payload or {})
    except HTTPException:
        raise
    except Exception as exc:
        if "channel_daily_settings" in str(exc):
            raise HTTPException(503, "the daily-pipeline migration (0070) is not applied yet")
        raise
    audit(user["id"], "channel.daily.settings", "creator_channel", channel_id,
          {k: saved.get(k) for k in daily_pipeline.DEFAULTS})
    return _pipeline_view(channel_id)


@router.post("/me/channels/{channel_id}/daily/run")
def daily_run_now(channel_id: str, request: Request):
    """"Discover today's best opportunities": run the daily pipeline now."""
    from . import daily_pipeline

    user = current_user(request)
    channel_id = _own(channel_id, user)
    if not _list(channel_id, only_active=True):
        raise HTTPException(422, "add an interest to this channel before discovering opportunities")
    report = daily_pipeline.start_pipeline(user, channel_id, "manual")
    audit(user["id"], "channel.daily.run", "creator_channel", channel_id,
          {"report_id": report.get("id"), "already_running": bool(report.get("already_running"))})
    return {"report": report, "waiting_for_worker": _waiting_for_worker(user["id"])}


@router.get("/me/channels/{channel_id}/daily/reports/{report_id}")
def daily_report(channel_id: str, report_id: str, request: Request):
    from . import daily_pipeline

    user = current_user(request)
    channel_id = _own(channel_id, user)
    rep = daily_pipeline.load_report(_uuid(report_id, "report"))
    if rep is None or rep["channel_id"] != channel_id:
        raise HTTPException(404, "report not found")
    return {"report": daily_pipeline.public_report(rep)}


@router.post("/me/channels/{channel_id}/daily/reports/{report_id}/cancel")
def daily_cancel(channel_id: str, report_id: str, request: Request):
    from . import daily_pipeline

    user = current_user(request)
    channel_id = _own(channel_id, user)
    out = daily_pipeline.cancel_pipeline(user, channel_id, _uuid(report_id, "report"))
    audit(user["id"], "channel.daily.cancel", "creator_channel", channel_id,
          {"report_id": report_id, "ok": bool(out.get("ok"))})
    return {"report": out}
