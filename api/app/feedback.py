"""Mission 024 — the creator feedback workspace.

A report is a fact about the product, not a preference. It is stored with the
project, the stage and the exact build, and it never changes the learning model
by itself. The creator can attach a screenshot they authorised.
"""
from __future__ import annotations

import pathlib
import tempfile
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import build_info, db, storage
from .users import current_user

router = APIRouter(tags=["feedback"])

# The eight reports the mission names, plus a free-form fallback.
CODES = {
    "boring": "This idea is boring.",
    "too_difficult": "This is too difficult.",
    "dont_know": "I do not know what to record.",
    "narration": "The narration feels unnatural.",
    "demo": "The demonstration is not interesting.",
    "edit": "The automatic edit is poor.",
    "confusing": "This page is confusing.",
    "broken": "Something is broken.",
    "other": "Something else.",
}

STAGES = (
    "today", "brain", "channels", "ideas", "research", "scripts", "workshop",
    "record", "studio", "moments", "director", "editor", "production",
    "export", "settings", "other",
)

MAX_SCREENSHOT = 8 * 1024 * 1024


@router.get("/feedback/codes")
def codes():
    return {"codes": [{"id": k, "label": v} for k, v in CODES.items()],
            "stages": list(STAGES)}


@router.post("/feedback")
async def create_feedback(
    request: Request,
    code: str = Form(...),
    stage: str = Form("other"),
    idea_id: str | None = Form(None),
    note: str | None = Form(None),
    screenshot: UploadFile | None = File(None),
):
    user = current_user(request)
    code = (code or "").strip().lower()
    if code not in CODES:
        raise HTTPException(422, f"unknown feedback code: {code}")
    stage = (stage or "other").strip().lower()
    if stage not in STAGES:
        stage = "other"
    idea_id = (idea_id or "").strip() or None
    if idea_id:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM video_ideas WHERE id = %s AND owner_id = %s",
                    (idea_id, user["id"]))
                if not cur.fetchone():
                    raise HTTPException(404, "idea not found")
    build = build_info.info()
    digest = build["source_digest"]
    version = build.get("build_label") or "0.1.0"
    screenshot_key = None
    screenshot_mime = None
    if screenshot is not None and screenshot.filename:
        mime = (screenshot.content_type or "image/png").lower()
        if not mime.startswith("image/"):
            raise HTTPException(422, "the screenshot must be an image")
        suffix = pathlib.Path(screenshot.filename).suffix or ".png"
        feedback_id = str(uuid.uuid4())
        screenshot_key = f"feedback/{user['id']}/{feedback_id}{suffix}"
        with tempfile.TemporaryDirectory(prefix="feedback-") as tmp:
            local = pathlib.Path(tmp) / f"screenshot{suffix}"
            size = 0
            with open(local, "wb") as out:
                while chunk := await screenshot.read(1 << 20):
                    size += len(chunk)
                    if size > MAX_SCREENSHOT:
                        raise HTTPException(413, "the screenshot is larger than 8 MB")
                    out.write(chunk)
            storage.put_file(screenshot_key, str(local))
        screenshot_mime = mime
    else:
        feedback_id = str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO creator_feedback "
                "(id, user_id, idea_id, stage, code, note, app_version, source_digest, "
                "screenshot_key, screenshot_mime) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at",
                (feedback_id, user["id"], idea_id, stage, code,
                 (note or "").strip()[:2000] or None, version, digest,
                 screenshot_key, screenshot_mime))
            row = cur.fetchone()
    return {"id": str(row[0]), "code": code, "stage": stage, "idea_id": idea_id,
            "app_version": version, "source_digest": digest,
            "screenshot": bool(screenshot_key), "created_at": row[1].isoformat()}


@router.get("/feedback")
def list_feedback(request: Request, idea_id: str | None = None):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            if idea_id:
                cur.execute(
                    "SELECT id, idea_id, stage, code, note, app_version, source_digest, "
                    "screenshot_key IS NOT NULL, created_at FROM creator_feedback "
                    "WHERE user_id = %s AND idea_id = %s ORDER BY created_at DESC LIMIT 50",
                    (user["id"], idea_id))
            else:
                cur.execute(
                    "SELECT id, idea_id, stage, code, note, app_version, source_digest, "
                    "screenshot_key IS NOT NULL, created_at FROM creator_feedback "
                    "WHERE user_id = %s ORDER BY created_at DESC LIMIT 50", (user["id"],))
            items = [{"id": str(r[0]), "idea_id": str(r[1]) if r[1] else None,
                      "stage": r[2], "code": r[3], "label": CODES.get(r[3], r[3]),
                      "note": r[4], "app_version": r[5], "source_digest": r[6],
                      "screenshot": bool(r[7]),
                      "screenshot_url": f"/feedback/{r[0]}/screenshot" if r[7] else None,
                      "created_at": r[8].isoformat()} for r in cur.fetchall()]
            cur.execute(
                "SELECT code, count(*) FROM creator_feedback WHERE user_id = %s "
                "GROUP BY code ORDER BY count(*) DESC", (user["id"],))
            counts = {r[0]: int(r[1]) for r in cur.fetchall()}
    return {"items": items, "counts": counts, "codes": CODES}


@router.get("/feedback/{feedback_id}/screenshot")
def feedback_screenshot(feedback_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT screenshot_key, screenshot_mime FROM creator_feedback "
                "WHERE id = %s AND user_id = %s", (feedback_id, user["id"]))
            row = cur.fetchone()
    if not row or not row[0]:
        raise HTTPException(404, "no screenshot")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="feedback-")) / "screenshot"
    storage.get_file(row[0], str(tmp))
    return FileResponse(tmp, media_type=row[1] or "image/png")