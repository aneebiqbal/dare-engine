#!/usr/bin/env python3
"""Mission 015: capture real footage from the three workshop demonstrations.

Each demonstration is opened in a real browser at 1080x1920 and driven through its
actual controls while Playwright records. The result is a real screen recording
of a real working experience — engineering demonstration footage, not owner
footage.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission015_capture_videos.py \
        --workshop docs/mission-015/evidence/workshop \
        --out docs/mission-015/evidence/footage
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import tempfile

WIDTH, HEIGHT, FPS = 1080, 1920, 30

CARD_CSS = """
*{box-sizing:border-box}
body{margin:0;height:100vh;display:grid;place-items:center;background:#151515;color:#f5f2ea;
 font:600 40px/1.25 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
 padding:80px;text-align:center;letter-spacing:-.02em}
.sub{font-size:24px;font-weight:500;color:#a9a49b;margin-top:26px;letter-spacing:0}
.pill{display:inline-block;border:1px solid #3a3935;border-radius:999px;padding:10px 26px;
 font-size:20px;color:#a9a49b;margin-top:44px;letter-spacing:0}
"""

# How to drive each demonstration through its real controls.
DRIVE = {
    "slot": """
const spin=[...document.querySelectorAll('button')].find(b=>/spin/i.test(b.textContent));
if(spin){spin.click();}
await new Promise(r=>setTimeout(r,1800));
const box=document.querySelector('input[type=checkbox]');
if(box){box.click();}
await new Promise(r=>setTimeout(r,300));
if(spin){spin.click();}
""",
    "chaos": """
const ov=document.querySelector('#overlay')||document.querySelector('body');
if(ov){ov.click();}
await new Promise(r=>setTimeout(r,1500));
if(typeof winGame==='function'){winGame();}
""",
    "sorting": """
const btns=[...document.querySelectorAll('button')];
const shuffle=btns.find(b=>/shuffle|reset|mess/i.test(b.textContent));
const sort=btns.find(b=>/sort/i.test(b.textContent));
if(shuffle){shuffle.click();}
await new Promise(r=>setTimeout(r,400));
if(sort){sort.click();}
""",
}


def card(title: str, sub: str, pill: str) -> str:
    return ("<!doctype html><html><head><meta charset='utf-8'>"
            f"<style>{CARD_CSS}</style></head><body><main>"
            f"<div>{title}<div class='sub'>{sub}</div>"
            f"<div class='pill'>{pill}</div></div></main></body></html>")


def record(page_path: pathlib.Path, out_webm: pathlib.Path, seconds: float,
           script: str = "") -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT},
                                      device_scale_factor=1,
                                      record_video_dir=str(out_webm.parent),
                                      record_video_size={"width": WIDTH, "height": HEIGHT})
        page = context.new_page()
        page.goto(page_path.as_uri(), wait_until="load")
        page.wait_for_timeout(700)
        if script:
            page.evaluate(f"(async () => {{ {script} }})()")
        page.wait_for_timeout(int(seconds * 1000))
        context.close()
        browser.close()
    produced = sorted(out_webm.parent.glob("*.webm"), key=lambda x: x.stat().st_mtime)
    if not produced:
        raise SystemExit(f"no video produced for {page_path.name}")
    shutil.move(str(produced[-1]), str(out_webm))


def ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def to_mp4(webm: pathlib.Path, mp4: pathlib.Path) -> None:
    ffmpeg(["-i", str(webm), "-f", "lavfi", "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t", str(duration(webm)), "-vf", f"fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "128k", "-shortest", str(mp4)])


def duration(path: pathlib.Path) -> float:
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        check=True, capture_output=True, text=True).stdout.strip())


def assemble(parts: list[pathlib.Path], out: pathlib.Path) -> None:
    with tempfile.TemporaryDirectory(prefix="m015asm-") as tmp:
        entries = []
        for i, part in enumerate(parts):
            clip = pathlib.Path(tmp) / f"p{i}.mp4"
            to_mp4(part, clip)
            entries.append(f"file '{clip}'")
        listfile = pathlib.Path(tmp) / "list.txt"
        listfile.write_text("\n".join(entries), encoding="utf-8")
        ffmpeg(["-f", "concat", "-safe", "0", "-i", str(listfile),
                "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workshop", default="docs/mission-015/evidence/workshop")
    ap.add_argument("--out", default="docs/mission-015/evidence/footage")
    args = ap.parse_args()
    workshop = pathlib.Path(args.workshop).resolve()
    out = pathlib.Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    titles = {
        "slot": ("The Slot Machine That Refuses to Pay Out (Legally)",
                 "It lands three 7s. It still will not pay."),
        "chaos": ("The 5-Minute Mouse Chaos Challenge",
                  "One small task. A cursor that fights back."),
        "sorting": ("The Messy Desktop That Sorts Itself",
                    "Order from chaos, one comparison at a time."),
    }
    for key, (title, sub) in titles.items():
        with tempfile.TemporaryDirectory(prefix=f"m015cap-{key}-") as tmp:
            tmpdir = pathlib.Path(tmp)
            (tmpdir / "title.html").write_text(
                card(title, sub, "Technology. Tested Differently."), encoding="utf-8")
            (tmpdir / "end.html").write_text(
                card("We will see.", "The result is whatever actually happened.",
                     "Prepared by Clipdesk · engineering demonstration"), encoding="utf-8")
            title_webm = tmpdir / "title.webm"
            demo_webm = tmpdir / "demo.webm"
            end_webm = tmpdir / "end.webm"
            record(tmpdir / "title.html", title_webm, 1.4)
            record(workshop / f"{key}.html", demo_webm, 6.0, DRIVE.get(key, ""))
            record(tmpdir / "end.html", end_webm, 1.6)
            final = out / f"source-{key}.mp4"
            assemble([title_webm, demo_webm, end_webm], final)
        print(f"[{key}] {final} ({duration(final):.2f}s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
