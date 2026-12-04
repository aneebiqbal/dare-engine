"""Six personalised research directions per channel, from its approved strategy.

The journey used to break here: an approved strategy listed research
opportunities and initial topics, but nothing turned them into research. This
module builds up to ``TARGET`` (six) distinct directions from what the
approved strategy already rests on, and stores each one as a channel interest
(``source='strategy'``), so "research this", batch research and daily
research all work on them unchanged.

Honesty rules:

* Every direction is built from an item the strategy produced, and keeps that
  item's basis (an audience question, a competitor, a creator answer, a model
  suggestion). Nothing is invented to reach six. With fewer distinct
  candidates the answer is fewer, with the reason.
* Confidence comes from the strategy's own uncertainty for the item, never a
  made-up score. Effort says what research still has to do, not how long a
  video takes.
* The research questions are questions for the research sweep to answer, not
  claims.

Deterministic: no model call. Syncing never deletes a creator's interests or
research history; directions from an older strategy are only marked stale.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException, Request

from . import db
from .users import current_user

router = APIRouter(tags=["directions"])

TARGET = 6
_DUP_JACCARD = 0.6
_CONFIDENCE = {"low": "high", "medium": "medium", "high": "low"}  # uncertainty → confidence
_EVIDENCE_KINDS = {"demand", "competitor", "research", "idea", "video"}
_STOP = {
    "the", "and", "for", "with", "your", "you", "that", "this", "from", "about",
    "into", "what", "how", "why", "are", "not", "yet", "uncovered", "audience",
    "question", "covers", "do",
}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
            if len(w) > 2 and w not in _STOP}


def _similar(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return a.strip().lower() == b.strip().lower()
    return len(wa & wb) / len(wa | wb) >= _DUP_JACCARD


def _subject(item: dict) -> str:
    """The researchable subject of a strategy item."""
    for key in ("topic", "pillar"):
        if isinstance(item.get(key), str) and item[key].strip():
            return item[key].strip()
    label = str(item.get("label") or "").strip()
    label = re.sub(r"^Uncovered audience question:\s*", "", label, flags=re.I)
    return label[:120]


def _items(sections: dict, key: str) -> list[dict]:
    return [i for i in ((sections.get(key) or {}).get("items") or []) if isinstance(i, dict)]


def _basis_kinds(item: dict) -> set[str]:
    return {b.get("kind") for b in item.get("basis") or [] if isinstance(b, dict)}


def _research_questions(subject: str, item: dict) -> list[str]:
    out: list[str] = []
    asked = item.get("question")
    if isinstance(asked, str) and asked.strip():
        out.append(asked.strip()[:300])
    out += [
        f"What do people actually ask, get wrong or struggle with about {subject}?",
        f"Who already covers {subject} on YouTube, and what do they leave unanswered?",
        f"What could be shown, tested or compared on camera about {subject}?",
    ]
    return out[:4]


def _audience_problem(item: dict, kinds: set[str], subject: str) -> str:
    label = str(item.get("label") or "")
    if "demand" in kinds:
        return f"Viewers are already asking: {subject}"
    if "competitor" in kinds:
        return label  # "<competitor> covers “X”; you do not yet"
    if item.get("detail"):
        return str(item["detail"])[:300]
    return "Not measured yet: researching this direction collects real audience questions"


def _fit(item: dict, kinds: set[str], positioning: str | None) -> str:
    if item.get("pillar"):
        return f"One of the channel's content pillars: {item['pillar']}"
    if "answer" in kinds:
        return "A subject the creator chose in the channel questionnaire"
    if "demand" in kinds:
        return ("Near the subjects the creator chose"
                + (f"; positioning: {positioning}" if positioning else ""))
    if "competitor" in kinds:
        return "A saved competitor covers it and this channel does not yet"
    return "Suggested from the channel's evidence; confirm it fits before researching"


def _effort(kinds: set[str]) -> str:
    if kinds & _EVIDENCE_KINDS:
        return "light: stored evidence already points at it; one research run confirms it"
    return "full: nothing is stored about it yet; a full research run starts from zero"


def build_directions(strategy: dict | None, *, existing_labels: list[str] | None = None,
                     limit: int = TARGET) -> dict:
    """``{"directions": [...], "insufficient": reason | None, "skipped": n}``.

    Candidates in order of evidence: research opportunities (audience questions,
    competitor gaps, model gaps), initial topics, content pillars. Near
    duplicates of a direction already chosen are dropped."""
    sections = (strategy or {}).get("sections") or {}
    positioning = (sections.get("positioning") or {}).get("value")
    formats = [f for f in _items(sections, "formats") if f.get("feasible") is not False]
    format_labels = [f["label"] for f in formats if f.get("label")][:3]
    constraints = [c["label"] for c in _items(sections, "production_constraints")
                   if c.get("label")][:3]
    candidates = (
        [(i, "research_opportunities") for i in _items(sections, "research_opportunities")]
        + [(i, "initial_topics") for i in _items(sections, "initial_topics")]
        + [(i, "content_pillars") for i in _items(sections, "content_pillars")
           if i.get("role") != "suggested"]
    )
    chosen: list[dict] = []
    skipped = 0
    for item, origin in candidates:
        subject = _subject(item)
        label = str(item.get("label") or "")
        if len(subject) < 3 or label.lower().startswith("avoid:"):
            skipped += 1
            continue
        if any(_similar(subject, c["label"]) for c in chosen):
            skipped += 1
            continue
        kinds = _basis_kinds(item)
        chosen.append({
            "label": subject,
            "opportunity": label if origin == "research_opportunities" else
                           f"Research {subject} for this channel",
            "fit": _fit(item, kinds, positioning),
            "audience_problem": _audience_problem(item, kinds, subject),
            "signals": [b for b in item.get("basis") or [] if isinstance(b, dict)][:4],
            "research_questions": _research_questions(subject, item),
            "formats": format_labels,
            "feasibility": ("producible with the formats this creator can record"
                            if format_labels else "no producible format chosen yet")
                           + (f"; constraints: {', '.join(constraints)}" if constraints else ""),
            "confidence": _CONFIDENCE.get(item.get("uncertainty") or "high", "low"),
            "effort": _effort(kinds),
            "origin": origin,
            "provenance": item.get("provenance"),
            "already_an_interest": any(_similar(subject, e) for e in existing_labels or []),
        })
        if len(chosen) >= limit:
            break
    insufficient = None
    if len(chosen) < limit:
        insufficient = (f"{len(chosen)} distinct direction(s): the approved strategy does not "
                        "yet rest on enough distinct subjects, audience questions or "
                        "competitor gaps. Answer more questions or research a subject to "
                        "add evidence; directions are never padded.")
    return {"directions": chosen, "insufficient": insufficient, "skipped": skipped}


# --- persistence ---------------------------------------------------------------

def _approved_strategy(cur, channel_id: str) -> tuple[dict | None, int | None]:
    cur.execute(
        "SELECT strategy, version FROM channel_strategy_proposals "
        "WHERE channel_id = %s AND status = 'approved' "
        "ORDER BY approved_at DESC NULLS LAST LIMIT 1", (channel_id,))
    row = cur.fetchone()
    if not row:
        return None, None
    strategy = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
    return strategy, row[1]


def sync(channel_id: str) -> dict:
    """Rebuild the channel's directions from its approved strategy and store
    them as interests. Never deletes; an older direction that is no longer in
    the set is marked ``current: false``. Returns what ``view`` returns."""
    from .channel_research import MAX_INTERESTS

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('directions:' || %s))",
                        (channel_id,))
            strategy, version = _approved_strategy(cur, channel_id)
            if strategy is None:
                return {"directions": [], "strategy_version": None, "insufficient":
                        "approve a channel strategy first: directions come from it"}
            cur.execute("SELECT lower(label), direction IS NOT NULL FROM channel_interests "
                        "WHERE channel_id = %s", (channel_id,))
            rows = cur.fetchall()
            existing = {r[0] for r in rows}
            built = build_directions(strategy, existing_labels=[r[0] for r in rows if not r[1]])
            capacity = MAX_INTERESTS - len(existing)
            stored, over_cap = [], 0
            for rank, d in enumerate(built["directions"]):
                card = {**d, "rank": rank, "strategy_version": version, "current": True}
                is_new = d["label"].lower() not in existing
                if is_new and capacity <= 0:
                    over_cap += 1
                    continue
                cur.execute(
                    "INSERT INTO channel_interests (channel_id, label, question, "
                    "research_questions, source, priority, direction) "
                    "VALUES (%s, %s, %s, %s, 'strategy', %s, %s) "
                    "ON CONFLICT (channel_id, lower(label)) DO UPDATE SET "
                    "direction = EXCLUDED.direction, "
                    "research_questions = CASE WHEN channel_interests.research_questions = '[]' "
                    "  THEN EXCLUDED.research_questions ELSE channel_interests.research_questions END, "
                    "updated_at = now() RETURNING id",
                    (channel_id, d["label"], d["research_questions"][0],
                     json.dumps(d["research_questions"]), TARGET - rank, json.dumps(card)),
                )
                stored.append(cur.fetchone()[0])
                if is_new:
                    capacity -= 1
            # Directions from an older strategy stay (with their research) but
            # are no longer offered as current.
            cur.execute(
                "UPDATE channel_interests SET direction = direction || '{\"current\": false}', "
                "updated_at = now() WHERE channel_id = %s AND direction IS NOT NULL "
                "AND NOT (id = ANY(%s))", (channel_id, stored))
    out = view(channel_id)
    if over_cap:
        out["insufficient"] = ((out.get("insufficient") or "") + f" {over_cap} direction(s) "
                               f"not stored: the channel already holds {MAX_INTERESTS} "
                               "research topics; pause or remove some.").strip()
    elif built["insufficient"] and not out.get("insufficient"):
        out["insufficient"] = built["insufficient"]
    return out


def view(channel_id: str) -> dict:
    rows = db.read(
        "SELECT id, label, status, favorite, last_researched_at, direction "
        "FROM channel_interests WHERE channel_id = %s AND direction IS NOT NULL "
        "AND coalesce((direction->>'current')::boolean, true) "
        "ORDER BY (direction->>'rank')::int NULLS LAST, created_at", (channel_id,))
    directions = []
    version = None
    for r in rows or []:
        card = r[5] if isinstance(r[5], dict) else json.loads(r[5] or "{}")
        version = version or card.get("strategy_version")
        directions.append({
            **card, "id": str(r[0]), "label": r[1], "status": r[2], "favorite": bool(r[3]),
            "last_researched_at": r[4].isoformat() if r[4] else None,
        })
    return {"directions": directions, "count": len(directions), "target": TARGET,
            "strategy_version": version,
            "insufficient": None if len(directions) >= TARGET else (
                f"{len(directions)} of {TARGET}: not enough distinct evidence yet"
                if directions else "no directions yet: approve a strategy or refresh")}


# --- HTTP ----------------------------------------------------------------------

def _owned(user: dict, channel_id: str) -> str:
    from .creators import _owned_channel_id

    return _owned_channel_id(user, channel_id)


@router.get("/me/channels/{channel_id}/directions")
def get_directions(channel_id: str, request: Request):
    user = current_user(request)
    return view(_owned(user, channel_id))


@router.post("/me/channels/{channel_id}/directions/refresh")
def refresh_directions(channel_id: str, request: Request):
    """Rebuild from the approved strategy. Deterministic and cheap: no model
    call and no research run; starting research stays a separate action."""
    user = current_user(request)
    return sync(_owned(user, channel_id))


@router.post("/me/channels/{channel_id}/directions/{interest_id}/favorite")
def set_favorite(channel_id: str, interest_id: str, request: Request, payload: dict):
    user = current_user(request)
    channel_id = _owned(user, channel_id)
    favorite = bool((payload or {}).get("favorite", True))
    import uuid

    try:
        interest_id = str(uuid.UUID(str(interest_id)))
    except (TypeError, ValueError):
        raise HTTPException(404, "direction not found") from None
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE channel_interests SET favorite = %s, updated_at = now() "
                "WHERE id = %s AND channel_id = %s RETURNING id",
                (favorite, interest_id, channel_id))
            row = cur.fetchone()
    if not row:
        raise HTTPException(404, "direction not found")
    return {"id": interest_id, "favorite": favorite}
