#!/usr/bin/env python3
"""Mission 023 — produce three complete creative videos from real interaction.

Mission 022 recorded a click and a result (3.6–5.9 s) and called it a draft.
This records a *structured* interaction: an opening, a progression, a payoff and
a stop, then cuts it through the canonical ``draft.assemble`` pipeline with
per-beat captions, narration and more than one camera decision.

    PYTHONPATH=api:shared /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission023_videos.py

Every output is labelled engineering footage. Nothing impersonates the owner.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import draft  # noqa: E402

DEMOS = ROOT / "docs/mission-023/demos"
OUT = ROOT / "docs/mission-023/evidence/videos"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

# A cursor dot is injected only into the recording, never into the demo file, so
# a viewer can see which control the creator actually pressed.
CURSOR_JS = """
(() => {
  const dot = document.createElement('div');
  dot.id = '__rec-cursor';
  dot.style.cssText = 'position:fixed;left:0;top:0;width:18px;height:18px;' +
    'border-radius:50%;background:rgba(212,255,69,.9);box-shadow:0 0 0 4px rgba(212,255,69,.18);' +
    'pointer-events:none;z-index:2147483647;transform:translate(-50%,-50%);transition:transform .12s ease;';
  document.body.appendChild(dot);
  document.addEventListener('mousemove', e => {
    dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px';
  });
  document.addEventListener('mousedown', () => { dot.style.transform = 'translate(-50%,-50%) scale(.7)'; });
  document.addEventListener('mouseup', () => { dot.style.transform = 'translate(-50%,-50%) scale(1)'; });
})();
"""


def _probe(path: pathlib.Path) -> float:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return round(float(out.stdout.strip()), 3)


def _wav(text: str, dest: pathlib.Path) -> str:
    aiff = dest.with_suffix(".aiff")
    subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), text], check=True)
    wav = dest.with_suffix(".wav")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ac", "1", "-ar", "44100", str(wav)], check=True)
    return str(wav)


def record(key: str, html: pathlib.Path, beats: list[dict], action,
           hide: list[str] | None = None) -> pathlib.Path:
    """Drive the demo and return the real WebM plus the beat timeline."""
    from playwright.sync_api import sync_playwright

    FOOTAGE = OUT / "footage"
    FOOTAGE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            record_video_dir=str(FOOTAGE),
            record_video_size={"width": 1280, "height": 800},
        )
        page = context.new_page()
        started = time.monotonic()
        page.goto(html.as_uri())
        page.wait_for_timeout(700)
        page.evaluate(CURSOR_JS)
        if hide:
            page.add_style_tag(content=" ".join(f"{s}{{display:none!important}}" for s in hide))
        timeline = []
        for beat in beats:
            timeline.append({"caption": beat["caption"], "narration": beat.get("narration", ""),
                             "at": round(time.monotonic() - started, 3)})
            if beat.get("action"):
                action(page, beat["action"])
            page.wait_for_timeout(int(beat["hold"] * 1000))
        page.wait_for_timeout(400)
        video = page.video.path()
        context.close()
        browser.close()
    dest = FOOTAGE / f"{key}.webm"
    pathlib.Path(video).replace(dest)
    return dest, timeline


def click(page, selector: str):
    page.click(selector, timeout=4000)


def click_odd(page, _=None):
    odd = page.evaluate("""() => {
      const tiles=[...document.querySelectorAll('.tile')];
      const bg=tiles.map(t=>getComputedStyle(t).backgroundColor);
      const counts={}; for(const c of bg) counts[c]=(counts[c]||0)+1;
      return bg.findIndex(c=>counts[c]===1);
    }""")
    tile = page.locator(".tile").nth(odd)
    box = tile.bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(120)
    # A real click event on the real tile: the overlay HUD must not be able to
    # swallow the creator's action, and the demo's own handler still runs.
    tile.dispatch_event("click")


def click_target(page, _=None):
    page.click(".tab.target", timeout=4000)


def wait_round(page, n):
    page.wait_for_function(
        "(n) => document.getElementById('level').textContent === String(n)", arg=n,
        timeout=8000)


def type_and_search(page, text):
    page.fill("#user-input", text)
    page.wait_for_timeout(250)
    page.click("#clipdesk-control")
    page.wait_for_timeout(250)


def plan_for(key: str, title: str, beats: list[dict], timeline: list[dict],
             duration: float, regions: list[dict], graphics=None) -> tuple[dict, list]:
    items, cues = [], []
    cursor_t = 0.0
    for i, (beat, t) in enumerate(zip(beats, timeline), start=1):
        start = max(0.0, min(t["at"], duration - 0.2))
        end = duration if i == len(beats) else max(start + 0.4, min(
            timeline[i]["at"], duration))
        items.append({
            "index": i, "scene": f"Beat {i}", "source_start": round(start, 3),
            "source_end": round(end, 3), "timeline_start": round(cursor_t, 3),
            "timeline_end": round(cursor_t + (end - start), 3),
            "caption": beat["caption"], "narration": "", "speed": 1.0, "clamped": False,
        })
        if beat.get("narration"):
            cues.append((round(cursor_t + 0.15, 3), beat["narration"]))
        cursor_t += end - start
    plan = {
        "idea_id": key, "title": title, "language": "en",
        "source": {"recording_id": key},
        "items": items,
        "camera": {"enabled": True, "transition": 1.1, "easing": "smoother",
                   "regions": regions},
        "style": {"aspect": "16:9", "padding": 0.05, "cornerRadius": 14,
                  "background": {"kind": "solid", "color": "#101418"}},
        "cursor": None, "webcam": None, "marks": [], "missing": [],
        "graphics": {"version": 1, "items": graphics} if graphics else None,
        "planned_duration_seconds": round(cursor_t, 3),
        "captions": True,
        "basis": "Mission 023 structured interaction (engineering footage)",
    }
    return plan, cues


VIDEOS = {
    "meeting_multiplier": {
        "title": "The Email That Became a Meeting",
        "html": DEMOS / "meeting_multiplier.html",
        "beats": [
            {"hold": 3.4, "caption": "I wrote a button that sends email.",
             "narration": "I wrote a button that sends email."},
            {"hold": 3.6, "action": ("click", "#clipdesk-control"),
             "caption": "It does not send email.",
             "narration": "It does not send email."},
            {"hold": 3.8, "action": ("click", "#clipdesk-control"),
             "caption": "It schedules a meeting.",
             "narration": "It schedules a meeting."},
            {"hold": 3.9, "action": ("click", "#clipdesk-control"),
             "caption": "Then every meeting schedules another.",
             "narration": "Then every meeting schedules another."},
            {"hold": 3.9, "action": ("click", "#clipdesk-control"),
             "caption": "And another.",
             "narration": "And another."},
            {"hold": 3.9, "action": ("click", "#clipdesk-control"),
             "caption": "The calendar becomes a wall.",
             "narration": "The calendar becomes a wall."},
            {"hold": 3.9, "action": ("click", "#clipdesk-control"),
             "caption": "One email. Fifty-eight meetings.",
             "narration": "One email. Fifty-eight meetings."},
            {"hold": 3.4, "caption": "None of them needed.",
             "narration": "None of them needed."},
        ],
        "regions": [
            {"start": 0.0, "end": 7.0, "focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0,
             "reason": "establish the email and the empty calendar", "confidence": 0.9,
             "evidence": {"source": "the opening state"}},
            {"start": 7.0, "end": 12.5, "focus_x": 0.36, "focus_y": 0.4, "zoom": 1.15,
             "reason": "the send and the first meeting", "confidence": 0.95,
             "evidence": {"source": "the send button"}},
            {"start": 12.5, "end": 26.0, "focus_x": 0.5, "focus_y": 0.44, "zoom": 1.18,
             "reason": "the accumulation is the story", "confidence": 0.95,
             "evidence": {"source": "meeting cards land in the calendar"}},
            {"start": 26.0, "end": 40.0, "focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0,
             "reason": "pull back for the reveal", "confidence": 0.9,
             "evidence": {"source": "final state"}},
        ],
        "hide": ["#clipdesk-result", ".note"],
    },
    "colour_outlier": {
        "title": "The Colour That Should Not Exist",
        "html": DEMOS / "colour_outlier.html",
        "beats": [
            {"hold": 3.4, "caption": "144 tiles. One is a different shade.",
             "narration": "One hundred and forty four tiles."},
            {"hold": 3.0, "action": ("click", "#clipdesk-control"),
             "caption": "Round one. Easy.", "narration": "Round one. Easy."},
            {"hold": 2.6, "action": ("odd", None), "caption": "Found it.",
             "narration": "Found it."},
            {"hold": 2.6, "action": ("wait_round", 2), "caption": "Round two. Closer.",
             "narration": "Round two. Closer."},
            {"hold": 2.4, "action": ("odd", None), "caption": "Still there.",
             "narration": "Still there."},
            {"hold": 2.6, "action": ("wait_round", 3),
             "caption": "Round three. The difference is shrinking.",
             "narration": "Round three. The difference is shrinking."},
            {"hold": 2.2, "action": ("odd", None), "caption": "Found it.",
             "narration": "Found it."},
            {"hold": 2.4, "action": ("wait_round", 4),
             "caption": "Round four. Almost the same colour.",
             "narration": "Round four. Almost the same colour."},
            {"hold": 2.0, "action": ("odd", None), "caption": "There.",
             "narration": "There."},
            {"hold": 2.2, "action": ("wait_round", 5), "caption": "The last one.",
             "narration": "The last one."},
            {"hold": 3.4, "action": ("odd", None), "caption": "Five rounds. Real times.",
             "narration": "Five rounds. Real times."},
            {"hold": 3.6, "caption": "Measured in the browser. Not a science test.",
             "narration": "Measured here. Not a science test."},
        ],
        "regions": [
            {"start": 0.0, "end": 6.0, "focus_x": 0.5, "focus_y": 0.46, "zoom": 1.0,
             "reason": "show the whole board", "confidence": 0.9,
             "evidence": {"source": "the challenge board"}},
            {"start": 6.0, "end": 40.0, "focus_x": 0.5, "focus_y": 0.5, "zoom": 1.12,
             "reason": "the tiles are small; the search is the story", "confidence": 0.95,
             "evidence": {"source": "tile grid"}},
            {"start": 40.0, "end": 52.0, "focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0,
             "reason": "pull back for the result", "confidence": 0.85,
             "evidence": {"source": "final result"}},
        ],
        "hide": ["#clipdesk-result"],
    },
    "search_bar": {
        "title": "The Polite Search Bar",
        "html": DEMOS / "search_bar.html",
        "beats": [
            {"hold": 3.4, "caption": "A search bar with standards.",
             "narration": "A search bar with standards."},
            {"hold": 3.9, "action": ("type", "find me a job"),
             "caption": "Rude: refused.",
             "narration": "Rude. Refused."},
            {"hold": 3.9, "action": ("type", "please find me a job"),
             "caption": "Polite: three fictional results.",
             "narration": "Polite. Three fictional results."},
            {"hold": 3.9, "action": ("type", "please find me a job on a boat"),
             "caption": "Still polite. Still strange.",
             "narration": "Still polite. Still strange."},
            {"hold": 3.9, "action": ("type", "please make it a job about meetings"),
             "caption": "It knows about the meetings.",
             "narration": "It knows about the meetings."},
            {"hold": 3.9, "caption": "Then it sends you an invite.",
             "narration": "Then it sends you an invite."},
            {"hold": 3.6, "caption": "Fictional. Local. Nothing leaves the page.",
             "narration": "Fictional. Local. Nothing leaves the page."},
        ],
        "regions": [
            {"start": 0.0, "end": 7.0, "focus_x": 0.34, "focus_y": 0.3, "zoom": 1.1,
             "reason": "the search field is the subject", "confidence": 0.9,
             "evidence": {"source": "search field"}},
            {"start": 7.0, "end": 26.0, "focus_x": 0.5, "focus_y": 0.36, "zoom": 1.0,
             "reason": "show the reply and the log together", "confidence": 0.9,
             "evidence": {"source": "reply and judgment log"}},
            {"start": 26.0, "end": 38.0, "focus_x": 0.78, "focus_y": 0.3, "zoom": 1.25,
             "reason": "the invite is the payoff", "confidence": 0.9,
             "evidence": {"source": "invite card"}},
        ],
    },
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for key, meta in VIDEOS.items():
        beats = [dict(b) for b in meta["beats"]]

        def action(page, spec):
            kind, arg = spec
            if kind == "click":
                click(page, arg)
            elif kind == "odd":
                click_odd(page)
            elif kind == "type":
                type_and_search(page, arg)
            elif kind == "wait_round":
                wait_round(page, arg)

        webm, timeline = record(key, meta["html"], beats, action, meta.get("hide"))
        mp4 = OUT / f"{key}.source.mp4"
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(webm),
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-r", "30", "-an", str(mp4)], check=True)
        duration = _probe(mp4)
        plan, cues = plan_for(key, meta["title"], beats, timeline, duration,
                              meta["regions"])
        wavs = []
        for i, (start, text) in enumerate(cues):
            wavs.append((start, _wav(text, OUT / f"{key}-line{i}"), 1.0))
        out_dir = OUT / f"{key}.render"
        out_dir.mkdir(parents=True, exist_ok=True)
        meta_out = draft.assemble(plan, str(mp4), str(out_dir), voiceovers=wavs)
        final = OUT / f"{key}.mp4"
        produced = out_dir / "draft.mp4"
        if produced.exists():
            produced.replace(final)
        results.append({
            "key": key, "title": meta["title"], "source_seconds": duration,
            "video": str(final.relative_to(ROOT)),
            "duration": meta_out["duration_seconds"],
            "resolution": meta_out["resolution"], "captions": meta_out["caption_count"],
            "camera_regions": meta_out["camera_regions"],
            "narration_lines": len(wavs), "meta": meta_out,
        })
        print(f"[{key}] source {duration}s -> {meta_out['duration_seconds']}s "
              f"({meta_out['caption_count']} captions, {len(wavs)} lines)", flush=True)
    (OUT / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())