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

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import db, media, storage
from .config import settings
from .users import audit, current_user
from .worker_protocol import current_device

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


def _looks_fragmented(path: str) -> bool:
    """True when an MP4 carries movie fragments (moof) in its header region.

    Screen recorders and browsers commonly produce fragmented MP4/WebM. Chromium
    then reports a wrong duration and refuses to seek past the first fragment,
    which breaks the editor's timeline mapping. Normalized at the boundary.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(262144)
    except OSError:
        return False
    return b"moof" in head


def ensure_progressive(path: str) -> bool:
    """Rewrite a fragmented container as a seekable progressive MP4.

    Lossless stream copy first; a re-encode only if the muxer cannot copy. The
    caller re-probes afterwards because the duration can shift by a frame.
    """
    import shutil
    if not _looks_fragmented(path):
        return False
    tmp = f"{path}.progressive.mp4"
    copy = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-c", "copy",
         "-movflags", "+faststart", tmp],
        capture_output=True, text=True)
    if copy.returncode != 0 or not pathlib.Path(tmp).is_file():
        reencode = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", path,
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", tmp],
            capture_output=True, text=True)
        if reencode.returncode != 0 or not pathlib.Path(tmp).is_file():
            return False
    shutil.move(tmp, path)
    return True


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
        "height, transcript, moments, marks FROM studio_recordings WHERE id = %s",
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
        "marks": row[9] if isinstance(row[9], list) else [],
        "analyzed_at": None,
    }


# ---------------------------------------------------------------------------
# Honest analysis state (Mission 032.2)
# ---------------------------------------------------------------------------
# A missing provider is a connection state, not an active operation. The UI
# needs one answer per recording: is anything running, is it waiting on a
# resource, or is the next thing the creator's own edit? These labels are the
# contract; the worker's durable job is the mechanism.

ANALYSIS_STATES = (
    "analyzing", "waiting", "connect_intelligence", "complete",
    "complete_silent", "failed", "ready",
)


def _device_counts(user_id: str) -> tuple[int, int]:
    """(paired, online) device counts for one owner."""
    from .worker_protocol import ONLINE_WINDOW_SECONDS

    rows = db.read(
        "SELECT count(*), count(*) FILTER (WHERE last_seen_at > now() "
        "- make_interval(secs => %s)) FROM worker_devices "
        "WHERE user_id = %s AND status = 'paired'",
        (ONLINE_WINDOW_SECONDS, user_id),
    )
    return int(rows[0][0] or 0), int(rows[0][1] or 0)


def analysis_state(user: dict, recording_id: str, job: dict | None,
                   detail: dict) -> dict:
    """The recording's real processing state, with the one next action.

    Basic analysis (duration, dimensions, waveform, audio presence, scene
    changes) is deterministic and always available; the transcript and moment
    ranking need an available transcription model. The state never claims a
    result that does not exist, and never presents a queued job as active work.
    """
    from . import execution

    words = len(detail.get("transcript") or [])
    moments = len(detail.get("moments") or [])
    has_speech = words > 0
    has_moments = moments > 0
    base = {
        "recording_id": recording_id,
        # Editing never waits on intelligence: the plan is derived from the
        # real recording, so the creator can always trim, split and export.
        "manual_editing": True,
        "advanced": has_speech or has_moments,
    }

    def plural(count: int, noun: str) -> str:
        return f"{count} {noun}{'' if count == 1 else 's'}"

    def result_label() -> str:
        if has_speech:
            return "Analysis complete."
        if has_moments:
            return "Basic analysis complete."
        return "Basic analysis complete. No speech was found."

    def result_detail() -> str:
        if has_speech:
            return (f"{plural(words, 'spoken word')} and "
                    f"{plural(moments, 'moment')} were found.")
        if has_moments:
            return f"{plural(moments, 'moment')} were found; no speech was detected."
        return ("This recording has no detectable speech. Caption it manually or "
                "cut it as silent footage.")

    if job is None:
        if has_speech or has_moments:
            return {**base, "state": "complete",
                    "label": result_label(),
                    "detail": result_detail(),
                    "action": None}
        return {**base, "state": "ready",
                "label": "Ready to edit manually.",
                "detail": "No analysis has run yet. Import is complete; the editor can use this footage now.",
                "action": "Open the editor and cut the take, or run Understand for a transcript."}
    state = str(job.get("state") or "")
    if state == "done":
        if has_speech or has_moments:
            return {**base, "state": "complete",
                    "label": result_label(),
                    "detail": result_detail(),
                    "action": None}
        return {**base, "state": "complete_silent",
                "label": "Basic analysis complete. No speech was found.",
                "detail": "This recording has no detectable speech. Caption it manually or cut it as silent footage.",
                "action": "Open the editor and add captions."}
    if state == "running":
        return {**base, "state": "analyzing",
                "label": "Analyzing your footage.",
                "detail": f"On your computer · {job.get('stage') or 'working'}",
                "action": None}
    if state == "failed":
        return {**base, "state": "failed",
                "label": "Advanced analysis unavailable.",
                "detail": job.get("error") or "The analysis job failed.",
                "action": "Retry Understand, or edit manually now."}
    # queued: distinguish "a computer will pick this up" from "nothing can".
    if not execution.can_infer():
        return {**base, "state": "connect_intelligence",
                "label": "Connect intelligence to continue.",
                "detail": "No inference mode is configured, so transcription is queued but cannot run.",
                "action": "Pair a computer or configure a provider in Settings → Intelligence. Editing works without it."}
    if execution.mode() == execution.REMOTE_WORKER:
        paired, online = _device_counts(user["id"])
        if online == 0 and paired > 0:
            return {**base, "state": "waiting",
                    "label": "Waiting for available resources.",
                    "detail": "A computer is paired but offline. The queued job resumes by itself when it returns.",
                    "action": "Start the Clipdesk worker on that computer. Editing works without it."}
        if online == 0:
            return {**base, "state": "connect_intelligence",
                    "label": "Connect intelligence to continue.",
                    "detail": "Transcription is queued, but no computer is paired to run it.",
                    "action": "Pair this computer in Settings → Intelligence. Editing works without it."}
    return {**base, "state": "waiting",
            "label": "Waiting for available resources.",
            "detail": "Transcription is queued for an available computer.",
            "action": "Editing works now; the transcript lands when a computer picks it up."}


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
# Durable understanding: the API enqueues, the worker transcribes
# ---------------------------------------------------------------------------

def _transcription_job(recording_id: str, active_only: bool = True) -> dict | None:
    """The recording's transcription job: the active one, or the most recent."""
    state_filter = "AND state IN ('queued', 'running')" if active_only else ""
    rows = db.read(
        "SELECT id, state, stage, error FROM jobs "
        f"WHERE capability = 'TRANSCRIPTION' AND payload->>'recording_id' = %s "
        f"{state_filter} ORDER BY created_at DESC LIMIT 1",
        (recording_id,))
    if not rows:
        return None
    return {"job_id": str(rows[0][0]), "state": rows[0][1],
            "stage": rows[0][2], "error": rows[0][3]}


def _enqueue_transcription(user: dict, recording_id: str, storage_key: str,
                           regenerate: bool = False) -> dict:
    """Idempotent enqueue. A second call while a job is active returns it
    instead of queueing a duplicate; ``regenerate`` replaces it."""
    active = _transcription_job(recording_id)
    if active and not regenerate:
        return {**active, "duplicate": True}
    with db.session() as conn:
        with conn.cursor() as cur:
            if regenerate and active:
                cur.execute(
                    "DELETE FROM jobs WHERE capability = 'TRANSCRIPTION' "
                    "AND payload->>'recording_id' = %s AND state IN ('queued', 'running')",
                    (recording_id,))
            cur.execute(
                "INSERT INTO jobs (kind, capability, payload, user_id, state, "
                "available_at, idempotency_key) VALUES "
                "('TRANSCRIPTION', 'TRANSCRIPTION', %s, %s, 'queued', now(), %s) "
                "RETURNING id",
                (json.dumps({
                    "recording_id": recording_id,
                    "storage_key": storage_key,
                    "user_id": str(user["id"]),
                    "deployment_id": settings.resolved_deployment_id,
                    "top_n": 6,
                }), user["id"], f"transcribe:{recording_id}:{uuid.uuid4().hex}"),
            )
            job_id = str(cur.fetchone()[0])
    audit(user["id"], "execution.understand", "studio_recording", recording_id,
          {"job_id": job_id, "regenerate": regenerate})
    return {"job_id": job_id, "state": "queued", "stage": None,
            "error": None, "duplicate": False}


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
        if ensure_progressive(str(local)):
            suffix = ".mp4"
            specs = probe(str(local))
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


@router.get("/execution/recordings/{recording_id}/waveform")
def recording_waveform(recording_id: str, request: Request, buckets: int = 240):
    """Real peak waveform decoded from the recording's own audio."""
    from . import media_analysis
    from .users import current_user

    user = current_user(request)
    _owned_recording(user, recording_id)
    safe_buckets = max(40, min(600, int(buckets)))
    return {"recording_id": recording_id, "buckets": safe_buckets,
            "peaks": media_analysis.waveform(user["id"], recording_id, safe_buckets)}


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


@router.post("/execution/recordings/{recording_id}/marks")
def recording_marks(recording_id: str, request: Request, payload: dict | None = None):
    """Persist the markers the creator pressed during the take.

    A marker is a real timestamp in the real recording. The coach sends them
    when the take stops, so a retake never inherits the previous take's marks.
    """
    user = current_user(request)
    _owned_recording(user, recording_id)
    marks = []
    for raw in (payload or {}).get("marks") or []:
        try:
            at = max(0.0, float(raw.get("at")))
        except (TypeError, ValueError):
            continue
        kind = str(raw.get("kind") or "interesting")[:40]
        if kind not in ("interesting", "camera", "failed", "result"):
            continue
        marks.append({"at": round(at, 2), "kind": kind,
                      "note": str(raw.get("note") or "")[:200]})
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE studio_recordings SET marks = %s WHERE id = %s",
                        (json.dumps(marks), recording_id))
    return {"recording_id": recording_id, "marks": marks}


@router.get("/execution/recordings/{recording_id}/understand")
def recording_understand_state(recording_id: str, request: Request):
    """The recording's real processing state, so the UI can poll a durable job."""
    user = current_user(request)
    _owned_recording(user, recording_id)
    job = _transcription_job(recording_id, active_only=False)
    out = _recording_json(_owned_recording(user, recording_id))
    out["job"] = job
    out["grounded_lines"] = grounded_lines(out.get("transcript"))
    out["analysis"] = analysis_state(user, recording_id, job, out)
    return out


@router.post("/execution/recordings/{recording_id}/understand")
def recording_understand(recording_id: str, request: Request,
                         regenerate: bool = False):
    """Queue transcription on the durable worker and return immediately.

    The API never loads a model: it validates ownership, enqueues an idempotent
    job and hands back its id. The paired device claims it, transcribes the real
    media and writes the result; the UI polls the state route above.
    """
    user = current_user(request)
    row = _owned_recording(user, recording_id)
    return _enqueue_transcription(user, recording_id, row[3], regenerate)


@router.get("/worker/recordings/{recording_id}/file")
def worker_recording_file(recording_id: str, device: dict = Depends(current_device)):
    """Stream the owner's recording to their own paired device.

    Device-authenticated and owner-scoped: a device may fetch only the recordings
    of the user it belongs to, and only while a transcription job is running.
    """
    row = db.read(
        "SELECT user_id, storage_key FROM studio_recordings WHERE id = %s",
        (recording_id,))
    if not row or str(row[0][0]) != str(device["user_id"]):
        raise HTTPException(404, "recording not found")
    # Only while this recording actually has work on the device's queue: a paired
    # computer cannot browse its owner's recordings at any other time.
    active = db.read(
        "SELECT 1 FROM jobs WHERE capability = 'TRANSCRIPTION' "
        "AND payload->>'recording_id' = %s AND state IN ('queued', 'running') "
        "AND user_id = %s LIMIT 1",
        (recording_id, device["user_id"]))
    if not active:
        raise HTTPException(409, "this recording has no work on your device")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="worker-rec-")) / "recording.mp4"
    storage.get_file(row[0][1], str(tmp))
    return FileResponse(tmp, media_type="video/mp4",
                        background=BackgroundTask(shutil.rmtree, tmp.parent))
