"""Creative Lab endpoints: the idea artifact (contract #4) and creative feedback.

GET  /ideas/{idea_id}/artifact          -> {"idea_id", "artifact" | null, "title", "hook"}
POST /ideas/{idea_id}/creative-feedback  {signal, note?} -> {"recorded", "memory", "signal"}

Feedback is recorded through creative memory (contract #2,
``creative_memory.record_signal``, owned by agent F). Until that module is
installed the signal is kept in the audit log only and the response says so
(``memory: "unavailable"``): it is never reported as learned when it was not.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from . import creative_lab, ideas
from .users import audit, current_user

router = APIRouter()

SIGNALS = (
    "more_like_this", "less_technical", "funnier", "more_surprising",
    "easier_to_record", "too_generic", "too_difficult", "different_direction",
    "not_my_audience", "liked", "rejected", "archived", "selected_title",
    "selected_thumbnail", "script_edited", "recorded", "published",
)


def _visible_idea(request: Request, idea_id: str) -> tuple[dict, dict]:
    user = current_user(request)
    idea = ideas.get_idea(idea_id)
    if idea is None or not ideas._can_view(user, idea):
        raise HTTPException(404, "idea not found")
    return user, idea


@router.get("/ideas/{idea_id}/artifact")
def idea_artifact(idea_id: str, request: Request):
    _user, idea = _visible_idea(request, idea_id)
    return {"idea_id": idea_id, "title": idea.get("title"), "hook": idea.get("hook"),
            "artifact": creative_lab.artifact_of(idea)}


@router.post("/ideas/{idea_id}/creative-feedback")
def creative_feedback(idea_id: str, request: Request, payload: dict):
    user, idea = _visible_idea(request, idea_id)
    signal = str((payload or {}).get("signal") or "")
    if signal not in SIGNALS:
        raise HTTPException(422, "unknown creative feedback signal")
    note = (payload or {}).get("note")
    note = " ".join(str(note).split())[:300] if note else None
    detail = {}
    for key in ("title", "thumbnail_index"):
        if key in (payload or {}):
            detail[key] = payload[key] if key != "title" else str(payload[key])[:160]
    memory = "unavailable"
    try:
        from . import creative_memory  # contract #2 (agent F)

        creative_memory.record_signal(user["id"], idea.get("channel_id"), idea_id, signal,
                                      note=note)
        memory = "recorded"
    except (ImportError, AttributeError):
        memory = "unavailable"
    except (TypeError, ValueError, KeyError) as exc:
        raise HTTPException(422, f"feedback not recorded: {exc}") from exc
    audit(user["id"], "idea.creative_feedback", "video_idea", idea_id,
          {"signal": signal, "memory": memory, **detail, **({"note": note} if note else {})})
    return {"recorded": memory == "recorded", "memory": memory, "signal": signal}
