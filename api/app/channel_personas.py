"""Multiple creative personas per channel.

The intelligence stack reads the live ``creator_channels`` persona/strategy;
the active ``channel_personas`` row is kept in sync. Additional personas hold
their own versions and strategy proposals without duplicating engines.
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db
from .users import audit, current_user

router = APIRouter(tags=["channel-personas"])


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _row_to_dict(row) -> dict:
    return {
        "id": str(row[0]),
        "channel_id": str(row[1]),
        "name": row[2],
        "persona": row[3] or {},
        "strategy": row[4] or {},
        "persona_version": int(row[5] or 0),
        "strategy_version": int(row[6] or 0),
        "is_active": bool(row[7]),
        "created_at": _iso(row[8]),
        "updated_at": _iso(row[9]),
    }


_PERSONA_SELECT = (
    "id, channel_id, name, persona, strategy, persona_version, strategy_version, "
    "is_active, created_at, updated_at"
)


def _owned_channel(cur, user_id: str, channel_id: str) -> None:
    cur.execute(
        "SELECT id FROM creator_channels WHERE id = %s AND profile_id IN "
        "(SELECT id FROM creator_profiles WHERE user_id = %s)",
        (channel_id, user_id),
    )
    if cur.fetchone() is None:
        raise HTTPException(404, "channel not found")


def sync_channel_from_persona(cur, persona_id: str) -> None:
    """Mirror one persona onto creator_channels (live intelligence)."""
    cur.execute(
        "SELECT channel_id, persona, strategy, persona_version, strategy_version "
        "FROM channel_personas WHERE id = %s",
        (persona_id,),
    )
    row = cur.fetchone()
    if row is None:
        return
    channel_id, persona, strategy, pv, sv = row
    cur.execute(
        "UPDATE creator_channels SET persona = %s, strategy = %s, "
        "persona_version = %s, strategy_version = %s, active_persona_id = %s, "
        "updated_at = now() WHERE id = %s",
        (json.dumps(persona or {}), json.dumps(strategy or {}),
         int(pv or 0), int(sv or 0), persona_id, channel_id),
    )


def ensure_default_persona(cur, channel_id: str) -> str:
    """Return the active persona id, creating a Default row from the channel if needed."""
    cur.execute(
        "SELECT active_persona_id FROM creator_channels WHERE id = %s FOR UPDATE",
        (channel_id,),
    )
    row = cur.fetchone()
    if row and row[0]:
        return str(row[0])
    cur.execute(
        f"SELECT {_PERSONA_SELECT} FROM channel_personas "
        "WHERE channel_id = %s AND is_active LIMIT 1",
        (channel_id,),
    )
    active = cur.fetchone()
    if active:
        pid = str(active[0])
        cur.execute(
            "UPDATE creator_channels SET active_persona_id = %s WHERE id = %s",
            (pid, channel_id),
        )
        return pid
    cur.execute(
        "SELECT persona, strategy, COALESCE(persona_version, 0), COALESCE(strategy_version, 0) "
        "FROM creator_channels WHERE id = %s",
        (channel_id,),
    )
    ch = cur.fetchone()
    if ch is None:
        raise HTTPException(404, "channel not found")
    persona, strategy, pv, sv = ch
    cur.execute(
        "INSERT INTO channel_personas "
        "(channel_id, name, persona, strategy, persona_version, strategy_version, is_active) "
        "VALUES (%s, 'Default', %s, %s, %s, %s, true) RETURNING id",
        (channel_id, json.dumps(persona or {}), json.dumps(strategy or {}), pv, sv),
    )
    pid = str(cur.fetchone()[0])
    cur.execute(
        "UPDATE creator_channels SET active_persona_id = %s WHERE id = %s",
        (pid, channel_id),
    )
    return pid


def active_persona_id(cur, channel_id: str) -> str:
    return ensure_default_persona(cur, channel_id)


def list_personas(user_id: str, channel_id: str) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned_channel(cur, user_id, channel_id)
            ensure_default_persona(cur, channel_id)
            cur.execute(
                f"SELECT {_PERSONA_SELECT} FROM channel_personas "
                "WHERE channel_id = %s ORDER BY is_active DESC, created_at ASC",
                (channel_id,),
            )
            rows = cur.fetchall()
    items = [_row_to_dict(r) for r in rows]
    active = next((p["id"] for p in items if p["is_active"]), None)
    return {"items": items, "active_persona_id": active}


def create_persona(user_id: str, channel_id: str, payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "name is required")
    copy_active = payload.get("copy_active", True)
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned_channel(cur, user_id, channel_id)
            src_persona, src_strategy, pv, sv = {}, {}, 0, 0
            if copy_active:
                apid = ensure_default_persona(cur, channel_id)
                cur.execute(
                    "SELECT persona, strategy, persona_version, strategy_version "
                    "FROM channel_personas WHERE id = %s",
                    (apid,),
                )
                row = cur.fetchone()
                if row:
                    src_persona, src_strategy, pv, sv = row[0] or {}, row[1] or {}, row[2], row[3]
            else:
                if payload.get("persona") is not None:
                    src_persona = payload["persona"]
                if payload.get("strategy") is not None:
                    src_strategy = payload["strategy"]
            cur.execute(
                "INSERT INTO channel_personas "
                "(channel_id, name, persona, strategy, persona_version, strategy_version) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (channel_id, name, json.dumps(src_persona), json.dumps(src_strategy),
                 int(pv or 0), int(sv or 0)),
            )
            new_id = str(cur.fetchone()[0])
            cur.execute(
                f"SELECT {_PERSONA_SELECT} FROM channel_personas WHERE id = %s",
                (new_id,),
            )
            out = _row_to_dict(cur.fetchone())
    audit(user_id, "channel.persona.create", "creator_channel", channel_id,
          {"persona_id": new_id, "name": name})
    return out


def update_persona(user_id: str, channel_id: str, persona_id: str, payload: dict) -> dict:
    try:
        persona_id = str(uuid.UUID(persona_id))
    except (ValueError, TypeError):
        raise HTTPException(404, "persona not found")
    name = payload.get("name")
    persona = payload.get("persona")
    strategy = payload.get("strategy")
    if name is None and persona is None and strategy is None:
        raise HTTPException(422, "name, persona or strategy is required")
    from . import creators

    with db.session() as conn:
        with conn.cursor() as cur:
            _owned_channel(cur, user_id, channel_id)
            cur.execute(
                "SELECT is_active FROM channel_personas WHERE id = %s AND channel_id = %s",
                (persona_id, channel_id),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "persona not found")
            is_active = bool(row[0])
            if name is not None:
                text = str(name).strip()
                if not text:
                    raise HTTPException(422, "name cannot be empty")
                cur.execute(
                    "UPDATE channel_personas SET name = %s, updated_at = now() WHERE id = %s",
                    (text, persona_id),
                )
            if persona is not None:
                creators._save_version(
                    cur, channel_id, "persona", persona, user_id, persona_id=persona_id)
            if strategy is not None:
                creators._save_version(
                    cur, channel_id, "strategy", strategy, user_id, persona_id=persona_id)
            if is_active:
                sync_channel_from_persona(cur, persona_id)
            cur.execute(
                f"SELECT {_PERSONA_SELECT} FROM channel_personas WHERE id = %s",
                (persona_id,),
            )
            out = _row_to_dict(cur.fetchone())
    audit(user_id, "channel.persona.update", "creator_channel", channel_id,
          {"persona_id": persona_id})
    return out


def activate_persona(user_id: str, channel_id: str, persona_id: str) -> dict:
    try:
        persona_id = str(uuid.UUID(persona_id))
    except (ValueError, TypeError):
        raise HTTPException(404, "persona not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned_channel(cur, user_id, channel_id)
            cur.execute(
                "SELECT id FROM channel_personas WHERE id = %s AND channel_id = %s",
                (persona_id, channel_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "persona not found")
            cur.execute(
                "UPDATE channel_personas SET is_active = false, updated_at = now() "
                "WHERE channel_id = %s",
                (channel_id,),
            )
            cur.execute(
                "UPDATE channel_personas SET is_active = true, updated_at = now() "
                "WHERE id = %s",
                (persona_id,),
            )
            sync_channel_from_persona(cur, persona_id)
            cur.execute(
                f"SELECT {_PERSONA_SELECT} FROM channel_personas WHERE id = %s",
                (persona_id,),
            )
            out = _row_to_dict(cur.fetchone())
    from . import dashboard

    audit(user_id, "channel.persona.activate", "creator_channel", channel_id,
          {"persona_id": persona_id})
    dashboard.invalidate(user_id)
    return out


def _route_channel_id(user: dict, channel_id: str) -> str:
    try:
        channel_id = str(uuid.UUID(str(channel_id)))
    except (ValueError, TypeError):
        raise HTTPException(404, "channel not found")
    return channel_id


@router.get("/me/channels/{channel_id}/personas")
def personas_list(channel_id: str, request: Request):
    user = current_user(request)
    channel_id = _route_channel_id(user, channel_id)
    return list_personas(user["id"], channel_id)


@router.post("/me/channels/{channel_id}/personas")
def personas_create(channel_id: str, request: Request, payload: dict | None = None):
    user = current_user(request)
    channel_id = _route_channel_id(user, channel_id)
    return create_persona(user["id"], channel_id, payload or {})


@router.patch("/me/channels/{channel_id}/personas/{persona_id}")
def personas_update(channel_id: str, persona_id: str, request: Request,
                    payload: dict | None = None):
    user = current_user(request)
    channel_id = _route_channel_id(user, channel_id)
    return update_persona(user["id"], channel_id, persona_id, payload or {})


@router.post("/me/channels/{channel_id}/personas/{persona_id}/activate")
def personas_activate(channel_id: str, persona_id: str, request: Request):
    user = current_user(request)
    channel_id = _route_channel_id(user, channel_id)
    return activate_persona(user["id"], channel_id, persona_id)