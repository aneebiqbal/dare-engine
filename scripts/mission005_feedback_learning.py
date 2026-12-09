#!/usr/bin/env python3
"""Mission 005 Journey E: real feedback learning on Breakthrough Pulse.

A real creator account with a real channel and a real recommendation declines an
idea with a specific reason through the product, the bounded preference change is
verified, a subsequent discovery runs, the new recommendations are compared, and
the preference is reversed. Every decision goes through the authenticated API;
the creator is the existing test account, not the owner.

    CLIPDESK_API_URL=http://127.0.0.1:8020 .venv/bin/python \
        scripts/mission005_feedback_learning.py --out docs/mission-005/feedback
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

TERMINAL = {"done", "partially_completed", "budget_exhausted", "failed",
            "cancelled", "interrupted", "attention_required"}
USER = "mission003-breakthrough-pulse-39fd34"
TOPIC = "What can an old smartphone do that a new one cannot?"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run_research(client, channel_id: str, timeout: float) -> dict:
    interest = client.post(f"/me/channels/{channel_id}/interests", {"items": [{
        "label": TOPIC, "question": TOPIC, "research_questions": [TOPIC],
        "source": "mission-005-feedback",
    }]})["items"][0]
    started = client.post(f"/me/channels/{channel_id}/research", {
        "interest_id": interest["id"], "mode": "complete"})
    runs = started.get("runs") or [started]
    run = next((r for r in runs if r.get("run_id")), None)
    run_id = run["run_id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/me/channels/{channel_id}/research?limit=5")
        current = next((r for r in data["runs"] if r.get("id") == run_id), None)
        if current and current.get("status") in TERMINAL:
            return current
        time.sleep(4)
    return {}


def ideas_for(client, run_id: str) -> list[dict]:
    items = [i for i in client.get("/ideas")["items"] if i.get("run_id") == run_id]
    return sorted(items, key=lambda i: (i.get("editorial") or {}).get("score") or 0,
                  reverse=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=900.0)
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    client = dev_sign_in(USER)
    log(f"signed in as {USER} ({getattr(client, 'user_id', None)})")
    baseline = (client.get("/me/profile").get("profile") or {}).get("preferences")
    log(f"baseline preferences: {json.dumps(baseline)}")

    channels = client.get("/me/channels")["items"]
    channel = next((c for c in channels if c.get("display_name") == "Breakthrough Pulse"),
                   channels[0] if channels else None)
    if channel is None:
        raise SystemExit("no channel for this creator")
    channel_id = channel["id"]
    log(f"channel {channel.get('display_name')!r} id={channel_id}")

    # Baseline: the channel's existing real recommendation.
    existing = sorted(client.get("/ideas")["items"],
                      key=lambda i: (i.get("editorial") or {}).get("score") or 0,
                      reverse=True)
    ideas1 = [{"id": i["id"], "title": i.get("title"),
               "score": (i.get("editorial") or {}).get("score"),
               "run_id": i.get("run_id")} for i in existing]
    log(f"baseline recommendations: {len(ideas1)}")
    for i in ideas1[:4]:
        log(f"  - {i['title']} score={i['score']}")

    if not ideas1:
        (out / "feedback.json").write_text(json.dumps({
            "error": "no baseline recommendation", "baseline": baseline}, indent=2))
        return 1

    target = ideas1[0]
    reason = "too_difficult_to_produce"
    fb = client.post(f"/ideas/{target['id']}/feedback", {"reason": reason})
    prefs = fb.get("preferences") or {}
    log(f"declined {target['title']!r} reason={reason}")
    log(f"preferences after feedback: {json.dumps(prefs)}")

    second = run_research(client, channel_id, args.timeout)
    ideas2 = [{"id": i["id"], "title": i.get("title"),
               "score": (i.get("editorial") or {}).get("score")}
              for i in ideas_for(client, second.get("run_id") or second.get("id"))]
    log(f"subsequent discovery: {second.get('status')} new ideas={len(ideas2)}")
    for i in ideas2[:4]:
        log(f"  - {i['title']} score={i['score']}")

    reversed_ = client.call("PUT", "/me/profile", {"preferences": "reset"})
    prefs_after = reversed_.get("profile", {}).get("preferences")
    log(f"after reset: {json.dumps(prefs_after)}")

    report = {
        "creator": USER,
        "channel_id": channel_id,
        "baseline_preferences": baseline,
        "baseline_recommendations": ideas1,
        "declined": {"id": target["id"], "title": target["title"],
                     "score": target["score"], "reason": reason},
        "preferences_after_feedback": prefs,
        "subsequent_run": {"run_id": second.get("run_id") or second.get("id"),
                           "status": second.get("status"),
                           "counters": second.get("counters") or {},
                           "ideas": ideas2},
        "preferences_after_reset": prefs_after,
    }
    (out / "feedback.json").write_text(json.dumps(report, indent=2, default=str))
    log(f"wrote {out / 'feedback.json'}")
    ok = bool(prefs.get("adjustments")) and not (prefs_after or {}).get("adjustments")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
