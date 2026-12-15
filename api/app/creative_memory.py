"""Creative memory: retrieve past likes/rejects as steer, record new signals.

A signal is a preference hint, never an editorial override. Retrieval degrades
to an empty list when tables are missing or the channel has no history.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request

from . import db, personalization
from .users import current_user

router = APIRouter(tags=["creative-memory"])

SIGNALS = frozenset({
    "more_like_this", "less_technical", "funnier", "more_surprising",
    "easier_to_record", "too_generic", "too_difficult", "different_direction",
    "not_my_audience", "liked", "rejected", "archived", "selected_title",
    "selected_thumbnail", "script_edited", "recorded", "published",
    # Mission 023: the production choices the creator actually makes.
    "moment_useful", "moment_rejected", "opening_chosen", "edit_accepted",
    "edit_rejected", "camera_style", "narration_revised", "face_camera_choice",
    "export_completed",
})

KINDS = frozenset({
    "liked_pattern", "rejected_pattern", "preference", "audience_question",
    "production_note", "open_opportunity",
})

# Map a feedback code to the memory kind + a short steer phrase the lab/ideation
# can paste into the prompt without inventing new rules.
_SIGNAL_KIND = {
    "more_like_this": "liked_pattern",
    "liked": "liked_pattern",
    "selected_title": "liked_pattern",
    "selected_thumbnail": "liked_pattern",
    "recorded": "liked_pattern",
    "published": "liked_pattern",
    "moment_useful": "liked_pattern",
    "opening_chosen": "liked_pattern",
    "edit_accepted": "liked_pattern",
    "export_completed": "liked_pattern",
    "moment_rejected": "rejected_pattern",
    "edit_rejected": "rejected_pattern",
    "camera_style": "preference",
    "narration_revised": "preference",
    "face_camera_choice": "preference",
    "too_generic": "rejected_pattern",
    "too_difficult": "rejected_pattern",
    "rejected": "rejected_pattern",
    "archived": "rejected_pattern",
    "not_my_audience": "rejected_pattern",
    "different_direction": "rejected_pattern",
    "funnier": "preference",
    "more_surprising": "preference",
    "easier_to_record": "preference",
    "less_technical": "preference",
    "script_edited": "production_note",
}

_SIGNAL_TEXT = {
    "more_like_this": "Lean toward the same comic logic, twist and visual payoff as ideas the creator liked.",
    "liked": "Prefer patterns from liked concepts: concrete demo, clear payoff, one mechanism.",
    "funnier": "Stronger humor mechanism: misunderstanding, role reversal, or a tool that refuses.",
    "more_surprising": "Lead with an unexpected contrast or twist the viewer does not see coming.",
    "easier_to_record": "Keep production easy: one sitting, phone or screen record, no extra gear.",
    "less_technical": "Accessible to a newcomer; no jargon-heavy explainers.",
    "too_generic": "Avoid broad packaging (explained, tips, guide, overview); name one concrete object.",
    "too_difficult": "Drop heavy production; filmable in one sitting with stated gear.",
    "different_direction": "Take a clearly different mechanism and premise from earlier picks.",
    "not_my_audience": "Re-read the stated audience and write only for them.",
    "rejected": "Do not repeat rejected premises or titles.",
    "archived": "Do not revive archived premises.",
}

# Preference-learner reasons when a signal should also nudge ranking.
_SIGNAL_REASON = {
    "too_generic": "too_generic",
    "too_difficult": "too_difficult_to_produce",
    "easier_to_record": "too_difficult_to_produce",
    "not_my_audience": "not_relevant_to_my_audience",
    "more_surprising": "not_original_enough",
    "different_direction": "wrong_format",
    "rejected": "not_original_enough",
}


def _row_memory(kind: str, text: str, weight: float, source: str) -> dict:
    return {
        "kind": kind if kind in KINDS else "preference",
        "text": (text or "")[:400],
        "weight": round(float(weight), 3),
        "source": (source or "signal")[:80],
    }


def retrieve(channel_id: str, purpose: str, topic: str | None = None,
             limit: int = 8) -> list[dict]:
    """Recent creative memory for a channel. Empty list = nothing learned yet."""
    if not channel_id:
        return []
    limit = max(1, min(int(limit or 8), 20))
    out: list[dict] = []
    try:
        rows = db.read(
            "SELECT code, note, subject_id, created_at FROM creative_signals "
            "WHERE channel_id = %s AND reversed_at IS NULL "
            "AND (%s::text IS NULL OR topic_id::text = %s OR topic_id IS NULL) "
            "ORDER BY created_at DESC LIMIT %s",
            (channel_id, topic, topic, limit * 3),
        )
    except Exception:  # noqa: BLE001 - pre-migration or missing column
        # No channel-blind fallback: reading every channel's signals here
        # leaked one creator's preferences into another's prompts.
        rows = []
    seen: set[str] = set()
    for code, note, subject_id, _created in rows or []:
        kind = _SIGNAL_KIND.get(code, "preference")
        base = _SIGNAL_TEXT.get(code) or f"Creator signal: {code}"
        text = base if not note else f"{base} Note: {str(note)[:160]}"
        key = f"{kind}:{text[:80]}"
        if key in seen:
            continue
        seen.add(key)
        weight = 1.0 if kind == "liked_pattern" else (
            0.9 if kind == "rejected_pattern" else 0.7)
        out.append(_row_memory(kind, text, weight, f"signal:{code}"))
        if len(out) >= limit:
            break

    if len(out) < limit:
        try:
            mem = db.read(
                "SELECT kind, subject, detail FROM channel_memory "
                "WHERE channel_id = %s AND kind IN ('feedback', 'rejected_idea') "
                "ORDER BY observed_at DESC LIMIT %s",
                (channel_id, limit - len(out)),
            )
        except Exception:
            mem = []
        for row in mem or []:
            if not isinstance(row, (list, tuple)) or len(row) < 3:
                continue
            kind, subject, detail = row[0], row[1], row[2]
            detail = detail if isinstance(detail, dict) else {}
            text = (detail.get("note") or detail.get("reason")
                    or subject or "")[:400]
            if not text:
                continue
            mapped = ("rejected_pattern" if kind == "rejected_idea"
                      else "preference")
            out.append(_row_memory(mapped, text, 0.6, f"channel_memory:{kind}"))
            if len(out) >= limit:
                break

    # Purpose is a soft filter: ideation prefers patterns; production prefers notes.
    if purpose in ("production", "recording", "script"):
        out.sort(key=lambda m: (0 if m["kind"] == "production_note" else 1,
                                -m["weight"]))
    elif purpose in ("ideation", "lab", "research"):
        out.sort(key=lambda m: (0 if m["kind"] in (
            "liked_pattern", "rejected_pattern", "preference") else 1,
            -m["weight"]))
    return out[:limit]


def record_production_signal(user_id: str, idea_id: str, signal: str,
                             note: str | None = None) -> dict:
    """Record a production choice against the idea's own channel."""
    if signal not in SIGNALS:
        raise ValueError(f"unknown signal: {signal}")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT channel_id FROM video_ideas WHERE id = %s", (idea_id,))
            row = cur.fetchone()
    if not row or not row[0]:
        raise ValueError("the idea has no channel to learn from")
    return record_signal(user_id, str(row[0]), idea_id, signal, note=note)


def record_signal(user_id: str, channel_id: str, idea_id: str | None, signal: str,
                  note: str | None = None, topic_id: str | None = None) -> dict:
    """Persist one explicit signal and optionally nudge preferences."""
    if signal not in SIGNALS:
        raise ValueError(f"unknown signal: {signal}")
    if not user_id or not channel_id:
        raise ValueError("user_id and channel_id are required")
    note_text = (note or "")[:300] or None
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO creative_signals "
                "(user_id, channel_id, kind, code, subject_type, subject_id, "
                "topic_id, note) "
                "VALUES (%s, %s, %s, %s, 'idea', %s, %s, %s) "
                "RETURNING id, created_at",
                (
                    user_id, channel_id,
                    "steer" if signal not in ("liked", "rejected", "archived")
                    else signal.replace("liked", "like").replace("rejected", "dislike"),
                    signal, idea_id, topic_id, note_text,
                ),
            )
            row = cur.fetchone()
            reason = _SIGNAL_REASON.get(signal)
            prefs = None
            if reason:
                cur.execute(
                    "SELECT preferences FROM creator_profiles WHERE user_id = %s",
                    (user_id,),
                )
                profile = cur.fetchone()
                prefs = personalization.apply_feedback(
                    (profile[0] if profile else None) or personalization.empty(),
                    reason, note_text,
                )
                if profile:
                    cur.execute(
                        "UPDATE creator_profiles SET preferences = %s "
                        "WHERE user_id = %s",
                        (json.dumps(prefs), user_id),
                    )
    reeval = None
    from . import strategy_reeval

    if strategy_reeval.meaningful_signal(signal):
        reeval = strategy_reeval.record_feedback_event(
            {"id": user_id}, channel_id)
    out = {
        "id": str(row[0]) if row else None,
        "signal": signal,
        "channel_id": channel_id,
        "idea_id": idea_id,
        "preferences": prefs,
    }
    if reeval is not None:
        out["strategy_reeval"] = reeval
    return out


def memory_prompt_block(channel_id: str, purpose: str = "ideation",
                        topic: str | None = None, limit: int = 6) -> str:
    """Prompt-ready block; empty string when nothing is known."""
    items = retrieve(channel_id, purpose, topic=topic, limit=limit)
    if not items:
        return ""
    lines = ["Creative memory (preference hints, not hard rules):"]
    for item in items:
        lines.append(f"- [{item['kind']}] {item['text']}")
    return "\n".join(lines)


def _owned(user: dict, channel_id: str) -> str:
    """The channel id when the signed-in user owns it; 404 otherwise (the same
    answer as a channel that does not exist, so ids cannot be probed)."""
    from .creators import _owned_channel_id

    return _owned_channel_id(user, channel_id)


@router.post("/creative-memory/signal")
def post_signal(request: Request, body: dict):
    """Record an explicit creative signal from the lab or idea card."""
    user = current_user(request)
    signal = str(body.get("signal") or "").strip()
    channel_id = str(body.get("channel_id") or "").strip()
    idea_id = str(body.get("idea_id") or body.get("concept_id") or "").strip() or None
    topic_id = str(body.get("topic_id") or "").strip() or None
    note = body.get("note")
    if signal not in SIGNALS:
        raise HTTPException(422, f"unknown signal; expected one of {sorted(SIGNALS)}")
    if not channel_id:
        raise HTTPException(422, "channel_id is required")
    channel_id = _owned(user, channel_id)
    try:
        return record_signal(user["id"], channel_id, idea_id, signal,
                             note=str(note) if note else None, topic_id=topic_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/creative-memory")
def get_memory(request: Request, channel_id: str, purpose: str = "ideation",
               topic: str | None = None, limit: int = 8):
    user = current_user(request)
    if not channel_id:
        raise HTTPException(422, "channel_id is required")
    channel_id = _owned(user, channel_id)
    return {"items": retrieve(channel_id, purpose, topic=topic, limit=limit)}
