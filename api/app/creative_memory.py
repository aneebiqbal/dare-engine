"""Creative memory: what a creator taught ClipDesk, bounded and reversible.

Contract #2 (round 4):

    retrieve(channel_id, purpose, topic=None, limit=8) -> [{kind, text, weight, source}]
    record_signal(user_id, channel_id, idea_id, signal, note=None) -> dict

Principles enforced here:

- Learn only from explicit signals. Nothing is inferred from silence: an idea
  the creator never touched teaches nothing, and a signal without anything
  to learn from (e.g. "script edited" with no note) is logged, not learned.
- Learn *why*: each item stores the signal, the creator's note and the
  idea's features (mechanism, format, humour, effort, topic terms).
- Bounded: per-feature weights are clamped to [-1, 1], decay with a
  half-life, and at most ``MAX_WEIGHTS`` are kept; items are capped per kind;
  ``retrieve`` returns at most 12 short items relevant to a purpose/topic,
  never the history.
- Inspectable, editable, reversible: every change bumps a version and stores
  a snapshot; items can be edited or deleted and any version restored.
"""
from __future__ import annotations

import datetime
import json
import re

from fastapi import APIRouter, HTTPException, Request

SIGNALS = (
    "more_like_this", "less_technical", "funnier", "more_surprising",
    "easier_to_record", "too_generic", "too_difficult", "different_direction",
    "not_my_audience", "liked", "rejected", "archived", "selected_title",
    "selected_thumbnail", "script_edited", "recorded", "published",
)

# The lightweight feedback chips (label shown to the creator).
FEEDBACK_ACTIONS = (
    ("more_like_this", "More like this"),
    ("less_technical", "Less technical"),
    ("funnier", "Funnier"),
    ("more_surprising", "More surprising"),
    ("easier_to_record", "Easier to record"),
    ("too_generic", "Too generic"),
    ("too_difficult", "Too difficult"),
    ("different_direction", "Different direction"),
    ("not_my_audience", "Not my audience"),
)

KINDS = ("liked_pattern", "rejected_pattern", "preference", "audience_question",
         "production_note", "open_opportunity", "useful_research")
CONTRACT_KINDS = KINDS[:6]

# Legacy rejection reasons (personalization.REASONS) -> the signal they mean.
REASON_TO_SIGNAL = {
    "not_relevant_to_my_audience": "not_my_audience",
    "too_generic": "too_generic",
    "not_original_enough": "too_generic",
    "already_covered_this": "different_direction",
    "too_difficult_to_produce": "too_difficult",
}

DEFAULT_STEP = 0.2
WEIGHT_BOUND = 1.0
HALF_LIFE_DAYS = 45.0
MAX_WEIGHTS = 60
MAX_ITEMS_PER_KIND = 40
RETRIEVE_MAX = 12
TEXT_MAX = 200
MIN_WEIGHT_SHOWN = 0.15

PURPOSE_PRIORITY = {
    "ideation": {"liked_pattern": 0.9, "rejected_pattern": 1.0, "preference": 1.0,
                 "audience_question": 0.8, "production_note": 0.6,
                 "open_opportunity": 0.7},
    "script": {"preference": 1.0, "production_note": 0.9, "liked_pattern": 0.6,
               "rejected_pattern": 0.5, "audience_question": 0.7,
               "useful_research": 0.6, "open_opportunity": 0.2},
    "packaging": {"preference": 1.0, "liked_pattern": 0.7, "rejected_pattern": 0.7,
                  "audience_question": 0.3},
    "production": {"production_note": 1.0, "preference": 0.6, "liked_pattern": 0.3},
    "research": {"audience_question": 1.0, "useful_research": 1.0,
                 "open_opportunity": 0.9, "rejected_pattern": 0.4,
                 "liked_pattern": 0.4},
}

_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are",
         "how", "what", "why", "with", "your", "you", "my", "i", "it", "this",
         "that", "can", "do", "does", "at", "by", "from", "vs", "into", "when",
         "which", "who", "be", "we", "our", "its", "than", "then", "every", "one"}


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _clip(text, n: int = TEXT_MAX) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _slug(value) -> str:
    return "_".join(re.findall(r"[a-z0-9]+", str(value or "").lower()))[:40]


def terms(text: str, limit: int = 6) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9+#.'-]*", (text or "").lower()):
        w = w.strip(".'-")
        if len(w) > 2 and w not in _STOP and w not in out:
            out.append(w)
    return out[:limit]


# --- features of an idea ------------------------------------------------------

def features(idea: dict | None) -> dict:
    """The parts of an idea a preference can attach to. Missing = omitted."""
    idea = idea or {}
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    effort = idea.get("production_effort")
    if isinstance(effort, dict):
        effort_level, effort_why = effort.get("level"), effort.get("why")
    else:
        effort_level, effort_why = effort or concept.get("effort"), None
    if not effort_level:
        effort_level = concept.get("effort")
    out = {
        "title": _clip(idea.get("title"), 140),
        "mechanism": idea.get("mechanism") or concept.get("mechanism"),
        "format": concept.get("archetype") or idea.get("opportunity_type"),
        "humor": idea.get("humor_mechanism") or concept.get("humor_mechanism"),
        "effort": effort_level,
        "effort_why": _clip(effort_why, 120) if effort_why else None,
        "audience": _clip(idea.get("target_audience") or idea.get("audience"), 100),
        "topic_terms": terms(idea.get("title") or "", 5),
    }
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def _feature_keys(feat: dict) -> list[str]:
    keys = []
    for name in ("mechanism", "format", "humor"):
        if feat.get(name):
            keys.append(f"{name}:{_slug(feat[name])}")
    if feat.get("effort"):
        keys.append(f"effort:{_slug(feat['effort'])}")
    return keys


def _why(feat: dict) -> str:
    bits = []
    for name, label in (("mechanism", "mechanism"), ("format", "format"),
                        ("humor", "humour"), ("effort", "effort")):
        if feat.get(name):
            bits.append(f"{label} {str(feat[name]).replace('_', ' ').lower()}")
    return f" ({', '.join(bits)})" if bits else ""


# --- what one signal teaches (pure; executed as the preference-learning skill) -

def plan_learning(signal: str, idea: dict | None, note: str | None = None,
                  step: float = DEFAULT_STEP) -> dict:
    if signal not in SIGNALS:
        raise ValueError(f"unknown signal: {signal}")
    step = max(0.05, min(0.3, float(step)))
    feat = features(idea)
    title = feat.get("title") or "this idea"
    note = _clip(note, 160) if note else ""
    said = f" — creator said: {note}" if note else ""
    keys = _feature_keys(feat)
    deltas: dict[str, float] = {}
    items: list[dict] = []
    topic = " ".join(feat.get("topic_terms") or []) or None

    def nudge(key: str, delta: float) -> None:
        deltas[key] = round(deltas.get(key, 0.0) + delta, 3)

    def item(kind: str, text: str, weight: float) -> None:
        items.append({"kind": kind, "text": _clip(text), "weight": weight,
                      "topic": topic, "features": feat})

    if signal == "more_like_this":
        for k in keys:
            nudge(k, step)
        item("liked_pattern", f"More like “{title}”{_why(feat)}{said}", 0.7)
    elif signal == "liked":
        for k in keys:
            nudge(k, step / 2)
        item("liked_pattern", f"Liked “{title}”{_why(feat)}{said}", 0.6)
    elif signal == "recorded":
        for k in keys:
            nudge(k, step)
        item("liked_pattern", f"Recorded “{title}”{_why(feat)}", 0.8)
        if note:
            item("production_note", f"While recording “{title}”: {note}", 0.6)
    elif signal == "published":
        for k in keys:
            nudge(k, step / 2)
        item("liked_pattern", f"Published “{title}”{_why(feat)}", 0.7)
        if note:  # an outcome the creator reported; nothing is invented here
            item("production_note", f"Publication outcome for “{title}”: {note}", 0.6)
    elif signal == "selected_title":
        chosen = note or title
        item("preference", f"Chose the title “{_clip(chosen, 120)}”", 0.5)
    elif signal == "selected_thumbnail":
        if note:
            item("preference", f"Chose a thumbnail: {note}", 0.5)
    elif signal == "script_edited":
        if note:
            item("production_note", f"Script edit on “{title}”: {note}", 0.5)
    elif signal == "less_technical":
        nudge("tone:technical", -step)
        item("preference", "Less technical: show it instead of explaining it, keep "
             f"jargon out (said about “{title}”){said}", 0.7)
    elif signal == "funnier":
        nudge("tone:humor", step)
        if feat.get("humor"):
            nudge(f"humor:{_slug(feat['humor'])}", step)
        item("preference", f"Funnier: give it a genuinely playful moment (said about “{title}”){said}", 0.7)
    elif signal == "more_surprising":
        nudge("tone:surprise", step)
        item("preference", "More surprising: open on an unexpected result or twist "
             f"(said about “{title}”){said}", 0.7)
    elif signal == "easier_to_record":
        nudge("effort:quick", step)
        if feat.get("effort") and _slug(feat["effort"]) not in ("quick", "easy"):
            nudge(f"effort:{_slug(feat['effort'])}", -step)
        item("production_note", "Easier to record: prefer one-sitting screen or "
             f"camera recordings (said about “{title}”){said}", 0.7)
    elif signal == "too_generic":
        for k in keys:
            if not k.startswith("effort:"):
                nudge(k, -step / 2)
        nudge("tone:specific", step)
        item("rejected_pattern", f"Too generic: “{title}”{_why(feat)}{said}", 0.7)
    elif signal == "too_difficult":
        nudge("effort:heavy", -step)
        if feat.get("effort"):
            nudge(f"effort:{_slug(feat['effort'])}", -step)
        why = f" — {feat['effort_why']}" if feat.get("effort_why") else ""
        item("production_note", f"Too difficult to record: “{title}”{why}{said}", 0.7)
    elif signal == "different_direction":
        for k in keys:
            if k.startswith(("mechanism:", "format:")):
                nudge(k, -step)
        item("rejected_pattern", f"Wanted a different direction than “{title}”{_why(feat)}{said}", 0.7)
    elif signal == "not_my_audience":
        aimed = f" (aimed at {feat['audience']})" if feat.get("audience") else ""
        item("rejected_pattern", f"Not this channel's audience: “{title}”{aimed}{said}", 0.7)
    elif signal == "rejected":
        for k in keys:
            nudge(k, -step / 2)
        item("rejected_pattern", f"Rejected “{title}”{_why(feat)}{said}", 0.6)
    elif signal == "archived":
        # Archiving is explicit but ambiguous (done, or parked): remembered so
        # it is not proposed again, never turned into a dislike of its features.
        item("rejected_pattern", f"Archived “{title}” (do not propose again)", 0.25)
    deltas = {k: max(-WEIGHT_BOUND, min(WEIGHT_BOUND, v)) for k, v in deltas.items()}
    learned = bool(deltas or items)
    return {"deltas": deltas, "items": items, "learned": learned,
            "reason": None if learned else "nothing to learn without a note",
            "features": feat}


# --- bounded weights ------------------------------------------------------------

def decay(weights: dict, since: datetime.datetime | None, now=None) -> dict:
    if not since:
        return dict(weights or {})
    now = now or _now()
    days = max(0.0, (now - since).total_seconds() / 86400.0)
    factor = 0.5 ** (days / HALF_LIFE_DAYS)
    return {k: round(v * factor, 4) for k, v in (weights or {}).items()}


def apply_deltas(weights: dict, deltas: dict) -> dict:
    out = dict(weights or {})
    for key, delta in (deltas or {}).items():
        out[key] = round(max(-WEIGHT_BOUND, min(WEIGHT_BOUND, out.get(key, 0.0) + delta)), 3)
    out = {k: v for k, v in out.items() if abs(v) >= 0.01}
    if len(out) > MAX_WEIGHTS:
        out = dict(sorted(out.items(), key=lambda kv: -abs(kv[1]))[:MAX_WEIGHTS])
    return out


_TONE_TEXT = {
    "tone:technical": ("Keep it technical where it helps", "Keep it non-technical: show, don't lecture"),
    "tone:humor": ("Make it funny — a real playful moment, not a pun in the title", "Keep humour light"),
    "tone:surprise": ("Lead with something surprising or counter-intuitive", None),
    "tone:specific": ("Be very specific: one named thing, one concrete test", None),
}


def describe_weight(key: str, value: float) -> str | None:
    if key in _TONE_TEXT:
        pos, neg = _TONE_TEXT[key]
        return pos if value > 0 else neg
    family, _, name = key.partition(":")
    name = name.replace("_", " ")
    label = {"mechanism": "creative mechanism", "format": "format",
             "humor": "humour style", "effort": "production effort"}.get(family, family)
    if family == "effort":
        return (f"Prefers {name} productions" if value > 0
                else f"Avoid {name} productions")
    return (f"Responds well to the {label} “{name}”" if value > 0
            else f"Has pushed back on the {label} “{name}”")


# --- persistence ----------------------------------------------------------------

def _key(channel_id) -> str:
    return str(channel_id) if channel_id else "user"


def _db():
    """The database module. Unit tests are hermetic: under pytest this
    refuses (tests that exercise persistence replace ``_db``), so an idea edit
    or a research run in a unit test never waits on, or writes to, a real
    database through creative memory."""
    import os

    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("creative memory has no database in unit tests")
    from . import db

    return db


def _uuid(value) -> str | None:
    import uuid

    try:
        return str(uuid.UUID(str(value))) if value else None
    except (ValueError, TypeError, AttributeError):
        return None


_ITEM_COLS = ("id, kind, text, weight, source, topic, features, evidence_count, "
              "edited, status, created_at, updated_at")


def _item_row(r) -> dict:
    return {"id": str(r[0]), "kind": r[1], "text": r[2], "weight": round(float(r[3]), 3),
            "source": r[4], "topic": r[5], "features": r[6] or {},
            "evidence_count": r[7], "edited": bool(r[8]), "status": r[9],
            "created_at": r[10].isoformat() if r[10] else None,
            "updated_at": r[11].isoformat() if r[11] else None}


def _channel_filter(channel_id) -> tuple[str, tuple]:
    if channel_id:
        return "channel_id = %s::uuid", (str(channel_id),)
    return "channel_id IS NULL", ()


def _state(cur, user_id: str, channel_id, lock: bool = False) -> dict:
    cur.execute(
        "INSERT INTO creative_memory_state (user_id, channel_key) VALUES (%s, %s) "
        "ON CONFLICT (user_id, channel_key) DO NOTHING", (user_id, _key(channel_id)))
    cur.execute(
        "SELECT weights, version, learning_enabled, updated_at FROM creative_memory_state "
        "WHERE user_id = %s AND channel_key = %s" + (" FOR UPDATE" if lock else ""),
        (user_id, _key(channel_id)))
    w, v, enabled, at = cur.fetchone()
    return {"weights": w or {}, "version": v, "learning_enabled": enabled, "updated_at": at}


def _snapshot(cur, user_id: str, channel_id, weights: dict, enabled: bool,
              reason: str) -> int:
    where, params = _channel_filter(channel_id)
    cur.execute(
        f"SELECT {_ITEM_COLS} FROM creative_memory_items WHERE user_id = %s AND "
        f"{where} AND status = 'active' ORDER BY weight DESC LIMIT 400",
        (user_id, *params))
    items = [_item_row(r) for r in cur.fetchall()]
    cur.execute(
        "UPDATE creative_memory_state SET version = version + 1, weights = %s, "
        "learning_enabled = %s, updated_at = now() WHERE user_id = %s AND "
        "channel_key = %s RETURNING version",
        (json.dumps(weights), enabled, user_id, _key(channel_id)))
    version = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO creative_memory_versions (user_id, channel_key, version, reason, snapshot) "
        "VALUES (%s, %s, %s, %s, %s)",
        (user_id, _key(channel_id), version, reason[:200],
         json.dumps({"items": items, "weights": weights, "learning_enabled": enabled},
                    default=str)))
    return version


def _upsert_item(cur, user_id: str, channel_id, item: dict, source: str) -> str:
    where, params = _channel_filter(channel_id)
    cur.execute(
        f"SELECT id, weight, evidence_count FROM creative_memory_items WHERE user_id = %s "
        f"AND {where} AND status = 'active' AND kind = %s AND lower(text) = lower(%s) LIMIT 1",
        (user_id, *params, item["kind"], item["text"]))
    row = cur.fetchone()
    if row:
        cur.execute(
            "UPDATE creative_memory_items SET weight = %s, evidence_count = evidence_count + 1, "
            "updated_at = now() WHERE id = %s",
            (round(min(1.0, max(float(row[1]), item["weight"]) + 0.05), 3), row[0]))
        return str(row[0])
    cur.execute(
        "INSERT INTO creative_memory_items (user_id, channel_id, kind, text, weight, source, "
        "topic, features) VALUES (%s, %s::uuid, %s, %s, %s, %s, %s, %s) RETURNING id",
        (user_id, _uuid(channel_id), item["kind"], item["text"], item["weight"], source,
         item.get("topic"), json.dumps(item.get("features") or {})))
    new_id = str(cur.fetchone()[0])
    # Cap per kind: the weakest, oldest items beyond the cap expire.
    cur.execute(
        f"UPDATE creative_memory_items SET status = 'expired', updated_at = now() "
        f"WHERE id IN (SELECT id FROM creative_memory_items WHERE user_id = %s AND {where} "
        f"AND status = 'active' AND kind = %s ORDER BY weight DESC, updated_at DESC "
        f"OFFSET %s)",
        (user_id, *params, item["kind"], MAX_ITEMS_PER_KIND))
    return new_id


def _learn(signal: str, idea: dict, note, ctx: dict) -> dict:
    """Run the preference-learning skill (recorded) or the plain function."""
    direct = lambda: plan_learning(signal, idea, note)  # noqa: E731
    try:
        from . import skills
    except Exception:  # noqa: BLE001
        return direct()
    inputs = {"signal": signal, "idea": _jsonable(idea), "note": note}
    return skills.run_or("preference-learning", inputs, ctx, direct)


def _jsonable(value):
    return json.loads(json.dumps(value or {}, default=str))


def record_signal(user_id: str, channel_id, idea_id, signal: str,
                  note: str | None = None, idea: dict | None = None) -> dict:
    """Store one explicit signal and learn from it (when learning is on)."""
    if signal not in SIGNALS:
        raise ValueError(f"unknown signal: {signal}")
    if idea is None and idea_id:
        try:
            from . import ideas

            idea = ideas.get_idea(str(idea_id))
        except Exception:  # noqa: BLE001
            idea = None
    idea = idea or {}
    if channel_id is None and idea.get("channel_id"):
        channel_id = idea.get("channel_id")
    note = _clip(note, 300) if note else None
    plan = _learn(signal, idea, note, {"user_id": user_id, "channel_id": channel_id,
                                       "purpose": "production"})
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            state = _state(cur, user_id, channel_id, lock=True)
            cur.execute(
                "INSERT INTO creative_signals (user_id, channel_id, idea_id, signal, note, features) "
                "VALUES (%s, %s::uuid, %s::uuid, %s, %s, %s)",
                (user_id, _uuid(channel_id), _uuid(idea_id), signal, note,
                 json.dumps(plan.get("features") or {})))
            if not state["learning_enabled"] or not plan["learned"]:
                conn.commit()
                return {"signal": signal, "learned": False, "version": state["version"],
                        "reason": "learning is turned off" if not state["learning_enabled"]
                        else plan.get("reason"), "items": [], "deltas": {}}
            weights = apply_deltas(decay(state["weights"], state["updated_at"]),
                                   plan["deltas"])
            ids = [_upsert_item(cur, user_id, channel_id, it, f"signal:{signal}")
                   for it in plan["items"]]
            version = _snapshot(cur, user_id, channel_id, weights, True,
                                f"signal {signal}" + (f" on idea {str(idea_id)[:8]}" if idea_id else ""))
        conn.commit()
    return {"signal": signal, "learned": True, "version": version,
            "items": [{**it, "id": i} for it, i in zip(plan["items"], ids)],
            "deltas": plan["deltas"]}


def remember(user_id: str, channel_id, kind: str, text: str, *, source: str,
             topic: str | None = None, weight: float = 0.5) -> dict:
    """Add an item another stage observed (e.g. a recurring audience question
    from research, a useful source, an unresolved opportunity). The caller
    names its source; nothing is stored without text."""
    if kind not in KINDS:
        raise ValueError(f"unknown memory kind: {kind}")
    text = _clip(text)
    if not text:
        raise ValueError("empty memory text")
    weight = max(0.0, min(1.0, float(weight)))
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            state = _state(cur, user_id, channel_id, lock=True)
            item_id = _upsert_item(cur, user_id, channel_id,
                                   {"kind": kind, "text": text, "weight": weight,
                                    "topic": topic, "features": {}}, source[:60])
            version = _snapshot(cur, user_id, channel_id, state["weights"],
                                state["learning_enabled"], f"remember {kind} ({source[:40]})")
        conn.commit()
    return {"id": item_id, "version": version}


# --- retrieval --------------------------------------------------------------------

def _overlap(topic_terms: list[str], text: str) -> float:
    if not topic_terms:
        return 0.0
    words = set(terms(text, 40))
    return len(set(topic_terms) & words) / len(topic_terms)


def rank(items: list[dict], weights: dict, purpose: str, topic: str | None,
         limit: int) -> list[dict]:
    """Pure ranking used by ``retrieve`` (bounded, purpose- and topic-aware)."""
    priority = PURPOSE_PRIORITY.get(purpose) or PURPOSE_PRIORITY["ideation"]
    topic_terms = terms(topic or "", 8)
    now = _now()
    scored = []
    for it in items:
        p = priority.get(it["kind"], 0.0)
        if p <= 0 or it.get("kind") not in KINDS:
            continue
        age_days = 0.0
        if it.get("updated_at"):
            try:
                at = datetime.datetime.fromisoformat(str(it["updated_at"]))
                age_days = max(0.0, (now - at).total_seconds() / 86400.0)
            except ValueError:
                pass
        score = float(it.get("weight") or 0) * p * (0.5 ** (age_days / (2 * HALF_LIFE_DAYS)))
        if topic_terms:
            ov = _overlap(topic_terms, f"{it.get('topic') or ''} {it.get('text') or ''}")
            if ov:
                score += 0.3 * ov
            elif it.get("topic") and it["kind"] in ("liked_pattern", "rejected_pattern",
                                                    "audience_question", "open_opportunity",
                                                    "useful_research"):
                score *= 0.5  # about a different topic: still a pattern, weaker
        scored.append((score, {"kind": it["kind"], "text": _clip(it["text"]),
                               "weight": round(float(it.get("weight") or 0), 2),
                               "source": it.get("source") or "memory"}))
    if priority.get("preference", 0) > 0:
        for key, value in sorted(weights.items(), key=lambda kv: -abs(kv[1])):
            if abs(value) < MIN_WEIGHT_SHOWN:
                continue
            text = describe_weight(key, value)
            if text:
                scored.append((abs(value) * priority["preference"],
                               {"kind": "preference", "text": text,
                                "weight": round(value, 2), "source": "learned_weights"}))
    scored.sort(key=lambda s: -s[0])
    out, seen = [], set()
    for _, it in scored:
        k = it["text"].lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
        if len(out) >= limit:
            break
    return out


def retrieve(channel_id, purpose: str, topic: str | None = None, limit: int = 8,
             user_id: str | None = None) -> list[dict]:
    """Relevant, bounded memory for one purpose. Never raises; [] when empty."""
    limit = max(1, min(int(limit or 8), RETRIEVE_MAX))
    if not channel_id and not user_id:
        return []
    try:
        db = _db()
        where, params = _channel_filter(channel_id)
        owner = ""
        if user_id:
            owner = " AND user_id = %s"
            params = (*params, str(user_id))
        rows = db.read(
            f"SELECT {_ITEM_COLS} FROM creative_memory_items WHERE {where}{owner} "
            "AND status = 'active' ORDER BY weight DESC, updated_at DESC LIMIT 200", params)
        items = [_item_row(r) for r in rows]
        state_rows = db.read(
            "SELECT weights, updated_at, learning_enabled FROM creative_memory_state "
            "WHERE channel_key = %s" + (" AND user_id = %s" if user_id else ""),
            (_key(channel_id), *([str(user_id)] if user_id else [])))
    except Exception:  # noqa: BLE001 - before migration 0096, or a read error
        return []
    weights: dict = {}
    for w, at, enabled in state_rows[:1]:
        if enabled is False:
            return []
        weights = decay(w or {}, at)
    return rank(items, weights, purpose, topic, limit)


def prompt_block(items: list[dict]) -> str:
    """The lines an ideation/script prompt reads. Empty when nothing learned."""
    if not items:
        return ""
    label = {"liked_pattern": "worked", "rejected_pattern": "avoid",
             "preference": "preference", "audience_question": "audience asks",
             "production_note": "production", "open_opportunity": "open idea",
             "useful_research": "research"}
    lines = [f"- [{label.get(i['kind'], i['kind'])}] {i['text']}" for i in items]
    return ("What this creator taught us through their own feedback (preferences "
            "to honour, not facts and not a reason to break the rules above):\n"
            + "\n".join(lines))


# --- inspection / editing / rollback -------------------------------------------------

def overview(user_id: str, channel_id) -> dict:
    db = _db()
    where, params = _channel_filter(channel_id)
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                state = _state(cur, user_id, channel_id)
                cur.execute(
                    f"SELECT {_ITEM_COLS} FROM creative_memory_items WHERE user_id = %s "
                    f"AND {where} AND status = 'active' ORDER BY kind, weight DESC LIMIT 400",
                    (user_id, *params))
                items = [_item_row(r) for r in cur.fetchall()]
                cur.execute(
                    "SELECT version, reason, created_at FROM creative_memory_versions "
                    "WHERE user_id = %s AND channel_key = %s ORDER BY version DESC LIMIT 30",
                    (user_id, _key(channel_id)))
                versions = [{"version": v, "reason": r,
                             "created_at": at.isoformat() if at else None}
                            for v, r, at in cur.fetchall()]
                cur.execute(
                    "SELECT signal, note, idea_id, created_at FROM creative_signals "
                    "WHERE user_id = %s AND " + where + " ORDER BY created_at DESC LIMIT 20", (user_id, *params))
                signals = [{"signal": s, "note": n, "idea_id": str(i) if i else None,
                            "at": at.isoformat() if at else None}
                           for s, n, i, at in cur.fetchall()]
            conn.commit()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, f"creative memory is not available: {type(exc).__name__}")
    weights = decay(state["weights"], state["updated_at"])
    return {
        "channel_id": str(channel_id) if channel_id else None,
        "version": state["version"], "learning_enabled": state["learning_enabled"],
        "weights": [{"key": k, "value": v, "text": describe_weight(k, v)}
                    for k, v in sorted(weights.items(), key=lambda kv: -abs(kv[1]))],
        "items": items, "versions": versions, "recent_signals": signals,
        "kinds": list(KINDS), "actions": [{"signal": s, "label": l} for s, l in FEEDBACK_ACTIONS],
        "bounds": {"weight": WEIGHT_BOUND, "half_life_days": HALF_LIFE_DAYS,
                   "max_items_per_kind": MAX_ITEMS_PER_KIND, "retrieve_max": RETRIEVE_MAX},
    }


def _owned_item(cur, user_id: str, item_id: str):
    cur.execute("SELECT channel_id FROM creative_memory_items WHERE id = %s::uuid "
                "AND user_id = %s AND status = 'active'", (item_id, user_id))
    row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "memory item not found")
    return str(row[0]) if row[0] else None


def edit_item(user_id: str, item_id: str, *, text: str | None = None,
              weight: float | None = None, kind: str | None = None) -> dict:
    if _uuid(item_id) is None:
        raise HTTPException(404, "memory item not found")
    if kind is not None and kind not in KINDS:
        raise HTTPException(422, "unknown memory kind")
    if text is not None and not _clip(text):
        raise HTTPException(422, "text cannot be empty")
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            channel_id = _owned_item(cur, user_id, item_id)
            state = _state(cur, user_id, channel_id, lock=True)
            sets, params = ["edited = true", "updated_at = now()"], []
            if text is not None:
                sets.append("text = %s")
                params.append(_clip(text))
            if weight is not None:
                sets.append("weight = %s")
                params.append(max(0.0, min(1.0, float(weight))))
            if kind is not None:
                sets.append("kind = %s")
                params.append(kind)
            cur.execute(f"UPDATE creative_memory_items SET {', '.join(sets)} WHERE id = %s::uuid",
                        (*params, item_id))
            version = _snapshot(cur, user_id, channel_id, state["weights"],
                                state["learning_enabled"], f"edited item {item_id[:8]}")
        conn.commit()
    return {"id": item_id, "version": version}


def delete_item(user_id: str, item_id: str) -> dict:
    if _uuid(item_id) is None:
        raise HTTPException(404, "memory item not found")
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            channel_id = _owned_item(cur, user_id, item_id)
            state = _state(cur, user_id, channel_id, lock=True)
            cur.execute("UPDATE creative_memory_items SET status = 'deleted', updated_at = now() "
                        "WHERE id = %s::uuid", (item_id,))
            version = _snapshot(cur, user_id, channel_id, state["weights"],
                                state["learning_enabled"], f"deleted item {item_id[:8]}")
        conn.commit()
    return {"id": item_id, "version": version}


def clear_weight(user_id: str, channel_id, key: str) -> dict:
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            state = _state(cur, user_id, channel_id, lock=True)
            weights = {k: v for k, v in decay(state["weights"], state["updated_at"]).items()
                       if k != key}
            version = _snapshot(cur, user_id, channel_id, weights,
                                state["learning_enabled"], f"cleared preference {key[:40]}")
        conn.commit()
    return {"version": version}


def set_learning(user_id: str, channel_id, enabled: bool) -> dict:
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            state = _state(cur, user_id, channel_id, lock=True)
            version = _snapshot(cur, user_id, channel_id, state["weights"], bool(enabled),
                                "learning turned " + ("on" if enabled else "off"))
        conn.commit()
    return {"version": version, "learning_enabled": bool(enabled)}


def rollback(user_id: str, channel_id, version: int) -> dict:
    """Restore the memory exactly as it was at ``version`` (a new version)."""
    db = _db()
    where, params = _channel_filter(channel_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            _state(cur, user_id, channel_id, lock=True)
            cur.execute(
                "SELECT snapshot FROM creative_memory_versions WHERE user_id = %s AND "
                "channel_key = %s AND version = %s", (user_id, _key(channel_id), int(version)))
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "memory version not found")
            snap = row[0] or {}
            keep = [it for it in snap.get("items") or [] if _uuid(it.get("id"))]
            keep_ids = [it["id"] for it in keep]
            cur.execute(
                f"UPDATE creative_memory_items SET status = 'rolled_back', updated_at = now() "
                f"WHERE user_id = %s AND {where} AND status = 'active' "
                f"AND NOT (id = ANY(%s::uuid[]))", (user_id, *params, keep_ids))
            for it in keep:
                cur.execute(
                    "INSERT INTO creative_memory_items (id, user_id, channel_id, kind, text, "
                    "weight, source, topic, features, evidence_count, edited, status) "
                    "VALUES (%s::uuid, %s, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, 'active') "
                    "ON CONFLICT (id) DO UPDATE SET kind = EXCLUDED.kind, text = EXCLUDED.text, "
                    "weight = EXCLUDED.weight, evidence_count = EXCLUDED.evidence_count, "
                    "edited = EXCLUDED.edited, status = 'active', updated_at = now()",
                    (it["id"], user_id, _uuid(channel_id), it["kind"], it["text"],
                     it["weight"], it.get("source") or "memory", it.get("topic"),
                     json.dumps(it.get("features") or {}), it.get("evidence_count") or 1,
                     bool(it.get("edited"))))
            new_version = _snapshot(cur, user_id, channel_id, snap.get("weights") or {},
                                    bool(snap.get("learning_enabled", True)),
                                    f"rolled back to version {int(version)}")
        conn.commit()
    return {"version": new_version, "restored_from": int(version), "items": len(keep)}


# --- capture from idea edits (called by ideas.patch_idea) ---------------------------

def capture_patch(user: dict, before: dict, payload: dict, changed: list) -> list[str]:
    """Explicit creator actions in an idea edit become signals. Best effort."""
    signals: list[tuple[str, str | None]] = []
    status = payload.get("status") if "status" in changed else None
    if status == "archived":
        signals.append(("archived", None))
    if "title" in changed:
        alts = [str(t) for t in (before.get("alternative_titles") or []) if t]
        packaging = before.get("packaging") or (before.get("concept") or {}).get("packaging") or []
        alts += [str(p.get("title")) for p in packaging if isinstance(p, dict) and p.get("title")]
        if payload.get("title") in alts:
            signals.append(("selected_title", payload.get("title")))
    if "script" in changed:
        signals.append(("script_edited", payload.get("edit_note")))
    prod = payload.get("production_status") if "production_status" in changed else None
    if prod in ("recorded", "published"):
        signals.append((prod, payload.get("outcome_note")))
    done = []
    for signal, note in signals:
        try:
            record_signal(user["id"], before.get("channel_id"), before.get("id"), signal,
                          note, idea=before)
            done.append(signal)
        except Exception:  # noqa: BLE001 - learning never blocks an edit
            continue
    return done


# --- routes -------------------------------------------------------------------------

router = APIRouter(tags=["creative-memory"])


def _user(request: Request) -> dict:
    from .users import current_user

    return current_user(request)


def _channel_or_none(user: dict, channel_id: str | None) -> str | None:
    if not channel_id or channel_id in ("user", "none"):
        return None
    if _uuid(channel_id) is None:
        raise HTTPException(404, "channel not found")
    rows = _db().read(
        "SELECT 1 FROM creator_channels WHERE id = %s::uuid AND profile_id IN "
        "(SELECT id FROM creator_profiles WHERE user_id = %s)", (channel_id, user["id"]))
    if not rows and user.get("role") != "admin":
        raise HTTPException(404, "channel not found")
    return channel_id


@router.get("/me/memory")
def memory_overview(request: Request, channel_id: str | None = None):
    user = _user(request)
    return overview(user["id"], _channel_or_none(user, channel_id))


@router.get("/me/memory/retrieve")
def memory_retrieve(request: Request, purpose: str = "ideation",
                    channel_id: str | None = None, topic: str | None = None, limit: int = 8):
    """Exactly what a pipeline stage would receive (for inspection)."""
    user = _user(request)
    if purpose not in PURPOSE_PRIORITY:
        raise HTTPException(422, "unknown purpose")
    ch = _channel_or_none(user, channel_id)
    items = retrieve(ch, purpose, topic, limit, user_id=user["id"])
    return {"purpose": purpose, "topic": topic, "items": items,
            "prompt_block": prompt_block(items)}


@router.patch("/me/memory/items/{item_id}")
def memory_edit(item_id: str, request: Request, payload: dict):
    user = _user(request)
    out = edit_item(user["id"], item_id, text=payload.get("text"),
                    weight=payload.get("weight"), kind=payload.get("kind"))
    _audit(user, "memory.edit", item_id, {k: payload.get(k) for k in ("kind", "weight")})
    return out


@router.delete("/me/memory/items/{item_id}")
def memory_delete(item_id: str, request: Request):
    user = _user(request)
    out = delete_item(user["id"], item_id)
    _audit(user, "memory.delete", item_id, {})
    return out


@router.post("/me/memory/items")
def memory_add(request: Request, payload: dict):
    user = _user(request)
    ch = _channel_or_none(user, payload.get("channel_id"))
    try:
        out = remember(user["id"], ch, payload.get("kind") or "preference",
                       payload.get("text") or "", source="creator")
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    _audit(user, "memory.add", out["id"], {"kind": payload.get("kind")})
    return out


@router.post("/me/memory/rollback")
def memory_rollback(request: Request, payload: dict):
    user = _user(request)
    ch = _channel_or_none(user, payload.get("channel_id"))
    try:
        version = int(payload.get("version"))
    except (TypeError, ValueError):
        raise HTTPException(422, "version is required")
    out = rollback(user["id"], ch, version)
    _audit(user, "memory.rollback", str(ch or "user"), out)
    return out


@router.post("/me/memory/learning")
def memory_learning(request: Request, payload: dict):
    user = _user(request)
    ch = _channel_or_none(user, payload.get("channel_id"))
    return set_learning(user["id"], ch, bool(payload.get("enabled", True)))


@router.delete("/me/memory/weights/{key}")
def memory_clear_weight(key: str, request: Request, channel_id: str | None = None):
    user = _user(request)
    return clear_weight(user["id"], _channel_or_none(user, channel_id), key)


def _audit(user: dict, action: str, target: str, meta: dict) -> None:
    try:
        from .users import audit

        audit(user["id"], action, "creative_memory", target, meta)
    except Exception:  # noqa: BLE001
        pass
