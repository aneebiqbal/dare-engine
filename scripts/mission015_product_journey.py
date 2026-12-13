#!/usr/bin/env python3
"""Mission 015: real product journey for the automatic first draft.

Seeds a local development database with one creator, one channel and the
prepared keyboard first-video idea, attaches a real recording to it, then walks
the actual HTTP surface: dev sign-in, GET the draft plan, POST the render, read
the persisted draft back, download the file and probe it.

Nothing here touches production. The recording is real media on local disk; the
creator is a local test account.

    .venv/bin/python scripts/mission015_product_journey.py
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import pathlib
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
USER_ID = "00000000-0000-4000-8000-000000000015"
PROFILE_ID = "00000000-0000-4000-8000-000000000016"
CHANNEL_ID = "00000000-0000-4000-8000-000000000017"
IDEA_ID = "00000000-0000-4000-8000-000000000018"
RECORDING_ID = "00000000-0000-4000-8000-000000000019"
PROJECT_ID = "00000000-0000-4000-8000-00000000001a"

PERSONA = {
    "channel_name": "Breakthrough Pulse",
    "niche": "Entertaining technology experiments",
    "language": "English",
    "recording": {"mode": "standard", "face_camera": "optional", "language": "en",
                  "preferred_video_length": "30-60s", "editing_experience": "some"},
}

CONCEPT = {
    "premise": "I made a keyboard that throws every letter off the screen, so a simple sentence destroys itself.",
    "demonstration": "Type a sentence and press 'Throw the sentence'; every letter flies off with its own physics.",
    "visible_result": "The sentence scattered across the screen, unreadable but satisfying.",
    "mechanism": "build_ridiculous",
    "experiment_status": "PROPOSED_EXPERIMENT",
}

NARRATION = [
    "I made a keyboard that attacks you while you type.",
    "Watch what happens when I try to type hello.",
    "The physics engine does not care about your spelling.",
    "And that is why you can never finish a sentence here.",
]


def probe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-show_entries", "stream=codec_type,width,height", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def seed(dsn: str, storage_dir: pathlib.Path, source: pathlib.Path) -> None:
    specs = probe(source)
    duration = float(specs["format"]["duration"])
    width = height = 0
    for s in specs.get("streams", []):
        if s.get("codec_type") == "video":
            width, height = s.get("width", 0), s.get("height", 0)
            break
    key = f"recordings/{USER_ID}/studio-{RECORDING_ID}.mp4"
    dest = storage_dir / key
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)

    beats = [{"beat": f"Shot {i}", "role": "setup", "duration_seconds": 2,
              "narration": line, "visual": CONCEPT["demonstration"]}
             for i, line in enumerate(NARRATION, start=1)]
    script = {"hook": NARRATION[0], "payoff": CONCEPT["visible_result"],
              "experiment_status": "PROPOSED_EXPERIMENT", "narrative": beats,
              "estimated_minutes": 1, "production_effort": "low"}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (id, google_subject, email, display_name, role) "
                "VALUES (%s,'dev:aneeb','aneeb@example.com','Aneeb','admin') "
                "ON CONFLICT (id) DO NOTHING", (USER_ID,))
            cur.execute(
                "INSERT INTO creator_profiles (id, user_id, display_name, language) "
                "VALUES (%s,%s,'Aneeb','en') ON CONFLICT (id) DO NOTHING",
                (PROFILE_ID, USER_ID))
            cur.execute(
                "INSERT INTO creator_channels (id, profile_id, platform, channel_ref, "
                "display_name, persona) VALUES (%s,%s,'youtube','@bPulseNetworks',%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                (CHANNEL_ID, PROFILE_ID, "Breakthrough Pulse", json.dumps(PERSONA)))
            cur.execute(
                "INSERT INTO video_ideas (id, fingerprint, title, angle, audience, why_now, "
                "hook, promise, platform, language, production_effort, sources, editorial, "
                "rules_applied, claims, script, status, current_version, owner_id, channel_id, "
                "concept, checklist, script_state, production_status, recording_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'youtube_long','en','low','[]'::jsonb,"
                "'{}'::jsonb,'[]'::jsonb,'[]'::jsonb,%s,'candidate',1,%s,%s,%s,'{}'::jsonb,"
                "'ready','idea',%s) ON CONFLICT (id) DO UPDATE SET title=EXCLUDED.title, "
                "concept=EXCLUDED.concept, script=EXCLUDED.script, recording_id=EXCLUDED.recording_id",
                (IDEA_ID, uuid.uuid4().hex, "The Keyboard That Types Too Hard",
                 CONCEPT["demonstration"], "A curious viewer", CONCEPT["premise"],
                 NARRATION[0], CONCEPT["visible_result"], json.dumps(script),
                 USER_ID, CHANNEL_ID, json.dumps(CONCEPT), RECORDING_ID))
            cur.execute(
                "INSERT INTO studio_recordings (id, user_id, filename, storage_key, "
                "duration_seconds, width, height) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (id) DO UPDATE SET storage_key=EXCLUDED.storage_key",
                (RECORDING_ID, USER_ID, "keyboard-take.mp4", key, duration, width, height))
            cur.execute(
                "INSERT INTO projects (id, user_id, name, recording_id, platform, "
                "channel_id, idea_id, idea_version, script_version) "
                "VALUES (%s,%s,%s,%s,'youtube_long',%s,%s,1,1) "
                "ON CONFLICT (id) DO UPDATE SET idea_id=EXCLUDED.idea_id, "
                "recording_id=EXCLUDED.recording_id",
                (PROJECT_ID, USER_ID, "The Keyboard That Types Too Hard", RECORDING_ID,
                 CHANNEL_ID, IDEA_ID))
        conn.commit()
    print(json.dumps({"seeded": True, "idea_id": IDEA_ID, "recording_id": RECORDING_ID,
                      "project_id": PROJECT_ID, "duration_seconds": duration}))


class Client:
    def __init__(self, api: str):
        self.api = api.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _csrf(self) -> str:
        for c in self.jar:
            if c.name == "clipdesk_csrf":
                return c.value
        return ""

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict | bytes]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.api + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        csrf = self._csrf()
        if csrf:
            req.add_header("X-CSRF-Token", csrf)
        try:
            with self.opener.open(req, timeout=180) as res:
                raw = res.read()
                return res.status, raw
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def sign_in(self) -> None:
        status, _ = self.call("GET", "/auth/csrf")
        if status != 200:
            raise SystemExit(f"csrf bootstrap failed: {status}")
        status, _ = self.call("POST", "/auth/dev/sign-in", {"display_name": "Aneeb"})
        if status != 200:
            raise SystemExit(f"dev sign-in failed: {status}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8015")
    ap.add_argument("--db", default="clipdesk_m015")
    ap.add_argument("--storage", default=str(ROOT / ".dev-clipdesk_m015" / "storage"))
    ap.add_argument("--source",
                    default=str(ROOT / "docs/mission-015/evidence/videos/keyboard/draft.mp4"))
    args = ap.parse_args()
    dsn = f"postgresql://mac@127.0.0.1:5432/{args.db}"
    seed(dsn, pathlib.Path(args.storage), pathlib.Path(args.source))

    c = Client(args.api)
    c.sign_in()

    status, raw = c.call("GET", f"/execution/ideas/{IDEA_ID}/draft")
    plan = json.loads(raw)
    print(json.dumps({"step": "plan", "status": status,
                      "clips": len(plan["plan"]["items"]),
                      "source": plan["source"] is not None,
                      "draft": plan["draft"]}, ensure_ascii=False))
    if status != 200 or not plan["plan"]["items"]:
        raise SystemExit("the draft plan did not load")

    status, raw = c.call("POST", f"/execution/ideas/{IDEA_ID}/draft")
    created = json.loads(raw)
    print(json.dumps({"step": "render", "status": status,
                      "state": created["draft"]["state"],
                      "duration_seconds": created["draft"].get("duration_seconds"),
                      "error": created["draft"].get("error")}, ensure_ascii=False))
    if status != 200 or created["draft"]["state"] != "ready":
        raise SystemExit("the draft did not render")

    status, raw = c.call("GET", f"/execution/ideas/{IDEA_ID}/draft")
    reread = json.loads(raw)
    if not reread["draft"] or reread["draft"]["state"] != "ready":
        raise SystemExit("the persisted draft did not read back as ready")

    status, raw = c.call("GET", f"/execution/ideas/{IDEA_ID}/draft/download")
    out = ROOT / "docs/mission-015/evidence/product-journey/draft.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    specs = probe(out)
    streams = {s["codec_type"] for s in specs["streams"]}
    print(json.dumps({"step": "download", "status": status, "bytes": len(raw),
                      "duration_seconds": round(float(specs["format"]["duration"]), 3),
                      "streams": sorted(streams),
                      "resolution": f"{specs['streams'][0].get('width')}x{specs['streams'][0].get('height')}",
                      "file": str(out)}, ensure_ascii=False))
    if status != 200 or not {"video", "audio"} <= streams:
        raise SystemExit("the downloaded draft is not a playable video")

    # A creator edit is a revision, not a re-guess: drop one clip and re-render.
    items = [i for i in reread["plan"]["items"]][:-1]
    status, raw = c.call("POST", f"/execution/ideas/{IDEA_ID}/draft",
                         {"plan": {**reread["plan"], "items": items}})
    revised = json.loads(raw)
    print(json.dumps({"step": "revision", "status": status,
                      "state": revised["draft"]["state"],
                      "clips": len(items),
                      "duration_seconds": revised["draft"].get("duration_seconds")},
                      ensure_ascii=False))
    if status != 200 or revised["draft"]["state"] != "ready":
        raise SystemExit("the revised draft did not render")
    print(json.dumps({"verified": True, "idea_id": IDEA_ID, "project_id": PROJECT_ID}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
