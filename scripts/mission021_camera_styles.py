#!/usr/bin/env python3
"""Render the five camera styles from one real recording.

Mission 020 certified the five configurations and the regions they produced from
27 real pointer events, but never rendered five separate videos. This closes
that gate: one real recording, the certified real regions per style, five real
FFmpeg renders, and a measured comparison.

The source is Clipdesk's own engineering footage (the Mission 020 certification
recording), not stock or downloaded media. The regions come from
docs/mission-020/evidence/camera-styles.json, which records what the real
pointer telemetry produced; no coordinate here is invented. Fresh native
telemetry is externally blocked on this machine (Accessibility is not granted),
which is recorded in the evidence.

    PYTHONPATH=api:shared .venv/bin/python scripts/mission021_camera_styles.py

Writes docs/mission-021/evidence/camera-styles/{subtle,natural,dynamic,
presentation,manual}.mp4, a comparison JSON, and a contact sheet.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import camera, draft  # noqa: E402

# The real recording used for the Mission 020 exports (1280x720, 10.7 s).
SOURCE = ROOT / "docs" / "mission-021" / "evidence" / "source" / "keyboard-demo.mp4"
CERTIFIED = ROOT / "docs" / "mission-020" / "evidence" / "camera-styles.json"
OUT = ROOT / "docs" / "mission-021" / "evidence" / "camera-styles"
FPS = 30.0


def _probe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,width,height",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s.get("codec_type") == "video")
    audio = [s for s in data["streams"] if s.get("codec_type") == "audio"]
    return {
        "duration_seconds": round(float(data["format"]["duration"]), 3),
        "width": video["width"], "height": video["height"],
        "video_codec": video["codec_name"],
        "has_audio": bool(audio),
    }


def _plan(duration: float, regions: list[dict], cfg: dict, enabled: bool) -> dict:
    return {
        "idea_id": "camera-styles", "title": "Camera style certification",
        "revision": 0, "planned_duration_seconds": duration,
        "items": [{"index": 1, "scene": "A", "source_start": 0.0,
                   "source_end": duration, "timeline_start": 0.0,
                   "timeline_end": duration, "caption": "A first line",
                   "speed": 1.0}],
        "camera": {"regions": regions, "enabled": enabled,
                   "transition": cfg.get("transition", 0.8),
                   "easing": "ease-in-out-cubic"},
        "style": None,
    }


def _travel(regions: list[dict], duration: float, src_w: int, src_h: int,
            out_w: int, out_h: int, cfg: dict) -> dict:
    """Total camera travel in output pixels, from the authoritative path.

    This is the same `camera_path_at` the exporter uses, so the number describes
    the rendered movement rather than a pixel diff of the (also moving) content.
    """
    if not regions:
        return {"travel_px": 0.0, "zoom_change": 0.0, "samples": 0}
    total = 0.0
    zoom_change = 0.0
    prev = None
    steps = max(2, int(duration * FPS))
    for i in range(steps + 1):
        t = duration * i / steps
        frame = camera.camera_path_at(
            regions, src_w, src_h, out_w, out_h, int(FPS),
            cfg.get("transition", 0.8), "ease-in-out-cubic", t)
        cur = (frame["x"], frame["y"], frame["zoom"])
        if prev is not None:
            # x/y are source-normalised centres; convert to output pixels.
            total += (abs(cur[0] - prev[0]) * out_w
                      + abs(cur[1] - prev[1]) * out_h)
            zoom_change += abs(cur[2] - prev[2])
        prev = cur
    return {"travel_px": round(total, 1), "zoom_change": round(zoom_change, 3),
            "samples": steps + 1}


def main() -> int:
    if not SOURCE.is_file():
        print(f"missing source recording: {SOURCE}", file=sys.stderr)
        return 2
    certified = json.loads(CERTIFIED.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    duration = _probe(SOURCE)["duration_seconds"]
    src_probe = _probe(SOURCE)
    src_w, src_h = src_probe["width"], src_probe["height"]
    report = {
        "source": str(SOURCE.relative_to(ROOT)),
        "source_probe": _probe(SOURCE),
        "duration_seconds": duration,
        "certified_regions_from": "docs/mission-020/evidence/camera-styles.json",
        "fresh_telemetry": "EXTERNALLY BLOCKED: Accessibility not granted "
                           "(AXIsProcessTrusted() = false)",
        "styles": {},
    }
    for style, detail in certified["styles"].items():
        cfg = detail["config"]
        enabled = style != "manual"
        regions = detail["regions"]
        out_dir = OUT / style
        out_dir.mkdir(exist_ok=True)
        plan = _plan(duration, regions, cfg, enabled)
        meta = draft.assemble(plan, str(SOURCE), str(out_dir))
        rendered = out_dir / "draft.mp4"
        probe = _probe(rendered)
        travel = (_travel(regions, duration, src_w, src_h, probe["width"],
                          probe["height"], cfg) if regions else {
            "travel_px": 0.0, "zoom_change": 0.0, "samples": 0})
        report["styles"][style] = {
            "config": cfg,
            "enabled": enabled,
            "regions": regions,
            "zoom_count": len(regions),
            "max_magnification": max((r["zoom"] for r in regions), default=0.0),
            "transition_seconds": cfg.get("transition"),
            "hold_seconds": cfg.get("hold"),
            "camera_travel_px": travel["travel_px"],
            "zoom_change": travel["zoom_change"],
            "render": {k: meta[k] for k in
                       ("duration_seconds", "resolution", "fps", "aspect",
                        "camera_regions", "engine") if k in meta},
            "probe": probe,
        }
        print(f"{style}: {len(regions)} zooms, max {report['styles'][style]['max_magnification']}x, "
              f"travel {travel['travel_px']}px, {probe['width']}x{probe['height']}")

    (OUT / "comparison.json").write_text(json.dumps(report, indent=2))
    print(f"wrote {OUT / 'comparison.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
