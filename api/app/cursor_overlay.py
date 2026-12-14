"""Render the cursor overlay for an export (Mission 018.6).

The same authoritative camera rectangle (:func:`app.camera.camera_path_at`) that
the zoom uses places the pointer, so a cursor cannot drift out of the crop
differently in the preview and the file. The overlay is rendered as an RGBA
image sequence at the content frame rate and composited with FFmpeg's
``overlay`` filter, then the styled canvas is applied on top.

shortcut: full content-resolution frames make a long export's cursor pass the
dominant render cost; upgrade to a sprite/expression path when exports exceed a
few minutes.
"""
from __future__ import annotations

import math
import pathlib
import subprocess

from . import camera, cursor_assets, media

HOTSPOT = cursor_assets.hotspot()


def _smooth(samples: list[dict], smoothing: float) -> list[dict]:
    """Time-constant smoothing; ``smoothing`` 0 is raw, 1 is heavily damped."""
    if not samples:
        return []
    tau = max(1e-3, float(smoothing) * 0.25)
    out = [dict(samples[0])]
    for prev_sample, sample in zip(samples, samples[1:]):
        dt = max(0.0, float(sample["t"]) - float(prev_sample["t"]))
        k = 1.0 - math.exp(-dt / tau) if dt > 0 else 1.0
        out.append({
            "t": sample["t"],
            "x": out[-1]["x"] + (float(sample["x"]) - out[-1]["x"]) * k,
            "y": out[-1]["y"] + (float(sample["y"]) - out[-1]["y"]) * k,
            "v": bool(sample.get("v", True)),
        })
    return out


def _at(samples: list[dict], t: float):
    """Position at ``t``: interpolate short gaps, hold across long ones."""
    if not samples:
        return None
    times = [s["t"] for s in samples]
    import bisect

    i = bisect.bisect_right(times, t)
    if i == 0:
        return samples[0]
    a = samples[i - 1]
    if i < len(samples):
        b = samples[i]
        gap = b["t"] - a["t"]
        if 1e-6 < gap < 0.1:
            k = (t - a["t"]) / gap
            return {"x": a["x"] + (b["x"] - a["x"]) * k,
                    "y": a["y"] + (b["y"] - a["y"]) * k, "v": a["v"]}
    return a


def _window(src_w: float, src_h: float, out_w: int, out_h: int):
    scale = max(out_w / src_w, out_h / src_h)
    rw, rh = src_w * scale, src_h * scale
    return ((rw - out_w) / 2 / rw, (rw + out_w) / 2 / rw,
            (rh - out_h) / 2 / rh, (rh + out_h) / 2 / rh)


def _content_position(cx: float, cy: float, cam: dict, win) -> tuple[float, float]:
    wx0, wx1, wy0, wy1 = win
    z = max(1.0, cam["zoom"])
    u = 0.5 + (cx - cam["x"]) * z / (wx1 - wx0)
    v = 0.5 + (cy - cam["y"]) * z / (wy1 - wy0)
    return u, v


def render_overlay_sequence(telemetry: dict, block: dict, regions: list[dict],
                            src_w: float, src_h: float, out_w: int, out_h: int,
                            fps: int, transition: float, easing: str,
                            duration: float, tmp_dir: pathlib.Path) -> pathlib.Path | None:
    """Write ``cursor_%05d.png`` frames and return the sequence directory."""
    from PIL import Image, ImageDraw

    samples = _smooth(telemetry.get("samples") or [], float(block.get("smoothing") or 0))
    clicks = telemetry.get("clicks") or []
    if not samples and not clicks:
        return None
    win = _window(src_w, src_h, out_w, out_h)
    size_px = max(16, int(round(min(out_w, out_h) * 0.035 * float(block.get("size") or 1))))
    sprite = Image.open(cursor_assets.arrow_path(tmp_dir / "cursor.png", size_px,
                                                 str(block.get("style") or "standard")))
    ring = None
    if block.get("click_ripple"):
        ring = Image.open(cursor_assets.ring_path(tmp_dir / "ring.png", size_px * 2.4))
    spotlight = None
    if block.get("spotlight"):
        spotlight = Image.open(cursor_assets.spotlight_path(tmp_dir / "spotlight.png",
                                                            max(out_w, out_h) * 0.5))
    ripple_s = float(block.get("ripple_ms") or 450) / 1000.0
    frames = int(math.ceil(duration * fps))
    hx, hy = HOTSPOT
    for n in range(frames):
        t = n / fps
        img = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        cam = camera.camera_path_at(regions, src_w, src_h, out_w, out_h, fps,
                                    transition, easing, t)
        # Click ripples first, so the pointer sits on top.
        if ring is not None:
            for click in clicks:
                age = t - float(click["t"])
                if age < 0 or age > ripple_s:
                    continue
                u, v = _content_position(float(click["x"]), float(click["y"]), cam, win)
                if not (0 <= u <= 1 and 0 <= v <= 1):
                    continue
                k = age / ripple_s
                dim = int(ring.width * (0.25 + 0.75 * k))
                if dim < 2:
                    continue
                scaled = ring.resize((dim, dim), Image.LANCZOS)
                alpha = int(255 * (1 - k))
                layer = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                layer.paste(scaled, (int(u * out_w - dim / 2), int(v * out_h - dim / 2)),
                           scaled)
                layer.putalpha(layer.getchannel("A").point(lambda a: int(a * alpha / 255)))
                img = Image.alpha_composite(img, layer)
        pos = _at(samples, t) if samples else None
        visible = bool(pos and pos.get("v", True) and block.get("visible", True))
        if visible:
            u, v = _content_position(float(pos["x"]), float(pos["y"]), cam, win)
            if 0 <= u <= 1 and 0 <= v <= 1:
                px = int(u * out_w - sprite.width * hx)
                py = int(v * out_h - sprite.height * hy)
                if spotlight is not None:
                    layer = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                    sw = spotlight.width
                    layer.paste(spotlight, (int(u * out_w - sw / 2), int(v * out_h - sw / 2)),
                                spotlight)
                    img = Image.alpha_composite(img, layer)
                img.paste(sprite, (px, py), sprite)
                if block.get("click_emphasis"):
                    for click in clicks:
                        if abs(t - float(click["t"])) < 0.06:
                            d = ImageDraw.Draw(img)
                            d.ellipse([px - 4, py - 4, px + 4, py + 4],
                                      fill=(255, 255, 255, 210))
        img.save(tmp_dir / f"cursor_{n:05d}.png")
    return tmp_dir


def compose(video: str, sequence: pathlib.Path, out: str, fps: int) -> None:
    """Overlay the rendered cursor sequence onto the content-sized video."""
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
         "-framerate", str(fps), "-i", str(sequence / "cursor_%05d.png"),
         "-filter_complex", "[0:v][1:v]overlay=0:0",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", str(fps), out],
        check=True)
