"""Mission 023 — the moments workspace and alternative playable openings.

The detector already writes real candidate windows (``studio_candidates``) from
the real recording. What was missing was the creator-facing surface: a frame to
recognise, a decision to record, and a way to turn a window into an opening
without watching the whole take.

Every range here is a real source range. Nothing is invented, and a candidate
with no media is not shown as a moment.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from . import db, storage
from .config import settings
from .users import current_user

router = APIRouter(tags=["moments"])

DECISIONS = ("useful", "uninteresting", "surprising", "failed", "important")


def _owned(cur, recording_id: str, user: dict) -> tuple:
    cur.execute(
        "SELECT id, user_id, filename, storage_key, duration_seconds, width, height "
        "FROM studio_recordings WHERE id = %s", (recording_id,))
    row = cur.fetchone()
    if not row or str(row[1]) != str(user["id"]):
        raise HTTPException(404, "recording not found")
    return row


def _candidate(cur, candidate_id: str, user: dict) -> tuple:
    cur.execute(
        "SELECT c.id, c.recording_id, c.start_seconds, c.end_seconds, c.score, "
        "c.reasons, c.state, c.source, c.decision, c.note, r.user_id, r.storage_key "
        "FROM studio_candidates c JOIN studio_recordings r ON r.id = c.recording_id "
        "WHERE c.id = %s", (candidate_id,))
    row = cur.fetchone()
    if not row or str(row[10]) != str(user["id"]):
        raise HTTPException(404, "moment not found")
    return row


def _frame_path(recording_key: str, at: float, dest: pathlib.Path) -> None:
    """Extract a real frame at ``at`` seconds. Raises when the media is gone."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="moment-frame-"))
    try:
        if settings.storage_driver == "local":
            src = storage.local_path(recording_key)
        else:
            src = tmp / "recording.mp4"
            storage.get_file(recording_key, str(src))
        if not pathlib.Path(src).is_file():
            raise HTTPException(404, "the recording file is missing")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, at):.3f}",
             "-i", str(src), "-frames:v", "1", "-vf", "scale=640:-2", str(dest)],
            check=True, capture_output=True)
    finally:
        for child in tmp.iterdir():
            child.unlink(missing_ok=True)
        tmp.rmdir()


@router.get("/studio/recordings/{recording_id}/moments")
def moments(recording_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            rec = _owned(cur, recording_id, user)
            cur.execute(
                "SELECT id, start_seconds, end_seconds, score, reasons, state, source, "
                "decision, note, thumb_key FROM studio_candidates "
                "WHERE recording_id = %s ORDER BY score DESC", (recording_id,))
            items = [{
                "id": str(r[0]),
                "start": round(float(r[1]), 2),
                "end": round(float(r[2]), 2),
                "score": round(float(r[3] or 0), 3),
                "reasons": r[4] if isinstance(r[4], list) else json.loads(r[4] or "[]"),
                "state": r[5],
                "source": r[6] or "audio",
                "decision": r[7],
                "note": r[8],
                "frame_url": f"/studio/moments/{r[0]}/frame",
            } for r in cur.fetchall()]
            cur.execute(
                "SELECT transcript FROM studio_recordings WHERE id = %s", (recording_id,))
            transcript = cur.fetchone()[0] if cur.rowcount else None
    segments = (transcript or {}).get("segments") if isinstance(transcript, dict) else None
    return {
        "recording": {"id": str(rec[0]), "filename": rec[2],
                      "duration_seconds": float(rec[4] or 0),
                      "width": rec[5], "height": rec[6]},
        "moments": items,
        "transcript": segments or [],
        "decisions": list(DECISIONS),
    }


@router.get("/studio/moments/{candidate_id}/frame")
def moment_frame(candidate_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _candidate(cur, candidate_id, user)
    start = float(row[2])
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="moment-")) / "frame.jpg"
    _frame_path(row[11], start + 0.35, tmp)
    return FileResponse(tmp, media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})


@router.post("/studio/moments/{candidate_id}/decision")
def decide(candidate_id: str, request: Request, payload: dict | None = None):
    user = current_user(request)
    decision = str((payload or {}).get("decision") or "").strip().lower()
    if decision not in DECISIONS:
        raise HTTPException(422, f"decision must be one of {', '.join(DECISIONS)}")
    note = str((payload or {}).get("note") or "")[:500]
    with db.session() as conn:
        with conn.cursor() as cur:
            _candidate(cur, candidate_id, user)
            cur.execute(
                "UPDATE studio_candidates SET decision = %s, note = %s, decided_at = now() "
                "WHERE id = %s", (decision, note, candidate_id))
    return {"id": candidate_id, "decision": decision, "note": note}


def _openings(cur, idea_id: str, user: dict) -> list[dict]:
    cur.execute(
        "SELECT id, label, start_seconds, end_seconds, rationale, evidence, chosen, "
        "created_at, chosen_at FROM idea_openings WHERE idea_id = %s AND user_id = %s "
        "ORDER BY created_at DESC", (idea_id, user["id"]))
    return [{"id": str(r[0]), "label": r[1], "start": round(float(r[2]), 2),
             "end": round(float(r[3]), 2), "rationale": r[4], "evidence": r[5],
             "chosen": bool(r[6]), "created_at": r[7].isoformat(),
             "chosen_at": r[8].isoformat() if r[8] else None} for r in cur.fetchall()]


@router.get("/studio/ideas/{idea_id}/openings")
def list_openings(idea_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM video_ideas WHERE id = %s", (idea_id,))
            row = cur.fetchone()
            if not row or str(row[0]) != str(user["id"]):
                raise HTTPException(404, "idea not found")
            return {"items": _openings(cur, idea_id, user)}


@router.post("/studio/ideas/{idea_id}/openings")
def propose_openings(idea_id: str, request: Request):
    """Up to three openings, each a real window from the real recording.

    The rules are deliberate: the strongest scored window, the first surprising
    one, and the last important one. A window that does not exist is never
    proposed, and the original editing plan is untouched until the creator
    chooses.
    """
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM video_ideas WHERE id = %s", (idea_id,))
            row = cur.fetchone()
            if not row or str(row[0]) != str(user["id"]):
                raise HTTPException(404, "idea not found")
            cur.execute(
                "SELECT r.id, r.duration_seconds, c.id, c.start_seconds, c.end_seconds, "
                "c.score, c.reasons, c.decision FROM studio_candidates c "
                "JOIN studio_recordings r ON r.id = c.recording_id "
                "JOIN idea_recordings ir ON ir.recording_id = r.id "
                "WHERE ir.idea_id = %s ORDER BY c.score DESC", (idea_id,))
            rows = cur.fetchall()
            if not rows:
                raise HTTPException(409, "no detected moments yet: analyse the footage first")
            recording_id = str(rows[0][0])
            duration = float(rows[0][1] or 0)
            surprising = next((r for r in rows if r[7] == "surprising"), None)
            important = next((r for r in reversed(rows) if r[7] == "important"), None)
            picks: list[tuple[str, str, tuple]] = [(("The strongest moment"),
                                                    "highest detector score", rows[0])]
            if surprising is not None:
                picks.append(("The first strange interaction", "marked surprising", surprising))
            if important is not None:
                picks.append(("The result", "marked important", important))
            if len(picks) < 3 and len(rows) > 1:
                picks.append(("The first moment", "the earliest detected window", rows[-1]))
            cur.execute("DELETE FROM idea_openings WHERE idea_id = %s AND user_id = %s",
                        (idea_id, user["id"]))
            made = []
            seen = set()
            for label, why, source in picks[:3]:
                if str(source[2]) in seen:
                    continue
                seen.add(str(source[2]))
                start = max(0.0, float(source[3]))
                end = min(duration, max(start + 0.6, float(source[4])))
                cur.execute(
                    "INSERT INTO idea_openings "
                    "(id, idea_id, user_id, recording_id, label, start_seconds, end_seconds, "
                    "rationale, evidence) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                    (str(uuid.uuid4()), idea_id, user["id"], recording_id, label, start, end,
                     why, json.dumps({"candidate_id": str(source[2]), "score": float(source[5] or 0),
                                      "reasons": source[6]})))
                made.append(str(cur.fetchone()[0]))
            return {"items": _openings(cur, idea_id, user), "proposed": made}


@router.post("/studio/openings/{opening_id}/choose")
def choose_opening(opening_id: str, request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT o.id, o.idea_id FROM idea_openings o WHERE o.id = %s AND o.user_id = %s",
                (opening_id, user["id"]))
            row = cur.fetchone()
            if not row:
                raise HTTPException(404, "opening not found")
            cur.execute("UPDATE idea_openings SET chosen = false, chosen_at = NULL "
                        "WHERE idea_id = %s AND user_id = %s", (row[1], user["id"]))
            cur.execute("UPDATE idea_openings SET chosen = true, chosen_at = now() "
                        "WHERE id = %s", (opening_id,))
            return {"items": _openings(cur, str(row[1]), user)}