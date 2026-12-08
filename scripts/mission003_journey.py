#!/usr/bin/env python3
"""Mission 003 certification journey: persona -> research -> opportunity ->
concepts -> script -> production package, driven through the real creator API.

    CLIPDESK_API_URL=http://127.0.0.1:8020 \
      .venv/bin/python scripts/mission003_journey.py \
        --name breakthrough-pulse \
        --channel-ref https://www.youtube.com/channel/UCq1kQ6Chn7rkr6EteHhINUA \
        --topic "Repurposing old smartphones" \
        --interest "What can an old smartphone do that a new one cannot?" \
        --mode complete \
        --out docs/mission-003/breakthrough-pulse

Everything reported comes from the API's own run counters and stored rows. A
run that does not finish is reported as unfinished; nothing is labelled a
deliverable unless the API returned a stored script and package.
"""
from __future__ import annotations

import argparse
import json
import os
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


def _persona(name: str) -> dict:
    """The canonical Breakthrough Pulse brief (scripts/golden_configure.py).

    Kept in sync with that file so the runtime journey and the golden workspace
    describe the same creator. Values are the owner's brief, not model guesses.
    """
    if name != "breakthrough-pulse":
        return {}
    return {
        "channel_name": "Breakthrough Pulse",
        "tagline": "Technology. Tested Differently.",
        "niche": "Entertaining technology experiments",
        "category": "Science & Technology",
        "language": "English",
        "identity": "A curious solo creator who tests technology in ways nobody asked for.",
        "audience_segments": ["Curious non-engineers who enjoy technology",
                              "Fans of experiments and surprising results"],
        "personality": ["curious", "humorous", "playful", "surprising", "intelligent",
                        "visually entertaining", "accessible", "authentic"],
        "humor_style": "Situational: the joke is the experiment going sideways.",
        "storytelling": ["Cold open on the strangest moment", "Escalating rounds",
                         "A real discovery changes the plan", "Payoff viewers can repeat"],
        "narration_style": "Conversational first person, plain English, no lecturing.",
        "formats": ["Experiment", "Constraint challenge", "Revival of old tech",
                    "Curiosity investigation"],
        "preferred_duration": "8 to 14 minutes",
        "production_capabilities": ["Solo creator", "Existing desk setup",
                                    "Owned or free tools only",
                                    "Repeatable desk-and-screen shoots"],
        "production_resources": ["Solo creator", "Existing desk setup",
                                 "Owned or free tools only",
                                 "Repeatable desk-and-screen shoots"],
        "expertise": ["technology experiments", "solo video production",
                      "consumer hardware"],
        "format": "Experiment",
        "visual_identity": "Bright, clean desk-lab look; clear screen captures with zooms.",
        "interests": ["AI and unusual experiments",
                      "Forgotten technology and internet curiosities",
                      "Gaming technology and digital discoveries",
                      "Software, filmmaking and creative engineering"],
        "dislikes": ["generic tutorials", "AI news summaries",
                     "repetitive software comparisons",
                     "dark technical explanations", "recycled competitor titles"],
        "boundaries": ["No fabricated results or sources",
                       "No bypassing access restrictions",
                       "No expensive gear, travel or crew"],
        "growth_objectives": ["One fully prepared video at a time",
                              "A recognisable 'tested differently' format"],
    }


def _strategy(name: str) -> dict:
    if name != "breakthrough-pulse":
        return {}
    return {
        "source": "creator_brief",
        "positioning": "Technology. Tested Differently. Entertaining technology "
                       "experiments, original challenges, surprising discoveries and "
                       "accessible creative engineering.",
        "content_pillars": ["AI and unusual experiments",
                            "Forgotten technology and internet curiosities",
                            "Gaming technology and digital discoveries",
                            "Software, filmmaking and creative engineering"],
        "goals": ["One fully prepared video at a time",
                  "A recognisable 'tested differently' format"],
        "publishing": "One complete production package at a time; quality over volume.",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--channel-ref", default="")
    ap.add_argument("--display-name", default="")
    ap.add_argument("--topic", required=True)
    ap.add_argument("--keywords", default="")
    ap.add_argument("--interest", default="")
    ap.add_argument("--mode", default="complete")
    ap.add_argument("--timeout", type=float, default=1800.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--persona-file", default="",
                    help="JSON with {persona: {}, strategy: {}} for a test persona")
    args = ap.parse_args()

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    client = dev_sign_in(f"mission003-{args.name}-{uuid.uuid4().hex[:6]}")
    user_id = getattr(client, "user_id", None)
    log(f"signed in as {user_id}")

    persona = _persona(args.name)
    strategy = _strategy(args.name)
    if args.persona_file:
        loaded = json.loads((ROOT / args.persona_file).read_text())
        persona = loaded.get("persona") or {}
        strategy = loaded.get("strategy") or {}
    channel_payload = {
        "ref": args.channel_ref,
        "display_name": args.display_name or None,
        "allow_draft": True,
    }
    if persona:
        channel_payload["persona"] = persona
        channel_payload["strategy"] = strategy
    channel = client.post("/me/channels", channel_payload)
    channel_id = channel["id"]
    log(f"channel {channel.get('display_name')} id={channel_id} "
        f"persona_version={channel.get('persona_version')}")

    interest_label = args.interest or args.topic
    interests = client.post(f"/me/channels/{channel_id}/interests", {"items": [{
        "label": interest_label,
        "question": interest_label,
        "research_questions": [args.topic],
        "source": "mission-003",
    }]})["items"]
    interest_id = interests[0]["id"]
    log(f"interest {interest_label!r} id={interest_id}")

    started = client.post(f"/me/channels/{channel_id}/research", {
        "interest_id": interest_id, "mode": args.mode})
    runs = started.get("runs") or [started]
    run = next((r for r in runs if r.get("run_id")), None)
    if not run:
        raise SystemExit(f"no run started: {started}")
    run_id = run["run_id"]
    topic_id = run.get("topic_id")
    log(f"run {run_id} topic={args.topic!r} mode={args.mode}")

    deadline = time.time() + args.timeout
    last = None
    while time.time() < deadline:
        data = client.get(f"/me/channels/{channel_id}/research?limit=5")
        current = next((r for r in data["runs"] if r.get("id") == run_id), None)
        if current is None:
            time.sleep(3)
            continue
        key = (current.get("status"), current.get("stage"), current.get("detail"))
        if key != last:
            log(f"{current.get('status')} {current.get('stage')} | "
                f"{(current.get('detail') or '')[:110]}")
            last = key
        if current.get("status") in TERMINAL:
            break
        time.sleep(4)

    data = client.get(f"/me/channels/{channel_id}/research?limit=5&full=1")
    current = next((r for r in data["runs"] if r.get("id") == run_id), {})
    counters = current.get("counters") or {}
    ideas = [i for i in client.get("/ideas")["items"] if i.get("run_id") == run_id]
    deliverables = []
    for idea in ideas:
        detail = client.get(f"/ideas/{idea['id']}")
        deliverables.append({
            "id": idea["id"],
            "title": idea.get("title"),
            "score": (idea.get("editorial") or {}).get("score"),
            "script_state": detail.get("script_state"),
            "readiness": detail.get("readiness"),
            "package_state": detail.get("package_state"),
            "script": detail.get("script"),
            "claims": detail.get("claims"),
            "plan": detail.get("script_plan"),
            "package": detail.get("package"),
            "shorts": detail.get("shorts"),
        })

    report = {
        "journey": args.name,
        "channel_id": channel_id,
        "topic_id": topic_id,
        "run_id": run_id,
        "status": current.get("status"),
        "stage": current.get("stage"),
        "counters": counters,
        "stage_seconds": counters.get("stage_seconds"),
        "demand_counts": counters.get("demand_counts"),
        "demand_signals": counters.get("demand_signals"),
        "coverage": counters.get("coverage"),
        "source_plan": current.get("source_plan"),
        "sources_skipped": current.get("sources_skipped"),
        "ideas": deliverables,
        "result": current.get("result") if isinstance(current.get("result"), dict) else {},
    }
    (out / "journey.json").write_text(json.dumps(report, indent=2, default=str))
    log(f"wrote {out / 'journey.json'} status={current.get('status')} "
        f"ideas={len(deliverables)}")
    for item in deliverables:
        log(f"  - {item['title']} | score {item['score']} | "
            f"script {item['script_state']} | package {item['package_state']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
