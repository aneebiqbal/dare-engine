"""Headless screenshots of every page at phone and desktop widths, light and dark.

Writes into docs/screens/. Run with the stack up and NEXT_PUBLIC_API_MOCK=1 so
pages whose backend does not exist still render their filled state.
"""
import os
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = pathlib.Path(os.environ.get("CLIPDESK_SCREENS_DIR", ROOT / "docs" / "screens")).resolve()
BASE = os.environ.get("CLIPDESK_WEB_URL", "http://localhost:3100")

PAGES = [
    ("landing", "/landing"),
    ("signin", "/signin"),
    ("signup", "/signup"),
    ("discover", "/"),
    ("create", "/create"),
    ("library", "/library"),
    ("settings", "/settings"),
    ("help", "/help"),
    ("pricing", "/pricing"),
    ("styleguide", "/styleguide"),
    ("terms", "/terms"),
    ("privacy", "/privacy"),
    ("admin", "/admin/overview"),
    ("admin-research", "/admin/research"),
    ("admin-content", "/admin/content"),
    ("admin-brain", "/admin/brain"),
    ("admin-creators", "/admin/creators"),
    ("admin-models", "/admin/models"),
    ("admin-tools", "/admin/tools"),
    ("admin-analytics", "/admin/analytics"),
    ("admin-system", "/admin/system"),
]

SIZES = [("phone", 390, 844), ("desktop", 1280, 900)]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for size_name, width, height in SIZES:
            for theme in ("dark", "light"):
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                for name, path in PAGES:
                    url = f"{BASE}{path}?theme={theme}"
                    page.goto(url, wait_until="networkidle")
                    page.wait_for_timeout(400)
                    target = OUT / f"{size_name}-{theme}-{name}.png"
                    page.screenshot(path=str(target), full_page=True)
                    print(f"{target.relative_to(ROOT)}")
                context.close()
        browser.close()


if __name__ == "__main__":
    sys.exit(main())
