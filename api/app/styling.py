"""Recording-friendly visual composition: aspect, background, padding, corners.

Mission 018. Independent implementation (no upstream code). The geometry is
expressed relative to a 1080 px-tall reference canvas so a 4K export matches a
1080p preview, only sharper. ``drafts.plan`` stays the canonical model: a plan
may carry a ``style`` object, and the renderer is a pure function of it.
"""
from __future__ import annotations

import math
import pathlib

from . import media, storage

ASPECTS = {
    "9:16": (9, 16),
    "16:9": (16, 9),
    "1:1": (1, 1),
    "4:5": (4, 5),
}
REF_HEIGHT = 1080.0


class StyleError(RuntimeError):
    """A style cannot be rendered."""


def canvas_size(aspect: str, source_w: float | None = None,
                source_h: float | None = None) -> tuple[int, int]:
    """Output canvas size for an aspect ratio (``auto`` keeps the source)."""
    if aspect == "auto":
        if source_w and source_h:
            return (int(source_w), int(source_h))
        return (1080, 1920)
    if aspect not in ASPECTS:
        raise StyleError(f"unsupported aspect {aspect!r}")
    rw, rh = ASPECTS[aspect]
    # The shorter side is the 1080 reference, so a portrait canvas is taller.
    if rw >= rh:
        h = int(REF_HEIGHT)
        w = int(round(h * rw / rh))
        if w % 2:
            w += 1
    else:
        w = int(REF_HEIGHT)
        h = int(round(w * rh / rw))
        if h % 2:
            h += 1
    return (w, h)


def content_size(aspect: str, padding: float = 0.08,
                 source_w: float | None = None,
                 source_h: float | None = None) -> tuple[int, int]:
    """The recorded frame's size inside the canvas after padding."""
    cw, ch = canvas_size(aspect, source_w, source_h)
    pad = int(round(float(padding) * min(cw, ch)))
    return (max(2, cw - 2 * pad), max(2, ch - 2 * pad))


def _gradient_png(path: pathlib.Path, w: int, h: int, angle: float,
                  stops: list[dict]) -> None:
    """A smooth gradient with PIL only.

    This used to build the projection with numpy, which the API image does not
    ship: a professional edit that chose a gradient background failed to render
    with "No module named 'numpy'". A 64x64 projection resized to the canvas is
    visually identical and has no dependency.
    """
    from PIL import Image

    stops = sorted(stops, key=lambda s: float(s.get("at", 0.0)))
    if len(stops) < 2:
        raise StyleError("a gradient needs at least two stops")
    ats = [float(s.get("at", 0.0)) for s in stops]
    cols = [[int(str(s.get("color", "#000000")).lstrip("#")[i:i + 2], 16)
             for i in (0, 2, 4)] for s in stops]

    def colour(t: float) -> tuple[int, int, int]:
        t = min(1.0, max(0.0, t))
        for i in range(len(ats) - 1):
            if t <= ats[i + 1]:
                span = (ats[i + 1] - ats[i]) or 1e-6
                f = (t - ats[i]) / span
                return tuple(int(cols[i][c] + (cols[i + 1][c] - cols[i][c]) * f)
                             for c in range(3))  # type: ignore[return-value]
        return tuple(cols[-1])  # type: ignore[return-value]

    a = math.radians(float(angle))
    dx, dy = math.sin(a), -math.cos(a)  # CSS: 0° points up, 90° right
    sw, sh = 64, 64
    small = Image.new("RGB", (sw, sh))
    px = small.load()
    projs = [x * dx + y * dy for x in range(sw) for y in range(sh)]
    lo, hi = min(projs), max(projs)
    for y in range(sh):
        for x in range(sw):
            px[x, y] = colour((x * dx + y * dy - lo) / (hi - lo + 1e-6))
    small.resize((max(2, w), max(2, h)), Image.BILINEAR).save(path)


def _rounded_mask(path: pathlib.Path, w: int, h: int, radius: float) -> None:
    from PIL import Image, ImageDraw

    img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(img)
    r = max(0.0, min(float(radius), min(w, h) / 2.0))
    draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    img.save(path)


def _run(cmd: list[str]) -> None:
    import subprocess
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise StyleError(f"ffmpeg failed: {proc.stderr[-800:]}")


def _duration(path: str) -> float:
    import subprocess
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return 0.0


def apply_style(src: str, dst: str, style: dict, tmp_dir: str, fps: int = 30,
                source_size: tuple[float, float] | None = None) -> dict:
    """Compose ``src`` onto a styled canvas and write ``dst``.

    ``style`` keys: ``aspect``, ``padding``, ``cornerRadius``, ``background``
    (``{kind:solid,color}`` | ``{kind:gradient,angle,stops}`` |
    ``{kind:image,key}``), ``backgroundBlur``. Returns the real output size.
    """
    src = pathlib.Path(src)
    if not src.is_file():
        raise StyleError("the source video is missing")
    aspect = str(style.get("aspect") or "9:16")
    # `auto` keeps the recording's own aspect. Without the source size it fell
    # back to a 1080x1920 portrait canvas, which letterboxed a landscape take.
    sw, sh = source_size if source_size else (None, None)
    out_w, out_h = canvas_size(aspect, sw, sh)
    padding = float(style.get("padding", 0.08))
    cw, ch = content_size(aspect, padding, sw, sh)
    radius = float(style.get("cornerRadius", 14.0)) * (min(cw, ch) / REF_HEIGHT)
    bg = style.get("background") or {"kind": "solid", "color": "#151515"}
    tmp = pathlib.Path(tmp_dir)
    tmp.mkdir(parents=True, exist_ok=True)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src)]
    blur = bool(style.get("backgroundBlur"))
    if not blur:
        kind = str(bg.get("kind") or "solid")
        if kind == "gradient":
            p = tmp / "bg.png"
            _gradient_png(p, out_w, out_h, float(bg.get("angle", 135.0)),
                          list(bg.get("stops") or []))
            # An image input must share the video's frame rate or the filter
            # graph deadlocks waiting for the looped stream.
            cmd += ["-framerate", str(fps), "-loop", "1", "-i", str(p)]
        elif kind == "image":
            key = str(bg.get("key") or "").strip()
            if not key:
                raise StyleError("an image background needs a storage key")
            cmd += ["-framerate", str(fps), "-loop", "1", "-i", str(storage.local_path(key))]
        else:
            color = str(bg.get("color") or "#151515")
            cmd += ["-f", "lavfi", "-i", f"color=c={color}:s={out_w}x{out_h}"]

    mask = tmp / "mask.png"
    _rounded_mask(mask, cw, ch, radius)
    cmd += ["-framerate", str(fps), "-loop", "1", "-i", str(mask)]
    mask_index = 1 if blur else 2  # with a blurred background there is no bg input

    fg = (f"[0:v]scale={cw}:{ch}:force_original_aspect_ratio=decrease,setsar=1,"
          f"format=rgba,pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:color=0x00000000[fg];"
          f"[{mask_index}:v]format=gray,scale={cw}:{ch}[mk];"
          f"[fg][mk]alphamerge[fgm]")
    if blur:
        bgf = (f"[fg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
               f"crop={out_w}:{out_h},boxblur=20:5[bg];"
               f"[bg][fgm]overlay=(W-w)/2:(H-h)/2[out]")
    else:
        bgf = (f"[1:v]scale={out_w}:{out_h}[bg];"
               f"[bg][fgm]overlay=(W-w)/2:(H-h)/2[out]")
    # An explicit duration is required: `-shortest` alone deadlocks against a
    # looped image input, and a looped input otherwise encodes forever.
    duration = _duration(str(src))
    cmd += ["-filter_complex", fg + ";" + bgf, "-map", "[out]", "-map", "0:a?",
            "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)]
    _run(cmd)
    return {"width": out_w, "height": out_h, "content": [cw, ch]}
