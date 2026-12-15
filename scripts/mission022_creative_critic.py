#!/usr/bin/env python3
"""Mission 022 independent creative critic.

A different local model scores the generated candidates against the mission's
creative-quality gate and selects five genuinely differentiated concepts.
The output records the scores and the reasons, not just the winners.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_creative_critic.py \
        --candidates docs/mission-022/evidence/creative-discovery/candidates.json \
        --out docs/mission-022/evidence/creative-discovery/critic.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
CRITIC = "qwen3.8:27b-mlx"

SYSTEM = """You are an independent creative critic for a solo technology
channel. You are skeptical and specific. You separate research confidence from
watchability. You reject ideas that are technically impressive but boring to
watch, and ideas whose result cannot be shown honestly.

Answer with JSON only."""

USER = """Score these __COUNT__ candidate video experiences for the mission's
creative gate, then select exactly five.

CANDIDATES JSON:
__CANDIDATES__

The creator: films at a desk, one screen, 30-60 seconds, under 20 minutes
preparation, natural short narration or none, no extra gear.

Score each candidate 0-10 on: immediate_visual_interest, understandable_premise,
originality, curiosity, entertainment, genuine_payoff, relatability, filmability,
speaking_difficulty (10 = no speaking needed), preparation_effort (10 = almost
none), editing_feasibility, audience_relevance.

Then select exactly five, one for each role:
- A: entertaining software invention
- B: surprising technology discovery
- C: visual challenge
- D: useful experiment
- E: satisfying transformation

Requirements for the five: at least three filmable with existing equipment, at
least three work without face camera, at least two need minimal narration, and
all five must use clearly different creative mechanisms. Do not pick a candidate
just to fill a quota; if one role has no strong candidate, say null for it.

Return JSON:
{candidates: [{index, title, scores: {..}, total, watchable, reject_reason}],
 selection: {A: {index, title, why} | null, B: .., C: .., D: .., E: ..},
 differentiated: true|false,
 notes: a short honest paragraph}"""


def _ask(model: str, system: str, user: str) -> str:
    body = json.dumps({
        "model": model,
        "system": system,
        "prompt": user,
        "stream": False,
        "think": False,
        "options": {"num_predict": 8000, "temperature": 0.4},
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/generate", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=1200).read()).get("response", "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    candidates = json.loads(pathlib.Path(args.candidates).read_text(encoding="utf-8"))
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    prompt = (USER.replace("__COUNT__", str(len(candidates)))
                  .replace("__CANDIDATES__", json.dumps(candidates, ensure_ascii=False)))
    raw = _ask(CRITIC, SYSTEM, prompt)
    (out.with_suffix(".raw.txt")).write_text(raw, encoding="utf-8")
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise SystemExit("the critic did not return JSON")
    value = json.loads(match.group(0))
    value["candidate_count"] = len(candidates)
    value["critic_model"] = CRITIC
    out.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(value.get("selection", {}), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
