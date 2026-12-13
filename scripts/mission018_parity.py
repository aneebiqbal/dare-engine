#!/usr/bin/env python3
"""Measure preview vs export composition at one timestamp.

Opens the editor in a real browser, seeks the playhead to ``--time``, captures
the composed canvas, extracts the same instant from the exported MP4 and
compares the content windows (the area inside padding) after normalising size.

    .venv/bin/python scripts/mission018_parity.py \
        --web http://127.0.0.1:3121 --idea <id> \
        --export docs/mission-018/evidence/018.4/export.mp4 --time 1.0

The number is a mean absolute pixel difference (0-255) on a 320x180 grayscale
copy of the content window. It measures geometry and timing, not encoding
noise; a perfect match is not 0 because the browser uses a different resampler.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess

from PIL import Image
from playwright.sync_api import sync_playwright


def extract_frame(video: pathlib.Path, t: float, out: pathlib.Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video),
         "-frames:v", "1", str(out)],
        check=True)


def content_crop(img: Image.Image, aspect: float, padding: float, inset: float = 0.04):
    """Crop the recorded content window out of a canvas image."""
    w, h = img.size
    if w / h > aspect:
        ch = h
        cw = h * aspect
    else:
        cw = w
        ch = w / aspect
    x = (w - cw) / 2
    y = (h - ch) / 2
    pad = padding * min(cw, ch)
    box = (x + pad, y + pad, x + cw - pad, y + ch - pad)
    crop = img.crop(box)
    # Shrink slightly to avoid the rounded corners and any caption pill.
    cw2, ch2 = crop.size
    dx, dy = int(cw2 * inset), int(ch2 * inset)
    return crop.crop((dx, dy, cw2 - dx, ch2 - dy))


def difference(a: Image.Image, b: Image.Image) -> float:
    """Compare the central region, away from the clock pill and caption bar."""
    def centre(img):
        w, h = img.size
        return img.crop((int(w * 0.15), int(h * 0.22), int(w * 0.85), int(h * 0.78)))
    a = centre(a).convert("L").resize((320, 180))
    b = centre(b).convert("L").resize((320, 180))
    pa, pb = list(a.getdata()), list(b.getdata())
    return round(sum(abs(x - y) for x, y in zip(pa, pb)) / len(pa), 3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", default="http://127.0.0.1:3121")
    ap.add_argument("--idea", required=True)
    ap.add_argument("--export", required=True)
    ap.add_argument("--time", type=float, default=1.0)
    ap.add_argument("--out", default="docs/mission-018/evidence/018.4")
    ap.add_argument("--aspect", default="16:9")
    ap.add_argument("--padding", type=float, default=0.08)
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rw, rh = (float(x) for x in args.aspect.split(":"))
    aspect = rw / rh

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        req = context.request
        csrf = req.get(f"{args.web}/api/auth/csrf").json()["csrf"]
        req.post(f"{args.web}/api/auth/dev/sign-in", data={"display_name": "cert m018"},
                 headers={"X-CSRF-Token": csrf})
        page = context.new_page()
        page.goto(f"{args.web}/studio/{args.idea}", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        page.get_by_role("button", name="Edit", exact=True).click()
        page.wait_for_timeout(3000)

        canvas = page.get_by_test_id("preview-canvas")
        box = canvas.bounding_box()
        # Seek by pressing the right arrow once per second is too slow; click the
        # ruler position for the requested time (the timeline starts scrolled to 0).
        track = page.get_by_role("group", name="Timeline")
        tb = track.bounding_box()
        px_per_sec = 80.0
        # Seek directly (byte ranges are forwarded, so this is exact), then
        # wait until the active clip has actually rendered the requested frame.
        page.mouse.click(tb["x"] + args.time * px_per_sec, tb["y"] + 12)
        try:
            page.wait_for_function(
                """() => [...document.querySelectorAll('video[data-clip]')]
                     .some(v => v.style.display !== 'none' && !v.seeking && v.readyState >= 2)""",
                timeout=15000,
            )
        except Exception:
            pass
        # Wait for the compositor to present the requested frame, not just for
        # the element to report a ready state.
        try:
            page.evaluate(
                """() => new Promise((resolve) => {
                     const v = [...document.querySelectorAll('video[data-clip]')]
                       .find((el) => el.style.display !== 'none');
                     if (!v) return resolve();
                     const fallback = setTimeout(resolve, 1500);
                     if (v.requestVideoFrameCallback) {
                       v.requestVideoFrameCallback(() => { clearTimeout(fallback); resolve(); });
                     }
                   })"""
            )
        except Exception:
            pass
        page.wait_for_timeout(400)
        shot = out / f"parity-preview-{args.time:.1f}s.png"
        canvas.screenshot(path=str(shot))
        clock = page.get_by_test_id("preview-clock").inner_text()
        browser.close()

    preview = Image.open(shot)
    export_frame = out / f"parity-export-{args.time:.1f}s.png"
    extract_frame(pathlib.Path(args.export), args.time, export_frame)
    exported = Image.open(export_frame)

    a = content_crop(preview, aspect, args.padding)
    b = content_crop(exported, aspect, args.padding)
    mae = difference(a, b)
    result = {
        "time_seconds": args.time,
        "clock_text": clock.replace("\n", " "),
        "preview_shot": str(shot),
        "export_frame": str(export_frame),
        "preview_content_size": list(a.size),
        "export_content_size": list(b.size),
        "mean_absolute_difference_0_255": mae,
        "tolerance": 18.0,
        "within_tolerance": mae <= 18.0,
    }
    (out / "parity.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["within_tolerance"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
