"""Real capture and grounded understanding (Mission 015, Priorities 2 and 3).

Two jobs:

* **Capture** — a recording captured in the browser or imported from disk is
  stored, attached to the idea, kept in history and made the current source, so
  retakes and interrupted sessions survive a refresh. It lands in the same
  ``studio_recordings`` store the draft pipeline already reads.
* **Understand** — the real media is transcribed with faster-whisper and scanned
  for moments with the existing ``clip.detect``; the transcript and the moments
  are stored on the recording. Narration is then derived **only** from the words
  actually spoken. Nothing is invented.

Generated code is never executed. The media is processed with ffmpeg/ffprobe and
the repository's own transcription and detection code.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import uuid

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from . import db, storage
from .users import audit, current_user

router = APIRouter(tags=["recordings"])

# The repository's own media intelligence lives in worker/clip. Import it the
# same way the worker does, so the API and the worker share one implementation.
_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_ROOT / "worker") not in sys.path:
    sys.path.insert(0, str(_ROOT / "worker"))

CHUNK_SIZE = 1024 * 1024


# ---------------------------------------------------------------------------
# Probe + store
# ---------------------------------------------------------------------------

def probe(path: str) -> dict:
    """Real container facts from ffprobe. Never guessed."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    data = json.loads(out)
    duration = float(data.get("format", {}).get("duration") or 0.0)
    width = height = 0
    has_audio = False
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
        if stream.get("codec_type") == "audio":
            has_audio = True
    return {"duration_seconds": round(duration, 3), "width": width,
            "height": height, "has_audio": has_audio}


def _insert_recording(user: dict, filename: str, key: str, specs: dict) -> str:
    recording_id = str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO studio_recordings "
                "(id, user_id, filename, storage_key, duration_seconds, width, height) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (recording_id, user["id"], filename, key,
                 specs["duration_seconds"], specs["width"], specs["height"]),
            )
    return recording_id


def _attach(cur, idea_id: str, user_id: str, recording_id: str, kind: str) -> None:
    cur.execute(
        "INSERT INTO idea_recordings (idea_id, recording_id, user_id, kind) "
        "VALUES (%s, %s, %s, %s)",
        (idea_id, recording_id, user_id, kind),
    )
    cur.execute(
        "UPDATE video_ideas SET recording_id = %s, updated_at = now() WHERE id = %s",
        (recording_id, idea_id),
    )


def _owned_recording(user: dict, recording_id: str) -> tuple:
    rows = db.read(
        "SELECT id, user_id, filename, storage_key, duration_seconds, width, "
        "height, transcript, moments FROM studio_recordings WHERE id = %s",
        (recording_id,))
    if not rows:
        raise HTTPException(404, "recording not found")
    row = rows[0]
    if str(row[1]) != str(user["id"]):
        raise HTTPException(404, "recording not found")
    return row


def _recording_json(row) -> dict:
    return {
        "id": str(row[0]), "filename": row[2], "duration_seconds": float(row[4] or 0),
        "width": int(row[5] or 0), "height": int(row[6] or 0),
        "transcript": row[7] if isinstance(row[7], list) else None,
        "moments": row[8] if isinstance(row[8], list) else None,
        "analyzed_at": None,
    }


# ---------------------------------------------------------------------------
# Grounded narration: only what was actually said
# ---------------------------------------------------------------------------

_STOP = {"", "um", "uh", "hmm"}


def grounded_lines(transcript: list[dict], limit: int = 6) -> list[str]:
    """Short spoken lines, in the speaker's own words.

    The transcript is grouped into utterances on pauses and punctuation, then
    each utterance is trimmed with the same deterministic simplifier the coach
    uses. No word is added, so a line can never claim something that was not said.
    """
    from .creator_execution import simpler_line

    words = []
    for w in transcript or []:
        text = str(w.get("text") or "").strip()
        if text:
            words.append((float(w.get("start") or 0), text))
    if not words:
        return []
    utterances: list[list[str]] = []
    current: list[str] = []
    last_end = None
    for start, text in words:
        if last_end is not None and (start - last_end) > 0.7 and current:
            utterances.append(current)
            current = []
        current.append(text)
        last_end = start + 0.15
        if text.rstrip().endswith((".", "!", "?")) and current:
            utterances.append(current)
            current = []
            last_end = None
    if current:
        utterances.append(current)

    lines = []
    for utterance in utterances:
        line = simpler_line(" ".join(utterance))
        line = line.strip().strip('"')
        if len(line.split()) >= 3 and line.lower() not in _STOP:
            lines.append(line)
        if len(lines) >= limit:
            break
    return lines


# ---------------------------------------------------------------------------
# Understanding
# ---------------------------------------------------------------------------

def _run_understanding(path: str) -> dict:
    """Transcribe and detect moments with the repository's own code."""
    from clip.detect import detect_moments
    from clip.transcribe import transcribe

    words = transcribe(path)
    transcript = [{"start": round(w.start, 3), "end": round(w.end, 3),
                   "text": w.text} for w in words]
    candidates, _path = detect_moments(path, top_n=6)
    moments = [c.as_dict() for c in candidates]
    return {"transcript": transcript, "moments": moments}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _owned_idea(request: Request, idea_id: str) -> dict:
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    return {"user": user, "idea": idea}


@router.get("/execution/ideas/{idea_id}/recordings")
def idea_recordings(idea_id: str, request: Request):
    """The recordings captured or imported for this idea, newest first."""
    held = _owned_idea(request, idea_id)
    rows = db.read(
        "SELECT r.id, r.filename, r.duration_seconds, r.width, r.height, "
        "r.transcript, r.moments, ir.kind, ir.created_at "
        "FROM idea_recordings ir JOIN studio_recordings r ON r.id = ir.recording_id "
        "WHERE ir.idea_id = %s ORDER BY ir.created_at DESC LIMIT 20",
        (idea_id,))
    items = []
    for row in rows:
        items.append({
            "id": str(row[0]), "filename": row[1], "duration_seconds": float(row[2] or 0),
            "width": int(row[3] or 0), "height": int(row[4] or 0),
            "analyzed": bool(row[5] or row[6]), "kind": row[7],
            "created_at": row[8].isoformat() if hasattr(row[8], "isoformat") else row[8],
        })
    current = held["idea"].get("recording_id")
    return {"idea_id": idea_id, "current_id": str(current) if current else None,
            "recordings": items}


@router.post("/execution/ideas/{idea_id}/recordings")
async def idea_recordings_upload(idea_id: str, request: Request,
                                 file: UploadFile = File(...),
                                 kind: str = "capture"):
    """Store a captured or imported recording and make it the idea's source."""
    held = _owned_idea(request, idea_id)
    user, idea = held["user"], held["idea"]
    suffix = pathlib.Path(file.filename or "recording.mp4").suffix or ".mp4"
    if suffix.lower() not in (".mp4", ".webm", ".mov", ".m4a", ".wav", ".mkv"):
        raise HTTPException(422, "unsupported recording format")
    with tempfile.TemporaryDirectory(prefix="capture-") as tmp:
        local = pathlib.Path(tmp) / f"recording{suffix}"
        with open(local, "wb") as out:
            while chunk := await file.read(CHUNK_SIZE):
                out.write(chunk)
        specs = probe(str(local))
        if specs["duration_seconds"] <= 0:
            raise HTTPException(422, "the file has no readable media stream")
        key = f"recordings/{user['id']}/idea-{idea_id}-{uuid.uuid4().hex}{suffix}"
        storage.put_file(key, str(local))
    recording_id = _insert_recording(user, file.filename or "recording", key, specs)
    with db.session() as conn:
        with conn.cursor() as cur:
            _attach(cur, idea_id, user["id"], recording_id,
                    "import" if kind == "import" else "capture")
    audit(user["id"], "execution.recording", "video_idea", idea_id,
          {"recording_id": recording_id, "kind": kind})
    return {"id": recording_id, "filename": file.filename, **specs,
            "current": True}


@router.get("/execution/recordings/{recording_id}/file")
def recording_file(recording_id: str, request: Request):
    """Stream the creator's own recording. Same-origin for the coach's player."""
    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    user = current_user(request)
    row = _owned_recording(user, recording_id)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="play-")) / "recording.mp4"
    storage.get_file(row[3], str(tmp))
    return FileResponse(tmp, media_type="video/mp4",
                        background=BackgroundTask(shutil.rmtree, tmp.parent))


@router.get("/execution/recordings/{recording_id}")
def recording_detail(recording_id: str, request: Request):
    user = current_user(request)
    row = _owned_recording(user, recording_id)
    out = _recording_json(row)
    out["grounded_lines"] = grounded_lines(out.get("transcript"))
    return out


@router.post("/execution/recordings/{recording_id}/understand")
def recording_understand(recording_id: str, request: Request):
    """Transcribe the real media and detect real moments. Never invented."""
    user = current_user(request)
    row = _owned_recording(user, recording_id)
    key = row[3]
    with tempfile.TemporaryDirectory(prefix="understand-") as tmp:
        local = pathlib.Path(tmp) / "source.mp4"
        storage.get_file(key, str(local))
        result = _run_understanding(str(local))
    db.write_one(
        "UPDATE studio_recordings SET transcript = %s, moments = %s WHERE id = %s",
        (json.dumps(result["transcript"]), json.dumps(result["moments"]), recording_id))
    audit(user["id"], "execution.understand", "studio_recording", recording_id,
          {"words": len(result["transcript"]), "moments": len(result["moments"])})
    out = _recording_json(_owned_recording(user, recording_id))
    out["grounded_lines"] = grounded_lines(out.get("transcript"))
    return out
