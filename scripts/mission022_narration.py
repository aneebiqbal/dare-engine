#!/usr/bin/env python3
"""Mission 022: natural narration lines for the five selected experiences.

One bounded model call writes short, conversational lines for each concept:
an exact line, a simpler line, a shortest line, talking points, and an Urdu
line where the language is actually supported. The owner records in English;
Urdu is offered as an option, never invented as a translation of record.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_narration.py \
        --candidates docs/mission-022/evidence/creative-discovery/candidates.json \
        --critic docs/mission-022/evidence/creative-discovery/critic.json \
        --out docs/mission-022/evidence/narration.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen3.6:35b-mlx"

SYSTEM = """You write natural spoken lines for a solo creator's short tech
videos. One thought per line. Conversational, not scripted. No forced jokes, no
artificial enthusiasm, no statistics. The creator prefers to record first and
decide what to say afterwards, so the lines are optional aids.

Answer with JSON only."""

USER = """For each of these __COUNT__ video concepts, write optional narration.

For each return:
- exact: one short conversational line (max 14 words)
- simpler: the same thought in plainer words (max 10 words)
- shortest: the fewest words that still make sense (max 6 words)
- talking_points: 2 to 3 short bullets the creator can say
- urdu: one natural Urdu line, or null if the concept has no natural Urdu form
- mixed: one natural Urdu-English mixed line, or null

CONCEPTS JSON:
__CANDIDATES__

Return a JSON array of __COUNT__ objects. No prose, no markdown."""


def ask(prompt: str) -> str:
    body = json.dumps({
        "model": MODEL, "system": SYSTEM, "prompt": prompt,
        "stream": False, "think": False,
        "options": {"num_predict": 4000, "temperature": 0.6},
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/generate", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=1200).read()).get("response", "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--critic", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    candidates = json.loads(pathlib.Path(args.candidates).read_text(encoding="utf-8"))
    selection = json.loads(pathlib.Path(args.critic).read_text(encoding="utf-8"))["selection"]
    picks = []
    for role in ("A", "B", "C", "D", "E"):
        pick = selection.get(role)
        if pick:
            picks.append({"role": role, "index": int(pick["index"]),
                          "title": pick["title"],
                          **candidates[int(pick["index"])]})
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prompt = (USER.replace("__COUNT__", str(len(picks)))
                  .replace("__CANDIDATES__", json.dumps(picks, ensure_ascii=False)))
    raw = ask(prompt)
    out.with_suffix(".raw.txt").write_text(raw, encoding="utf-8")
    match = re.search(r"\[.*\]", raw, re.S)
    if not match:
        raise SystemExit("the model did not return JSON")
    lines = json.loads(match.group(0))
    for pick, line in zip(picks, lines):
        pick["narration"] = line
    out.write_text(json.dumps(lines, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(lines, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
