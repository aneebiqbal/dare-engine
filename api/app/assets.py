"""Scene visual assets: what each scene needs to show, and on what terms.

An asset row is a researched answer to "what does this scene show, where does it
come from, and what am I allowed to do with it". The rights status is never
inferred from a URL: `ready_to_use` and `attribution_required` require a real
source, `creator_must_record` / `creator_must_create` are the honest answer when
nothing usable exists, and `rights_unknown` is the default, not a licence.

Nothing here fabricates a link or a thumbnail. A preview is only ever shown when
a real URL was stored; an unavailable URL is recorded as unavailable, not hidden.
"""
from __future__ import annotations

import datetime
import urllib.error
import urllib.request

from fastapi import APIRouter, HTTPException, Request

from . import db, ideas as idea_store, production
from .users import audit, current_user

router = APIRouter()

KINDS = (
    "reference_image", "stock_footage", "public_domain", "creative_commons",
    "official_docs", "open_source_graphic", "sound_effect", "music",
    "screen_recording", "original_footage", "thumbnail",
)
RIGHTS = (
    "ready_to_use", "attribution_required", "reference_only",
    "creator_must_record", "creator_must_create", "rights_unknown",
)
# Statuses that mean "a real file exists that the creator may use". Everything
# else is either a reference or work the creator still has to do.
USABLE = ("ready_to_use", "attribution_required")

_COLUMNS = (
    "id, idea_id, scene_key, scene_label, kind, title, source_url, source_name, "
    "rights_status, attribution, availability, preview_url, purpose, action, "
    "verified_at, created_by, created_at, updated_at"
)

_EDITABLE = (
    "scene_key", "scene_label", "kind", "title", "source_url", "source_name",
    "rights_status", "attribution", "preview_url", "purpose", "action",
)


def _serialize(row) -> dict:
    return {
        "id": str(row[0]), "idea_id": str(row[1]), "scene_key": row[2],
        "scene_label": row[3], "kind": row[4], "title": row[5],
        "source_url": row[6], "source_name": row[7], "rights_status": row[8],
        "attribution": row[9], "availability": row[10], "preview_url": row[11],
        "purpose": row[12], "action": row[13],
        "verified_at": row[14].isoformat() if row[14] else None,
        "created_by": str(row[15]) if row[15] else None,
        "created_at": row[16].isoformat() if row[16] else None,
        "updated_at": row[17].isoformat() if row[17] else None,
    }


def scenes(idea: dict) -> list[dict]:
    """The scene list for the workspace, from the same plan the teleprompter uses.

    Reusing `production.recording_plan` means the asset workspace cannot invent
    a scene the recording plan does not have.
    """
    plan = production.recording_plan(idea)
    out = []
    for scene in plan.get("scenes") or []:
        out.append({
            "key": scene["key"], "index": scene["index"],
            "beat": scene["beat"], "purpose": scene.get("purpose"),
            "visual": scene.get("visual"), "broll": scene.get("broll"),
            "narration": scene.get("narration"),
            "duration_seconds": scene.get("duration_seconds"),
        })
    return out


def workspace(idea: dict) -> dict:
    """The whole asset workspace for one idea, grouped by scene."""
    idea_id = idea.get("id")
    rows = db.read(
        f"SELECT {_COLUMNS} FROM scene_assets WHERE idea_id = %s "
        "ORDER BY scene_key, created_at",
        (idea_id,),
    ) if idea_id else []
    assets = [_serialize(r) for r in rows]
    by_scene: dict[str, list[dict]] = {}
    for asset in assets:
        by_scene.setdefault(asset["scene_key"], []).append(asset)

    scene_rows = []
    for scene in scenes(idea):
        items = by_scene.get(scene["key"], [])
        scene_rows.append({**scene, "assets": items})
    # Assets whose scene key no longer matches a beat (an edited script) still
    # belong to the creator; keep them in an "Unlinked" group rather than hiding.
    linked = {s["key"] for s in scene_rows}
    unlinked = [a for a in assets if a["scene_key"] not in linked]

    counts = {"total": len(assets), "usable": 0, "attribution": 0,
              "creator_action": 0, "unknown": 0, "unavailable": 0}
    for a in assets:
        if a["rights_status"] in USABLE:
            counts["usable"] += 1
            if a["rights_status"] == "attribution_required":
                counts["attribution"] += 1
        elif a["rights_status"] in ("creator_must_record", "creator_must_create"):
            counts["creator_action"] += 1
        else:
            counts["unknown"] += 1
        if a["availability"] == "unavailable":
            counts["unavailable"] += 1
    return {
        "scenes": scene_rows,
        "unlinked": unlinked,
        "counts": counts,
        "suggestions": suggestions(idea, assets),
    }


def suggestions(idea: dict, assets: list[dict] | None = None) -> list[dict]:
    """Original-alternative instructions for scenes with nothing usable.

    Deterministic and honest: the instruction is the scene's own recorded
    requirement, not an invented link. Only scenes with no usable asset get a
    suggestion, so a scene that already has a licensed image is never told to
    reshoot it.
    """
    assets = assets if assets is not None else [
        _serialize(r) for r in db.read(
            f"SELECT {_COLUMNS} FROM scene_assets WHERE idea_id = %s",
            (idea.get("id"),),
        )
    ]
    covered = {a["scene_key"] for a in assets if a["rights_status"] in USABLE}
    out = []
    for scene in scenes(idea):
        if scene["key"] in covered:
            continue
        need = (scene.get("broll") or scene.get("visual") or "").strip()
        if not need:
            continue
        out.append({
            "scene_key": scene["key"],
            "scene_label": scene["beat"],
            "kind": "original_footage",
            "rights_status": "creator_must_record",
            "title": f"Record: {scene['beat']}",
            "purpose": scene.get("purpose") or need,
            "action": need,
            "source": "derived from the scene's own recording requirement",
        })
    return out


def _check_payload(payload: dict, *, partial: bool = False) -> dict:
    """Validate one asset payload. Returns the supported fields to write."""
    data = {k: v for k, v in (payload or {}).items() if k in _EDITABLE}
    if not partial and not str(data.get("title") or "").strip():
        raise HTTPException(422, "a title is required")
    kind = data.get("kind")
    if kind is not None and kind not in KINDS:
        raise HTTPException(422, f"unknown asset kind: {kind}")
    rights = data.get("rights_status")
    if rights is not None and rights not in RIGHTS:
        raise HTTPException(422, f"unknown rights status: {rights}")
    if not partial:
        kind = kind or "reference_image"
        rights = rights or "rights_unknown"
        data["kind"] = kind
        data["rights_status"] = rights
    if rights in USABLE and not str(data.get("source_url") or "").strip():
        raise HTTPException(422, "a usable asset needs a real source_url")
    if rights in ("creator_must_record", "creator_must_create") and not str(
        data.get("action") or ""
    ).strip():
        raise HTTPException(422, "an original alternative needs an action")
    if "source_url" in data and data["source_url"]:
        url = str(data["source_url"]).strip()
        if not url.startswith(("http://", "https://")):
            raise HTTPException(422, "source_url must be an http(s) URL")
        data["source_url"] = url
    if "preview_url" in data and data["preview_url"]:
        url = str(data["preview_url"]).strip()
        if not url.startswith(("http://", "https://")):
            raise HTTPException(422, "preview_url must be an http(s) URL")
        data["preview_url"] = url
    return data


def _owned(cur, user: dict, idea_id: str) -> None:
    cur.execute("SELECT 1 FROM video_ideas WHERE id = %s AND "
                "(owner_id = %s OR assignee_id = %s OR %s)",
                (idea_id, user["id"], user["id"], user.get("role") == "admin"))
    if cur.fetchone() is None:
        raise HTTPException(404, "idea not found")


@router.get("/me/ideas/{idea_id}/assets")
def list_assets(idea_id: str, request: Request):
    user, idea = idea_store.load_for_viewer(request, idea_id)
    return workspace(idea)


@router.post("/me/ideas/{idea_id}/assets")
def add_asset(idea_id: str, request: Request, payload: dict):
    user, idea = idea_store.load_for_viewer(request, idea_id)
    data = _check_payload(payload)
    if not str(data.get("scene_key") or "").strip():
        # Default to the first scene so a creator is never blocked by a key.
        scene_list = scenes(idea)
        if not scene_list:
            raise HTTPException(422, "this idea has no script scenes yet")
        data["scene_key"] = scene_list[0]["key"]
        data["scene_label"] = scene_list[0]["beat"]
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned(cur, user, idea_id)
            cur.execute(
                "INSERT INTO scene_assets (idea_id, scene_key, scene_label, kind, "
                "title, source_url, source_name, rights_status, attribution, "
                "preview_url, purpose, action, created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (
                    idea_id, data["scene_key"], data.get("scene_label"),
                    data["kind"], data["title"], data.get("source_url"),
                    data.get("source_name"), data["rights_status"],
                    data.get("attribution"), data.get("preview_url"),
                    data.get("purpose"), data.get("action"), user["id"],
                ),
            )
            asset_id = str(cur.fetchone()[0])
    audit(user["id"], "asset.add", "scene_asset", asset_id,
          {"kind": data["kind"], "rights": data["rights_status"]})
    return {"items": workspace(idea)}


@router.patch("/me/ideas/{idea_id}/assets/{asset_id}")
def update_asset(idea_id: str, asset_id: str, request: Request, payload: dict):
    user, idea = idea_store.load_for_viewer(request, idea_id)
    data = _check_payload(payload, partial=True)
    if not data:
        raise HTTPException(422, "no supported field supplied")
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned(cur, user, idea_id)
            cur.execute(
                "SELECT id FROM scene_assets WHERE id = %s AND idea_id = %s",
                (asset_id, idea_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "asset not found")
            assignments, params = [], []
            for key, value in data.items():
                assignments.append(f"{key} = %s")
                params.append(value)
            params.append(asset_id)
            cur.execute(
                f"UPDATE scene_assets SET {', '.join(assignments)}, "
                "updated_at = now() WHERE id = %s",
                params,
            )
    audit(user["id"], "asset.update", "scene_asset", asset_id,
          {"fields": sorted(data)})
    return {"items": workspace(idea)}


@router.delete("/me/ideas/{idea_id}/assets/{asset_id}")
def delete_asset(idea_id: str, asset_id: str, request: Request):
    user, idea = idea_store.load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned(cur, user, idea_id)
            cur.execute(
                "DELETE FROM scene_assets WHERE id = %s AND idea_id = %s RETURNING id",
                (asset_id, idea_id),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "asset not found")
    audit(user["id"], "asset.delete", "scene_asset", asset_id, {})
    return {"deleted": True, "items": workspace(idea)}


@router.post("/me/ideas/{idea_id}/assets/{asset_id}/verify")
def verify_asset(idea_id: str, asset_id: str, request: Request):
    """Check that a stored source URL actually resolves, and record the result.

    A reachable page is not evidence of rights; this only sets `availability`.
    A network failure is recorded honestly as unknown, never as available.
    """
    user, idea = idea_store.load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned(cur, user, idea_id)
            cur.execute(
                f"SELECT {_COLUMNS} FROM scene_assets WHERE id = %s AND idea_id = %s",
                (asset_id, idea_id),
            )
            row = cur.fetchone()
            if row is None:
                raise HTTPException(404, "asset not found")
            asset = _serialize(row)
    url = asset.get("source_url")
    if not url:
        raise HTTPException(422, "this asset has no source_url to verify")
    availability, note = _probe(url)
    checked = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE scene_assets SET availability = %s, verified_at = %s, "
                "updated_at = %s WHERE id = %s",
                (availability, checked, checked, asset_id),
            )
    audit(user["id"], "asset.verify", "scene_asset", asset_id,
          {"availability": availability, "url": url})
    return {"id": asset_id, "source_url": url, "availability": availability,
            "verified_at": checked, "note": note}


def _probe(url: str) -> tuple[str, str]:
    """A bounded HEAD, falling back to a range GET. Returns (availability, note)."""
    headers = {"User-Agent": "Clipdesk-asset-check/1.0", "Accept": "*/*"}
    try:
        req = urllib.request.Request(url, method="HEAD", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            if 200 <= resp.status < 400:
                return "available", f"HTTP {resp.status}"
            return "unavailable", f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        # 429 is rate limiting, not evidence the asset is gone; 405/503 on HEAD
        # are common, so a range GET is the honest second attempt for those.
        if exc.code == 429:
            return "unknown", "HTTP 429 (rate limited — not evidence of availability)"
        if exc.code in (403, 405, 503):
            try:
                req = urllib.request.Request(
                    url, method="GET", headers={**headers, "Range": "bytes=0-0"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    return "available", f"HTTP {resp.status} (GET fallback)"
            except Exception as exc2:  # noqa: BLE001 - reported, not raised
                return "unavailable", f"{type(exc2).__name__}: {exc2}"
        return "unavailable", f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - a network failure is data
        return "unknown", f"{type(exc).__name__}: {exc}"
