"""Render Open Graph and social launch images from scripts/landing/og/template.html.

usage: make_social.py            (writes into web/public/landing/og and docs/landing/launch-kit/social)
"""
import pathlib
from playwright.sync_api import sync_playwright
from PIL import Image

root = pathlib.Path(__file__).resolve().parents[2]
tpl = (root / "scripts/landing/og/template.html").as_uri()
og = root / "web/public/landing/og"
kit = root / "docs/landing/launch-kit/social"
og.mkdir(parents=True, exist_ok=True); kit.mkdir(parents=True, exist_ok=True)

JOBS = [
    # (dir, name, w, h, query)
    (og, "og-default", 1200, 630, "v=default"),
    (og, "og-film", 1200, 630, "v=film&tone=dark"),
    (og, "og-open-source", 1200, 630, "v=oss&tone=lime"),
    (kit, "square-1080-ideas", 1080, 1080, "v=idea&tone=lime&layout=tall.sq"),
    (kit, "square-1080-local", 1080, 1080, "v=local&tone=dark&layout=tall.sq"),
    (kit, "x-header-1500x500", 1500, 500, "v=default&layout=banner"),
    (kit, "product-hunt-gallery-1270x760", 1270, 760, "v=default"),
    (kit, "product-hunt-gallery-2-1270x760", 1270, 760, "v=oss&tone=dark"),
    (kit, "youtube-thumbnail-1280x720", 1280, 720, "v=film&tone=dark"),
    (kit, "story-1080x1920", 1080, 1920, "v=default&layout=tall"),
]
with sync_playwright() as p:
    b = p.chromium.launch()
    for d, name, w, h, q in JOBS:
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.goto(f"{tpl}?{q}")
        pg.wait_for_selector("body[data-ready]")
        pg.wait_for_timeout(250)
        path = d / f"{name}.png"
        pg.screenshot(path=str(path))
        pg.close()
        # Quantise to keep the PNGs small; flat colour compresses well.
        Image.open(path).convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(path, optimize=True)
        print(name, path.stat().st_size // 1024, "KB")
    b.close()
