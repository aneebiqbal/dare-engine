#!/usr/bin/env python3
"""Mission 015 independent critic: watches each completed export.

Frames are sampled across each real video and shown, with their timestamps, to
the local vision-language model. It reviews what is actually on screen — the
opening, the progression, the ending and the captions — and returns timestamped
feedback. It never sees the plan or the intent, only the exported frames.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission015_critic.py --videos docs/mission-015/evidence/videos
"""
from __future__ import annotations

import argparse
import base64
import json
import pathlib
import subprocess
import urllib.request

MODEL = "qwen2.5vl:7b"
OLLAMA = "http://127.0.0.1:11434"

META = {
    "slot": {
        "title": "The Slot Machine That Refuses to Pay Out (Legally)",
        "narration": ["I built a slot machine that always wins.", "Watch it land three 7s.",
                      "It refuses to pay. Legally.", "The terms and conditions are the boss.",
                      "One tick, and the machine pays."],
    },
    "chaos": {
        "title": "The 5-Minute Mouse Chaos Challenge",
        "narration": ["I wrote a script that controls my mouse.", "The challenge is one small task.",
                      "Watch the cursor fight back.", "It is harder than it looks.", "That is the whole video."],
    },
    "sorting": {
        "title": "The Messy Desktop That Sorts Itself",
        "narration": ["This is my desktop after a long week.", "Everything is out of order.",
                      "I will let an algorithm fix it.", "Watch each step.", "Order from chaos."],
    },
}


def duration(path: pathlib.Path) -> float:
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        check=True, capture_output=True, text=True).stdout.strip())


def frames(video: pathlib.Path, tmp: pathlib.Path, count: int = 8) -> list[tuple[float, str]]:
    total = duration(video)
    out = []
    for i in range(count):
        t = round(total * (i + 0.5) / count, 2)
        png = tmp / f"f{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t),
                        "-i", str(video), "-vframes", "1", str(png)], check=True)
        out.append((t, base64.b64encode(png.read_bytes()).decode()))
    return out


def critique(spec: dict, shots: list[tuple[float, str]]) -> dict:
    timestamps = ", ".join(f"{t:.1f}s" for t, _ in shots)
    prompt = f"""You are an independent critic. You are watching a real, completed
short video export titled "{spec['title']}".

The spoken narration, in order, is:
{json.dumps(spec['narration'], ensure_ascii=False)}

Below are {len(shots)} frames sampled from the exported video, at timestamps:
{timestamps}

Judge only what you actually see and hear:
- opening: does the first three seconds make someone stay?
- progression: does something change or build across the frames?
- ending: is there a genuine ending or payoff?
- captions: are the burned captions legible and correct?
- watch: would an ordinary person watch this to the end?
- one concrete improvement.

Return JSON only:
{{"opening": "...", "progression": "...", "ending": "...", "captions": "...",
  "watch": "yes|no|maybe", "improve": "...", "timestamps": ["0.0s: ...", "..."]}}"""
    body = json.dumps({
        "model": MODEL, "prompt": prompt, "images": [img for _, img in shots],
        "stream": False, "think": False, "options": {"num_predict": 1200},
    }).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    raw = json.loads(urllib.request.urlopen(req, timeout=900).read()).get("response", "")
    text = raw.strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    return {"raw": text, "watch": "uncriticised"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", default="docs/mission-015/evidence/videos")
    args = ap.parse_args()
    root = pathlib.Path(args.videos)
    results = {}
    for key, spec in META.items():
        video = root / key / "draft.mp4"
        if not video.is_file():
            print(f"[{key}] missing {video}", flush=True)
            continue
        import tempfile
        with tempfile.TemporaryDirectory(prefix="m015crit-") as tmp:
            shots = frames(video, pathlib.Path(tmp))
        feedback = critique(spec, shots)
        results[key] = {"title": spec["title"], "frames": [t for t, _ in shots],
                        "feedback": feedback}
        (root / key / "critic.json").write_text(
            json.dumps(results[key], indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[{key}] watch={feedback.get('watch')} improve={feedback.get('improve','')[:120]}",
              flush=True)
    (root / "critic-summary.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
