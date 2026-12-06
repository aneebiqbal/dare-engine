"""Routes for the creator persona, competitor intelligence and the per-channel
Creative Playbook (persona.py, competitor_intel.py, playbook.py). Same
ownership check and audit trail as the channel profile routes in creators.py."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from . import dashboard
from .users import audit, current_user

router = APIRouter()


def _channel(request: Request, channel_id: str) -> tuple[dict, str]:
    from .creators import _owned_channel_id

    user = current_user(request)
    return user, _owned_channel_id(user, channel_id)


# --- persona -------------------------------------------------------------------------

@router.get("/me/channels/{channel_id}/persona")
def persona_get(channel_id: str, request: Request):
    from . import persona

    user, channel_id = _channel(request, channel_id)
    return persona.persona_view(user["id"], channel_id)


@router.post("/me/channels/{channel_id}/persona/answers")
def persona_answer(channel_id: str, request: Request, payload: dict):
    """Body: {"answers": {question_id: [values]}, "skip": [question_id]}."""
    from . import persona

    user, channel_id = _channel(request, channel_id)
    out = persona.answer(user["id"], channel_id, payload or {})
    audit(user["id"], "channel.persona.answer", "creator_channel", channel_id,
          {"questions": sorted((payload or {}).get("answers") or {})[:10],
           "skipped": list((payload or {}).get("skip") or [])[:10]})
    dashboard.invalidate(user["id"])
    return out


@router.post("/me/channels/{channel_id}/persona/fields/{key}")
def persona_field(channel_id: str, key: str, request: Request, payload: dict):
    """Body: {"action": "approve"|"edit"|"reject"|"restore"|"accept_suggestion",
    "value": text | [items] (edit only)}. Every decision is a new version."""
    from . import persona

    user, channel_id = _channel(request, channel_id)
    payload = payload or {}
    out = persona.act(user["id"], channel_id, key, str(payload.get("action") or ""),
                      payload.get("value"))
    audit(user["id"], "channel.persona.decide", "creator_channel", channel_id,
          {"field": key, "action": payload.get("action"), "version": out.get("version")})
    dashboard.invalidate(user["id"])
    return out


@router.post("/me/channels/{channel_id}/persona/revert")
def persona_revert(channel_id: str, request: Request, payload: dict):
    from . import persona

    user, channel_id = _channel(request, channel_id)
    try:
        version = int((payload or {}).get("version"))
    except (TypeError, ValueError):
        raise HTTPException(422, "version is required") from None
    out = persona.revert(user["id"], channel_id, version)
    audit(user["id"], "channel.persona.revert", "creator_channel", channel_id,
          {"to": version, "version": out.get("version")})
    return out


@router.post("/me/channels/{channel_id}/persona/infer")
def persona_infer(channel_id: str, request: Request):
    """The one optional model call (on the creator's paired device)."""
    from . import persona

    user, channel_id = _channel(request, channel_id)
    return persona.request_inference(user, channel_id)


@router.get("/me/channels/{channel_id}/persona/brief")
def persona_brief(channel_id: str, request: Request):
    from . import channel_profile

    _user, channel_id = _channel(request, channel_id)
    return channel_profile.creative_brief(channel_id)


@router.get("/me/channels/{channel_id}/persona/history")
def persona_history(channel_id: str, request: Request):
    from . import persona

    _user, channel_id = _channel(request, channel_id)
    return {"items": persona.history(channel_id, 50)}


# --- competitors -----------------------------------------------------------------------

@router.get("/me/channels/{channel_id}/competitors")
def competitors_get(channel_id: str, request: Request):
    from . import competitor_intel

    _user, channel_id = _channel(request, channel_id)
    return competitor_intel.view(channel_id)


@router.post("/me/channels/{channel_id}/competitors/discover")
def competitors_discover(channel_id: str, request: Request, payload: dict | None = None):
    """Body: {"mode": "live" | "fixture"}. Live spends bounded YouTube quota
    through the shared guards; fixture (development stacks only) replays
    recorded synthetic responses and labels every profile origin=fixture."""
    from . import competitor_intel
    from .user_limits import enforce

    user, channel_id = _channel(request, channel_id)
    mode = str((payload or {}).get("mode") or "live")
    if mode == "live":
        enforce(user, "audit")
    out = competitor_intel.discover(user, channel_id, mode)
    audit(user["id"], "channel.competitors.discover", "creator_channel", channel_id,
          {"mode": mode, "status": out.get("status"), "units": out.get("units"),
           "calls": out.get("calls")})
    return out


@router.post("/me/channels/{channel_id}/competitors/{profile_id}/dismiss")
def competitors_dismiss(channel_id: str, profile_id: str, request: Request,
                        payload: dict | None = None):
    import uuid

    from . import competitor_intel

    user, channel_id = _channel(request, channel_id)
    try:
        profile_id = str(uuid.UUID(profile_id))
    except ValueError:
        raise HTTPException(404, "profile not found") from None
    out = competitor_intel.dismiss(channel_id, profile_id, bool((payload or {}).get("restore")))
    audit(user["id"], "channel.competitors.dismiss", "creator_channel", channel_id,
          {"profile": profile_id})
    return out


# --- playbook --------------------------------------------------------------------------

@router.get("/me/channels/{channel_id}/playbook")
def playbook_get(channel_id: str, request: Request):
    """The channel's original Creative Playbook, rebuilt when the persona or
    the reference creators changed (a new version only when it differs)."""
    from . import playbook

    user, channel_id = _channel(request, channel_id)
    return playbook.build_and_store(channel_id, user["id"])
