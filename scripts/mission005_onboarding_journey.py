#!/usr/bin/env python3
"""Mission 005 Journey A: a brand-new planned channel, minimal input.

Drives the real onboarding endpoints (categories -> niches -> questions ->
scenarios -> persona), persists the draft, creates the channel from the
generated persona, then starts a real research run so the persona is proven to
drive personalized discovery. Every value printed comes from the API.

    CLIPDESK_API_URL=http://127.0.0.1:8020 .venv/bin/python \
        scripts/mission005_onboarding_journey.py --out docs/mission-005/onboarding
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))
from helpers import dev_sign_in  # noqa: E402

TERMINAL = {"done", "partially_completed", "budget_exhausted", "failed",
            "cancelled", "interrupted", "attention_required"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=1500.0)
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    client = dev_sign_in(f"mission005-onboarding-{uuid.uuid4().hex[:6]}")
    log(f"signed in as {getattr(client, 'user_id', None)}")

    cats = client.get("/onboarding/categories")["categories"]
    cat = next(c for c in cats if c["id"] == "technology")
    log(f"category {cat['label']!r} with {len(cat['niches'])} niches")

    niches = client.post("/onboarding/niches", {
        "category": "technology",
        "selected": ["Home lab and self-hosting", "Open-source projects"],
    })
    log(f"niches: curated={len(niches.get('niches') or [])} "
        f"ai_status={niches.get('ai_status')}")

    questions = client.post("/onboarding/questions", {
        "category": "technology",
        "answers": {
            "weekly_time": "2_to_4_hours",
            "production_setup": "desk_only",
            "experience": "some_experience",
        },
    })
    log(f"questions: {len(questions.get('questions') or [])} curated, "
        f"unknown={questions.get('unknown')}")

    scenarios = client.post("/onboarding/scenarios", {
        "category": "technology",
        "niches": ["home-lab-self-hosting", "open-source-projects"],
        "answers": {"weekly_time": "2_to_4_hours", "production_setup": "desk_only"},
    })
    log(f"scenarios: curated={len(scenarios.get('scenarios') or [])} "
        f"ai_status={scenarios.get('ai_status')}")

    persona_res = client.post("/onboarding/persona", {
        "category": "technology",
        "niches": ["home-lab-self-hosting", "open-source-projects"],
        "answers": {
            "weekly_time": "2_to_4_hours",
            "production_setup": "desk_only",
            "experience": "some_experience",
        },
        "channel_name": "Weekend Homelab",
               "channel_public": {"display_name": "Weekend Homelab"},
    })
    persona = persona_res.get("persona") or {}
    interests = persona_res.get("interests") or []
    log(f"persona fields={len(persona)} interests={len(interests)} "
        f"ai_status={persona_res.get('ai_status')}")
    draft = client.call("PUT", "/onboarding/draft", {"state": {
        "category": "technology", "persona": persona, "interests": interests,
        "channel_name": "Weekend Homelab",
    }})
    log(f"draft saved: {bool(draft)}")

    channel = client.post("/me/channels", {
        "display_name": "Weekend Homelab",
        "allow_draft": True,
        "persona": persona,
        "strategy": {"source": "onboarding", "positioning": "Weekend homelab projects"},
    })
    channel_id = channel["id"]
    log(f"channel {channel.get('display_name')!r} id={channel_id} "
        f"persona_version={channel.get('persona_version')}")

    interest = client.post(f"/me/channels/{channel_id}/interests", {"items": [{
        "label": "Self-hosted home services",
        "question": "What can a cheap home server do that the cloud cannot?",
        "research_questions": ["Home lab self hosting for a small apartment"],
        "source": "mission-005-onboarding",
    }]})["items"][0]
    log(f"interest {interest['label']!r} id={interest['id']}")

    started = client.post(f"/me/channels/{channel_id}/research", {
        "interest_id": interest["id"], "mode": "complete"})
    runs = started.get("runs") or [started]
    run = next((r for r in runs if r.get("run_id")), None)
    run_id = run["run_id"]
    log(f"run {run_id}")

    deadline = time.time() + args.timeout
    last = None
    while time.time() < deadline:
        data = client.get(f"/me/channels/{channel_id}/research?limit=5")
        current = next((r for r in data["runs"] if r.get("id") == run_id), None)
        if current is None:
            time.sleep(3)
            continue
        key = (current.get("status"), current.get("stage"))
        if key != last:
            log(f"{current.get('status')} {current.get('stage')} | "
                f"{(current.get('detail') or '')[:100]}")
            last = key
        if current.get("status") in TERMINAL:
            break
        time.sleep(4)

    data = client.get(f"/me/channels/{channel_id}/research?limit=5&full=1")
    current = next((r for r in data["runs"] if r.get("id") == run_id), {})
    ideas = [i for i in client.get("/ideas")["items"] if i.get("run_id") == run_id]
    report = {
        "channel_id": channel_id,
        "persona": persona,
        "interests": interests,
        "scenarios": scenarios.get("scenarios") or [],
        "questions": questions.get("questions") or [],
        "run_id": run_id,
        "status": current.get("status"),
        "counters": current.get("counters") or {},
        "ideas": [{"id": i["id"], "title": i.get("title"),
                   "score": (i.get("editorial") or {}).get("score")}
                  for i in ideas],
    }
    (out / "onboarding.json").write_text(json.dumps(report, indent=2, default=str))
    log(f"wrote {out / 'onboarding.json'} status={current.get('status')} "
        f"ideas={len(ideas)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
