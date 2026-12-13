#!/usr/bin/env python3
"""Mission 016: three complete 30–60s videos from multiple recorded takes.

Each video is assembled from at least two separately recorded takes of a real
working demonstration, with burned captions and (for one) an authorized
synthetic narration track. The plan is a real persisted editing plan rendered by
``app.draft.assemble`` — multi-source, non-contiguous windows.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission016_videos.py --workshop docs/mission-016/evidence/workshop \
        --out docs/mission-016/evidence/videos
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)
sys.path.insert(0, str(ROOT / "shared"))
import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _s = _ilu.spec_from_file_location(_name, _src)
        _m = _ilu.module_from_spec(_s)
        _s.loader.exec_module(_m)
        sys.modules[_name] = _m

from app import draft, storage  # noqa: E402

WIDTH, HEIGHT = 1080, 1920

CONCEPTS = {
    "slot": {
        "title": "The Slot Machine That Refuses to Pay Out (Legally)",
        "lines": ["I built a slot machine that always wins.",
                 "Watch it land three 7s.", "It refuses to pay. Legally.",
                 "The terms and conditions are the boss.", "One tick, and it pays."],
        "drive": """
const spin=[...document.querySelectorAll('button')].find(b=>/spin/i.test(b.textContent));
for(let i=0;i<3;i++){ if(spin) spin.click(); await new Promise(r=>setTimeout(r,1600)); }
const box=document.querySelector('input[type=checkbox]'); if(box) box.click();
await new Promise(r=>setTimeout(r,400)); if(spin) spin.click();
""",
    },
    "chaos": {
        "title": "The 5-Minute Mouse Chaos Challenge",
        "lines": ["I wrote a script that controls my mouse.",
                 "The challenge is one small task.", "Watch the cursor fight back.",
                 "It is harder than it looks.", "That is the whole video."],
        "drive": """
const ov=document.querySelector('#overlay')||document.body; if(ov) ov.click();
await new Promise(r=>setTimeout(r,2500));
if(typeof winGame==='function') winGame();
""",
    },
    "sorting": {
        "title": "The Messy Desktop That Sorts Itself",
        "lines": ["This is my desktop after a long week.",
                 "Everything is out of order.", "I will let an algorithm fix it.",
                 "Watch each step.", "Order from chaos."],
        "drive": """
const btns=[...document.querySelectorAll('button')];
const sh=btns.find(b=>/shuffle|reset|mess/i.test(b.textContent));
const so=btns.find(b=>/sort/i.test(b.textContent));
if(sh) sh.click(); await new Promise(r=>setTimeout(r,500)); if(so) so.click();
""",
    },
}


def record(page: pathlib.Path, out: pathlib.Path, seconds: float, script: str) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT},
                                  device_scale_factor=1,
                                  record_video_dir=str(out.parent),
                                  record_video_size={"width": WIDTH, "height": HEIGHT})
        pg = ctx.new_page()
        pg.goto(page.as_uri(), wait_until="load")
        pg.wait_for_timeout(700)
        pg.evaluate(f"(async () => {{ {script} }})()")
        pg.wait_for_timeout(int(seconds * 1000))
        ctx.close()
        browser.close()
    made = sorted(out.parent.glob("*.webm"), key=lambda x: x.stat().st_mtime)
    if not made:
        raise SystemExit(f"no footage for {page.name}")
    shutil.move(str(made[-1]), str(out))


def ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def tts(lines: list[str], out: pathlib.Path) -> None:
    """Authorized synthetic narration, clearly labelled. macOS say + ffmpeg."""
    parts = []
    with tempfile.TemporaryDirectory(prefix="m016tts-") as tmp:
        for i, line in enumerate(lines):
            aiff = pathlib.Path(tmp) / f"{i}.aiff"
            subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), line], check=True)
            m4a = pathlib.Path(tmp) / f"{i}.m4a"
            ffmpeg(["-i", str(aiff), "-c:a", "aac", "-b:a", "128k", str(m4a)])
            parts.append(m4a)
        listfile = pathlib.Path(tmp) / "list.txt"
        listfile.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
        ffmpeg(["-f", "concat", "-safe", "0", "-i", str(listfile),
                "-c:a", "aac", "-b:a", "128k", str(out)])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workshop", default="docs/mission-016/evidence/workshop")
    ap.add_argument("--out", default="docs/mission-016/evidence/videos")
    args = ap.parse_args()
    workshop = pathlib.Path(args.workshop).resolve()
    out = pathlib.Path(args.out).resolve()

    summary = {}
    for key, spec in CONCEPTS.items():
        folder = out / key
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"m016-{key}-") as tmp:
            tmp = pathlib.Path(tmp)
            take1 = tmp / "take1.mp4"
            take2 = tmp / "take2.mp4"
            for i, take in enumerate((take1, take2), start=1):
                webm = tmp / f"take{i}.webm"
                record(workshop / f"{key}.html", webm, 34.0, spec["drive"])
                ffmpeg(["-i", str(webm), "-f", "lavfi", "-i",
                        "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-t", str(34.0), "-vf", "fps=30,format=yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-shortest", str(take)])
            # A real multi-source plan: six non-contiguous windows across two takes.
            plan = {
                "idea_id": f"mission016-{key}",
                "title": spec["title"],
                "language": "en",
                "items": [],
            }
            windows = [(1, 0.0, 5.0), (2, 2.0, 7.0), (1, 8.0, 13.0),
                       (2, 9.0, 14.0), (1, 16.0, 21.0), (2, 18.0, 23.0)]
            for n, (take_id, start, end) in enumerate(windows, start=1):
                timeline_start = sum(w[2] - w[1] for w in windows[:n - 1])
                plan["items"].append({
                    "index": n, "scene": f"Take {take_id} · part {n}",
                    "source_start": start, "source_end": end,
                    "timeline_start": round(timeline_start, 3),
                    "timeline_end": round(timeline_start + (end - start), 3),
                    "caption": spec["lines"][(n - 1) % len(spec["lines"])],
                    "narration": spec["lines"][(n - 1) % len(spec["lines"])],
                    "source_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{key}-take{take_id}")),
                })
            # Store both takes so the multi-source renderer can find them.
            sources = {}
            for take_id, path in ((1, take1), (2, take2)):
                sid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{key}-take{take_id}"))
                key_path = f"mission016/{key}-take{take_id}.mp4"
                storage.put_file(key_path, str(path))
                sources[sid] = str(path)
            with tempfile.TemporaryDirectory(prefix="m016render-") as rt:
                meta = draft.assemble(plan, sources, rt)
                shutil.copyfile(pathlib.Path(rt) / "draft.mp4", folder / "draft.mp4")
                shutil.copyfile(pathlib.Path(rt) / "captions.srt", folder / "captions.srt")
                (folder / "metadata.json").write_text(
                    json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
            # Authorized synthetic narration, muxed over the assembly.
            narration = tmp / "narration.m4a"
            tts(spec["lines"], narration)
            with_narration = folder / "draft.mp4"
            ffmpeg(["-i", str(with_narration), "-i", str(narration),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "128k", "-shortest",
                    str(folder / "with-narration.mp4")])
            summary[key] = {"title": spec["title"], "duration": meta["duration_seconds"],
                            "clips": len(plan["items"]), "takes": 2,
                            "narration": "synthetic (macOS say), labelled"}
        print(f"[{key}] {summary[key]['duration']}s, {summary[key]['clips']} clips, 2 takes",
              flush=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
