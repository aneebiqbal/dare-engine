"""Render the launch film frame by frame from the live page.

usage:
  render_film.py stills <outdir> [h|v] [t1,t2,...]     # poster frames / review
  render_film.py video  <outdir> [h|v] [--fps 30]      # PNG frames -> mp4 + webm via ffmpeg

The page exposes window.__film.seek(seconds); every frame is deterministic, so
the result does not depend on the capture machine's speed. No audio track.
"""
import pathlib, subprocess, sys, shutil
from playwright.sync_api import sync_playwright

mode, out = sys.argv[1], pathlib.Path(sys.argv[2])
fmt = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] in ("h", "v") else "h"
base = "http://127.0.0.1:3210"
if "--base" in sys.argv:
    base = sys.argv[sys.argv.index("--base") + 1]
fps = int(sys.argv[sys.argv.index("--fps") + 1]) if "--fps" in sys.argv else 30
w, h = (1920, 1080) if fmt == "h" else (1080, 1920)
out.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1).new_page()
    pg.goto(f"{base}/landing/film?record=1&format={fmt}", wait_until="load", timeout=120000)
    pg.wait_for_function("window.__film && document.fonts.status === 'loaded'", timeout=60000)
    pg.wait_for_timeout(800)
    dur = pg.evaluate("window.__film.duration")
    seek = "t => new Promise(r => { window.__film.seek(t); requestAnimationFrame(() => requestAnimationFrame(r)); })"
    if mode == "stills":
        times = [float(x) for x in sys.argv[4].split(",")] if len(sys.argv) > 4 and sys.argv[4][0].isdigit() else [3, 8.5, 13, 16.5, 22.5, 30, 36.5, 42.5]
        for t in times:
            pg.evaluate(seek, t)
            pg.screenshot(path=str(out / f"film-{fmt}-{t:05.1f}s.png"))
        print("stills", len(times))
    else:
        frames = out / f"frames-{fmt}"
        if frames.exists():
            shutil.rmtree(frames)
        frames.mkdir()
        n = int(dur * fps)
        for i in range(n):
            pg.evaluate(seek, i / fps)
            pg.screenshot(path=str(frames / f"{i:05d}.png"))
        b.close()
        name = "clipdesk-launch-16x9" if fmt == "h" else "clipdesk-launch-9x16"
        src = ["-framerate", str(fps), "-i", str(frames / "%05d.png")]
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "slow", "-movflags", "+faststart", str(out / f"{name}.mp4")], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-crf", "34", "-b:v", "0", "-row-mt", "1", str(out / f"{name}.webm")], check=True)
        shutil.rmtree(frames)
        print("video", n, "frames")
        sys.exit(0)
    b.close()
