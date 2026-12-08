#!/usr/bin/env python3
"""Technical media certification on authorised test footage.

Renders a real 9:16 Short from ``tests/fixtures/standin_speech_45s.mp4`` (the
repository's own test fixture) through the production ``worker/clip`` engine,
then inspects the result with ffprobe: codec, dimensions, duration, audio
stream, caption sidecar and export metadata. A representative frame is checked
for non-black content.

This is a TECHNICAL certification of the rendering pipeline. It does not
certify the owner's footage, and it says so in the report.

    .venv/bin/python scripts/mission003_media_cert.py --out docs/mission-003/media
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "worker"))
sys.path.insert(0, str(ROOT / "shared"))

FIXTURE = ROOT / "tests" / "fixtures" / "standin_speech_45s.mp4"
FFPROBE = "ffprobe"
FFMPEG = "ffmpeg"


def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {proc.stderr[-1200:]}")
    return proc.stdout


def _run_err(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {proc.stderr[-1200:]}")
    return proc.stderr


def probe(path: pathlib.Path) -> dict:
    out = _run([FFPROBE, "-v", "error", "-show_entries",
                "format=duration,size,format_name:stream=index,codec_type,"
                "codec_name,width,height,r_frame_rate,sample_rate,channels",
                "-of", "json", str(path)])
    return json.loads(out)


def frame_brightness(path: pathlib.Path, at: float) -> dict:
    """Mean luma of one frame: scale the frame to 1x1 and read the byte."""
    proc = subprocess.run(
        [FFMPEG, "-v", "error", "-ss", f"{at:.2f}", "-i", str(path),
         "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo",
         "-pix_fmt", "gray", "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        return {}
    return {"YAVG": float(proc.stdout[0])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    if not FIXTURE.exists():
        raise SystemExit(f"missing test fixture: {FIXTURE}")

    from clip import engine
    from clip.transcribe import Word

    card = {
        "id": "m_mission003",
        "question": "Can a 45-second test clip become a vertical short?",
        "hook_text": "Technical media certification.",
        "title_options": ["Technical media certification"],
        "label": "mission-003",
        "mode": "certification",
        "language": "en",
        "end_lines": [],
    }
    # Timed synthetic words: the engine's caption/burn path is what is under
    # test, and the fixture's own speech is not transcribed here.
    words = [Word(float(i * 1.5), float(i * 1.5 + 1.2), f"word{i}")
             for i in range(24)]
    result = engine.render_short(
        str(FIXTURE), card, 5.0, 40.0, str(out),
        result_value="TECHNICAL CERTIFICATION", template="cold_open",
        llm=None, words_abs=words,
    )
    rendered = pathlib.Path(result.out_path)
    evidence = probe(rendered)
    streams = evidence.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    brightness = frame_brightness(rendered, result.duration / 2)
    metadata = json.loads(pathlib.Path(result.metadata_path).read_text())
    srt = pathlib.Path(result.srt_path).read_text()

    checks = {
        "vertical_9_16": width > 0 and height > 0 and abs(width / height - 9 / 16) < 0.02,
        "h264_video": video.get("codec_name") == "h264",
        "aac_audio": audio.get("codec_name") == "aac",
        "audio_present": bool(audio),
        "duration_in_window": 5.0 <= result.duration <= 45.0,
        "captions_sidecar": "word" in srt and "-->" in srt,
        "metadata_complete": bool(metadata.get("title")) and bool(
            metadata.get("duration_seconds")),
        "frame_not_black": float(brightness.get("YAVG") or 0) > 12.0,
    }
    report = {
        "kind": "TECHNICAL media certification on repository test footage",
        "footage": str(FIXTURE.relative_to(ROOT)),
        "owner_footage_certified": False,
        "rendered": str(rendered.relative_to(ROOT)),
        "thumbnail": str(pathlib.Path(result.thumb_path).relative_to(ROOT)),
        "probe": evidence,
        "frame_signalstats": brightness,
        "metadata": metadata,
        "checks": checks,
        "certified": all(checks.values()),
    }
    (out / "media-certification.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"certified": report["certified"], "checks": checks,
                      "duration": result.duration, "width": width,
                      "height": height}, indent=2))
    return 0 if report["certified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
