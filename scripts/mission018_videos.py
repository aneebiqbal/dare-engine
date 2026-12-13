#!/usr/bin/env python3
"""Render the three Mission 018.6 certification videos.

All footage is Clipdesk's own engineering/synthetic media (the repository's
keyboard demonstration and the labelled calibration and webcam fixtures). No
third-party watermarked material is used, and every output is labelled as an
engineering render.

    PYTHONPATH=api:shared .venv/bin/python scripts/mission018_videos.py

Writes three MP4s under docs/mission-018/evidence/018.6/ and prints metadata.
"""
from __future__ import annotations

import json
import math
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import draft  # noqa: E402

FIX = ROOT / "fixtures" / "original"
OUT = ROOT / "docs" / "mission-018" / "evidence" / "018.6"


def cursor_telemetry(duration: float, phase: float = 0.0) -> dict:
    samples = []
    steps = max(30, int(duration * 20))
    for i in range(steps + 1):
        t = duration * i / steps
        samples.append({
            "t": round(t, 4),
            "x": round(0.5 + 0.30 * math.sin(2 * math.pi * t / duration + phase), 5),
            "y": round(0.5 + 0.24 * math.sin(4 * math.pi * t / duration + phase + 0.7), 5),
            "v": True,
        })
    clicks = [
        {"t": round(duration * 0.25, 3),
         "x": samples[int(steps * 0.25)]["x"], "y": samples[int(steps * 0.25)]["y"],
         "button": "left"},
        {"t": round(duration * 0.8, 3),
         "x": samples[int(steps * 0.8)]["x"], "y": samples[int(steps * 0.8)]["y"],
         "button": "left"},
    ]
    return {"source_width": 1280, "source_height": 720, "samples": samples, "clicks": clicks}


def plan(source: dict, duration: float, *, aspect: str, padding: float,
         regions: list[dict], cursor: dict | None, webcam: dict | None,
         captions: list[tuple[float, float, str]]) -> dict:
    items = []
    cursor_t = 0.0
    for i, (start, end, text) in enumerate(captions, start=1):
        items.append({
            "index": i, "scene": f"Beat {i}", "source_start": start, "source_end": end,
            "timeline_start": cursor_t,
            "timeline_end": cursor_t + (end - start), "caption": text,
            "narration": "", "speed": 1.0, "clamped": False,
        })
        cursor_t += end - start
    return {
        "idea_id": "cert-video", "title": "Certification video", "language": "en",
        "source": source,
        "items": items,
        "camera": {"enabled": bool(regions), "transition": 1.4, "easing": "smoother",
                   "regions": regions},
        "style": {"aspect": aspect, "padding": padding, "cornerRadius": 16,
                  "background": {"kind": "solid", "color": "#101418"}},
        "cursor": cursor, "webcam": webcam, "marks": [], "missing": [],
        "planned_duration_seconds": duration,
        "captions": bool(captions), "basis": "certification render",
    }


def narration(text: str, destination: pathlib.Path) -> str:
    """Locally spoken narration (original, not the owner's voice)."""
    aiff = destination.with_suffix(".aiff")
    subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), text], check=True)
    wav = destination.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ac", "1", "-ar", "44100", str(wav)], check=True)
    return str(wav)


def render(name: str, plan_: dict, source_path: str, *, webcam_path: str | None,
           cursor: dict | None, narration_wav: str | None = None) -> dict:
    out = OUT / (name + ".dir")
    out.mkdir(parents=True, exist_ok=True)
    cues = [(0.0, narration_wav, 1.0)] if narration_wav else None
    meta = draft.assemble(plan_, source_path, str(out), voiceovers=cues,
                          cursor_telemetry=cursor, webcam_path=webcam_path)
    final = OUT / name
    produced = out / "draft.mp4"
    if produced.exists():
        produced.replace(final)
    print(json.dumps({"video": name, "meta": meta}))
    return meta


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    keyboard = str(FIX / "keyboard-demo.mp4")
    calibration = str(FIX / "calibration.mp4")
    webcam = str(FIX / "webcam-synthetic.mp4")

    # A — the keyboard invention, 16:9, one real zoom and a rendered cursor.
    a = plan(
        {"recording_id": "keyboard"}, 10.7, aspect="16:9", padding=0.06,
        regions=[{"id": "z", "start": 1.2, "end": 6.5, "focus_x": 0.5, "focus_y": 0.52,
                  "zoom": 1.8, "entry": "smooth-step-in", "exit": "smooth-step-out",
                  "reason": "certification", "confidence": 1.0, "evidence": {}}],
        cursor={"version": 1, "recording_id": None, "visible": True, "size": 1.1,
                "smoothing": 0.25, "click_emphasis": True, "click_ripple": True,
                "ripple_ms": 450, "spotlight": False, "style": "standard",
                "baked_in": False},
        webcam=None,
        captions=[(0.0, 3.0, "I made a keyboard that attacks you while you type."),
                  (3.0, 6.5, "Every letter is loaded with a little too much spring."),
                  (6.5, 10.7, "Press throw and the sentence destroys itself.")],
    )
    render("video-a-keyboard.mp4", a, keyboard, webcam_path=None,
           cursor=cursor_telemetry(10.7))

    # B — a feature walkthrough, 16:9, cursor + synchronised webcam.
    b = plan(
        {"recording_id": "calibration"}, 6.0, aspect="16:9", padding=0.08,
        regions=[{"id": "z", "start": 0.6, "end": 4.2, "focus_x": 0.38, "focus_y": 0.42,
                  "zoom": 2.0, "entry": "smooth-step-in", "exit": "smooth-step-out",
                  "reason": "certification", "confidence": 1.0, "evidence": {}}],
        cursor={"version": 1, "recording_id": None, "visible": True, "size": 1.0,
                "smoothing": 0.3, "click_emphasis": True, "click_ripple": True,
                "ripple_ms": 450, "spotlight": False, "style": "standard",
                "baked_in": False},
        webcam={"version": 1, "recording_id": "synthetic-webcam",
                "source_start": 0.0, "source_end": 6.0, "timeline_start": 0.0,
                "offset": 0.0, "x": 0.82, "y": 0.78, "size": 0.24,
                "shape": "circle", "crop": 1.0, "mirror": False, "margin": 0.04,
                "visible": True},
        captions=[(0.0, 2.0, "The camera follows the recorded pointer."),
                  (2.0, 4.0, "Clicks get a real emphasis and ripple."),
                  (4.0, 6.0, "The webcam stays synchronised to the timeline.")],
    )
    vo_dir = OUT / "narration"
    vo_dir.mkdir(parents=True, exist_ok=True)
    vo_b = narration(
        "The camera follows the recorded pointer. Clicks get a real emphasis "
        "and ripple. The webcam stays synchronised to the timeline.",
        vo_dir / "b")
    render("video-b-walkthrough.mp4", b, calibration, webcam_path=webcam,
           cursor=cursor_telemetry(6.0, phase=0.4), narration_wav=vo_b)

    # C — a vertical technology demonstration, 9:16, off-centre zoom + webcam.
    c = plan(
        {"recording_id": "calibration"}, 6.0, aspect="9:16", padding=0.08,
        regions=[{"id": "z", "start": 0.4, "end": 3.6, "focus_x": 0.62, "focus_y": 0.34,
                  "zoom": 2.2, "entry": "smooth-step-in", "exit": "smooth-step-out",
                  "reason": "certification", "confidence": 1.0, "evidence": {}}],
        cursor={"version": 1, "recording_id": None, "visible": True, "size": 1.2,
                "smoothing": 0.2, "click_emphasis": True, "click_ripple": True,
                "ripple_ms": 500, "spotlight": False, "style": "high-contrast",
                "baked_in": False},
        webcam={"version": 1, "recording_id": "synthetic-webcam",
                "source_start": 0.0, "source_end": 6.0, "timeline_start": 0.0,
                "offset": 0.0, "x": 0.5, "y": 0.82, "size": 0.42,
                "shape": "rounded", "crop": 1.0, "mirror": False, "margin": 0.05,
                "visible": True},
        captions=[(0.0, 2.0, "Vertical output keeps the subject in frame."),
                  (2.0, 4.0, "The zoom stays smooth through the move."),
                  (4.0, 6.0, "One plan drives the preview and the export.")],
    )
    vo_c = narration(
        "Vertical output keeps the subject in frame. The cursor stays sharp "
        "through the zoom. One plan drives the preview and the export.",
        vo_dir / "c")
    render("video-c-vertical.mp4", c, calibration, webcam_path=webcam,
           cursor=cursor_telemetry(6.0, phase=1.1), narration_wav=vo_c)
    print(json.dumps({"note": "all footage is Clipdesk engineering/synthetic media",
                      "outputs": ["video-a-keyboard.mp4", "video-b-walkthrough.mp4",
                                  "video-c-vertical.mp4"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
