#!/usr/bin/env python3
"""Repair a stored script's blocking claims and re-review them offline.

Loads the real idea and its ranked evidence, applies a sentence rewritemap,
re-runs the deterministic claim review, and prints what is still blocking. The
persisted repair goes through the product API (PATCH + Verify claims); this
harness only designs and checks it.

    DATABASE_URL_DIRECT=postgresql://mac@127.0.0.1:5432/clipdesk_m3 \
    .venv/bin/python scripts/mission004_claims_repair.py \
        --idea-id 21902dd3-5032-47ac-8805-4995be373618
"""
from __future__ import annotations

import argparse
import importlib.util as ilu
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))
for src, name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                  (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if name not in sys.modules:
        spec = ilu.spec_from_file_location(name, src)
        mod = ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules[name] = mod
sys.path.insert(0, str(ROOT / "api"))

from app import claims as claim_plan, db, ideas, scripts  # noqa: E402

# Sentence rewrites: unsupported/subjective wording -> supported or clearly
# non-factual framing. Keys are exact spoken sentences.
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


def load_idea(idea_id: str) -> dict:
    rows = db.read(
        "SELECT id, title, status, script, claims, concept, topic_id, channel_id, "
        "claim_resolutions, current_version FROM video_ideas WHERE id = %s",
        (idea_id,),
    )
    if not rows:
        raise SystemExit("idea not found")
    (id_, title, status, script, claims, concept, topic_id, channel_id,
     resolutions, version) = rows[0]
    return {
        "id": str(id_), "title": title, "status": status, "script": script or {},
        "claims": claims or [], "concept": concept or {}, "topic_id": topic_id,
        "channel_id": channel_id, "claim_resolutions": resolutions or [],
        "current_version": version or 0,
    }


def rewrite(script: dict, mapping: dict) -> tuple[dict, list[str]]:
    out = json.loads(json.dumps(script))
    applied = []
    for old, new in mapping.items():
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


def review(idea: dict, script: dict) -> list[dict]:
    records, topic_name = ideas.review_records(idea)
    return claim_plan.review_script(
        script, records, topic_name=topic_name, concept=idea.get("concept") or {},
    )["claims"]


def show(claims: list[dict]) -> None:
    for c in claims:
        mark = "BLOCK" if c.get("status") in ("UNSUPPORTED", "DISPUTED") else " ok "
        src = ",".join(c.get("source_ids") or [])
        print(f"[{mark}] {c.get('status'):12} {c.get('text','')[:78]!r} src={src}")
        if c.get("status") in ("UNSUPPORTED", "DISPUTED"):
            print(f"        reason: {c.get('reason')}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--apply-rewrites", action="store_true")
    args = ap.parse_args()

    idea = load_idea(args.idea_id)
    print(f"idea {idea['id']} {idea['title']!r} version={idea['current_version']}")
    script = idea["script"]
    if args.apply_rewrites:
        script, applied = rewrite(script, REWRITES)
        print(f"applied {len(applied)} rewrite(s)")
    claims = review(idea, script)
    show(claims)
    blocking = [c for c in claims if c.get("status") in ("UNSUPPORTED", "DISPUTED")]
    print(f"\nblocking: {len(blocking)} / {len(claims)}")
    return 0 if not blocking else 1


if __name__ == "__main__":
    raise SystemExit(main())
