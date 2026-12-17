#!/usr/bin/env python3
"""Mission 031.1 — record a certified Workshop demonstration and render it
through the canonical editing pipeline.

The capture is real browser footage of a generated demonstration page, driven
through its actual controls. The edit is ``draft.plan_from_idea`` on the stored
idea's recording plan and ``draft.assemble``, the same renderer the app uses.
No narration is invented: captions come from the stored script's beats, and the
audio track is silent (the creator records the real voiceover later).

    DATABASE_URL=... .venv/bin/python scripts/mission0311_video.py \
        --idea-id <uuid> --demo docs/mission-031/evidence/demo-xxxx.html \
        --out docs/mission-031/evidence/fresh-video-2.mp4

This is engineering footage of a generated demonstration. It is NOT footage
recorded by the channel owner.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import db, draft, storage  # noqa: E402

WIDTH, HEIGHT, FPS = 1280, 720, 30


def record(demo: pathlib.Path, out_mp4: pathlib.Path, seconds: float,
           drive: str | None) -> dict:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="m0311-video-") as tmp:
        tmpdir = pathlib.Path(tmp)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(
                viewport={"width": WIDTH, "height": HEIGHT},
                device_scale_factor=1,
                record_video_dir=str(tmpdir),
                record_video_size={"width": WIDTH, "height": HEIGHT},
            )
            page = context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(f"{type(exc).__name__}: {exc}"))
            page.goto(demo.resolve().as_uri(), wait_until="load")
            page.wait_for_timeout(800)
            if drive:
                page.evaluate(drive)
            page.wait_for_timeout(int(seconds * 1000))
            context.close()
            browser.close()
        produced = sorted(tmpdir.glob("*.webm"), key=lambda q: q.stat().st_mtime)
        if not produced:
            raise SystemExit(f"Playwright produced no video for {demo.name}")
        webm = tmpdir / "capture.webm"
        shutil.move(str(produced[-1]), str(webm))
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-i", str(webm),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t", f"{seconds:.2f}",
            "-vf", f"fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            str(out_mp4),
        ], check=True)
    duration = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(out_mp4)],
        check=True, capture_output=True, text=True).stdout.strip())
    return {"duration_seconds": round(duration, 3), "js_errors": errors}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--demo", required=True)
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--drive", default=None,
                    help="JavaScript run once after load to exercise the controls")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    demo = pathlib.Path(args.demo)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="m0311-source-") as tmp:
        source = pathlib.Path(tmp) / "capture.mp4"
        capture = record(demo, source, args.seconds, args.drive)
        key = f"mission0311/{out.stem}-source.mp4"
        storage.get_storage().put_file(key, str(source))
        recording_id = None
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO studio_recordings "
                    "(user_id, filename, storage_key, duration_seconds, width, height) "
                    "VALUES ((SELECT owner_id FROM video_ideas WHERE id=%s), %s, %s, %s, %s, %s) "
                    "RETURNING id",
                    (args.idea_id, demo.name, key, capture["duration_seconds"],
                     WIDTH, HEIGHT))
                recording_id = str(cur.fetchone()[0])
                cur.execute(
                    "INSERT INTO idea_recordings (idea_id, recording_id, user_id, kind) "
                    "VALUES (%s,%s,(SELECT owner_id FROM video_ideas WHERE id=%s),'capture') "
                    "ON CONFLICT DO NOTHING", (args.idea_id, recording_id, args.idea_id))
                cur.execute("SELECT title, concept, script FROM video_ideas WHERE id=%s",
                            (args.idea_id,))
                row = cur.fetchone()
        idea = {"id": args.idea_id, "title": row[0], "concept": row[1] or {},
                "script": row[2] or {}}
        plan = draft.plan_from_idea(idea, idea["script"], {
            "recording_id": recording_id, "filename": demo.name,
            "duration_seconds": capture["duration_seconds"]})
        with tempfile.TemporaryDirectory(prefix="m0311-render-") as tmp:
            draft.assemble(plan, str(source), tmp)
            produced = pathlib.Path(tmp) / "draft.mp4"
            shutil.copyfile(produced, out)
        plan_path = out.with_suffix(".plan.json")
        plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    meta = {
        "file": out.name,
        "bytes": out.stat().st_size,
        "sha256": digest,
        "duration_seconds": capture["duration_seconds"],
        "resolution": f"{WIDTH}x{HEIGHT}",
        "idea_id": args.idea_id,
        "idea_title": row[0],
        "recording_id": recording_id,
        "storage_key": key,
        "renderer": "app.draft.assemble on app.draft.plan_from_idea",
        "plan_items": len(plan.get("items") or []),
        "plan_missing": plan.get("missing") or [],
        "js_errors": capture["js_errors"],
        "honesty": "engineering footage of a generated demonstration; not the "
                   "channel owner's recording; silent audio (no invented voiceover)",
    }
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n",
                                             encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
