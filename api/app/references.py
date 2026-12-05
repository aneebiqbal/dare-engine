"""Reference channels: competitors, peers, aspirational and format references.

A reference is not ownership. The director records why a channel matters to this
creator's strategy, the pillars and formats worth learning from, and their own
observations. A reference that already is a channel id or channel URL resolves
keylessly (its public upload feed is derivable from it); a bare handle goes
through the permitted YouTube Data API. Only what is publicly visible is
stored; when no key is configured, or the reference is a private example, it is
stored as a creator-added reference with the source link the creator supplied.
No analytics are invented.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request

from . import creators, db
from .users import audit, current_user, require_admin

router = APIRouter()

KINDS = (
    "PUBLIC_REFERENCE", "VERIFIED_CONNECTED",
    "CREATOR_ADDED_REFERENCE", "SYSTEM_SUGGESTED_REFERENCE",
)
_EDITABLE = (
    "display_name", "notes", "why_relevant", "content_pillars",
    "video_formats", "observations", "attribution", "archived", "kind",
)

_COLUMNS = (
    "id, channel_id, kind, platform, ref, resolved_id, resolved_handle, "
    "display_name, source_url, avatar_url, subscriber_count, notes, "
    "why_relevant, content_pillars, video_formats, observations, attribution, "
    "freshness_at, archived, created_by, created_at, updated_at"
)


def _serialize(row) -> dict:
    return {
        "id": str(row[0]), "channel_id": str(row[1]), "kind": row[2],
        "platform": row[3], "ref": row[4], "resolved_id": row[5],
        "resolved_handle": row[6], "display_name": row[7], "source_url": row[8],
        "avatar_url": row[9],
        "subscriber_count": int(row[10]) if row[10] is not None else None,
        "notes": row[11], "why_relevant": row[12],
        "content_pillars": row[13] or [], "video_formats": row[14] or [],
        "observations": row[15], "attribution": row[16],
        "freshness_at": row[17].isoformat() if row[17] else None,
        "archived": bool(row[18]),
        "created_by": str(row[19]) if row[19] else None,
        "created_at": row[20].isoformat() if row[20] else None,
        "updated_at": row[21].isoformat() if row[21] else None,
    }


def _owned(cur, user_id: str, channel_id: str) -> bool:
    cur.execute(
        "SELECT 1 FROM creator_channels c "
        "JOIN creator_profiles p ON p.id = c.profile_id "
        "WHERE c.id = %s AND p.user_id = %s",
        (channel_id, user_id),
    )
    return cur.fetchone() is not None


def _videos(cur, reference_id: str) -> list[dict]:
    cur.execute(
        "SELECT id, source_url, title, note FROM reference_videos "
        "WHERE reference_channel_id = %s ORDER BY created_at DESC",
        (reference_id,),
    )
    return [
        {"id": str(r[0]), "source_url": r[1], "title": r[2], "note": r[3]}
        for r in cur.fetchall()
    ]


def _list(cur, channel_id: str, include_archived: bool = False) -> list[dict]:
    query = f"SELECT {_COLUMNS} FROM reference_channels WHERE channel_id = %s"
    if not include_archived:
        query += " AND archived = false"
    query += " ORDER BY created_at DESC"
    cur.execute(query, (channel_id,))
    rows = cur.fetchall()
    out = []
    for row in rows:
        item = _serialize(row)
        item["videos"] = _videos(cur, item["id"])
        out.append(item)
    return out


def _resolve(ref: str) -> dict | None:
    """Resolve a public reference, keylessly when the ref already is a channel.

    A channel id (``UC…``) or a ``youtube.com/channel/UC…`` URL is complete in
    itself: the public upload feed is derivable from it with no API key. Only a
    bare handle needs the Data API, so a keyless deployment can still add the
    reference channels its video lane depends on.
    """
    text = (ref or "").strip()
    match = re.search(r"UC[0-9A-Za-z_-]{22}", text)
    if match:
        return {"resolved_id": match.group(0), "resolved_handle": None,
                "display_name": None, "avatar_url": None,
                "subscriber_count": None}
    try:
        return creators._youtube_public(ref)
    except Exception:
        return None


def _suggestions(cur, channel_id: str, limit: int = 10) -> list[dict]:
    """Channels this channel's own discoveries came from, with the evidence.

    Only real discovered videos: the channel id, how many of its videos this
    channel's topics surfaced, the most recent publication and the example
    titles. Nothing is fetched and nothing is invented, so a keyless stack can
    still offer references. Channels already added as references are excluded.
    """
    cur.execute(
        "SELECT dv.youtube_channel_id, dv.channel_title, count(*) AS n, "
        "max(dv.published_at) AS latest, "
        "jsonb_agg(dv.title ORDER BY dv.published_at DESC NULLS LAST) AS titles "
        "FROM discovered_videos dv "
        "JOIN topics t ON t.id = dv.topic_id "
        "WHERE t.channel_id = %s AND dv.youtube_channel_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM reference_channels rc "
        "                WHERE rc.channel_id = %s AND rc.resolved_id = dv.youtube_channel_id) "
        "GROUP BY 1, 2 ORDER BY n DESC, latest DESC NULLS LAST LIMIT %s",
        (channel_id, channel_id, int(limit)),
    )
    out = []
    for channel, title, n, latest, titles in cur.fetchall():
        out.append({
            "resolved_id": channel,
            "channel_title": title or channel,
            "video_count": int(n),
            "latest_published_at": latest.isoformat() if latest else None,
            "example_titles": [str(t) for t in (titles or [])[:3]],
            "source": "discovered_videos",
        })
    return out


@router.get("/me/channels/{channel_id}/references")
def list_references(channel_id: str, request: Request,
                    include_archived: bool = False):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            return {"items": _list(cur, channel_id, include_archived)}


@router.get("/me/channels/{channel_id}/reference-suggestions")
def reference_suggestions(channel_id: str, request: Request, limit: int = 10):
    """Reference channels supported by this channel's own discovered videos.

    Evidence-backed and keyless: the channels are the ones real discoveries came
    from, with counts and example titles, so the creator can accept or ignore
    them. An empty list is the honest answer when nothing has been discovered.
    """
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            return {"items": _suggestions(cur, channel_id, limit)}


@router.post("/me/channels/{channel_id}/references")
def add_reference(channel_id: str, request: Request, payload: dict):
    user = current_user(request)
    ref = (payload.get("ref") or "").strip()
    name = (payload.get("display_name") or "").strip()
    if not ref and not name:
        raise HTTPException(422, "a reference or a name is required")
    kind = payload.get("kind")
    if kind and kind not in KINDS:
        raise HTTPException(422, "unknown reference kind")
    resolved = _resolve(ref) if ref else None
    if kind is None:
        kind = "PUBLIC_REFERENCE" if resolved else "CREATOR_ADDED_REFERENCE"
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            display_name = name or (resolved or {}).get("display_name") or ref
            source_url = (resolved or {}).get("resolved_id") and (
                f"https://www.youtube.com/channel/{(resolved or {}).get('resolved_id')}"
            ) or (ref if ref.startswith("http") else None)
            cur.execute(
                "INSERT INTO reference_channels (channel_id, kind, platform, ref, "
                "resolved_id, resolved_handle, display_name, source_url, avatar_url, "
                "subscriber_count, notes, why_relevant, content_pillars, "
                "video_formats, observations, attribution, freshness_at, created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),%s) "
                "RETURNING id",
                (
                    channel_id, kind, payload.get("platform") or "youtube",
                    ref or None, (resolved or {}).get("resolved_id"),
                    (resolved or {}).get("resolved_handle"), display_name,
                    source_url, (resolved or {}).get("avatar_url"),
                    (resolved or {}).get("subscriber_count"),
                    payload.get("notes"), payload.get("why_relevant"),
                    json.dumps(payload.get("content_pillars") or []),
                    json.dumps(payload.get("video_formats") or []),
                    payload.get("observations"), payload.get("attribution"),
                    user["id"],
                ),
            )
            reference_id = str(cur.fetchone()[0])
            items = _list(cur, channel_id)
    audit(user["id"], "reference.add", "reference_channel", reference_id,
          {"kind": kind, "ref": ref or name})
    return {"items": items}


@router.patch("/me/channels/{channel_id}/references/{reference_id}")
def update_reference(channel_id: str, reference_id: str, request: Request,
                     payload: dict):
    user = current_user(request)
    sets = {k: v for k, v in payload.items() if k in _EDITABLE and v is not None}
    if "kind" in sets and sets["kind"] not in KINDS:
        raise HTTPException(422, "unknown reference kind")
    if not sets:
        raise HTTPException(422, "no supported field supplied")
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            cur.execute(
                "SELECT id FROM reference_channels WHERE id = %s AND channel_id = %s",
                (reference_id, channel_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "reference not found")
            assignments = []
            params = []
            for key, value in sets.items():
                if isinstance(value, (list, dict)):
                    value = json.dumps(value)
                assignments.append(f"{key} = %s")
                params.append(value)
            params.append(reference_id)
            cur.execute(
                f"UPDATE reference_channels SET {', '.join(assignments)}, "
                "updated_at = now() WHERE id = %s",
                params,
            )
            cur.execute(f"SELECT {_COLUMNS} FROM reference_channels WHERE id = %s",
                        (reference_id,))
            row = cur.fetchone()
            item = _serialize(row)
            item["videos"] = _videos(cur, reference_id)
    audit(user["id"], "reference.update", "reference_channel", reference_id,
          {"fields": sorted(sets)})
    return {"reference": item}


@router.delete("/me/channels/{channel_id}/references/{reference_id}")
def delete_reference(channel_id: str, reference_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            cur.execute(
                "DELETE FROM reference_channels WHERE id = %s AND channel_id = %s "
                "RETURNING id",
                (reference_id, channel_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "reference not found")
    audit(user["id"], "reference.delete", "reference_channel", reference_id, {})
    return {"deleted": True}


@router.post("/me/channels/{channel_id}/references/{reference_id}/videos")
def add_reference_video(channel_id: str, reference_id: str, request: Request,
                        payload: dict):
    user = current_user(request)
    url = (payload.get("source_url") or "").strip()
    if not url:
        raise HTTPException(422, "source_url is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            cur.execute(
                "SELECT id FROM reference_channels WHERE id = %s AND channel_id = %s",
                (reference_id, channel_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "reference not found")
            cur.execute(
                "INSERT INTO reference_videos (reference_channel_id, source_url, title, note) "
                "VALUES (%s, %s, %s, %s)",
                (reference_id, url, payload.get("title"), payload.get("note")),
            )
            videos = _videos(cur, reference_id)
    audit(user["id"], "reference.video", "reference_channel", reference_id,
          {"url": url})
    return {"videos": videos}


@router.delete(
    "/me/channels/{channel_id}/references/{reference_id}/videos/{video_id}"
)
def delete_reference_video(channel_id: str, reference_id: str, video_id: str,
                           request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            if not _owned(cur, user["id"], channel_id):
                raise HTTPException(404, "channel not found")
            cur.execute(
                "DELETE FROM reference_videos WHERE id = %s AND "
                "reference_channel_id = %s RETURNING id",
                (video_id, reference_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "video not found")
    return {"deleted": True}


@router.get("/admin/reference-channels", dependencies=[Depends(require_admin)])
def admin_reference_channels():
    """Every reference with its channel and owner, for the admin library."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_COLUMNS} FROM reference_channels ORDER BY created_at DESC "
                "LIMIT 200"
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT r.id, c.display_name, p.display_name, u.email "
                "FROM reference_channels r "
                "JOIN creator_channels c ON c.id = r.channel_id "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "LEFT JOIN users u ON u.id = p.user_id"
            )
            owners = {str(r[0]): {"channel": r[1], "profile": r[2], "email": r[3]}
                      for r in cur.fetchall()}
    items = []
    for row in rows:
        item = _serialize(row)
        item.update(owners.get(item["id"], {}))
        items.append(item)
    return {"items": items}
