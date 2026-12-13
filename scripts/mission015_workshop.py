#!/usr/bin/env python3
"""Mission 015 creative workshop: three genuinely different experiences.

For each concept the authorized local model writes ONE self-contained HTML
demonstration. The output is validated (no external resources, a real control, a
visible result, a size ceiling) and saved. Nothing is executed on the server: the
page runs only in the creator's browser.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission015_workshop.py --out docs/mission-015/evidence/workshop

The three concepts use three different mechanisms (invention, challenge,
transformation) and are based on the owner's real idea collection. The model is
asked for the demonstration, not for an implementation prompt.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app.workshop import prompt_for, strip_markdown, validate_demo  # noqa: E402

MODEL = "qwen3.6:35b-mlx"
OLLAMA = "http://127.0.0.1:11434"

CONCEPTS = [
    {
        "key": "slot",
        "title": "The Slot Machine That Refuses to Pay Out (Legally)",
        "mechanism": "build_ridiculous",
        "premise": "A slot machine that lands three 7s every time but refuses to pay out until the player accepts the terms and conditions.",
        "demonstration": "Press SPIN; the reels really spin and stop on three 7s; the machine refuses the jackpot with an on-screen error until the terms checkbox is ticked.",
        "visible_result": "Three 7s and a refused payout, with a counter of how many times it refused.",
        "narration": [
            "I built a slot machine that always wins.",
            "Watch it land three 7s.",
            "It refuses to pay. Legally.",
            "The terms and conditions are the boss.",
            "One tick, and the machine pays.",
        ],
    },
    {
        "key": "chaos",
        "title": "The 5-Minute Mouse Chaos Challenge",
        "mechanism": "five_minute_challenge",
        "premise": "Try to do one simple computer task while a script moves, hides and inverts your cursor.",
        "demonstration": "Start the challenge; a script jitters the cursor and swaps the buttons; try to press the one button that ends it before the timer runs out.",
        "visible_result": "A visible timer, a chaos level, and either a finished task or a failed one — whatever actually happens.",
        "narration": [
            "I wrote a script that controls my mouse.",
            "The challenge is one small task.",
            "Watch the cursor fight back.",
            "It is harder than it looks.",
            "That is the whole video.",
        ],
    },
    {
        "key": "sorting",
        "title": "The Messy Desktop That Sorts Itself",
        "mechanism": "visually_satisfying",
        "premise": "A grid of scattered files sorts itself into perfect order, one comparison at a time, so you can watch order appear from chaos.",
        "demonstration": "Press Shuffle, then Sort; every comparison and swap is drawn on screen, step by step, until the grid is ordered.",
        "visible_result": "A grid of numbered tiles moving into ascending order, with a comparison counter.",
        "narration": [
            "This is my desktop after a long week.",
            "Everything is out of order.",
            "I will let an algorithm fix it.",
            "Watch each step.",
            "Order from chaos.",
        ],
    },
]

PROMPT = """Write ONE self-contained HTML file that IS the demonstration for a short video.

TITLE: {title}
PREMISE: {premise}
DEMONSTRATION: {demonstration}
THE VIEWER SHOULD SEE: {visible_result}

Hard requirements:
- Exactly one HTML file. NO external scripts, styles, fonts, images, CDNs or network calls. Inline CSS and inline JavaScript only.
- ONE large control the presenter presses on camera, and ONE large visible result that changes when it is pressed.
- The result must be COMPUTED by the page. If the concept says the reels spin, they spin; if it says a counter counts, it counts; if it says the cursor jitters, it jitters. Never fake a result with static text.
- The page must work when opened straight from disk with no internet.
- Dark background #151515, high-contrast accent #D4ff45, system sans-serif, large readable type for a phone screen.
- Under 200 lines.
- A visible counter or status that proves something happened.

Return the HTML only, no markdown fences, no commentary."""


def _generate(model: str, prompt: str) -> str:
    body = json.dumps({
        "model": model,
        "system": "You write tiny, self-contained, entertaining web demonstrations. Return HTML only, no markdown.",
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {"num_predict": 4000, "temperature": 0.7},
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/generate", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=900).read()).get("response", "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/mission-015/evidence/workshop")
    ap.add_argument("--model", default=MODEL)
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    results = []
    for concept in CONCEPTS:
        raw = _generate(args.model, prompt_for(concept))
        html = strip_markdown(raw)
        gates = validate_demo(html)
        path = out / f"{concept['key']}.html"
        path.write_text(html, encoding="utf-8")
        results.append({"key": concept["key"], "title": concept["title"],
                        "mechanism": concept["mechanism"], "bytes": len(html),
                        "gates": gates, "ok": not gates})
        print(f"[{concept['key']}] {len(html)} bytes gates={gates}", flush=True)

    (out / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    failed = [r for r in results if not r["ok"]]
    if failed:
        raise SystemExit(f"workshop demos failed validation: {failed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
