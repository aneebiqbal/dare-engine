"""Original cursor sprites for the Mission 018.6 overlay.

These are Clipdesk's own vector-style pointer designs, drawn here as rasters.
They are not copied from any third-party cursor pack. Three styles cover the
common cases: a white arrow with a dark outline (standard), a thin dark arrow
(minimal) and a dark arrow with a light outline (high contrast).
"""
from __future__ import annotations

import math
import pathlib

# The pointer outline in a 100x100 design box. The hotspot is the tip at (14, 4).
_ARROW = [(14.0, 4.0), (14.0, 74.0), (30.0, 60.0), (42.0, 88.0),
          (56.0, 79.0), (44.0, 54.0), (68.0, 54.0)]

_STYLES = {
    "standard": {"fill": (255, 255, 255, 255), "outline": (20, 20, 22, 255),
                 "width": 7.0},
    "minimal": {"fill": (20, 20, 22, 255), "outline": (20, 20, 22, 255),
                "width": 9.0},
    "high-contrast": {"fill": (16, 16, 18, 255), "outline": (255, 255, 255, 255),
                      "width": 8.0},
}


def _draw_arrow(size_px: float, style: str):
    from PIL import Image, ImageDraw

    cfg = _STYLES.get(style, _STYLES["standard"])
    supersample = 4
    dim = max(16, int(round(size_px * supersample)))
    img = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    scale = dim / 100.0
    pts = [(x * scale, y * scale) for x, y in _ARROW]
    width = max(1, int(round(cfg["width"] * scale)))
    draw.polygon(pts, fill=cfg["fill"], outline=cfg["outline"], width=width)
    if size_px != dim:
        img = img.resize((max(16, int(round(size_px))),) * 2, Image.LANCZOS)
    return img


def arrow_path(path: pathlib.Path, size_px: float, style: str = "standard") -> pathlib.Path:
    """Write the pointer sprite and return its path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _draw_arrow(size_px, style).save(path)
    return path


def ring_path(path: pathlib.Path, size_px: float, color=(255, 255, 255, 255)) -> pathlib.Path:
    """A click-ripple ring sprite (hollow circle)."""
    from PIL import Image, ImageDraw

    supersample = 4
    dim = max(16, int(round(size_px * supersample)))
    img = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    inset = dim * 0.06
    width = max(2, int(round(dim * 0.09)))
    draw.ellipse([inset, inset, dim - inset, dim - inset], outline=color, width=width)
    img = img.resize((max(16, int(round(size_px))),) * 2, Image.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def spotlight_path(path: pathlib.Path, size_px: float) -> pathlib.Path:
    """A dark mask with a clear circular window, for the optional spotlight."""
    from PIL import Image, ImageDraw

    dim = max(32, int(round(size_px)))
    img = Image.new("RGBA", (dim, dim), (0, 0, 0, 190))
    draw = ImageDraw.Draw(img)
    margin = dim * 0.04
    draw.ellipse([margin, margin, dim - margin, dim - margin], fill=(0, 0, 0, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def hotspot(style: str = "standard") -> tuple[float, float]:
    """The sprite pixel that sits on the recorded pointer position."""
    return (14.0 / 100.0, 4.0 / 100.0)
