"""Per-clip voice-over studio (Mission 017).

A voice-over belongs to one idea and one editing-plan item, so the render can
place it at that item's timeline offset. The creator records one short line at a
time in the browser (or imports an externally recorded file); nothing is
recorded in one take and nothing is synthesized here.

The original audio is stored untouched. Mixing happens at render time and is
non-destructive: the plan names the voice-over, the renderer ducks the source
audio under it.
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import tempfile
import uuid

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import db, storage
from .users import audit, current_user

router = APIRouter(tags=["voiceover"])

CHUNK_SIZE = 1024 * 1024
SUPPORTED = (".wav", ".m4a", ".mp3", ".webm", ".mp4", ".mov", ".ogg")


def _duration(path: str) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            check=True, capture_output=True, text=True, timeout=60,
        ).stdout.strip()
        return round(float(out), 3)
    except (subprocess.CalledProcessError, ValueError):
        return 0.0


def _owned_idea(request: Request, idea_id: str) -> dict:
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    return {"user": user, "idea": idea}


def _owned_voiceover(user: dict, voiceover_id: str) -> tuple:
    rows = db.read(
        "SELECT id, idea_id, user_id, item_index, text, source, audio_key, duration "
        "FROM idea_voiceovers WHERE id = %s", (voiceover_id,))
    if not rows:
        raise HTTPException(404, "voice-over not found")
    row = rows[0]
    if str(row[2]) != str(user["id"]):
        raise HTTPException(404, "voice-over not found")
    return row


def _json(row) -> dict:
    return {
        "id": str(row[0]), "idea_id": str(row[1]), "item_index": int(row[3]),
        "text": row[4], "source": row[5],
        "duration_seconds": float(row[7] or 0),
        "audio_url": f"/api/execution/voiceovers/{row[0]}/audio",
    }


@router.get("/execution/ideas/{idea_id}/voiceovers")
def list_voiceovers(idea_id: str, request: Request):
    held = _owned_idea(request, idea_id)
    rows = db.read(
        "SELECT id, idea_id, user_id, item_index, text, source, audio_key, duration "
        "FROM idea_voiceovers WHERE idea_id = %s ORDER BY item_index, created_at",
        (idea_id,))
    return {"idea_id": idea_id,
            "voiceovers": [_json(r) for r in rows if str(r[2]) == str(held["user"]["id"])]}


@router.post("/execution/ideas/{idea_id}/voiceovers")
async def create_voiceover(idea_id: str, request: Request,
                           file: UploadFile = File(...),
                           item_index: int = 0,
                           text: str = "",
                           source: str = "mic"):
    """Store one recorded or imported line against one plan item."""
    held = _owned_idea(request, idea_id)
    user = held["user"]
    suffix = pathlib.Path(file.filename or "voiceover.m4a").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(422, "unsupported audio format")
    if source not in ("mic", "import"):
        raise HTTPException(422, "source must be 'mic' or 'import'")
    with tempfile.TemporaryDirectory(prefix="voiceover-") as tmp:
        local = pathlib.Path(tmp) / f"voice{suffix}"
        with open(local, "wb") as out:
            while chunk := await file.read(CHUNK_SIZE):
                out.write(chunk)
        duration = _duration(str(local))
        if duration <= 0:
            raise HTTPException(422, "the file has no readable audio stream")
        voiceover_id = str(uuid.uuid4())
        key = f"voiceovers/{idea_id}/{voiceover_id}{suffix}"
        storage.put_file(key, str(local))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO idea_voiceovers "
                "(id, idea_id, user_id, item_index, text, source, audio_key, duration) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (voiceover_id, idea_id, user["id"], int(item_index),
                 str(text or "")[:400], source, key, duration),
            )
    audit(user["id"], "voiceover.record", "video_idea", idea_id,
          {"item_index": int(item_index), "source": source, "duration": duration})
    row = _owned_voiceover(user, voiceover_id)
    return {"voiceover": _json(row)}


@router.get("/execution/voiceovers/{voiceover_id}/audio")
def voiceover_audio(voiceover_id: str, request: Request):
    user = current_user(request)
    row = _owned_voiceover(user, voiceover_id)
    if not row[6]:
        raise HTTPException(404, "no audio stored")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="vo-play-")) / "voiceover.m4a"
    storage.get_file(row[6], str(tmp))
    return FileResponse(tmp, media_type="audio/mp4",
                        background=BackgroundTask(shutil.rmtree, tmp.parent))


@router.delete("/execution/voiceovers/{voiceover_id}")
def delete_voiceover(voiceover_id: str, request: Request):
    user = current_user(request)
    row = _owned_voiceover(user, voiceover_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM idea_voiceovers WHERE id = %s", (voiceover_id,))
    if row[6]:
        try:
            storage.delete_prefix(row[6])
        except Exception:  # noqa: BLE001 - the row is gone; a stray object is harmless
            pass
    audit(user["id"], "voiceover.delete", "video_idea", str(row[1]), {})
    return {"ok": True}
