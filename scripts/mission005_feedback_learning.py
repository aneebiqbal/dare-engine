#!/usr/bin/env python3
"""Mission 005 Journey E: real feedback learning, then reversal.

A fixed creator identity creates a channel, gets real recommendations, declines
one with a specific reason through the product, verifies the bounded preference
change, runs a second discovery and inspects how the ranking moved, then
reverses the preference. Nothing is impersonated: the creator is a test account
and every decision goes through the authenticated API.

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
USER = "mission005-feedback-lab"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run_research(client, channel_id: str, interest_label: str, timeout: float) -> dict:
    interest = client.post(f"/me/channels/{channel_id}/interests", {"items": [{
        "label": interest_label,
        "question": interest_label,
        "research_questions": [interest_label],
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
    if channels:
        channel_id = channels[0]["id"]
        log(f"reusing channel {channels[0].get('display_name')!r}")
    else:
        ch = client.post("/me/channels", {
            "display_name": "Feedback Lab",
            "allow_draft": True,
            "persona": {"niche": "Practical software workflows",
                        "interests": ["software workflows", "productivity"],
                        "formats": ["Experiment", "Curiosity investigation"]},
            "strategy": {"source": "test", "positioning": "Practical software workflows"},
        })
        channel_id = ch["id"]
        log(f"created channel {ch.get('display_name')!r}")

    first = run_research(client, channel_id, "Everyday software workflows", args.timeout)
    ideas1 = [i for i in client.get("/ideas")["items"]
              if i.get("run_id") == first.get("id") or i.get("run_id") == first.get("run_id")]
    ideas1 = sorted(ideas1, key=lambda i: (i.get("editorial") or {}).get("score") or 0,
                    reverse=True)
    log(f"first discovery: {first.get('status')} ideas={len(ideas1)}")
    for i in ideas1[:4]:
        log(f"  - {i.get('title')} score={(i.get('editorial') or {}).get('score')}")

    if not ideas1:
        (out / "feedback.json").write_text(json.dumps({
            "error": "no ideas from the first discovery", "first": first}, indent=2))
        return 1

    target = ideas1[0]
    reason = "too_difficult_to_produce"
    fb = client.post(f"/ideas/{target['id']}/feedback", {"reason": reason})
    prefs = fb.get("preferences") or {}
    log(f"declined {target.get('title')!r} reason={reason}")
    log(f"preferences after: {json.dumps(prefs)}")

    second = run_research(client, channel_id, "Unusual software and creative tools", args.timeout)
    ideas2 = [i for i in client.get("/ideas")["items"]
              if i.get("run_id") == second.get("id") or i.get("run_id") == second.get("run_id")]
    ideas2 = sorted(ideas2, key=lambda i: (i.get("editorial") or {}).get("score") or 0,
                    reverse=True)
    log(f"second discovery: {second.get('status')} ideas={len(ideas2)}")
    for i in ideas2[:4]:
        log(f"  - {i.get('title')} score={(i.get('editorial') or {}).get('score')}")

    reversed_ = client.call("PUT", "/me/profile", {"preferences": "reset"})
    prefs_after = reversed_.get("profile", {}).get("preferences")
    log(f"after reset: {json.dumps(prefs_after)}")

    report = {
        "creator": USER,
        "channel_id": channel_id,
        "baseline_preferences": baseline,
        "declined": {"id": target["id"], "title": target.get("title"),
                     "score": (target.get("editorial") or {}).get("score"),
                     "reason": reason},
        "preferences_after_feedback": prefs,
        "first_run": {"run_id": first.get("run_id") or first.get("id"),
                      "status": first.get("status"),
                      "ideas": [{"title": i.get("title"),
                                 "score": (i.get("editorial") or {}).get("score")}
                                for i in ideas1]},
        "second_run": {"run_id": second.get("run_id") or second.get("id"),
                       "status": second.get("status"),
                       "ideas": [{"title": i.get("title"),
                                  "score": (i.get("editorial") or {}).get("score")}
                                 for i in ideas2]},
        "preferences_after_reset": prefs_after,
    }
    (out / "feedback.json").write_text(json.dumps(report, indent=2, default=str))
    log(f"wrote {out / 'feedback.json'}")
    ok = bool(prefs.get("adjustments")) and not (prefs_after or {}).get("adjustments")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
