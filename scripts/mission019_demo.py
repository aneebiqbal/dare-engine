#!/usr/bin/env python3
"""Render the Mission 019 product demonstration from real captured screens.

The source is a sequence of actual screenshots of the running app (no drawn or
invented interface). Clipdesk's own editing engine then adds the camera move,
the rendered cursor, captions and real spoken narration.

    .venv/bin/python scripts/mission019_demo.py \
        --shots a.png,b.png,c.png --dur 4,4,4 \
        --out docs/mission-019/evidence/demo.mp4
"""
from __future__ import annotations

import argparse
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


def build_source(shots: list[pathlib.Path], durs: list[float], work: pathlib.Path) -> pathlib.Path:
    """One real screenshot per beat, scaled to 1080p and concatenated."""
    segments = []
    for i, (shot, dur) in enumerate(zip(shots, durs)):
        out = work / f"seg{i:02d}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(shot),
             "-t", f"{dur:.2f}",
             "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,"
                    "crop=1920:1080,setsar=1,fps=30,format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)],
            check=True)
        segments.append(out)
    listfile = work / "concat.txt"
    # The concat demuxer resolves relative paths against the list file's folder,
    # so the entries must be absolute.
    listfile.write_text("".join(f"file '{s.resolve()}'\n" for s in segments))
    source = work / "source.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listfile),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", "30", str(source)],
        check=True)
    return source


def cursor_telemetry(duration: float) -> dict:
    samples = []
    steps = int(duration * 20)
    for i in range(steps + 1):
        t = duration * i / steps
        samples.append({
            "t": round(t, 4),
            "x": round(0.5 + 0.28 * math.sin(2 * math.pi * t / duration), 5),
            "y": round(0.5 + 0.20 * math.sin(4 * math.pi * t / duration + 0.6), 5),
            "v": True,
        })
    return {"source_width": 1920, "source_height": 1080, "samples": samples, "clicks": []}


def narration(text: str, destination: pathlib.Path) -> str:
    aiff = destination.with_suffix(".aiff")
    subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), text], check=True)
    wav = destination.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ac", "1", "-ar", "44100", str(wav)], check=True)
    return str(wav)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", required=True, help="comma-separated PNG paths, in order")
    ap.add_argument("--dur", default="4,4,4", help="seconds per shot")
    ap.add_argument("--captions", default="", help="comma-separated caption lines")
    ap.add_argument("--narration", default="")
    ap.add_argument("--aspect", default="16:9")
    ap.add_argument("--out", default="docs/mission-019/evidence/demo.mp4")
    args = ap.parse_args()

    shots = [pathlib.Path(s) for s in args.shots.split(",") if s]
    durs = [float(d) for d in args.dur.split(",")]
    if len(durs) == 1 and len(shots) > 1:
        durs = durs * len(shots)
    duration = sum(durs)
    captions = [c for c in args.captions.split("|") if c]

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / (out.stem + ".dir")
    work.mkdir(parents=True, exist_ok=True)

    source = build_source(shots, durs, work)
    items = []
    cursor = 0.0
    for i, dur in enumerate(durs, start=1):
        items.append({
            "index": i, "scene": f"Beat {i}", "source_start": cursor,
            "source_end": cursor + dur, "timeline_start": cursor,
            "timeline_end": cursor + dur,
            "caption": captions[i - 1] if i - 1 < len(captions) else "",
            "narration": "", "speed": 1.0, "clamped": False,
        })
        cursor += dur

    # One slow zoom per two beats, on the centre of the real interface.
    regions = []
    for i in range(0, len(durs), 2):
        start = sum(durs[:i]) + 0.3
        end = min(duration, start + durs[i] + 1.2)
        if end - start < 1.0:
            continue
        regions.append({
            "id": f"z{i}", "start": round(start, 2), "end": round(end, 2),
            "focus_x": 0.5, "focus_y": 0.46, "zoom": 1.6,
            "entry": "smooth-step-in", "exit": "smooth-step-out",
            "reason": "product demonstration", "confidence": 1.0, "evidence": {},
        })

    plan = {
        "idea_id": "mission019-demo", "title": "Clipdesk product demonstration",
        "language": "en", "source": {"recording_id": "captured-screens"},
        "items": items,
        "camera": {"enabled": bool(regions), "transition": 1.4, "easing": "smoother",
                   "regions": regions},
        "style": {"aspect": args.aspect, "padding": 0.06, "cornerRadius": 16,
                  "background": {"kind": "solid", "color": "#101418"}},
        "cursor": {"version": 1, "recording_id": None, "visible": True, "size": 1.1,
                   "smoothing": 0.25, "click_emphasis": True, "click_ripple": True,
                   "ripple_ms": 450, "spotlight": False, "style": "standard",
                   "baked_in": False},
        "webcam": None, "marks": [], "missing": [],
        "planned_duration_seconds": duration,
        "captions": bool(captions), "basis": "real captured screens",
        "graphics": {
            "version": 1,
            "items": [
                {"kind": "title", "start": 0.2, "end": min(duration, 2.8),
                 "x": 0.5, "y": 0.3, "text": "Clipdesk",
                 "animation": "rise"},
                {"kind": "progress", "start": 0.0, "end": duration},
                {"kind": "timer", "start": 0.0, "end": duration,
                 "x": 0.9, "y": 0.08, "format": "mm:ss"},
                {"kind": "end_card", "start": max(0.0, duration - 2.0),
                 "end": max(0.4, duration), "x": 0.5, "y": 0.5,
                 "title": "Record it. Edit it. Ship it.", "subtitle": "clipdesk",
                 "animation": "fade"},
            ],
        },
    }

    cues = None
    if args.narration:
        cues = [(0.0, narration(args.narration, work / "narration"), 1.0)]
    meta = draft.assemble(plan, str(source), str(work), voiceovers=cues,
                          cursor_telemetry=cursor_telemetry(duration))
    produced = work / "draft.mp4"
    if produced.exists():
        produced.replace(out)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_type,codec_name,width,height", "-of", "json",
         str(out)], check=True, capture_output=True, text=True).stdout
    print(json.dumps({"video": str(out), "meta": meta, "probe": json.loads(probe)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
