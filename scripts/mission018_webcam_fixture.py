#!/usr/bin/env python3
"""Generate an original synthetic webcam fixture and attach it to an idea.

The clip is clearly labelled synthetic: a soft background, a swaying speaker
silhouette and a burned-in timestamp. It exists so the webcam overlay can be
certified without a real camera (the mission allows synthetic material when it is
labelled). It is not presented as a creator's footage.

    PYTHONPATH=api:.dev-clipdesk_m018/shim \
    .venv/bin/python scripts/mission018_webcam_fixture.py \
        --idea <id> --duration 6
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

FIXTURE = ROOT / "fixtures" / "original" / "webcam-synthetic.mp4"


def generate(seconds: float) -> pathlib.Path:
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    # A soft vertical background, a swaying speaker silhouette and a timestamp.
    source = ("gradients=s=1280x720:c0=0x1B2A32:c1=0x0E1A22:x0=0:y0=0:"
              "x1=1280:y1=720:speed=0.02")
    vf = ",".join([
        "drawbox=x='640-90+18*sin(t*1.3)':y=250:w=180:h=180:color=0xE8D9C0:t=fill",
        "drawbox=x='640-150+18*sin(t*1.3)':y=430:w=300:h=220:color=0x2A6F77:t=fill",
        "drawtext=fontfile=/System/Library/Fonts/Monaco.ttf:"
        "text='SYNTHETIC WEBCAM  t %{pts\\:hms}':fontcolor=white:fontsize=26:"
        "x=24:y=h-th-24:box=1:boxcolor=black@0.55",
    ])
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", source,
         "-t", str(seconds), "-r", "30",
         "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", str(FIXTURE)],
        check=True)
    print(json.dumps({"fixture": str(FIXTURE), "seconds": seconds,
                      "label": "synthetic webcam fixture"}))
    return FIXTURE


def attach(idea_id: str, seconds: float) -> dict:
    from app import db, draft, storage

    facts = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height", "-of", "json", str(FIXTURE)],
        check=True, capture_output=True, text=True).stdout)
    video = next(s for s in facts["streams"] if s.get("codec_type") == "video")
    key = f"certifications/m018/{uuid.uuid4().hex[:8]}-webcam.mp4"
    storage.put_file(key, str(FIXTURE))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM video_ideas WHERE id=%s", (idea_id,))
            row = cur.fetchone()
            if not row:
                raise SystemExit("idea not found")
            user_id = str(row[0])
            recording_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO studio_recordings (id,user_id,filename,storage_key,"
                "duration_seconds,width,height,encoder) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (recording_id, user_id, FIXTURE.name, key,
                 float(facts["format"]["duration"]), int(video["width"]),
                 int(video["height"]), "synthetic-webcam-fixture"))
            cur.execute(
                "INSERT INTO idea_recordings (idea_id,recording_id,user_id,kind) "
                "VALUES (%s,%s,%s,'import') ON CONFLICT DO NOTHING",
                (idea_id, recording_id, user_id))
            cur.execute("SELECT plan FROM drafts WHERE idea_id=%s ORDER BY created_at DESC LIMIT 1",
                        (idea_id,))
            plan_row = cur.fetchone()
            if not plan_row:
                raise SystemExit("idea has no draft plan")
            plan = plan_row[0] if isinstance(plan_row[0], dict) else json.loads(plan_row[0])
            plan["webcam"] = {
                "version": 1, "recording_id": recording_id,
                "source_start": 0.0, "source_end": float(facts["format"]["duration"]),
                "timeline_start": 0.0, "offset": 0.0,
                "x": 0.82, "y": 0.78, "size": 0.24, "shape": "circle",
                "crop": 1.0, "mirror": True, "margin": 0.04, "visible": True,
            }
            draft._store_plan(cur, idea_id, user_id, plan)
    print(json.dumps({"idea_id": idea_id, "recording_id": recording_id,
                      "webcam": plan["webcam"], "storage_key": key}, indent=2))
    return {"recording_id": recording_id}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea", required=True)
    ap.add_argument("--duration", type=float, default=6.0)
    args = ap.parse_args()
    generate(args.duration)
    attach(args.idea, args.duration)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
