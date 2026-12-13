"""Automatic first draft: real footage + a persisted editing plan → one video.

Mission 015. Everything before this gets a creator to the desk with something
worth showing and a plan for shooting it. This module closes the last gap: it
assembles the *actual* recording into a real, playable first draft.

It is deterministic and honest.

* The plan is built from the stored recording plan's scene timings, or from an
  explicit plan the creator/editor has revised. Nothing is invented.
* If the idea has no recording, the plan says so and no render is attempted.
* A scene whose window falls outside the real recording is clamped and flagged;
  a scene with no media at all is listed under ``missing``.
* The plan is persisted with the draft, so a render is reproducible and a
  creator edit is a new plan, not a re-guess.

The render is a plain ffmpeg cut-and-concatenate of the source windows, normalised
to 9:16, with the narration burned as captions and an SRT sidecar. It does not
pretend to be a colour-graded finish; it is the editable first assembly the
mission asks for.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import tempfile
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import db, storage
from .config import settings
from .users import audit

router = APIRouter(tags=["draft"])

WIDTH, HEIGHT, FPS = 1080, 1920, 30
NORMALIZE = (
    f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
    f"crop={WIDTH}:{HEIGHT},setsar=1,fps={FPS}"
)
# A draft is a first assembly, not a broadcast master: one pass, fast preset.
_VIDEO = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
_AUDIO = ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"]

MAX_ITEMS = 24
MAX_SECONDS = 180.0


class DraftError(RuntimeError):
    """A draft cannot be produced from the media that exists."""


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

def _first_line(text: str) -> str:
    return str(text or "").strip().splitlines()[0].strip() if str(text or "").strip() else ""


def plan_from_idea(idea: dict, script: dict | None = None,
                   source: dict | None = None) -> dict:
    """Build an editing plan from the stored recording plan's scene timings.

    ``source`` is ``{recording_id, filename, duration_seconds}`` or None. The
    scene windows are *planned* timings; they are clamped to the real recording
    and any scene with no media is reported as missing rather than silently
    dropped.
    """
    from . import production

    script = script if script is not None else (
        idea.get("script") if isinstance(idea.get("script"), dict) else {})
    plan = production.recording_plan(idea)
    scenes = [s for s in (plan.get("scenes") or []) if isinstance(s, dict)]
    duration = float((source or {}).get("duration_seconds") or 0.0)

    items: list[dict] = []
    missing: list[dict] = []
    for scene in scenes:
        start = float(scene.get("start_seconds") or 0)
        end = start + float(scene.get("duration_seconds") or 0)
        narration = _first_line(scene.get("narration"))
        caption = narration or _first_line(scene.get("visual"))
        if duration and start >= duration:
            missing.append({"scene": scene.get("beat") or f"Scene {scene.get('index')}",
                            "reason": "the recording ends before this scene starts"})
            continue
        clamped = False
        if duration and end > duration:
            end = duration
            clamped = True
        if end - start < 0.4:
            missing.append({"scene": scene.get("beat") or f"Scene {scene.get('index')}",
                            "reason": "the recording leaves no usable footage for this scene"})
            continue
        items.append({
            "index": len(items) + 1,
            "scene": scene.get("beat") or f"Scene {scene.get('index')}",
            "source_start": round(start, 3),
            "source_end": round(end, 3),
            "timeline_start": round(sum(float(i["source_end"]) - float(i["source_start"])
                                        for i in items), 3),
            "caption": caption,
            "narration": narration,
            "clamped": clamped,
        })
    for item in items:
        item["timeline_end"] = round(
            item["timeline_start"] + (item["source_end"] - item["source_start"]), 3)

    if len(items) > MAX_ITEMS:
        items = items[:MAX_ITEMS]
    total = sum(i["source_end"] - i["source_start"] for i in items)
    if total > MAX_SECONDS:
        # Keep the opening and drop the tail rather than render an over-long draft.
        kept, acc = [], 0.0
        for item in items:
            span = item["source_end"] - item["source_start"]
            if acc + span > MAX_SECONDS:
                missing.append({"scene": item["scene"],
                                "reason": "left out to keep the first draft under 3 minutes"})
                continue
            kept.append(item)
            acc += span
        items = kept
        total = acc
        for n, item in enumerate(items, start=1):
            item["index"] = n

    return {
        "idea_id": idea.get("id"),
        "title": idea.get("title"),
        "language": plan.get("language") or "en",
        "source": source,
        "items": items,
        "missing": missing,
        "planned_duration_seconds": round(total, 3),
        "captions": any(i["caption"] for i in items),
        "basis": "planned scene timings" if scenes else "no script scenes",
    }


def plan_from_payload(payload: dict) -> dict:
    """Accept a creator/editor revision of the plan, validated.

    Only the fields the editor is allowed to change are read; the idea, title
    and source are re-attached by the caller so a client cannot relabel a draft.
    """
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(422, "a draft plan needs at least one item")
    if len(raw_items) > MAX_ITEMS:
        raise HTTPException(422, f"a first draft holds at most {MAX_ITEMS} clips")
    items: list[dict] = []
    for i, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            raise HTTPException(422, f"item {i} is not an object")
        try:
            start = float(raw.get("source_start"))
            end = float(raw.get("source_end"))
        except (TypeError, ValueError):
            raise HTTPException(422, f"item {i} needs numeric source_start and source_end")
        if start < 0 or end <= start:
            raise HTTPException(422, f"item {i} has an invalid source window")
        if end - start < 0.4:
            raise HTTPException(422, f"item {i} is shorter than 0.4s")
        items.append({
            "index": i,
            "scene": str(raw.get("scene") or f"Clip {i}")[:120],
            "source_start": round(start, 3),
            "source_end": round(end, 3),
            "timeline_start": round(sum(float(x["source_end"]) - float(x["source_start"])
                                        for x in items), 3),
            "caption": str(raw.get("caption") or "")[:160],
            "narration": str(raw.get("narration") or "")[:400],
            "source_id": (str(raw.get("source_id")) if raw.get("source_id") else None),
            "clamped": bool(raw.get("clamped")),
        })
    for item in items:
        item["timeline_end"] = round(
            item["timeline_start"] + (item["source_end"] - item["source_start"]), 3)
    total = sum(i["source_end"] - i["source_start"] for i in items)
    if total > MAX_SECONDS:
        raise HTTPException(422, f"the draft is longer than {int(MAX_SECONDS)}s")
    return {
        "idea_id": payload.get("idea_id"),
        "title": payload.get("title"),
        "language": payload.get("language") or "en",
        "source": payload.get("source"),
        "items": items,
        "missing": payload.get("missing") if isinstance(payload.get("missing"), list) else [],
        "planned_duration_seconds": round(total, 3),
        "captions": any(i["caption"] for i in items),
        "basis": "creator-edited plan",
    }


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise DraftError(f"{cmd[0]} failed: {proc.stderr[-1200:]}")
    return proc.stdout


def _duration(path: str) -> float:
    out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", path]).strip()
    return float(out)


def _has_audio(path: str) -> bool:
    out = _run(["ffprobe", "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=index", "-of", "csv=p=0", path]).strip()
    return bool(out)


def _srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _srt(items: list[dict]) -> str:
    """Captions at each item's timeline window, one per clip."""
    out: list[str] = []
    for item in items:
        text = str(item.get("caption") or "").strip()
        if not text:
            continue
        start = float(item["timeline_start"])
        end = min(float(item["timeline_end"]), start + 4.0)
        if end <= start:
            continue
        out += [str(len(out) // 4 + 1), f"{_srt_time(start)} --> {_srt_time(end)}",
                text.replace("\n", " "), ""]
    return "\n".join(out)


def _escape_filter_path(path: str) -> str:
    """Escape a path for an ffmpeg filter argument."""
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def assemble(plan: dict, source_path, out_dir: str) -> dict:
    """Render the plan into one playable 9:16 draft. Returns real metadata.

    ``source_path`` is either one path (every clip comes from it) or a mapping of
    ``source_id`` to path, so a plan can cut between separately recorded takes.
    Raises :class:`DraftError` with a plain message when the media cannot be
    assembled; the caller stores it as the draft's failure.
    """
    items = [i for i in (plan.get("items") or []) if isinstance(i, dict)]
    if not items:
        raise DraftError("the plan has no clips")

    def _resolve(item: dict) -> str:
        if isinstance(source_path, dict):
            key = str(item.get("source_id") or "")
            if key in source_path:
                return source_path[key]
            if len(source_path) == 1:
                return next(iter(source_path.values()))
            raise DraftError(f"clip {item.get('index')} has no usable source")
        return str(source_path)

    cache: dict[str, tuple[float, bool]] = {}

    def _facts(path: str) -> tuple[float, bool]:
        if path not in cache:
            if not pathlib.Path(path).is_file():
                raise DraftError("a source recording is missing on disk")
            cache[path] = (_duration(path), _has_audio(path))
        return cache[path]

    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="draft-") as tmp:
        tmp = pathlib.Path(tmp)
        parts: list[pathlib.Path] = []
        for item in items:
            src = _resolve(item)
            source_duration, source_audio = _facts(src)
            start = max(0.0, min(float(item["source_start"]), source_duration - 0.2))
            end = max(start + 0.4, min(float(item["source_end"]), source_duration))
            length = end - start
            part = tmp / f"part{len(parts):03d}.mp4"
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", src]
            maps = ["-map", "0:v:0"]
            if source_audio:
                maps += ["-map", "0:a:0"]
            else:
                # A silent track keeps the concat and the player behaviour uniform.
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
                maps += ["-map", "1:a:0"]
            cmd += ["-t", f"{length:.3f}", "-vf", NORMALIZE, "-pix_fmt", "yuv420p",
                    *_VIDEO, *_AUDIO, *maps, str(part)]
            _run(cmd)
            parts.append(part)

        concat = tmp / "concat.txt"
        concat.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
        timeline = tmp / "timeline.mp4"
        _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
              "-i", str(concat), *_VIDEO, *_AUDIO, "-pix_fmt", "yuv420p",
              str(timeline)])

        captions = _srt(items)
        srt_path = out_dir / "captions.srt"
        srt_path.write_text(captions, encoding="utf-8")
        out_path = out_dir / "draft.mp4"
        if captions:
            vf = f"subtitles=filename={_escape_filter_path(srt_path)}"
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(timeline),
                  "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                  "-pix_fmt", "yuv420p", "-r", str(FPS), *_AUDIO,
                  "-movflags", "+faststart", str(out_path)])
        else:
            shutil.move(str(timeline), str(out_path))

        duration = _duration(str(out_path))
        meta = {
            "idea_id": plan.get("idea_id"),
            "title": plan.get("title"),
            "duration_seconds": round(duration, 3),
            "resolution": f"{WIDTH}x{HEIGHT}",
            "fps": FPS,
            "clips": len(items),
            "captions": bool(captions),
            "caption_count": captions.count("-->"),
            "source": plan.get("source"),
            "basis": plan.get("basis"),
            "engine": "ffmpeg cut+concat (deterministic)",
        }
        (out_dir / "metadata.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        return meta


# ---------------------------------------------------------------------------
# Storage + routes
# ---------------------------------------------------------------------------

def _recording_for_idea(cur, idea: dict) -> tuple | None:
    """The idea's own recording, or the one attached to its project."""
    rid = idea.get("recording_id")
    if rid:
        cur.execute(
            "SELECT id, user_id, filename, storage_key, duration_seconds, width, height "
            "FROM studio_recordings WHERE id = %s", (rid,))
        row = cur.fetchone()
        if row:
            return row
    cur.execute(
        "SELECT recording_id FROM projects WHERE idea_id = %s ORDER BY created_at DESC LIMIT 1",
        (idea.get("id"),))
    row = cur.fetchone()
    if not row or not row[0]:
        return None
    cur.execute(
        "SELECT id, user_id, filename, storage_key, duration_seconds, width, height "
        "FROM studio_recordings WHERE id = %s", (row[0],))
    return cur.fetchone()


def _draft_row(cur, idea_id: str) -> dict | None:
    cur.execute(
        "SELECT id, idea_id, user_id, plan, state, video_key, captions_key, "
        "duration_seconds, error, created_at, updated_at FROM drafts "
        "WHERE idea_id = %s ORDER BY created_at DESC LIMIT 1", (idea_id,))
    row = cur.fetchone()
    if not row:
        return None
    cols = [d.name for d in cur.description]
    return dict(zip(cols, row))


def _draft_json(row: dict | None) -> dict | None:
    if not row:
        return None
    return {
        "id": str(row["id"]),
        "idea_id": str(row["idea_id"]),
        "state": row["state"],
        "video_key": row["video_key"],
        "duration_seconds": row["duration_seconds"],
        "error": row["error"],
        "plan": row["plan"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
    }


def _preview(idea: dict) -> dict:
    """The plan and the recording state, without rendering anything."""
    with db.session() as conn:
        with conn.cursor() as cur:
            rec = _recording_for_idea(cur, idea)
    source = None
    if rec:
        source = {"recording_id": str(rec[0]), "filename": rec[2],
                  "duration_seconds": float(rec[4] or 0)}
    plan = plan_from_idea(idea, source=source)
    return {"source": source, "plan": plan}


@router.get("/execution/ideas/{idea_id}/draft")
def draft_status(idea_id: str, request: Request):
    """The plan, the recording it would use, and the latest rendered draft."""
    from .ideas import load_for_viewer

    _user, idea = load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _draft_row(cur, idea_id)
    return {**_preview(idea), "draft": _draft_json(row)}


@router.post("/execution/ideas/{idea_id}/draft")
def draft_create(idea_id: str, request: Request, payload: dict | None = None):
    """Build the plan, render the draft from the real recording, persist both.

    Pass ``{"plan": {...}}`` to render a creator-edited plan; otherwise the plan
    is derived from the stored recording plan. A failed render is stored as
    ``state='failed'`` with a plain reason — never as a pretend video.
    """
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    payload = payload or {}
    with db.session() as conn:
        with conn.cursor() as cur:
            rec = _recording_for_idea(cur, idea)
            if not rec:
                raise HTTPException(409, "no recording is attached to this idea yet")
            if str(rec[1]) != str(user["id"]):
                raise HTTPException(404, "recording not found")
            source = {"recording_id": str(rec[0]), "filename": rec[2],
                      "duration_seconds": float(rec[4] or 0)}
            if source["duration_seconds"] <= 0:
                raise HTTPException(409, "the recording has no readable duration")

            plan = plan_from_payload(payload["plan"]) if payload.get("plan") else \
                plan_from_idea(idea, source=source)
            plan["idea_id"] = idea_id
            plan["title"] = idea.get("title")
            plan["source"] = source
            if not plan["items"]:
                raise HTTPException(409, "the recording leaves no usable footage for this plan")

            draft_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO drafts (id, idea_id, user_id, plan, state) "
                "VALUES (%s, %s, %s, %s, 'pending')",
                (draft_id, idea_id, user["id"], json.dumps(plan)),
            )
            row = _draft_row(cur, idea_id)

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="draft-render-"))
    try:
        out_dir = tmp / "out"
        # One source, or several separately recorded takes named by source_id.
        requested = [str(x) for x in (payload.get("sources") or []) if str(x).strip()]
        if requested:
            sources: dict[str, str] = {}
            for rid in requested:
                rows = db.read(
                    "SELECT user_id, storage_key FROM studio_recordings WHERE id = %s",
                    (rid,))
                if not rows or str(rows[0][0]) != str(user["id"]):
                    raise HTTPException(404, "recording not found")
                path = tmp / f"source-{rid}.mp4"
                storage.get_file(rows[0][1], str(path))
                sources[rid] = str(path)
            source_path: object = sources
        else:
            local = tmp / "source.mp4"
            storage.get_file(rec[3], str(local))
            source_path = str(local)
        meta = assemble(plan, source_path, str(out_dir))
        video_key = f"drafts/{idea_id}/{draft_id}.mp4"
        captions_key = f"drafts/{idea_id}/{draft_id}.srt"
        storage.put_file(video_key, str(out_dir / "draft.mp4"))
        storage.put_file(captions_key, str(out_dir / "captions.srt"))
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE drafts SET state='ready', video_key=%s, captions_key=%s, "
                    "duration_seconds=%s, error=NULL, updated_at=now() WHERE id=%s",
                    (video_key, captions_key, meta["duration_seconds"], draft_id),
                )
    except Exception as exc:  # noqa: BLE001 - the reason is stored and shown plainly
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE drafts SET state='failed', error=%s, updated_at=now() WHERE id=%s",
                    (str(exc)[:800], draft_id),
                )
        audit(user["id"], "draft.failed", "video_idea", idea_id, {"error": str(exc)[:200]})
        return {"draft": {**_draft_json(row or {}), "state": "failed", "error": str(exc)[:800]}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    audit(user["id"], "draft.ready", "video_idea", idea_id,
          {"duration_seconds": meta["duration_seconds"], "clips": meta["clips"]})
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _draft_row(cur, idea_id)
    return {"draft": _draft_json(row), "metadata": meta}


@router.get("/execution/ideas/{idea_id}/draft/download")
def draft_download(idea_id: str, request: Request):
    """The rendered draft, or a clear 409 — never a placeholder."""
    from .ideas import load_for_viewer

    user, _idea = load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _draft_row(cur, idea_id)
    if not row or row["state"] != "ready" or not row["video_key"]:
        raise HTTPException(409, "this idea has no rendered draft yet")
    if str(row["user_id"]) != str(user["id"]):
        raise HTTPException(404, "draft not found")
    if settings.storage_driver == "local":
        path = storage.local_path(row["video_key"])
        if not path.is_file():
            raise HTTPException(404, "the draft file is missing")
        return FileResponse(path, media_type="video/mp4", filename=f"{idea_id}-draft.mp4")
    tmp = pathlib.Path(tempfile.mkdtemp()) / "draft.mp4"
    storage.get_file(row["video_key"], str(tmp))
    return FileResponse(tmp, media_type="video/mp4", filename=f"{idea_id}-draft.mp4",
                        background=BackgroundTask(shutil.rmtree, tmp.parent))
