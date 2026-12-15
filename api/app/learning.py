"""Mission 023 — reversible creator learning, reviewable and resettable.

The signals already existed; what was missing was the production choices (the
moment kept, the opening chosen, the edit accepted, the camera style) and a
surface where the creator can see what was learned, correct it, or start over.
Nothing here changes a channel's permanent strategy: it records an explicit
choice and nudges the bounded preference model.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from . import creative_memory, db, personalization
from .users import current_user

router = APIRouter(tags=["learning"])

PRODUCTION_SIGNALS = (
    "moment_useful", "moment_rejected", "opening_chosen", "edit_accepted",
    "edit_rejected", "camera_style", "narration_revised", "face_camera_choice",
    "export_completed",
)


@router.post("/execution/learning/signal")
def learn(request: Request, payload: dict | None = None):
    user = current_user(request)
    signal = str((payload or {}).get("signal") or "").strip()
    idea_id = str((payload or {}).get("idea_id") or "").strip()
    if signal not in PRODUCTION_SIGNALS:
        raise HTTPException(422, f"unknown production signal: {signal}")
    if not idea_id:
        raise HTTPException(422, "idea_id is required")
    try:
        return creative_memory.record_production_signal(
            user["id"], idea_id, signal, note=(payload or {}).get("note"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/execution/learning")
def review(request: Request, channel_id: str | None = None):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            if channel_id:
                cur.execute(
                    "SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                    "ON p.id = c.profile_id WHERE p.user_id = %s AND c.id = %s",
                    (user["id"], channel_id))
                row = cur.fetchone()
                if not row:
                    raise HTTPException(404, "channel not found")
                channel_id = str(row[0])
            else:
                cur.execute(
                    "SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                    "ON p.id = c.profile_id WHERE p.user_id = %s "
                    "ORDER BY c.created_at LIMIT 1", (user["id"],))
                row = cur.fetchone()
                channel_id = str(row[0]) if row else None
            cur.execute("SELECT preferences FROM creator_profiles WHERE user_id = %s",
                        (user["id"],))
            profile = cur.fetchone()
            prefs = (profile[0] if profile else None) or personalization.empty()
            cur.execute(
                "SELECT id, code, subject_id, note, created_at FROM creative_signals "
                "WHERE user_id = %s AND (%s::uuid IS NULL OR channel_id = %s) "
                "ORDER BY created_at DESC LIMIT 20",
                (user["id"], channel_id, channel_id))
            signals = [{"id": str(r[0]), "signal": r[1], "idea_id": str(r[2]) if r[2] else None,
                        "note": r[3], "created_at": r[4].isoformat()} for r in cur.fetchall()]
            cur.execute(
                "SELECT code, count(*) FROM creative_signals WHERE user_id = %s "
                "GROUP BY code ORDER BY count(*) DESC",
                (user["id"],))
            counts = {r[0]: int(r[1]) for r in cur.fetchall()}
    return {"channel_id": channel_id, "preferences": prefs, "signals": signals,
            "counts": counts, "production_signals": list(PRODUCTION_SIGNALS)}


@router.delete("/execution/learning/signals/{signal_id}")
def forget(request: Request, signal_id: str):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM creative_signals WHERE id = %s AND user_id = %s",
                        (signal_id, user["id"]))
            if cur.rowcount == 0:
                raise HTTPException(404, "signal not found")
    return {"ok": True}


@router.post("/execution/learning/reset")
def reset(request: Request):
    """Reset the learned preferences. The raw signal log is kept for review."""
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE creator_profiles SET preferences = %s WHERE user_id = %s",
                        (personalization.json_dumps(personalization.empty()), user["id"]))
    return {"ok": True, "preferences": personalization.empty()}