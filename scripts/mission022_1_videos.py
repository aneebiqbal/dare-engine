#!/usr/bin/env python3
"""Mission 022.1 — turn the three strongest demonstrations into real videos.

For each selected concept this records the real demonstration in Chromium,
converts the recording to H.264, builds an honest edit plan (real source ranges,
captions, one meaningful camera move), renders it through the canonical
``draft.assemble`` pipeline, and adds one short synthetic narration line. Every
output is labelled as engineering footage; nothing impersonates the owner.

    PYTHONPATH=api:shared /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_1_videos.py

Writes MP4s under docs/mission-022/evidence/videos/.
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

from app import draft  # noqa: E402

FOOTAGE = ROOT / "docs/mission-022/evidence/footage"
VIDEOS = ROOT / "docs/mission-022/evidence/videos"
PACKAGES = ROOT / "docs/mission-022/evidence/packages"
DEMOS = ROOT / "docs/mission-022/evidence/demos"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

SELECTED = ["meeting_multiplier", "colour_outlier", "A-search-bar-that-judges-you"]

META = {
    "meeting_multiplier": {
        "title": "The Email That Became a Meeting",
        "html": PACKAGES / "meeting_multiplier.html",
        "captions": [
            (0.0, 1.8, "I wrote a button that sends email."),
            (1.8, 3.6, "It does not send email. It schedules a meeting."),
            (3.6, 9.0, "Then every meeting schedules another meeting."),
        ],
        "region": {"focus_x": 0.5, "focus_y": 0.42, "zoom": 1.5},
        "narration": "One email. That is all it took.",
        # No end card: the demonstration's own "SYSTEM OVERLOAD" is the ending,
        # and a centred card would collide with the meeting cards.
        "graphics": [],
    },
    "colour_outlier": {
        "title": "The Colour That Should Not Exist",
        "html": PACKAGES / "colour_outlier.html",
        "captions": [
            (0.0, 1.4, "One of these tiles is not like the others."),
            (1.4, 3.6, "Find it before the timer runs out."),
            (3.6, 9.0, "Each round gets faster."),
        ],
        "region": {"focus_x": 0.5, "focus_y": 0.5, "zoom": 1.4},
        "narration": "One of these is not like the others.",
        "graphics": [
            {"kind": "timer", "x": 0.5, "y": 0.08, "format": "ss",
             "since": 1.4, "start": 1.4, "end": 4.4},
        ],
    },
    "A-search-bar-that-judges-you": {
        "title": "The Polite Search Bar",
        "html": DEMOS / "A-search-bar-that-judges-you.html",
        "captions": [
            (0.0, 1.5, "A rude query gets nothing."),
            (1.5, 9.0, "Say please, and it works."),
        ],
        "region": {"focus_x": 0.5, "focus_y": 0.46, "zoom": 1.5},
        "narration": "It will only search if you ask nicely.",
        # No end card: it would sit on the search field and its result.
        "graphics": [],
    },
}


def record(key: str, html: pathlib.Path, steps: list[tuple]) -> pathlib.Path:
    """Record the real demonstration interaction to a WebM next to the footage."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(FOOTAGE),
            record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()
        page.goto(html.as_uri())
        page.wait_for_timeout(500)
        for step in steps:
            kind = step[0]
            if kind == "click":
                page.click(step[1], timeout=3000)
            elif kind == "fill":
                page.fill(step[1], step[2], timeout=3000)
            elif kind == "odd_tile":
                page.evaluate("""() => {
                  const tiles=[...document.querySelectorAll('.tile')];
                  const colors=tiles.map(t=>getComputedStyle(t).backgroundColor);
                  const counts={}; for(const c of colors) counts[c]=(counts[c]||0)+1;
                  const odd=colors.findIndex(c=>counts[c]===1);
                  if(odd>=0) tiles[odd].click();
                }""")
            elif kind == "wait":
                page.wait_for_timeout(step[1])
        page.wait_for_timeout(600)
        video = page.video.path()
        context.close()
        browser.close()
    dest = FOOTAGE / f"{key}.webm"
    pathlib.Path(video).replace(dest)
    return dest


def to_mp4(webm: pathlib.Path) -> pathlib.Path:
    mp4 = VIDEOS / f"{webm.stem}.mp4"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(webm),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-r", "30", "-an", str(mp4)], check=True)
    return mp4


def duration(path: pathlib.Path) -> float:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                          "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return round(float(out), 3)


def narration_wav(text: str, dest: pathlib.Path) -> str:
    aiff = dest.with_suffix(".aiff")
    subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), text], check=True)
    wav = dest.with_suffix(".wav")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ac", "1", "-ar", "44100", str(wav)], check=True)
    return str(wav)


def build_plan(key: str, meta: dict, dur: float) -> dict:
    items = []
    cursor_t = 0.0
    for i, (start, end, text) in enumerate(meta["captions"], start=1):
        end = min(end, dur)
        if end <= start:
            continue
        items.append({
            "index": i, "scene": f"Beat {i}", "source_start": start, "source_end": end,
            "timeline_start": cursor_t, "timeline_end": cursor_t + (end - start),
            "caption": text, "narration": "", "speed": 1.0, "clamped": False,
        })
        cursor_t += end - start
    region = dict(meta["region"])
    region.update({"id": "z", "start": 0.4, "end": max(0.6, dur - 0.6),
                   "entry": "smooth-step-in", "exit": "smooth-step-out",
                   "reason": "the moment that matters", "confidence": 0.9,
                   "evidence": {"source": "mission-022.1 selection"}})
    graphics = []
    for raw in meta.get("graphics", []):
        item = dict(raw)
        item["start"] = round(float(item.get("start", max(0.0, dur - 1.6))), 3)
        item["end"] = round(float(item.get("end", dur)), 3)
        if item["end"] <= item["start"]:
            item["start"], item["end"] = max(0.0, dur - 1.6), dur
        graphics.append(item)
    return {
        "idea_id": key, "title": meta["title"], "language": "en",
        "source": {"recording_id": key},
        "items": items,
        "camera": {"enabled": True, "transition": 1.2, "easing": "smoother",
                   "regions": [region]},
        "style": {"aspect": "16:9", "padding": 0.06, "cornerRadius": 16,
                  "background": {"kind": "solid", "color": "#101418"}},
        "cursor": None, "webcam": None, "marks": [], "missing": [],
        "graphics": {"version": 1, "items": graphics} if graphics else None,
        "planned_duration_seconds": dur,
        "captions": True, "basis": "Mission 022.1 creative package (engineering footage)",
    }


STEPS = {
    "meeting_multiplier": [
        ("wait", 500), ("click", "#clipdesk-control"), ("wait", 700),
        ("click", "#clipdesk-control"), ("wait", 700),
        ("click", "#clipdesk-control"), ("wait", 700),
        ("click", "#clipdesk-control"), ("wait", 700),
        ("click", "#clipdesk-control"), ("wait", 900),
    ],
    "colour_outlier": [
        ("wait", 500), ("click", "#clipdesk-control"), ("wait", 900),
        ("odd_tile",), ("wait", 1200), ("odd_tile",), ("wait", 1200),
    ],
    "A-search-bar-that-judges-you": [
        ("wait", 500), ("fill", "#user-input", "find me a job"),
        ("click", "#clipdesk-control"), ("wait", 900),
        ("fill", "#user-input", "please find me a job"),
        ("click", "#clipdesk-control"), ("wait", 900),
    ],
}


def main() -> int:
    VIDEOS.mkdir(parents=True, exist_ok=True)
    results = []
    for key in SELECTED:
        meta = META[key]
        webm = record(key, meta["html"], STEPS[key])
        mp4 = to_mp4(webm)
        dur = duration(mp4)
        plan = build_plan(key, meta, dur)
        vo = narration_wav(meta["narration"], VIDEOS / f"{key}-narration")
        out_dir = VIDEOS / f"{key}.dir"
        out_dir.mkdir(parents=True, exist_ok=True)
        assemble_meta = draft.assemble(plan, str(mp4), str(out_dir),
                                       voiceovers=[(0.0, vo, 1.0)])
        final = VIDEOS / f"{key}.mp4"
        produced = out_dir / "draft.mp4"
        if produced.exists():
            produced.replace(final)
        results.append({"key": key, "title": meta["title"], "duration": dur,
                        "video": str(final.relative_to(ROOT)),
                        "meta": assemble_meta})
        print(f"[{key}] {dur}s -> {final.name}", flush=True)
    (VIDEOS / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
