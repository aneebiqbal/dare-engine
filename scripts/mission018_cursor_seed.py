#!/usr/bin/env python3
"""Seed a clearly-labelled development cursor-telemetry fixture.

Writes a synthetic pointer path (a Lissajous sweep with two clicks) to a
recording's cursor sidecar through the real API, and points the idea's plan at
it. The telemetry is development data, never a creator's real pointer, and the
plan records the recording id rather than any file path.

    PYTHONPATH=api:.dev-clipdesk_m018/shim \
    .venv/bin/python scripts/mission018_cursor_seed.py \
        --recording <id> --idea <id> --duration 6
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

WEB = "http://127.0.0.1:3121"


def _cookie_jar():
    import http.cookiejar

    return http.cookiejar.CookieJar()


def _opener(jar):
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def _csrf(opener):
    with opener.open(f"{WEB}/api/auth/csrf") as res:
        return json.load(res)["csrf"]


def sign_in(opener) -> None:
    csrf = _csrf(opener)
    req = urllib.request.Request(
        f"{WEB}/api/auth/dev/sign-in",
        data=json.dumps({"display_name": "cert m018"}).encode(),
        headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
        method="POST",
    )
    with opener.open(req) as res:
        res.read()


def upload_cursor(opener, recording_id: str, payload: dict) -> dict:
    csrf = _csrf(opener)
    req = urllib.request.Request(
        f"{WEB}/api/execution/recordings/{recording_id}/cursor",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
        method="POST",
    )
    with opener.open(req) as res:
        return json.load(res)


def set_plan_cursor(idea_id: str, recording_id: str, style: str) -> None:
    from app import db, draft

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT plan FROM drafts WHERE idea_id=%s ORDER BY created_at DESC LIMIT 1",
                        (idea_id,))
            row = cur.fetchone()
            if not row:
                raise SystemExit("idea has no draft plan")
            plan = row[0] if isinstance(row[0], dict) else json.loads(row[0])
            plan["cursor"] = {
                "version": 1, "recording_id": recording_id, "visible": True,
                "size": 1.0, "smoothing": 0.25, "click_emphasis": True,
                "click_ripple": True, "ripple_ms": 450, "spotlight": False,
                "style": style, "baked_in": False,
            }
            draft._store_plan(cur, idea_id, plan.get("owner_id") or _owner(cur, idea_id), plan)


def _owner(cur, idea_id: str) -> str:
    cur.execute("SELECT owner_id FROM video_ideas WHERE id=%s", (idea_id,))
    return str(cur.fetchone()[0])


def telemetry(duration: float) -> dict:
    samples = []
    steps = max(30, int(duration * 20))
    for i in range(steps + 1):
        t = duration * i / steps
        samples.append({
            "t": round(t, 4),
            "x": round(0.5 + 0.32 * math.sin(2 * math.pi * t / max(1.0, duration)), 5),
            "y": round(0.5 + 0.26 * math.sin(4 * math.pi * t / max(1.0, duration) + 0.6), 5),
            "v": True,
        })
    clicks = [
        {"t": round(duration * 0.2, 3), "x": samples[int(steps * 0.2)]["x"],
         "y": samples[int(steps * 0.2)]["y"], "button": "left"},
        {"t": round(duration * 0.7, 3), "x": samples[int(steps * 0.7)]["x"],
         "y": samples[int(steps * 0.7)]["y"], "button": "left"},
    ]
    return {"source_width": 1280, "source_height": 720, "samples": samples,
            "clicks": clicks}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recording", required=True)
    ap.add_argument("--idea", required=True)
    ap.add_argument("--duration", type=float, default=6.0)
    ap.add_argument("--style", default="standard")
    args = ap.parse_args()
    jar = _cookie_jar()
    opener = _opener(jar)
    sign_in(opener)
    payload = telemetry(args.duration)
    result = upload_cursor(opener, args.recording, payload)
    set_plan_cursor(args.idea, args.recording, args.style)
    print(json.dumps({"recording_id": args.recording, "idea_id": args.idea,
                      "samples": len(result["cursor"]["samples"]),
                      "clicks": len(result["cursor"]["clicks"]),
                      "note": "development telemetry fixture, not a creator's pointer"},
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
