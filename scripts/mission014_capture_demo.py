#!/usr/bin/env python3
"""Mission 014: capture a real working demonstration and assemble a video.

The demonstration is the prepared one-file invention from
``invention_package.demo_html``. Playwright records the page in a real browser
at 1080x1920 while a script drives the controls, then ffmpeg assembles a title
card, the demonstration and an end card into one playable file.

This is engineering demonstration footage generated from a repo-owned synthetic
demonstration. It is NOT footage recorded by the channel owner.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission014_capture_demo.py \
        --concept docs/mission-014/packages/concept-1.json \
        --out docs/mission-014/evidence/demo-video
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

import importlib.util as _ilu  # noqa: E402

sys.path.insert(0, str(ROOT / "shared"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import invention_package  # noqa: E402

WIDTH, HEIGHT, FPS = 1080, 1920, 30

CARD_CSS = """
*{box-sizing:border-box}
body{margin:0;height:100vh;display:grid;place-items:center;background:#151515;color:#f5f2ea;
 font:600 44px/1.25 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
 padding:80px;text-align:center;letter-spacing:-.02em}
.sub{font-size:26px;font-weight:500;color:#a9a49b;margin-top:28px;letter-spacing:0}
.pill{display:inline-block;border:1px solid #3a3935;border-radius:999px;padding:10px 26px;
 font-size:22px;color:#a9a49b;margin-top:48px;letter-spacing:0}
"""


def card_html(title: str, sub: str, pill: str) -> str:
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<style>{CARD_CSS}</style></head><body><main>"
        f"<div>{title}<div class='sub'>{sub}</div>"
        f"<div class='pill'>{pill}</div></div>"
        "</main></body></html>"
    )


def record(page_path: pathlib.Path, out_webm: pathlib.Path, seconds: float,
           drive: bool = False) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            device_scale_factor=1,
            record_video_dir=str(out_webm.parent),
            record_video_size={"width": WIDTH, "height": HEIGHT},
        )
        page = context.new_page()
        page.goto(page_path.as_uri(), wait_until="load")
        page.wait_for_timeout(700)
        if drive:
            # Drive the real controls so the recording shows the demo working.
            # Type a phrase, throw it, and let the letters fill the screen.
            field = page.query_selector("input")
            btn = page.query_selector("button")
            for phrase in ("Hello", "Hello there", "Hello there, friend"):
                if field:
                    field.fill(phrase)
                    page.wait_for_timeout(180)
                if btn:
                    btn.click()
                page.wait_for_timeout(1100)
            page.wait_for_timeout(500)
        page.wait_for_timeout(int(seconds * 1000))
        context.close()
        browser.close()
    # Playwright names the file itself; take the newest webm, never one of the
    # earlier clips already moved into this directory.
    produced = sorted(out_webm.parent.glob("*.webm"), key=lambda p: p.stat().st_mtime)
    if not produced:
        raise SystemExit(f"Playwright produced no video for {page_path.name}")
    shutil.move(str(produced[-1]), str(out_webm))


def ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def to_mp4(webm: pathlib.Path, mp4: pathlib.Path) -> None:
    ffmpeg([
        "-i", str(webm),
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-t", str(_duration(webm)),
        "-vf", f"fps={FPS},format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        str(mp4),
    ])


def _duration(path: pathlib.Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        check=True, capture_output=True, text=True)
    return float(out.stdout.strip())


def assemble(parts: list[pathlib.Path], out_mp4: pathlib.Path) -> None:
    """Concatenate the cards and the demonstration into one file."""
    with tempfile.TemporaryDirectory(prefix="m014-concat-") as tmp:
        listfile = pathlib.Path(tmp) / "list.txt"
        entries = []
        for part in parts:
            clip = pathlib.Path(tmp) / f"part-{len(entries)}.mp4"
            to_mp4(part, clip)
            entries.append(f"file '{clip}'")
        listfile.write_text("\n".join(entries), encoding="utf-8")
        ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(listfile),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            str(out_mp4),
        ])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--concept", required=True)
    ap.add_argument("--out", default="docs/mission-014/evidence/demo-video")
    args = ap.parse_args()
    concept_path = pathlib.Path(args.concept)
    package = json.loads(concept_path.read_text(encoding="utf-8"))
    candidate = package.get("candidate") or {}
    title = package.get("title") or candidate.get("title") or "The invention"
    premise = candidate.get("premise") or title
    narration = candidate.get("narration") or []
    if isinstance(narration, list):
        narration_lines = [str(x) for x in narration]
    else:
        narration_lines = [str(narration)]

    idea = {
        "id": "mission-014",
        "title": title,
        "concept": {
            "premise": premise,
            "demonstration": candidate.get("demonstration") or "",
            "visible_result": candidate.get("visible_result") or "",
            "mechanism": candidate.get("mechanism") or "",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "script": {},
    }
    html = invention_package.demo_html(idea)
    if not html:
        raise SystemExit("this concept has no static demonstration; choose the invention concept")

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="m014-demo-") as tmp:
        tmpdir = pathlib.Path(tmp)
        (tmpdir / "title.html").write_text(
            card_html(title, premise[:180], "Technology. Tested Differently."), encoding="utf-8")
        (tmpdir / "demo.html").write_text(html, encoding="utf-8")
        (tmpdir / "end.html").write_text(
            card_html("We will see.", "The result is whatever actually happened.",
                      "Prepared by Clipdesk · engineering demonstration"), encoding="utf-8")
        title_webm = tmpdir / "title.webm"
        demo_webm = tmpdir / "demo.webm"
        end_webm = tmpdir / "end.webm"
        record(tmpdir / "title.html", title_webm, 1.6)
        record(tmpdir / "demo.html", demo_webm, 1.2, drive=True)
        record(tmpdir / "end.html", end_webm, 2.0)
        final = out / "short.mp4"
        assemble([title_webm, demo_webm, end_webm], final)

    # A still for the thumbnail, and a caption track from the real narration.
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "7", "-i", str(final),
                    "-vframes", "1", str(out / "thumb.jpg")], check=True)
    srt = ["1", "00:00:02,000 --> 00:00:06,000", narration_lines[0] if narration_lines else title]
    if len(narration_lines) > 1:
        srt += ["2", "00:00:06,000 --> 00:00:10,000", narration_lines[1]]
    (out / "captions.srt").write_text("\n".join(srt) + "\n\n", encoding="utf-8")
    meta = {
        "title": title,
        "source": "prepared invention demonstration (repo-owned, synthetic)",
        "owner_footage": False,
        "engineered": True,
        "concept": concept_path.name,
        "resolution": f"{WIDTH}x{HEIGHT}",
        "duration_seconds": round(sum(_duration(p) for p in
                                      [out / "short.mp4"]), 2),
        "narration": narration_lines,
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                                       encoding="utf-8")
    print(json.dumps({"video": str(final), "metadata": meta}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
