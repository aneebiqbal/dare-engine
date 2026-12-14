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

from . import (camera, cursor, db, editing, graphics, media, storage, studio_core,
               styling, treatment, webcam)
from .config import settings
from .users import audit

router = APIRouter(tags=["draft"])

WIDTH, HEIGHT, FPS = 1080, 1920, 30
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
            "speed": 1.0,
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
        try:
            speed = float(raw.get("speed") or 1.0)
        except (TypeError, ValueError):
            raise HTTPException(422, f"item {i} has an invalid speed")
        if not 0.25 <= speed <= 4.0:
            raise HTTPException(422, f"item {i} speed must be between 0.25 and 4.0")
        items.append({
            "index": i,
            "scene": str(raw.get("scene") or f"Clip {i}")[:120],
            "source_start": round(start, 3),
            "source_end": round(end, 3),
            "timeline_start": round(sum(
                (float(x["source_end"]) - float(x["source_start"]))
                / (float(x.get("speed") or 1.0) or 1.0) for x in items), 3),
            "caption": str(raw.get("caption") or "")[:160],
            "narration": str(raw.get("narration") or "")[:400],
            "source_id": (str(raw.get("source_id")) if raw.get("source_id") else None),
            "voiceover_id": (str(raw.get("voiceover_id")) if raw.get("voiceover_id") else None),
            "speed": round(speed, 3),
            "clamped": bool(raw.get("clamped")),
        })
    for item in items:
        item["timeline_end"] = round(
            item["timeline_start"]
            + (item["source_end"] - item["source_start"])
            / (float(item.get("speed") or 1.0) or 1.0), 3)
    # The timeline length is the sum of each clip's *played* length, so a sped
    # clip shortens the draft instead of being ignored by the plan's own total.
    total = sum(float(i["timeline_end"]) - float(i["timeline_start"]) for i in items)
    if total > MAX_SECONDS:
        raise HTTPException(422, f"the draft is longer than {int(MAX_SECONDS)}s")
    # Optional intelligent-camera regions (Mission 018), clamped to the plan.
    # The camera *settings* (enabled/transition/easing) are part of the same
    # composition model as the regions, so an edited plan keeps them.
    camera_regions: list[dict] = []
    camera_block: dict = {}
    raw_camera = payload.get("camera")
    if isinstance(raw_camera, dict):
        if isinstance(raw_camera.get("regions"), list):
            camera_regions = camera.clamp_regions(raw_camera["regions"], MAX_SECONDS)
        for key in ("enabled", "transition", "easing"):
            if key in raw_camera:
                camera_block[key] = raw_camera[key]
    camera_block["regions"] = camera_regions
    style = payload.get("style") if isinstance(payload.get("style"), dict) else None
    if style:
        styling.canvas_size(str(style.get("aspect") or "9:16"))  # fail fast
    marks = payload.get("marks")
    try:
        cursor_block = cursor.cursor_block(payload.get("cursor"))
    except cursor.CursorError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        webcam_block = webcam.webcam_block(payload.get("webcam"))
    except webcam.WebcamError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        graphics_block = graphics.normalize_block(payload.get("graphics"), MAX_SECONDS)
    except graphics.GraphicsError as exc:
        raise HTTPException(422, str(exc)) from exc
    treatment_block = None
    if payload.get("treatment"):
        try:
            treatment_block = treatment.normalize_treatment(payload["treatment"], MAX_SECONDS)
        except treatment.TreatmentError as exc:
            raise HTTPException(422, str(exc)) from exc
    caption_style = None
    raw_caption_style = payload.get("caption_style")
    if isinstance(raw_caption_style, dict):
        mode = str(raw_caption_style.get("mode") or "sentence")
        if mode not in ("sentence", "word", "none"):
            raise HTTPException(422, "caption mode must be sentence, word or none")
        try:
            scale = float(raw_caption_style.get("scale", 1.0))
        except (TypeError, ValueError):
            raise HTTPException(422, "caption scale must be a number")
        if not 0.6 <= scale <= 1.6:
            raise HTTPException(422, "caption scale must be between 0.6 and 1.6")
        caption_style = {"version": 1, "mode": mode, "scale": round(scale, 3)}
    return {
        "idea_id": payload.get("idea_id"),
        "title": payload.get("title"),
        "language": payload.get("language") or "en",
        "source": payload.get("source"),
        "items": items,
        "camera": camera_block,
        "style": style,
        "cursor": cursor_block,
        "webcam": webcam_block,
        "graphics": graphics_block,
        "treatment": treatment_block,
        "caption_style": caption_style,
        "marks": marks if isinstance(marks, list) else [],
        "missing": payload.get("missing") if isinstance(payload.get("missing"), list) else [],
        "planned_duration_seconds": round(total, 3),
        "captions": any(i["caption"] for i in items),
        "basis": "creator-edited plan",
    }


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def preview_tracks(plan: dict, cursor_track: studio_core.CursorTrack,
                   rate: float = 60.0) -> dict:
    """Flat per-frame camera/cursor tracks for the preview player.

    The preview and the export read the same regions through the same
    evaluation code, so a frame cannot silently differ. ``cursor_track`` comes
    from the recorder's cursor sidecar (:func:`studio_core.track_from_dict`).
    """
    duration = float(plan.get("planned_duration_seconds") or 0)
    block = plan.get("camera") if isinstance(plan.get("camera"), dict) else {}
    regions = block.get("regions") or []
    segments = studio_core.regions_to_segments(regions)
    settings = studio_core.ZoomSettings(
        transition=float(block.get("transition") or 0.8),
        easing=str(block.get("easing") or studio_core.Easing.EASE_IN_OUT_CUBIC),
    )
    return studio_core.preview_tracks(segments, cursor_track, settings, duration, rate)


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


def _size(path: str) -> tuple[int, int]:
    out = _run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=p=0", path]).strip()
    w, h = out.split(",")[:2]
    return int(w), int(h)


def _atempo(speed: float) -> str:
    """Chain atempo filters (each stage is limited to 0.5..2.0)."""
    stages: list[float] = []
    remaining = float(speed)
    while remaining > 2.0:
        stages.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        stages.append(0.5)
        remaining /= 0.5
    stages.append(remaining)
    return ",".join(f"atempo={s:.4f}" for s in stages)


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


def _mix_voiceovers(video_path: str, cues: list[tuple[float, str, float]],
                    out_path: str) -> str:
    """Duck the source audio under each voice-over at its timeline offset.

    ``cues`` is a list of ``(start_seconds, wav_path, volume)``. A line longer
    than the video holds the last frame rather than being cut or sped up.
    """
    video_duration = _duration(video_path)
    voice_duration = max((start + _duration(wav) for start, wav, _ in cues), default=0.0)
    total = max(video_duration, voice_duration)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", video_path]
    labels: list[str] = []
    for i, (start, wav, volume) in enumerate(cues):
        cmd += ["-i", wav]
        delay = int(max(0.0, start) * 1000)
        labels.append(f"[{i + 1}:a]adelay={delay}|{delay},volume={volume:.3f}[v{i}]")
    bed = "".join(f"[v{i}]" for i in range(len(cues)))
    video_label = "0:v"
    filters: list[str] = []
    if total > video_duration + 0.01:
        filters.append(f"[0:v]tpad=stop_mode=clone:stop_duration={total - video_duration:.3f}[v]")
        video_label = "[v]"
    filters += labels + [
        f"{bed}amix=inputs={len(cues)}:normalize=0[voice]",
        # sidechaincompress consumes the sidechain stream and ends the graph at
        # the source's duration, so the voice must be split: one copy ducks, the
        # other is mixed in full length.
        "[voice]asplit=2[sc][vm]",
        "[0:a][sc]sidechaincompress=threshold=0.05:ratio=10:attack=20:release=250[duck]",
        # No `apad` here: padding the ducked stream to the total deadlocks
        # FFmpeg when the source audio is digital silence (anullsrc), which is
        # exactly what a silent recording gets. `amix:duration=longest` already
        # extends to the voice when the voice runs past the source.
        "[duck][vm]amix=inputs=2:duration=longest:normalize=0[aout]",
    ]
    cmd += ["-filter_complex", ";".join(filters),
            "-map", video_label, "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-t", f"{total:.3f}",
            out_path]
    _run(cmd)
    return out_path


def assemble(plan: dict, source_path, out_dir: str,
             voiceovers: list[tuple[float, str]] | None = None,
             cursor_telemetry: dict | None = None,
             webcam_path: str | None = None) -> dict:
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

    # Visual style (Mission 018): the recorded frame is composed onto a canvas
    # with an aspect ratio, background, padding and rounded corners. Without a
    # style the draft stays full-bleed 9:16, exactly as before.
    style = plan.get("style") if isinstance(plan.get("style"), dict) else None
    if style:
        aspect = str(style.get("aspect") or "9:16")
        padding = float(style.get("padding", 0.08))
        if aspect == "auto":
            sw, sh = _size(_resolve(items[0]))
            content_w, content_h = styling.content_size("auto", padding, sw, sh)
        else:
            content_w, content_h = styling.content_size(aspect, padding)
    else:
        # No style means the recording keeps its own aspect instead of being
        # cropped into a portrait canvas. The preview uses the same default, so
        # an unstyled plan cannot look different after export.
        sw, sh = _size(_resolve(items[0]))
        if sw > 0 and sh > 0:
            aspect, content_w, content_h = "auto", int(sw), int(sh)
        else:
            aspect, content_w, content_h = "9:16", WIDTH, HEIGHT
    normalize = (f"scale={content_w}:{content_h}:force_original_aspect_ratio=increase,"
                 f"crop={content_w}:{content_h},setsar=1,fps={FPS}")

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
            speed = float(item.get("speed") or 1.0) or 1.0
            length = (end - start) / speed
            vf = normalize if abs(speed - 1.0) < 1e-6 else f"{normalize},setpts=PTS/{speed:.4f}"
            af = None if abs(speed - 1.0) < 1e-6 else _atempo(speed)
            part = tmp / f"part{len(parts):03d}.mp4"
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", src]
            maps = ["-map", "0:v:0"]
            if source_audio:
                maps += ["-map", "0:a:0"]
            else:
                # A silent track keeps the concat and the player behaviour uniform.
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
                maps += ["-map", "1:a:0"]
            cmd += ["-t", f"{length:.3f}", "-vf", vf, "-pix_fmt", "yuv420p"]
            if af:
                cmd += ["-af", af]
            cmd += [*_VIDEO, *_AUDIO, *maps, str(part)]
            _run(cmd)
            parts.append(part)

        concat = tmp / "concat.txt"
        concat.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
        timeline = tmp / "timeline.mp4"
        _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
              "-i", str(concat), *_VIDEO, *_AUDIO, "-pix_fmt", "yuv420p",
              str(timeline)])

        # Intelligent camera (Mission 018): one composition model, shared with
        # the preview. No region means the timeline is left untouched.
        timeline_seconds = sum(float(i["source_end"]) - float(i["source_start"])
                               for i in items)
        regions = camera.clamp_regions(
            (plan.get("camera") or {}).get("regions") or [], timeline_seconds)
        camera_block = plan.get("camera") if isinstance(plan.get("camera"), dict) else {}
        transition = float(camera_block.get("transition") or 0.8)
        easing = str(camera_block.get("easing") or studio_core.Easing.EASE_IN_OUT_CUBIC)
        src_w, src_h = _size(_resolve(items[0]))
        if regions:
            mapped = camera.regions_for_content(regions, src_w, src_h,
                                                content_w, content_h)
            origin = camera.regions_for_content(
                [{"focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0}],
                src_w, src_h, content_w, content_h)[0]
            vf = camera.zoom_filtergraph(
                mapped, content_w, content_h, FPS, transition=transition,
                easing=easing, center=(origin["focus_x"], origin["focus_y"]))
            if vf:
                zoomed = tmp / "zoomed.mp4"
                _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(timeline),
                      "-vf", vf, "-map", "0:v:0", "-map", "0:a:0?",
                      "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                      "-pix_fmt", "yuv420p", "-r", str(FPS), *_AUDIO, str(zoomed)])
                timeline = zoomed

        # Cursor overlay (Mission 018.6): the same camera rectangle places the
        # pointer, rendered after the zoom and before the styled canvas.
        cursor_block = plan.get("cursor") if isinstance(plan.get("cursor"), dict) else None
        cursor_error = None
        if (cursor_block and cursor_telemetry and cursor_block.get("visible")
                and not cursor_block.get("baked_in") and src_w > 0 and src_h > 0):
            try:
                from . import cursor_overlay

                seq = cursor_overlay.render_overlay_sequence(
                    cursor_telemetry, cursor_block, regions, src_w, src_h,
                    content_w, content_h, FPS, transition, easing,
                    _duration(str(timeline)), tmp)
                if seq:
                    cursored = tmp / "cursored.mp4"
                    cursor_overlay.compose(str(timeline), seq, str(cursored), FPS)
                    timeline = cursored
            except Exception as exc:  # noqa: BLE001 - a cursor must not kill the export
                cursor_error = str(exc)[:300]

        # Webcam overlay (Mission 018.6): one synchronised overlay, composited
        # after the cursor and before the styled canvas.
        webcam_block = plan.get("webcam") if isinstance(plan.get("webcam"), dict) else None
        webcam_error = None
        if webcam_block and webcam_path and webcam_block.get("visible"):
            try:
                timeline = webcam.compose(str(timeline), str(webcam_path), webcam_block,
                                          content_w, content_h,
                                          _duration(str(timeline)), tmp)
            except Exception as exc:  # noqa: BLE001 - an overlay must not kill the export
                webcam_error = str(exc)[:300]

        if voiceovers:
            voiced = tmp / "voiced.mp4"
            _mix_voiceovers(str(timeline), voiceovers, str(voiced))
            timeline = voiced

        styled_size = [content_w, content_h]
        if style:
            styled = tmp / "styled.mp4"
            info = styling.apply_style(str(timeline), str(styled), style, str(tmp), FPS)
            styled_size = [info["width"], info["height"]]
            timeline = styled

        # Motion graphics (Mission 019): real overlays on the styled canvas,
        # under the captions. A graphics failure must not kill the export, so
        # the reason is recorded and the draft is still produced.
        graphics_block = plan.get("graphics") if isinstance(plan.get("graphics"), dict) else None
        graphics_error = None
        graphics_count = 0
        if graphics_block:
            try:
                vf = graphics.filtergraph(graphics_block, styled_size[0], styled_size[1],
                                          str(tmp), _duration(str(timeline)))
                if vf:
                    graphics_count = len(graphics.clamp_items(
                        graphics_block.get("items") or [], _duration(str(timeline))))
                    graphicsed = tmp / "graphics.mp4"
                    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(timeline),
                          "-vf", vf, "-map", "0:v:0", "-map", "0:a:0?",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-pix_fmt", "yuv420p", "-r", str(FPS), *_AUDIO, str(graphicsed)])
                    timeline = graphicsed
            except Exception as exc:  # noqa: BLE001 - overlays must not kill the export
                graphics_error = str(exc)[:300]

        captions = _srt(items)
        caption_style = plan.get("caption_style") if isinstance(plan.get("caption_style"), dict) else {}
        caption_mode = str(caption_style.get("mode") or "sentence")
        caption_scale = float(caption_style.get("scale") or 1.0)
        srt_path = out_dir / "captions.srt"
        srt_path.write_text(captions, encoding="utf-8")
        out_path = out_dir / "draft.mp4"
        if captions and caption_mode != "none":
            font_size = max(8, int(round(24 * caption_scale)))
            vf = (f"subtitles=filename={_escape_filter_path(srt_path)}"
                  f":force_style=FontSize={font_size}")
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
            "resolution": f"{styled_size[0]}x{styled_size[1]}",
            "fps": FPS,
            "clips": len(items),
            "camera_regions": len(regions),
            "cursor": bool(cursor_block and cursor_block.get("visible")
                           and not cursor_block.get("baked_in") and cursor_error is None),
            "cursor_error": cursor_error,
            "webcam": bool(webcam_block and webcam_block.get("visible")
                           and webcam_error is None),
            "webcam_error": webcam_error,
            "graphics": graphics_count,
            "graphics_error": graphics_error,
            "treatment": (plan.get("treatment") or {}).get("format")
                         if isinstance(plan.get("treatment"), dict) else None,
            "treatment_label": (plan.get("treatment") or {}).get("label")
                               if isinstance(plan.get("treatment"), dict) else None,
            "aspect": aspect,
            "captions": bool(captions) and caption_mode != "none",
            "caption_mode": caption_mode,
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
    base = _preview(idea)
    # A stored draft plan is authoritative: it carries the creator's camera
    # regions, style and edits. The derived preview is only the starting point.
    if row and isinstance(row.get("plan"), dict) and row["plan"]:
        base["plan"] = row["plan"]
    return {**base, "draft": _draft_json(row)}


def _record_plan_version(cur, idea_id: str, user_id: str, plan: dict,
                         source_draft_id: str | None, reason: str) -> None:
    cur.execute(
        "INSERT INTO draft_plan_versions (idea_id, user_id, plan, source_draft_id, reason) "
        "VALUES (%s, %s, %s, %s, %s)",
        (idea_id, user_id, json.dumps(plan), source_draft_id, reason))


def _store_plan(cur, idea_id: str, user_id: str, plan: dict) -> str:
    """Make ``plan`` the idea's current plan.

    The plan is the source of truth. An edit changes the plan, so the latest
    draft row must carry it; its previous render no longer matches and is
    cleared rather than left looking ready.
    """
    cur.execute("SELECT id FROM drafts WHERE idea_id = %s ORDER BY created_at DESC LIMIT 1",
                (idea_id,))
    row = cur.fetchone()
    if row:
        cur.execute(
            "UPDATE drafts SET plan=%s, state='pending', video_key=NULL, "
            "captions_key=NULL, duration_seconds=NULL, error=NULL, updated_at=now() "
            "WHERE id=%s",
            (json.dumps(plan), str(row[0])),
        )
        return str(row[0])
    draft_id = str(uuid.uuid4())
    cur.execute(
        "INSERT INTO drafts (id, idea_id, user_id, plan, state) VALUES (%s, %s, %s, %s, 'pending')",
        (draft_id, idea_id, user_id, json.dumps(plan)),
    )
    return draft_id


def _plan_history(cur, idea_id: str, limit: int = 12) -> list[dict]:
    cur.execute(
        "SELECT id, plan, reason, created_at FROM draft_plan_versions "
        "WHERE idea_id = %s ORDER BY created_at DESC LIMIT %s", (idea_id, limit))
    return [{"id": str(r[0]), "plan": r[1], "reason": r[2],
             "created_at": r[3].isoformat() if hasattr(r[3], "isoformat") else r[3]}
            for r in cur.fetchall()]


def _plan_voiceovers(user: dict, idea_id: str, plan: dict) -> list[tuple[float, str]]:
    """Resolve each item's voice-over: the plan's own id, or the one recorded
    against that item index. A voice-over is never invented or substituted."""
    rows = db.read(
        "SELECT id, item_index, preferred, offset_seconds, volume FROM idea_voiceovers "
        "WHERE idea_id = %s AND user_id = %s",
        (idea_id, user["id"]))
    by_index: dict[int, list[dict]] = {}
    for r in rows:
        by_index.setdefault(int(r[1]), []).append(
            {"id": str(r[0]), "preferred": bool(r[2]),
             "offset": float(r[3] or 0), "volume": float(r[4] or 1)})
    cues: list[tuple[float, str, float]] = []
    for item in plan.get("items") or []:
        index = int(item.get("index") or 0)
        takes = by_index.get(index, [])
        if item.get("voiceover_id"):
            takes = [t for t in takes if t["id"] == str(item["voiceover_id"])] or takes
        preferred = [t for t in takes if t["preferred"]]
        chosen = preferred or takes
        for take in chosen:
            cues.append((float(item["timeline_start"]) + take["offset"],
                         take["id"], take["volume"]))
    return cues


def _voice_wavs(user: dict, cues: list[tuple[float, str, float]],
                tmp: pathlib.Path) -> list[tuple[float, str, float]]:
    """Download each selected voice-over and convert it to a wav for mixing."""
    out: list[tuple[float, str, float]] = []
    for start, voiceover_id, volume in cues:
        rows = db.read(
            "SELECT user_id, audio_key FROM idea_voiceovers WHERE id = %s",
            (voiceover_id,))
        if not rows or str(rows[0][0]) != str(user["id"]) or not rows[0][1]:
            continue
        suffix = pathlib.Path(rows[0][1]).suffix
        src = tmp / f"vo-{voiceover_id}{suffix}"
        storage.get_file(rows[0][1], str(src))
        wav = tmp / f"vo-{voiceover_id}.wav"
        _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
              "-vn", "-ac", "1", "-ar", "44100", str(wav)])
        out.append((float(start), str(wav), float(volume)))
    return out


def _render(user: dict, idea: dict, idea_id: str, plan: dict,
            payload: dict, rec: tuple, draft_id: str,
            voiceovers: list[tuple[float, str]] | None = None) -> dict:
    """Render ``plan`` from the real recordings and store the draft."""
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
        cursor_telemetry = None
        cursor_block = plan.get("cursor") if isinstance(plan.get("cursor"), dict) else None
        if cursor_block and cursor_block.get("recording_id"):
            try:
                cursor_telemetry = cursor.fetch(user, str(cursor_block["recording_id"]))
            except HTTPException:
                cursor_telemetry = None
        webcam_path = None
        webcam_block = plan.get("webcam") if isinstance(plan.get("webcam"), dict) else None
        if webcam_block and webcam_block.get("recording_id"):
            rows = db.read(
                "SELECT user_id, storage_key FROM studio_recordings WHERE id = %s",
                (str(webcam_block["recording_id"]),))
            if rows and str(rows[0][0]) == str(user["id"]):
                webcam_path = tmp / "webcam.mp4"
                storage.get_file(rows[0][1], str(webcam_path))
        meta = assemble(plan, source_path, str(out_dir), voiceovers=_voice_wavs(
            user, voiceovers or [], tmp), cursor_telemetry=cursor_telemetry,
            webcam_path=webcam_path)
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
        return {"draft": {**_draft_json({"id": draft_id, "idea_id": idea_id,
                                          "user_id": user["id"], "plan": plan,
                                          "state": "failed", "video_key": None,
                                          "duration_seconds": None, "error": str(exc)[:800],
                                          "created_at": None}), "error": str(exc)[:800]}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    audit(user["id"], "draft.ready", "video_idea", idea_id,
          {"duration_seconds": meta["duration_seconds"], "clips": meta["clips"]})
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _draft_row(cur, idea_id)
    return {"draft": _draft_json(row), "metadata": meta}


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
            _record_plan_version(cur, idea_id, user["id"], plan, draft_id,
                                 "creator edit" if payload.get("plan") else "automatic")
    voiceovers = _plan_voiceovers(user, idea_id, plan)
    return _render(user, idea, idea_id, plan, payload, rec, draft_id, voiceovers)


@router.get("/execution/ideas/{idea_id}/draft/history")
def draft_history(idea_id: str, request: Request):
    """The plans that produced this idea's drafts, newest first."""
    from .ideas import load_for_viewer

    _user, idea = load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            history = _plan_history(cur, idea_id)
            row = _draft_row(cur, idea_id)
    return {"current": row["plan"] if row else None, "history": history}


@router.post("/execution/ideas/{idea_id}/draft/undo")
def draft_undo(idea_id: str, request: Request):
    """Restore the plan that was current before the most recent one.

    The plan is the source of truth, so undo re-renders the previous plan rather
    than editing a video. No plan is ever deleted: undoing again goes forward.
    """
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            history = _plan_history(cur, idea_id)
            if len(history) < 2:
                raise HTTPException(409, "there is no earlier plan to undo to")
            target = history[1]
            rec = _recording_for_idea(cur, idea)
            if not rec:
                raise HTTPException(409, "no recording is attached to this idea yet")
            if str(rec[1]) != str(user["id"]):
                raise HTTPException(404, "recording not found")
            plan = target["plan"]
            plan["idea_id"] = idea_id
            plan["title"] = idea.get("title")
            draft_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO drafts (id, idea_id, user_id, plan, state) "
                "VALUES (%s, %s, %s, %s, 'pending')",
                (draft_id, idea_id, user["id"], json.dumps(plan)),
            )
            _record_plan_version(cur, idea_id, user["id"], plan, draft_id, "undo")
    audit(user["id"], "draft.undo", "video_idea", idea_id,
          {"restored": target["id"]})
    voiceovers = _plan_voiceovers(user, idea_id, plan)
    return _render(user, idea, idea_id, plan, {}, rec, draft_id, voiceovers)


@router.post("/execution/ideas/{idea_id}/draft/redo")
def draft_redo(idea_id: str, request: Request):
    """Reapply the plan that the most recent undo put aside.

    Redo is only offered when the newest stored version is an undo and there is
    a plan ahead of it, so the creator can never redo into an unrelated edit.
    """
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            history = _plan_history(cur, idea_id)
            if not history or history[0].get("reason") != "undo":
                raise HTTPException(409, "there is nothing to redo")
            if len(history) < 2:
                raise HTTPException(409, "there is nothing to redo")
            target = history[1]
            rec = _recording_for_idea(cur, idea)
            if not rec:
                raise HTTPException(409, "no recording is attached to this idea yet")
            if str(rec[1]) != str(user["id"]):
                raise HTTPException(404, "recording not found")
            plan = target["plan"]
            plan["idea_id"] = idea_id
            plan["title"] = idea.get("title")
            draft_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO drafts (id, idea_id, user_id, plan, state) "
                "VALUES (%s, %s, %s, %s, 'pending')",
                (draft_id, idea_id, user["id"], json.dumps(plan)),
            )
            _record_plan_version(cur, idea_id, user["id"], plan, draft_id, "redo")
    audit(user["id"], "draft.redo", "video_idea", idea_id, {"restored": target["id"]})
    voiceovers = _plan_voiceovers(user, idea_id, plan)
    return _render(user, idea, idea_id, plan, {}, rec, draft_id, voiceovers)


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


# ---------------------------------------------------------------------------
# Camera + validated editing commands (Mission 018)
# ---------------------------------------------------------------------------

@router.post("/execution/ideas/{idea_id}/camera/suggest")
def camera_suggest(idea_id: str, request: Request, payload: dict | None = None):
    """Structured camera decisions from a cursor-telemetry sidecar."""
    from .ideas import load_for_viewer

    _user, _idea = load_for_viewer(request, idea_id)
    payload = payload or {}
    try:
        duration = float(payload.get("duration") or 0)
    except (TypeError, ValueError):
        raise HTTPException(422, "duration must be a number")
    config = payload.get("config") if isinstance(payload.get("config"), dict) else None
    regions = camera.suggest_regions(payload.get("telemetry") or {}, duration, config)
    return {"regions": regions}


@router.post("/execution/ideas/{idea_id}/camera/preview")
def camera_preview(idea_id: str, request: Request, payload: dict | None = None):
    """Flat per-frame camera/cursor tracks for the preview player."""
    from .ideas import load_for_viewer

    _user, _idea = load_for_viewer(request, idea_id)
    payload = payload or {}
    try:
        duration = float(payload.get("duration") or 0)
        rate = float(payload.get("rate") or 60.0)
    except (TypeError, ValueError):
        raise HTTPException(422, "duration and rate must be numbers")
    block = payload.get("camera") if isinstance(payload.get("camera"), dict) else {}
    regions = camera.clamp_regions(block.get("regions") or payload.get("regions") or [],
                                   duration)
    track = studio_core.track_from_dict(payload.get("cursor"))
    try:
        settings = studio_core.ZoomSettings(
            transition=float(block.get("transition") or 0.8),
            easing=str(block.get("easing") or studio_core.Easing.EASE_IN_OUT_CUBIC),
        )
    except (TypeError, ValueError):
        settings = studio_core.ZoomSettings()
    model = studio_core.preview_tracks(
        studio_core.regions_to_segments(regions), track, settings, duration, rate)
    return model


@router.get("/execution/treatments")
def treatment_library(request: Request):
    """The treatment formats and camera styles, with a plain-language summary."""
    from .users import current_user

    current_user(request)
    return {
        "formats": [
            {"id": fmt, **{k: v for k, v in treatment.FORMATS[fmt].items()
                           if k != "style"},
             "style": treatment.FORMATS[fmt]["style"],
             "summary": treatment.describe(treatment.normalize_treatment(fmt))}
            for fmt in treatment.FORMAT_ORDER
        ],
        "camera_styles": [
            {"id": name, "settings": treatment.CAMERA_STYLES[name]}
            for name in treatment.CAMERA_STYLES
        ],
    }


@router.post("/execution/ideas/{idea_id}/treatment/preview")
def treatment_preview(idea_id: str, request: Request, payload: dict | None = None):
    """Render a real representative sample of a treatment on this idea's footage.

    This is the visual-preset preview (Mission 020 §11): the actual recording,
    styled and overlaid, not a colour swatch. It renders on demand and is never
    stored as the draft.
    """
    from .ideas import load_for_viewer

    _user, idea = load_for_viewer(request, idea_id)
    payload = payload or {}
    try:
        block = treatment.normalize_treatment(
            payload.get("format") or payload.get("treatment"), 0)
    except treatment.TreatmentError as exc:
        raise HTTPException(422, str(exc)) from exc
    with db.session() as conn:
        with conn.cursor() as cur:
            rec = _recording_for_idea(cur, idea)
    if not rec:
        raise HTTPException(404, "this project has no recording to preview")
    source = storage.local_path(rec[3])
    if not source.is_file():
        raise HTTPException(404, "the recording file is not available")
    title = str((payload.get("title") if payload.get("title") is not None else idea.get("title")) or "")
    caption = str(payload.get("caption") or "")
    tmp = tempfile.mkdtemp(prefix="treatment-preview-")
    try:
        out = _treatment_sample(pathlib.Path(source), block, title, caption, tmp)
    except Exception as exc:  # noqa: BLE001 - a preview must never look like a draft
        shutil.rmtree(tmp, ignore_errors=True)
        raise HTTPException(500, f"the preview could not be rendered: {str(exc)[:200]}")
    return FileResponse(str(out), media_type="video/mp4",
                        background=BackgroundTask(shutil.rmtree, tmp, True))


def _treatment_sample(source: pathlib.Path, block: dict, title: str,
                      caption: str, out_dir: str) -> pathlib.Path:
    """A short real render: source segment → styled canvas → graphics → caption."""
    tmp = pathlib.Path(out_dir)
    tmp.mkdir(parents=True, exist_ok=True)
    src_dur = _duration(str(source))
    seg = max(1.0, min(3.0, src_dur))
    clip = tmp / "clip.mp4"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0", "-i", str(source),
          "-t", f"{seg:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
          "-pix_fmt", "yuv420p", "-r", str(FPS), *_AUDIO, str(clip)])
    styled = tmp / "styled.mp4"
    info = styling.apply_style(str(clip), str(styled), block["style"], str(tmp), FPS)
    timeline = styled
    graphics_block = treatment.preview_graphics(block, seg, title)
    if graphics_block:
        vf = graphics.filtergraph(graphics_block, info["width"], info["height"],
                                  str(tmp), seg)
        if vf:
            overlaid = tmp / "overlaid.mp4"
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(timeline),
                  "-vf", vf, "-map", "0:v:0", "-map", "0:a:0?",
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                  "-pix_fmt", "yuv420p", "-r", str(FPS), *_AUDIO, str(overlaid)])
            timeline = overlaid
    text = caption or title
    captions = block.get("captions") or {}
    if text and str(captions.get("mode") or "sentence") != "none":
        font_size = max(8, int(round(24 * float(captions.get("scale") or 1.0))))
        srt = tmp / "caption.srt"
        srt.write_text(f"1\n{_srt_time(0.2)} --> {_srt_time(seg)}\n{text}\n",
                       encoding="utf-8")
        captioned = tmp / "captioned.mp4"
        _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(timeline),
              "-vf", f"subtitles=filename={_escape_filter_path(str(srt))}"
                     f":force_style=FontSize={font_size}",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
              "-pix_fmt", "yuv420p", "-r", str(FPS), *_AUDIO,
              "-movflags", "+faststart", str(captioned)])
        timeline = captioned
    out = tmp / "preview.mp4"
    if timeline != out:
        shutil.move(str(timeline), str(out))
    return out


@router.post("/execution/ideas/{idea_id}/director")
def director_edit(idea_id: str, request: Request, payload: dict | None = None):
    """Turn a natural-language request into a validated, reversible edit.

    The request is parsed into commands; an ``auto_compose`` intent is expanded
    from the recording's real telemetry. Anything unsupported is returned as
    ``needs_review`` with a plain reason, never as a fake edit.
    """
    from . import ai_director as director
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    payload = payload or {}
    with db.session() as conn:
        with conn.cursor() as cur:
            rec = _recording_for_idea(cur, idea)
            source_duration = float(rec[4] or 0) if rec else 0.0
            row = _draft_row(cur, idea_id)
    base = row.get("plan") if row else None
    if not isinstance(base, dict) or not base:
        base = _preview(idea)["plan"]
    base = dict(base)
    base["idea_id"] = idea_id
    duration = float(payload.get("duration") or source_duration or 0)
    telemetry = payload.get("telemetry") or {}
    try:
        playhead = float(payload.get("playhead") or 0.0)
    except (TypeError, ValueError):
        playhead = 0.0
    result = director.parse_intent(str(payload.get("text") or ""), playhead)
    if payload.get("treatment"):
        # A treatment chosen directly (the visual preset picker) resolves the
        # same way as the spoken request, so both share one command path.
        try:
            block = director.treatment.normalize_treatment(payload["treatment"], duration)
        except director.treatment.TreatmentError as exc:
            raise HTTPException(422, str(exc))
        result = {"commands": [{"op": "_apply_treatment", "format": block["format"]}],
                  "needs_review": False,
                  "reason": f"apply the {block['label']} treatment"}
    commands, unresolved = director.expand_intent(
        result, telemetry, duration, payload.get("prefs"), plan=base, playhead=playhead)
    ctx = {"ownership_ok": True, "idea_id": idea_id,
           "revision": payload.get("expected_revision", base.get("revision") or 0),
           "source_duration": source_duration}
    if unresolved:
        return {"reason": "; ".join(unresolved), "needs_review": True,
                "plan": base, "applied": 0, "commands": []}
    response = {"reason": result.get("reason"), "needs_review": result.get("needs_review")}
    if commands and not result.get("needs_review"):
        try:
            plan = editing.apply_transaction(base, commands, ctx)
        except editing.EditingError as exc:
            raise HTTPException(422, str(exc))
        plan["idea_id"] = idea_id
        plan["title"] = idea.get("title")
        if payload.get("dry_run"):
            # Review only: the transaction is validated but nothing is stored.
            response.update({"plan": plan, "applied": 0, "commands": commands})
        else:
            if payload.get("record", True):
                with db.session() as conn:
                    with conn.cursor() as cur:
                        _record_plan_version(cur, idea_id, user["id"], plan, None, "director")
                        _store_plan(cur, idea_id, user["id"], plan)
            audit(user["id"], "draft.director", "video_idea", idea_id,
                  {"commands": len(commands), "revision": plan.get("revision")})
            response.update({"plan": plan, "applied": len(commands), "commands": commands})
    else:
        response.update({"plan": base, "applied": 0})
    return response


@router.post("/execution/ideas/{idea_id}/edit")
def draft_edit(idea_id: str, request: Request, payload: dict | None = None):
    """Apply a validated, reversible editing transaction to the plan.

    The plan is the source of truth: editing never mutates a rendered video. The
    client re-renders the returned plan through ``POST …/draft``.
    """
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    payload = payload or {}
    commands = payload.get("commands")
    if not isinstance(commands, list) or not commands:
        raise HTTPException(422, "a transaction needs at least one command")

    with db.session() as conn:
        with conn.cursor() as cur:
            rec = _recording_for_idea(cur, idea)
            source_duration = float(rec[4] or 0) if rec else 0.0
            row = _draft_row(cur, idea_id)
    base = row.get("plan") if row else None
    if not isinstance(base, dict) or not base:
        base = _preview(idea)["plan"]
    base = dict(base)
    base["idea_id"] = idea_id
    ctx = {
        "ownership_ok": True,
        "idea_id": idea_id,
        "revision": payload.get("expected_revision", base.get("revision") or 0),
        "source_duration": source_duration,
    }
    try:
        plan = editing.apply_transaction(base, commands, ctx)
    except editing.EditingError as exc:
        raise HTTPException(422, str(exc))
    plan["idea_id"] = idea_id
    plan["title"] = idea.get("title")
    if payload.get("record", True):
        with db.session() as conn:
            with conn.cursor() as cur:
                _record_plan_version(cur, idea_id, user["id"], plan, None, "ai edit")
                _store_plan(cur, idea_id, user["id"], plan)
    audit(user["id"], "draft.edit", "video_idea", idea_id,
          {"commands": len(commands), "revision": plan.get("revision")})
    return {"plan": plan, "applied": len(commands)}
