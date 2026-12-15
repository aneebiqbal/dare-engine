#!/usr/bin/env python3
"""Mission 022: five genuinely differentiated creative packages.

Each package is one experience a creator can actually film. The authorized local
model writes ONE self-contained HTML demonstration for each; the deterministic
gates in :mod:`app.workshop` validate it, and a bounded repair loop asks the
model to satisfy the same contract rather than relaxing it. Nothing here is
executed on the server: the page runs only in the creator's browser.

    PYTHONPATH=api /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_workshop.py --out docs/mission-022/evidence/packages

The five mechanisms are deliberately different: an invention, a discovery, a
challenge, an experiment and a transformation. No two share a creative
mechanism, and each answers "what does the viewer actually see".
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app.workshop import (REPAIR_ATTEMPTS, prompt_for, repair_prompt,  # noqa: E402
                          strip_markdown, validate_demo)

MODEL = "qwen3.6:35b-mlx"
OLLAMA = "http://127.0.0.1:11434"

# A. Entertaining software invention.
# B. Surprising technology discovery.
# C. Visual challenge.
# D. Useful experiment.
# E. Satisfying transformation.
CONCEPTS = [
    {
        "key": "meeting_multiplier",
        "category": "A. entertaining software invention",
        "title": "The Button That Turns Your Email Into a Meeting",
        "premise": "A fake “Send email” button that, instead of sending anything, "
                   "schedules a calendar meeting — and every attendee replies by "
                   "scheduling a smaller meeting about the meeting.",
        "demonstration": "Press SEND. A calendar invite appears. Press it again and "
                         "each attendee spawns a follow-up meeting, recursively, until "
                         "the calendar grid is full of meetings about meetings.",
        "visible_result": "A calendar grid that fills with nested meeting cards and a "
                          "counter of how many meetings one email created.",
        "why_it_interests": "Everyone has lived the meeting-about-a-meeting absurdity; "
                            "the joke lands instantly and escalates on screen.",
        "payoff": "The calendar is completely full of meetings about meetings.",
        "filmable": True, "face_camera": False, "narration": "minimal",
    },
    {
        "key": "ghost_keys",
        "category": "B. surprising technology discovery",
        "title": "The Keys You Thought You Pressed",
        "premise": "A live typing visualiser that shows two rows of keys: the keys you "
                   "intended to press and the keys the computer actually registered, so "
                   "you can watch your own dropped and duplicated keystrokes happen.",
        "demonstration": "Type the sentence on screen. The intended row lights up as you "
                         "type; the registered row lights up only when the browser really "
                         "receives the key, and a ghost counter counts the differences.",
        "visible_result": "Two rows of key caps with a live ghost counter and a replay of "
                          "the exact moment a key was lost.",
        "why_it_interests": "It makes an invisible everyday failure visible; the viewer "
                            "starts checking their own typing.",
        "payoff": "A real, personal ghost count for a sentence the creator typed.",
        "filmable": True, "face_camera": False, "narration": "minimal",
    },
    {
        "key": "colour_outlier",
        "category": "C. visual challenge",
        "title": "The Colour That Should Not Exist",
        "premise": "A grid of tiles that all look identical except one, which is a "
                   "slightly different shade. Find it before the timer runs out.",
        "demonstration": "Press Start. A 12x12 grid of near-identical colours appears with "
                         "a 15-second timer. Click the one tile that differs; the grid "
                         "generates a harder round after each success.",
        "visible_result": "A visible timer, a round counter, a misses counter, and a "
                          "clear win or lose state with the odd tile revealed.",
        "why_it_interests": "Instant, universal, competitive; the viewer plays along at "
                            "home and wants to beat the creator.",
        "payoff": "A genuine win or a genuine miss with the odd tile revealed.",
        "filmable": True, "face_camera": False, "narration": "none",
    },
    {
        "key": "tab_hunt",
        "category": "D. useful experiment",
        "title": "How Many Browser Tabs Can You Actually Search?",
        "premise": "A fake browser tab bar that measures how long it takes to find one "
                   "specific tab, then repeats with more tabs and plots the real curve.",
        "demonstration": "Press Start. A row of fake tabs appears; one is named as the "
                         "target. Click it as fast as you can. The page adds more tabs "
                         "each round and draws a live time-versus-tabs graph.",
        "visible_result": "A measured time per round and a line graph of search time "
                          "against tab count, with the creator's own best and worst.",
        "why_it_interests": "It turns a universal annoyance into a real measurement with "
                            "a payoff graph.",
        "payoff": "A real graph showing the creator's search time getting worse.",
        "filmable": True, "face_camera": False, "narration": "minimal",
    },
    {
        "key": "run_on_surgeon",
        "category": "E. satisfying transformation",
        "title": "The Run-On Sentence Surgeon",
        "premise": "A wall of run-on text, with no spaces or punctuation, that a machine "
                   "cuts into clean sentences and paragraphs while you watch.",
        "demonstration": "Press Operate. The page scans the run-on text and, one cut at a "
                         "time, splits it into sentences and paragraphs, counting every cut "
                         "and showing a before/after.",
        "visible_result": "The text visibly reflowing into clean paragraphs, a live cut "
                          "counter, and a before/after toggle.",
        "why_it_interests": "Order from chaos; the transformation is legible and "
                            "immediately satisfying.",
        "payoff": "An unreadable wall of text becomes a clean, readable page.",
        "filmable": True, "face_camera": False, "narration": "minimal",
    },
]


def _generate(model: str, prompt: str) -> tuple[str, dict]:
    body = json.dumps({
        "model": model,
        "system": "You write tiny, self-contained, entertaining web demonstrations. "
                  "Return HTML only, no markdown.",
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {"num_predict": 4000, "temperature": 0.7},
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/generate", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    started = time.time()
    reply = json.loads(urllib.request.urlopen(req, timeout=900).read())
    return reply.get("response", ""), {
        "latency_seconds": round(time.time() - started, 2),
        "model": reply.get("model", model),
        "done_reason": reply.get("done_reason"),
        "prompt_eval_count": reply.get("prompt_eval_count"),
        "eval_count": reply.get("eval_count"),
    }


def build_demo(model: str, concept: dict) -> dict:
    """Generate, validate and bounded-repair one demonstration."""
    base = prompt_for(concept)
    first_gates: list[str] = []
    last_gates: list[str] = []
    raw = ""
    html = ""
    attempts = []
    for attempt in range(1, REPAIR_ATTEMPTS + 1):
        prompt = base if attempt == 1 else repair_prompt(base, html, last_gates)
        raw, meta = _generate(model, prompt)
        html = strip_markdown(raw)
        last_gates = validate_demo(html)
        attempts.append({"attempt": attempt, "gates": last_gates,
                         "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                         **meta})
        if not last_gates:
            break
        if not first_gates:
            first_gates = list(last_gates)
    return {
        "key": concept["key"],
        "title": concept["title"],
        "category": concept["category"],
        "premise": concept["premise"],
        "demonstration": concept["demonstration"],
        "visible_result": concept["visible_result"],
        "why_it_interests": concept["why_it_interests"],
        "payoff": concept["payoff"],
        "filmable": concept["filmable"],
        "face_camera": concept["face_camera"],
        "narration": concept["narration"],
        "ok": not last_gates,
        "attempts_used": len(attempts),
        "repaired": len(attempts) > 1 and not last_gates,
        "first_gates": first_gates,
        "final_gates": last_gates,
        "bytes": len(html),
        "attempts": attempts,
        "raw": raw,
        "html": html,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/mission-022/evidence/packages")
    ap.add_argument("--model", default=MODEL)
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    results = []
    for concept in CONCEPTS:
        result = build_demo(args.model, concept)
        (out / f"{concept['key']}.html").write_text(result["html"], encoding="utf-8")
        (out / f"{concept['key']}.raw.txt").write_text(result["raw"], encoding="utf-8")
        results.append(result)
        print(f"[{concept['key']}] {result['bytes']} bytes "
              f"attempts={result['attempts_used']} gates={result['final_gates']}",
              flush=True)

    (out / "summary.json").write_text(
        json.dumps([{k: v for k, v in r.items() if k not in ("raw", "html")}
                    for r in results], indent=2), encoding="utf-8")
    failed = [r for r in results if not r["ok"]]
    if failed:
        raise SystemExit(f"mission 022 demos failed validation: "
                         f"{[r['key'] for r in failed]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
