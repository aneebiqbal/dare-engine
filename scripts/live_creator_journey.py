"""Run one fresh live creator research journey and print measured evidence.

    DATABASE_URL=... CLIPDESK_API_URL=http://127.0.0.1:18000 \
      .venv/bin/python scripts/live_creator_journey.py --topic "Software productivity"

Requires the API to be running against the local model (not `recorded`), so the
output is real generation rather than a labelled sample. Stage timings come from
`research_runs.counters`; nothing here fabricates a result.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))

from helpers import dev_sign_in  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", required=True)
    parser.add_argument("--keywords", default="")
    parser.add_argument("--display-name", default="Live Journey Creator")
    parser.add_argument("--expertise", default="software engineering")
    parser.add_argument("--interests", default="developer tools")
    parser.add_argument("--audience", default="developers")
    args = parser.parse_args()

    client = dev_sign_in("admin")
    client.call("PUT", "/me/profile", {
        "display_name": args.display_name,
        "expertise": [e.strip() for e in args.expertise.split(",") if e.strip()],
        "interests": [i.strip() for i in args.interests.split(",") if i.strip()],
        "audience": args.audience,
        "language": "en",
        "region": "global",
        "research_timezone": "UTC",
        "research_hour": 0,
        "daily_research_enabled": False,
    })
    topics = client.get("/admin/topics")["items"]
    topic = next((t for t in topics if t["name"] == args.topic), None)
    if topic is None:
        topic = client.post("/admin/topics", {
            "name": args.topic,
            "categories": ["technology"],
            "keywords": [k.strip() for k in args.keywords.split(",") if k.strip()],
            "region": "global",
            "language": "en",
        })
    started = client.post(f"/admin/topics/{topic['id']}/research", {})
    run_id = started["run_id"]
    print(f"run {run_id} topic={topic['name']}", flush=True)
    last = None
    deadline = time.time() + 1800
    while time.time() < deadline:
        run = client.get(f"/admin/research-runs/{run_id}")
        key = (run["status"], run["stage"], run.get("detail"))
        if key != last:
            print(time.strftime("%H:%M:%S"), run["status"], run["stage"],
                  "|", (run.get("detail") or "")[:100], flush=True)
            last = key
        if run["status"] in ("done", "partially_completed", "budget_exhausted",
                             "failed", "cancelled", "interrupted"):
            break
        time.sleep(4)
    run = client.get(f"/admin/research-runs/{run_id}")
    counters = run.get("counters") or {}
    print(json.dumps({
        "run_id": run_id,
        "status": run["status"],
        "counters": counters,
        "stage_seconds": counters.get("stage_seconds"),
        "latency_ms": (run.get("result") or {}).get("latency_ms"),
        "error": run.get("error"),
    }, indent=2))
    ideas = [i for i in client.get("/ideas")["items"] if i.get("run_id") == run_id]
    for idea in ideas:
        claims = idea.get("claims") or []
        unsupported = sum(1 for c in claims if c.get("status") in ("UNSUPPORTED", "DISPUTED"))
        detail = client.get(f"/ideas/{idea['id']}")
        print(f"IDEA {idea['title']} | score {idea.get('editorial', {}).get('score')} | "
              f"claims {len(claims)} unsupported {unsupported} | "
              f"readiness {detail.get('readiness')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
