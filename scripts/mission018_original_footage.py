#!/usr/bin/env python3
"""Record original certification footage — no third-party watermarks.

Drives the repository's own Creative Workshop demonstration in a real browser
and records it to a progressive MP4 suitable for seeding the editor.

    .venv/bin/python scripts/mission018_original_footage.py \
        --out fixtures/original/keyboard-demo.mp4 --seconds 24
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)
sys.path.insert(0, str(ROOT / "shared"))
# The container/host import shims the app expects next to the code.
_shim = ROOT / ".dev-clipdesk_m018" / "shim"
if _shim.is_dir():
    sys.path.insert(0, str(_shim))

from app import invention_package  # noqa: E402

IDEA = {
    "id": "original-keyboard",
    "title": "The Keyboard That Types Too Hard",
    "concept": {
        "premise": "A keyboard that throws every letter off the screen.",
        "demonstration": "Type a sentence and press “Throw the sentence”.",
        "visible_result": "The sentence scattered across the screen.",
        "mechanism": "build_ridiculous",
        "experiment_status": "PROPOSED_EXPERIMENT",
    },
    "script": {
        "narrative": [
            {"beat": f"Shot {i}", "role": "setup", "duration_seconds": 6,
             "narration": line, "visual": "Type and throw the sentence."}
            for i, line in enumerate([
                "I made a keyboard that attacks you while you type.",
                "Watch what happens when I try to type hello.",
                "The physics engine does not care about your spelling.",
                "And that is why you can never finish a sentence here.",
            ], start=1)
        ],
        "hook": "I made a keyboard that attacks you while you type.",
        "payoff": "The sentence scattered across the screen.",
        "experiment_status": "PROPOSED_EXPERIMENT",
    },
}


def drive(page) -> None:
    field = page.query_selector("input")
    button = page.query_selector("button")
    for phrase in ("Hello", "Hello there", "Hello there, friend"):
        if field:
            field.fill(phrase)
            page.wait_for_timeout(250)
        if button:
            button.click()
        page.wait_for_timeout(1600)
    buttons = page.query_selector_all("button")
    if len(buttons) > 1:
        buttons[1].click()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="fixtures/original/keyboard-demo.mp4")
    ap.add_argument("--seconds", type=float, default=24.0)
    args = ap.parse_args()

    html = invention_package.demo_html(IDEA)
    if not html:
        raise SystemExit("the workshop produced no demonstration")
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="m018-original-") as tmp:
        tmpdir = pathlib.Path(tmp)
        (tmpdir / "demo.html").write_text(html, encoding="utf-8")
        webm = tmpdir / "take.webm"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(
                viewport={"width": 1280, "height": 720},
                record_video_dir=str(tmpdir),
                record_video_size={"width": 1280, "height": 720},
            )
            page = context.new_page()
            page.goto((tmpdir / "demo.html").as_uri(), wait_until="load")
            page.wait_for_timeout(600)
            drive(page)
            page.wait_for_timeout(max(0.0, args.seconds - 8.0) * 1000)
            context.close()
            browser.close()
        produced = sorted(tmpdir.glob("*.webm"), key=lambda p: p.stat().st_mtime)
        if not produced:
            raise SystemExit("Playwright recorded no video")
        raw = produced[-1]

        # Original narration spoken locally (macOS `say`) so the take carries
        # real, redistributable audio rather than silence.
        narration = tmpdir / "narration.aiff"
        script_text = " ".join(beat["narration"] for beat in IDEA["script"]["narrative"])
        subprocess.run(["say", "-v", "Samantha", "-o", str(narration), script_text],
                       capture_output=True)
        has_narration = narration.is_file() and narration.stat().st_size > 1000
        audio = ["-i", str(narration)] if has_narration else [
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), *audio,
               "-map", "0:v:0", "-map", "1:a:0",
               "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "20", "-c:a", "aac", "-b:a", "128k", "-shortest",
               "-movflags", "+faststart", "-reset_timestamps", "1", str(out)]
        subprocess.run(cmd, check=True)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(out)], check=True, capture_output=True, text=True)
    print(f"original footage: {out} ({probe.stdout.strip()}s, 1280x720)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
