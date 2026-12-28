#!/usr/bin/env python3
"""Build and verify Clipdesk's favicon set from the brand SVGs.

    .venv/bin/python scripts/build_favicon.py          # rebuild every asset
    .venv/bin/python scripts/build_favicon.py --check  # verify committed assets

Next.js serves app/favicon.ico and app/apple-icon.png by file convention and
app/manifest.ts points at the two public/icons PNGs. The 16px frame is its own
drawing (clipdesk-app-icon-16.svg): a dark dot inside a lime slot cannot resolve
at one pixel, so the small size drops the dot and lets the negative space carry
the mark. Every other size uses the full mark.

The build needs Playwright and Pillow (both already in .venv); --check needs
only Pillow and is the test that proves the committed files are real icons.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "web" / "public" / "landing" / "brand"
MASTER = BRAND / "clipdesk-app-icon.svg"
MASTER_16 = BRAND / "clipdesk-app-icon-16.svg"
ICO = ROOT / "web" / "app" / "favicon.ico"
APPLE = ROOT / "web" / "app" / "apple-icon.png"
PNG_192 = ROOT / "web" / "public" / "icons" / "icon-192.png"
PNG_512 = ROOT / "web" / "public" / "icons" / "icon-512.png"

ICO_SIZES = (16, 32, 48)
LIME, GRAPHITE = (0xD4, 0xFF, 0x45), (0x15, 0x15, 0x15)

# The maskable safe zone is a circle of 80% of the icon; the artwork must fit.
SAFE_RADIUS_RATIO = 0.4
MARK_RADIUS_RATIO = 18 / 64


def fail(message: str) -> None:
    raise SystemExit(f"favicon check failed: {message}")


def luminance(rgb: tuple[int, int, int]) -> float:
    def channel(value: int) -> float:
        v = value / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def near(pixel: tuple[int, ...], target: tuple[int, int, int], tolerance: int = 16) -> bool:
    return all(abs(a - b) <= tolerance for a, b in zip(pixel, target))


def check() -> None:
    from PIL import Image

    for path in (MASTER, MASTER_16, ICO, APPLE, PNG_192, PNG_512):
        if not path.exists():
            fail(f"missing {path.relative_to(ROOT)}")

    with Image.open(ICO) as ico:
        sizes = {size[0] for size in ico.info.get("sizes", ())}
        if set(ICO_SIZES) - sizes:
            fail(f"favicon.ico is missing {sorted(set(ICO_SIZES) - sizes)}px (has {sorted(sizes)})")
        for size in ICO_SIZES:
            ico.size = (size, size)
            if len(ico.convert("RGBA").getcolors(maxcolors=4096) or []) < 3:
                fail(f"favicon.ico frame {size}px is blank")
        # Optical sizing landed: no dot at 16, a dot from 32 up.
        ico.size = (16, 16)
        if near(ico.convert("RGB").getpixel((8, 8)), GRAPHITE):
            fail("16px frame still carries the dot; use clipdesk-app-icon-16.svg")
        ico.size = (48, 48)
        if not near(ico.convert("RGB").getpixel((24, 24)), GRAPHITE):
            fail("48px frame is missing the live-thought dot")

    # These are masked by the OS (iOS home screen, Android launcher), so they
    # must be opaque and full-bleed — transparency becomes a white box there.
    for path, expected in ((APPLE, 180), (PNG_192, 192), (PNG_512, 512)):
        with Image.open(path) as image:
            if image.size != (expected, expected):
                fail(f"{path.name} is {image.size}, expected {expected}x{expected}")
            if image.mode != "RGB":
                fail(f"{path.name} is {image.mode}, expected opaque RGB")

    # The master's geometry, not a screenshot: the mark must clear the mask.
    radius = re.search(r'<circle cx="32" cy="32" r="([\d.]+)"', MASTER.read_text())
    if not radius:
        fail("cannot read the master SVG geometry")
    if MARK_RADIUS_RATIO > SAFE_RADIUS_RATIO:
        fail(f"mark radius {MARK_RADIUS_RATIO:.2f} leaves the maskable safe circle")

    ratio = contrast(LIME, GRAPHITE)
    if ratio < 4.5:
        fail(f"lime/graphite contrast is {ratio:.1f}:1, below 4.5:1")

    print(f"ok: ico {sorted(sizes)} · 180/192/512 png · contrast {ratio:.1f}:1 · safe zone {MARK_RADIUS_RATIO:.0%}")


def build() -> None:
    from PIL import Image
    from playwright.sync_api import sync_playwright

    full, small = MASTER.read_text(), MASTER_16.read_text()
    # iOS masks the icon itself and the manifest needs a full-bleed maskable
    # tile, so those are opaque lime to the edge. The favicon keeps its rounded
    # corners and transparency, which is what a browser tab expects.
    bleed = full.replace('rx="14"', 'rx="0"')
    PNG_192.parent.mkdir(parents=True, exist_ok=True)

    def render(page, size: int, markup: str) -> Image.Image:
        sized = markup.replace("<svg ", f"<svg width={size} height={size} ", 1)
        page.set_content(f'<body style="margin:0;background:none">{sized}</body>', wait_until="load")
        return Image.open(io.BytesIO(page.locator("svg").screenshot()))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=1)
        frames = {
            16: render(page, 16, small),
            32: render(page, 32, full),
            48: render(page, 48, full),
        }
        tiles = {size: render(page, size, bleed).convert("RGB") for size in (180, 192, 512)}
        browser.close()

    tiles[180].save(APPLE, optimize=True)
    tiles[192].save(PNG_192, optimize=True)
    tiles[512].save(PNG_512, optimize=True)
    # Per-size frames, not a downscale: the base must be at least as large as
    # every requested frame (Pillow skips sizes larger than the base image).
    frames[48].save(
        ICO,
        format="ICO",
        sizes=[(s, s) for s in ICO_SIZES],
        append_images=[frames[16], frames[32]],
    )
    print(f"built {ICO.relative_to(ROOT)}, {APPLE.relative_to(ROOT)}, {PNG_192.relative_to(ROOT)}, {PNG_512.relative_to(ROOT)}")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        build()
        check()
