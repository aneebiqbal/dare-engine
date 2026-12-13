#!/usr/bin/env python3
"""Seed one isolated Mission 018 certification project from real media.

Run this against the isolated dev database (scripts/dev_stack.sh). It creates a
dedicated certification creator, a channel, one idea whose script beats match
the real source duration, and attaches the repository's own demonstration
recording as an imported take.

    DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_m018 \
    STORAGE_LOCAL_DIR=.dev-clipdesk_m018/storage \
    .venv/bin/python scripts/mission018_seed_cert.py

The footage is repo-owned engineering demonstration media, not the channel
owner's video. The seeded title says so.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import db, orgs, storage  # noqa: E402

SUBJECT = "dev:cert-m018"
DISPLAY = "M018 Certification"
CHANNEL_REF = "m018-certification"
FIXTURE = ROOT / "fixtures" / "gameplay_4min.mp4"


def probe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=width,height,codec_type", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"] if s.get("codec_type") == "video"), {})
    return {
        "duration": round(float(data["format"]["duration"]), 3),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
    }


CONTROLLER_BEATS = [
    ("Opening hook", "This controller should not be able to do that.",
     "Show the controller, then the first impossible input."),
    ("Build", "I mapped the buttons to the wrong game on purpose.",
     "Cut between the mapping screen and the result."),
    ("First attempt", "The first run fails immediately and visibly.",
     "Play the failed run without commentary."),
    ("Turn", "Then one small change makes the whole run click.",
     "Show the setting, then the clean input."),
    ("Payoff", "By the end the run is completely different.",
     "Play the winning sequence in full."),
    ("Close", "That is what one wrong mapping actually does.",
     "Freeze on the final board."),
]

KEYBOARD_BEATS = [
    ("Opening hook", "I made a keyboard that attacks you while you type.",
     "Show the keyboard, then type a word."),
    ("Build", "Every letter is loaded with a little too much spring.",
     "Type hello and watch the first letters jump."),
    ("First throw", "Press throw and the sentence destroys itself.",
     "Trigger the throw and hold on the scatter."),
    ("Turn", "The physics does not care about your spelling.",
     "Letters bounce off each other across the screen."),
    ("Payoff", "One more try, and the whole sentence is gone.",
     "Throw the longest sentence and watch it break."),
    ("Close", "That is why you can never finish a sentence here.",
     "Freeze on the last letter mid-air."),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", default=str(FIXTURE))
    ap.add_argument("--title", default="Certification: controller remap demonstration")
    args = ap.parse_args()

    fixture = pathlib.Path(args.fixture)
    if not fixture.is_file():
        raise SystemExit(f"missing fixture: {fixture}")
    facts = probe(fixture)
    beats = KEYBOARD_BEATS if "keyboard" in fixture.name.lower() else CONTROLLER_BEATS
    segment = int(facts["duration"] // len(beats))

    # Fragmented MP4s (common from recorders) break browser seeking; store a
    # progressive copy, exactly as the import boundary now normalizes them.
    key = f"certifications/m018/{uuid.uuid4().hex[:8]}.mp4"
    media = fixture
    with fixture.open("rb") as fh:
        fragmented = b"moof" in fh.read(262144)
    if fragmented:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="m018-seed-") as tmp:
            progressive = pathlib.Path(tmp) / "source.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(fixture),
                 "-c", "copy", "-movflags", "+faststart", str(progressive)],
                check=True)
            facts = probe(progressive)
            storage.put_file(key, str(progressive))
    else:
        storage.put_file(key, str(media))

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (google_subject, display_name, role) "
                "VALUES (%s, %s, 'creator') "
                "ON CONFLICT (google_subject) DO UPDATE SET display_name = EXCLUDED.display_name "
                "RETURNING id",
                (SUBJECT, DISPLAY),
            )
            user_id = str(cur.fetchone()[0])
            orgs.create_personal(cur, user_id, DISPLAY, None)

            cur.execute("SELECT id FROM creator_profiles WHERE user_id = %s", (user_id,))
            row = cur.fetchone()
            if row:
                profile_id = str(row[0])
            else:
                profile_id = str(uuid.uuid4())
                cur.execute(
                    "INSERT INTO creator_profiles (id, user_id, display_name) VALUES (%s, %s, %s)",
                    (profile_id, user_id, DISPLAY),
                )

            cur.execute(
                "SELECT id FROM creator_channels WHERE profile_id = %s AND channel_ref = %s",
                (profile_id, CHANNEL_REF),
            )
            row = cur.fetchone()
            if row:
                channel_id = str(row[0])
            else:
                channel_id = str(uuid.uuid4())
                cur.execute(
                    "INSERT INTO creator_channels (id, profile_id, platform, channel_ref, "
                    "display_name, resolved_handle) VALUES (%s, %s, 'youtube', %s, %s, %s)",
                    (channel_id, profile_id, CHANNEL_REF, "M018 Certification",
                     "@m018cert"),
                )

            narrative = [
                {"beat": beat, "role": "setup", "duration_seconds": segment,
                 "narration": line, "visual": visual}
                for beat, line, visual in beats
            ]
            script = {"narrative": narrative, "hook": beats[0][1],
                      "payoff": beats[-1][1], "experiment_status": "PROPOSED_EXPERIMENT"}
            idea_id = str(uuid.uuid4())
            fingerprint = f"m018-cert-{uuid.uuid4().hex[:12]}"
            cur.execute(
                "INSERT INTO video_ideas (id, fingerprint, title, angle, audience, why_now, "
                "hook, promise, script, status, production_status, channel_id, owner_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'approved','recorded',%s,%s)",
                (idea_id, fingerprint, args.title, "engineering_demonstration",
                 "builders", "the editor needs real media to certify",
                 beats[0][1], beats[-1][1], json.dumps(script), channel_id, user_id),
            )

            recording_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO studio_recordings (id, user_id, filename, storage_key, "
                "duration_seconds, width, height, encoder) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (recording_id, user_id, fixture.name, key, facts["duration"],
                 facts["width"], facts["height"], "certification-fixture"),
            )
            cur.execute("UPDATE video_ideas SET recording_id = %s WHERE id = %s",
                        (recording_id, idea_id))
            cur.execute(
                "INSERT INTO idea_recordings (idea_id, recording_id, user_id, kind) "
                "VALUES (%s, %s, %s, 'import') "
                "ON CONFLICT DO NOTHING",
                (idea_id, recording_id, user_id),
            )

    print(json.dumps({
        "user": DISPLAY,
        "idea_id": idea_id,
        "channel_id": channel_id,
        "recording_id": recording_id,
        "source": facts,
        "beats": len(beats),
        "beat_seconds": segment,
        "storage_key": key,
        "studio_path": f"/studio/{idea_id}",
        "footage": "repo-owned engineering demonstration; not the owner's video",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
