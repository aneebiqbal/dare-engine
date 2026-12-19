#!/usr/bin/env python3
"""Mission 032.3 — the representative 30-60 s engineering video.

One continuous original take (38.8 s) with a deliberate dead-time hold. The
product does the work: real transcription, real moment detection, the
evidence-carrying professional proposal, then explicit manual edits (dead-time
removal is already in the baseline plan, captions, a zoom on the result) and a
real render. The result is probed and framed for review.

    CLIPDESK_API_URL=http://localhost:21176 \
      python3 docs/mission-032/make_long_export.py
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import dev_sign_in  # noqa: E402
from pipeline_evidence import upload_recording, wait_job  # noqa: E402

FOOTAGE = ROOT / "docs" / "mission-032" / "footage"
SOURCE = FOOTAGE / "m032_long_take.mp4"
OUT = FOOTAGE / "export_long_engineering.mp4"


def probe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height:format=duration,size",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    return {
        "video": [s for s in data.get("streams", []) if s.get("codec_type") == "video"],
        "audio": [s for s in data.get("streams", []) if s.get("codec_type") == "audio"],
        "duration": float(data["format"]["duration"]),
        "bytes": int(data["format"]["size"]),
    }


def frames(path: pathlib.Path, out_dir: pathlib.Path) -> list[pathlib.Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
         "-vf", "fps=1/6,scale=640:-1", str(out_dir / "frame_%02d.jpg")],
        check=True,
    )
    return sorted(out_dir.glob("frame_*.jpg"))


def main() -> None:
    client = dev_sign_in("Alice")
    idea = client.post("/ideas", {
        "title": "Mission 032.3 · the labelled drawer",
        "brief": "A drawer of tangled cables, fixed with one labelled loop at a time.",
    })
    idea_id = idea["id"]
    saved = upload_recording(client, idea_id, SOURCE, "import")
    recording_id = saved["id"]
    client.post(f"/execution/recordings/{recording_id}/understand", {})
    detail = wait_job(client, recording_id, timeout=900)
    words = detail.get("transcript") or []
    moments = detail.get("moments") or []

    proposal = client.post(f"/execution/ideas/{idea_id}/professional", {"dry_run": False})
    plan = proposal.get("plan") or {}
    base_items = len(plan.get("items") or [])
    # Zoom regions are in timeline coordinates (the plan's own duration), not
    # source time: the dead hold is already gone from the plan.
    planned = sum(float(i.get("source_end", 0)) - float(i.get("source_start", 0))
                  for i in plan.get("items") or [])
    # The baseline plan already drops the silent hold; the edit makes the
    # intention explicit and adds the caption and the result zoom.
    commands = [
        {"op": "set_caption", "index": 1, "caption": "A drawer of tangled cables."},
        {"op": "set_caption", "index": 2, "caption": "One label at a time — it closes with one finger."},
        {"op": "add_zoom", "start": round(planned - 4.5, 3), "end": round(planned - 0.6, 3),
         "zoom": 1.6, "focus_x": 0.5, "focus_y": 0.55, "reason": "hold on the result"},
        {"op": "set_caption_style", "mode": "sentence", "scale": 1.0},
    ]
    edited = client.post(f"/execution/ideas/{idea_id}/edit",
                          {"commands": commands, "expected_revision": plan.get("revision") or 0})
    edited_plan = edited.get("plan") or edited
    rendered = client.post(f"/execution/ideas/{idea_id}/draft", {"plan": edited_plan})
    draft = rendered.get("draft") or {}
    OUT.write_bytes(client.raw_get(f"/execution/ideas/{idea_id}/draft/download"))
    meta = probe(OUT)
    shots = frames(OUT, FOOTAGE / "long_frames")
    print(json.dumps({
        "idea_id": idea_id, "recording_id": recording_id,
        "source_duration": probe(SOURCE)["duration"],
        "analysis": detail.get("analysis"),
        "spoken_words": len(words), "moments": moments,
        "treatment": (proposal.get("treatment") or {}).get("label"),
        "proposal_applied_commands": proposal.get("applied"),
        "baseline_items": base_items,
        "edited_items": len(edited_plan.get("items") or []),
        "edited_captions": [i.get("caption") for i in edited_plan.get("items") or []],
        "zoom_regions": (edited_plan.get("camera") or {}).get("regions"),
        "draft_state": draft.get("state"),
        "export": {"bytes": meta["bytes"], "duration": meta["duration"],
                   "video": meta["video"], "audio": meta["audio"]},
        "review_frames": [str(p) for p in shots],
    }, indent=1, default=str))


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        print("HTTP", exc.code, exc.read().decode()[:1200], file=sys.stderr)
        raise
