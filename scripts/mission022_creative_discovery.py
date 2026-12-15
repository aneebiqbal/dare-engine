#!/usr/bin/env python3
"""Mission 022 creative discovery: generate a bounded candidate set.

Asks the authorized local model for original, filmable experiences across a
diverse creative vocabulary, grounded in the owner's real shelf and recording
preferences. Writes the raw model evidence verbatim so the selection can be
audited.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_creative_discovery.py --out docs/mission-022/evidence/creative-discovery
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
GENERATOR = "qwen3.6:35b-mlx"
CRITIC = "qwen3.8:27b-mlx"

SYSTEM = """You are a creative producer for a solo technology creator. You invent
experiences that are worth showing on camera, not topics to talk about.

Rules that matter more than volume:
- The viewer must SEE something happen. A visible change, result or payoff.
- The creator films at a desk with one screen, no extra gear, no crew.
- 30 to 60 seconds. Preparation under 20 minutes.
- Speaking is optional and should be short; the screen should carry the idea.
- No generic AI news, no technical lectures, no list of topics.
- Every candidate must use a DIFFERENT creative mechanism. Do not reskin the
  same trick with a new noun.
- Reject anything whose result cannot be shown honestly.

Answer with JSON only."""

USER = """Invent 15 candidate video experiences for this creator.

OWNER CONTEXT:
- Films at a desk, screen recording is comfortable, face camera optional.
- 30-60 second videos, under 20 minutes of preparation.
- Prefers natural short narration or none; low improvisation.
- Already made (do NOT repeat or reskin these): a slot machine that refuses to
  pay out, a browser that will not forget you, a router treated like a pension
  fund, a $500 VFX tool against a free app, AI solving a 2011 forum plea,
  extracting 3D dance moves from a blurry video, coding with voice earbuds,
  a text-only game, a $0 AI film.

CREATIVE VOCABULARY to draw from (use many different ones): strange software
inventions, unexpected product behaviour, satisfying transformations, visual
experiments, technology misconceptions, interactive comedy, creative
challenges, clever automation, unexpected comparisons, everyday technology
frustrations, interesting discoveries, tiny engineering achievements,
impossible interfaces, visual puzzles, useful inventions with surprising
behaviour.

For each candidate return an object with exactly these keys:
- title: a specific, concrete title (not a topic)
- category: one of the vocabulary above
- mechanism: the single creative trick, in a few words
- premise: what the invention or experiment is
- demonstration: exactly what the creator does on screen
- viewer_sees: what the viewer watches happen, moment by moment
- payoff: the moment that makes it worth watching
- change: what visibly changes during the video
- creator_does: the physical actions (3 to 6 steps)
- face_camera: "required" | "optional" | "not_needed"
- narration: "none" | "minimal" | "some"
- prep_minutes: a number under 20
- why_interesting: one sentence a viewer would feel
- honest_result: what the result will actually be, with no invented outcome

Return a JSON array of 15 objects. No prose, no markdown."""


def _ask(model: str, system: str, user: str) -> str:
    body = json.dumps({
        "model": model,
        "system": system,
        "prompt": user,
        "stream": False,
        "think": False,
        "options": {"num_predict": 8000, "temperature": 0.8},
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/generate", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=1200).read()).get("response", "")


def parse_array(text: str) -> list[dict]:
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return []
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    return [item for item in value if isinstance(item, dict)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/mission-022/evidence/creative-discovery")
    args = ap.parse_args()
    out = pathlib.Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    raw = _ask(GENERATOR, SYSTEM, USER)
    (out / "generator-raw.txt").write_text(raw, encoding="utf-8")
    candidates = parse_array(raw)
    (out / "candidates.json").write_text(
        json.dumps(candidates, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"generated {len(candidates)} candidates", flush=True)
    for c in candidates:
        print(f"- [{c.get('category')}] {c.get('title')}", flush=True)
    return 0 if candidates else 1


if __name__ == "__main__":
    raise SystemExit(main())
