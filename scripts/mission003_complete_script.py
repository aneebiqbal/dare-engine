#!/usr/bin/env python3
"""Complete a saved concept's script through the real creator API.

Resets an orphaned ``running`` script job (an API killed mid-write leaves one),
asks the product to (re)write the script, then polls the idea until the script
and its package land. Prints the measured result; nothing is fabricated.

    CLIPDESK_API_URL=http://127.0.0.1:8020 .venv/bin/python \
        scripts/mission003_complete_script.py \
        --user mission003-breakthrough-pulse-39fd34 \
        --idea-id ddd89259-0bef-4c05-9935-8f4bb5e95943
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

TERMINAL = {"ready", "failed", "none"}


def reset_orphans(idea_id: str) -> int:
    import psycopg

    url = os.environ.get("DATABASE_URL_DIRECT") or os.environ.get("DATABASE_URL")
    if not url:
        return 0
    conn = psycopg.connect(url, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state='queued', locked_by=NULL, "
                "available_at=now(), lease_expires_at=NULL, "
                "worker_device_id=NULL, attempt_id=NULL, heartbeat_at=NULL, "
                "updated_at=now() WHERE payload->>'idea_id'=%s "
                "AND kind='script_write.v2' AND state='running' RETURNING id",
                (idea_id,))
            rows = cur.fetchall()
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--timeout", type=float, default=900.0)
    args = ap.parse_args()

    client = dev_sign_in(args.user)
    reset = reset_orphans(args.idea_id)
    print(f"reset {reset} orphaned script job(s)", flush=True)
    before = client.get(f"/ideas/{args.idea_id}")
    print(f"before: {before.get('script_state')} "
          f"{(before.get('script') or {}).get('word_count')}", flush=True)
    out = client.post(f"/ideas/{args.idea_id}/regenerate", {})
    print("regenerate:", json.dumps(out)[:160], flush=True)

    deadline = time.time() + args.timeout
    last = None
    while time.time() < deadline:
        idea = client.get(f"/ideas/{args.idea_id}")
        script = idea.get("script") or {}
        key = (idea.get("script_state"), idea.get("readiness"),
               script.get("word_count"), idea.get("package_state"))
        if key != last:
            print(f"[{time.strftime('%H:%M:%S')}] {key}", flush=True)
            last = key
        if idea.get("script_state") in TERMINAL:
            break
        time.sleep(5)

    idea = client.get(f"/ideas/{args.idea_id}")
    script = idea.get("script") or {}
    report = {
        "idea_id": args.idea_id,
        "title": idea.get("title"),
        "script_state": idea.get("script_state"),
        "readiness": idea.get("readiness"),
        "package_state": idea.get("package_state"),
        "package_pending": script.get("package_pending"),
        "word_count": script.get("word_count"),
        "error": idea.get("script_error"),
        "hook": script.get("hook"),
        "beats": len(script.get("narrative") or []),
    }
    print(json.dumps(report, indent=2), flush=True)
    return 0 if idea.get("script_state") == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
