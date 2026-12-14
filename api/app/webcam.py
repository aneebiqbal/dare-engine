"""Webcam overlay contract and composition (Mission 018.6).

One reliable overlay, not a compositing architecture. The plan's ``webcam``
block references an authorized *recording* (never a path), a source window and
the timeline position it synchronises to. The same block drives the preview and
the export, and the overlay is composited after the cursor and before the styled
canvas.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db, media, storage
from .recordings import _owned_recording

router = APIRouter(tags=["webcam"])

SHAPES = ("circle", "rounded")


class WebcamError(ValueError):
    """A webcam block is not valid."""


def webcam_block(raw: dict | None) -> dict | None:
    if not isinstance(raw, dict) or not raw:
        return None
    if raw.get("version", 1) != 1:
        raise WebcamError("unsupported webcam version")
    recording_id = raw.get("recording_id")
    if recording_id is not None:
        if not isinstance(recording_id, str) or not recording_id.strip():
            raise WebcamError("webcam.recording_id must be a non-empty recording id")
        try:
            uuid.UUID(recording_id)
        except ValueError as exc:
            raise WebcamError("webcam.recording_id must be a recording id") from exc

    def number(key: str, default: float, lo: float, hi: float) -> float:
        try:
            value = float(raw.get(key, default))
        except (TypeError, ValueError) as exc:
            raise WebcamError(f"webcam.{key} must be a number") from exc
        if not lo <= value <= hi:
            raise WebcamError(f"webcam.{key} must be between {lo} and {hi}")
        return value

    source_start = number("source_start", 0.0, 0.0, 100000.0)
    source_end = number("source_end", 0.0, 0.0, 100000.0)
    if source_end <= source_start:
        raise WebcamError("webcam.source_end must be after source_start")
    shape = str(raw.get("shape") or "circle")
    if shape not in SHAPES:
        raise WebcamError(f"webcam.shape must be one of {', '.join(SHAPES)}")
    return {
        "version": 1,
        "recording_id": recording_id,
        "source_start": round(source_start, 3),
        "source_end": round(source_end, 3),
        "timeline_start": number("timeline_start", 0.0, 0.0, 100000.0),
        "offset": number("offset", 0.0, -1000.0, 1000.0),
        "x": number("x", 0.82, 0.0, 1.0),
        "y": number("y", 0.82, 0.0, 1.0),
        "size": number("size", 0.22, 0.05, 0.6),
        "shape": shape,
        "crop": number("crop", 1.0, 1.0, 3.0),
        "mirror": bool(raw.get("mirror", True)),
        "margin": number("margin", 0.04, 0.0, 0.2),
        "visible": bool(raw.get("visible", True)),
    }


def _probe(path: str) -> tuple[int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height", "-of", "json", path],
        check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s.get("codec_type") == "video")
    return int(video["width"]), int(video["height"])


def _mask(path: pathlib.Path, w: int, h: int, shape: str) -> pathlib.Path:
    from PIL import Image, ImageDraw

    supersample = 2
    img = Image.new("L", (w * supersample, h * supersample), 0)
    draw = ImageDraw.Draw(img)
    inset = 1
    if shape == "circle":
        draw.ellipse([inset, inset, img.width - inset, img.height - inset], fill=255)
    else:
        draw.rounded_rectangle([inset, inset, img.width - inset, img.height - inset],
                               radius=img.width * 0.12, fill=255)
    img = img.resize((w, h), Image.LANCZOS)
    img.save(path)
    return path


def compose(video: str, webcam_path: str, block: dict, content_w: int, content_h: int,
            duration: float, tmp_dir: pathlib.Path) -> str:
    """Overlay the webcam onto the content-sized video; returns the new path."""
    src_w, src_h = _probe(webcam_path)
    cam_w = max(8, int(round(content_w * float(block["size"]))))
    cam_h = max(8, int(round(cam_w * src_h / src_w)))
    margin = float(block["margin"]) * min(content_w, content_h)
    cx = min(max(float(block["x"]) * content_w, cam_w / 2 + margin),
             content_w - cam_w / 2 - margin)
    cy = min(max(float(block["y"]) * content_h, cam_h / 2 + margin),
             content_h - cam_h / 2 - margin)
    crop = float(block["crop"])
    vf = f"crop=iw/{crop:.4f}:ih/{crop:.4f}"
    if block.get("mirror"):
        vf += ",hflip"
    vf += f",scale={cam_w}:{cam_h},setsar=1"
    mask = _mask(tmp_dir / "webcam-mask.png", cam_w, cam_h, str(block["shape"]))
    timeline_start = float(block["timeline_start"])
    timeline_end = timeline_start + (float(block["source_end"]) - float(block["source_start"]))
    start = max(0.0, float(block["source_start"]) + float(block.get("offset") or 0.0))
    fg = (
        f"[1:v]{vf}[cam];"
        f"[2:v]scale={cam_w}:{cam_h},setsar=1[mask];"
        f"[cam][mask]alphamerge[cama];"
        f"[0:v][cama]overlay=x={cx - cam_w / 2:.2f}:y={cy - cam_h / 2:.2f}"
        f":enable='gte(t,{timeline_start:.3f})*lte(t,{timeline_end:.3f})'"
    )
    out = tmp_dir / "webcam.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
         "-ss", f"{start:.3f}", "-i", str(webcam_path),
         "-loop", "1", "-i", str(mask),
         "-filter_complex", fg, "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", "-t", f"{duration:.3f}",
         str(out)],
        check=True)
    return str(out)


@router.get("/execution/recordings/{recording_id}/webcam")
def recording_webcam_get(recording_id: str, request: Request):
    from .users import current_user

    user = current_user(request)
    _owned_recording(user, recording_id)
    return {"recording_id": recording_id, "available": True}
