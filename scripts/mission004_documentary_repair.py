#!/usr/bin/env python3
"""Repair the blocked documentary script through the real product API.

Edits the spoken sentences the claim review flagged (unsupported or subjective),
persists the edit as a creator version, then re-runs Verify claims and reports
the resulting readiness. Nothing is fabricated: the claims are re-extracted
from the edited script and re-checked against the stored evidence.

    CLIPDESK_API_URL=http://127.0.0.1:8020 .venv/bin/python \
        scripts/mission004_documentary_repair.py \
        --user mission003-documentary-847d46 \
        --idea-id 21902dd3-5032-47ac-8805-4995be373618
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))
from helpers import dev_sign_in  # noqa: E402

REWRITES = {
    "The eraser slips right off when you need it most.":
        "Why does the eraser slip right off when you need it most?",
    "This creates the structural trap I mentioned.":
        "That crimp is the whole trick.",
    "Every step here ensures that the final product feels balanced in your hand.":
        "This is where precision matters.",
    "The hidden engineering of that tiny ring solves a problem most people ignore.":
        "The hidden engineering of that tiny ring is easy to ignore.",
}


def rewrite(script: dict) -> tuple[dict, list[str]]:
    out = json.loads(json.dumps(script))
    applied = []
    for old, new in REWRITES.items():
        hit = False
        for field in ("hook", "why_now", "payoff"):
            if old in (out.get(field) or ""):
                out[field] = out[field].replace(old, new, 1)
                hit = True
        for beat in out.get("narrative") or []:
            if old in (beat.get("narration") or ""):
                beat["narration"] = beat["narration"].replace(old, new, 1)
                hit = True
        if hit:
            applied.append(old)
    return out, applied


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--timeout", type=float, default=600.0)
    args = ap.parse_args()

    client = dev_sign_in(args.user)
    idea = client.get(f"/ideas/{args.idea_id}")
    script = idea.get("script") or {}
    print(f"before: readiness={idea.get('readiness')} "
          f"blocking={len(idea.get('blocking_claims') or [])} "
          f"words={script.get('word_count')}")

    new_script, applied = rewrite(script)
    print(f"applied {len(applied)} rewrite(s)")
    if applied:
        patched = client.patch(f"/ideas/{args.idea_id}", {"script": new_script})
        print(f"patched -> version {patched.get('current_version')}")

    out = client.post(f"/ideas/{args.idea_id}/studio/verify-claims", {})
    print("verify-claims:", json.dumps(out.get("studio") or out)[:160])

    deadline = time.time() + args.timeout
    last = None
    while time.time() < deadline:
        st = client.get(f"/ideas/{args.idea_id}/studio")
        studio = st.get("studio") or {}
        key = (studio.get("state"), studio.get("stage"), st.get("claims"))
        if key != last:
            print(f"[{time.strftime('%H:%M:%S')}] studio={studio.get('state')} "
                  f"stage={studio.get('stage')} claims={st.get('claims')}")
            last = key
        if studio.get("state") in ("done", "failed", None):
            break
        time.sleep(4)

    idea = client.get(f"/ideas/{args.idea_id}")
    report = {
        "idea_id": args.idea_id,
        "title": idea.get("title"),
        "readiness": idea.get("readiness"),
        "blocking_claims": idea.get("blocking_claims"),
        "script_state": idea.get("script_state"),
        "package_state": idea.get("package_state"),
        "word_count": (idea.get("script") or {}).get("word_count"),
        "current_version": idea.get("current_version"),
    }
    print(json.dumps(report, indent=2))
    return 0 if idea.get("readiness") in (
        "READY_WITH_VERIFIED_CLAIMS",
        "READY_WITH_CREATOR_VERIFIED_INFORMATION",
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
