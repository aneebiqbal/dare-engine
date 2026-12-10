#!/usr/bin/env python3
"""Mission 009 visual evidence capture.

Signs in through the dev identity provider and captures creator + admin
surfaces at desktop and phone sizes in both themes. Real stored data from the
isolated scratch database; no production creator data is touched.

Usage:
    scripts/mission009_shots.py [base_url] [outdir]
"""
from __future__ import annotations

import pathlib
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3210"
CHANNEL = "9b160d66-beed-4d63-adf6-6fc85f0b744b"
IDEA = "8ac9ee25-66b4-4c9d-a9bc-22173f2622c0"
OUT = (
    pathlib.Path(sys.argv[2])
    if len(sys.argv) > 2
    else pathlib.Path(__file__).resolve().parents[1] / "docs" / "mission-009" / "after"
)

SURFACES = [
    ("today", "/"),
    ("brain", "/brain"),
    ("brainops", "/admin/brain"),
    ("director", "/director"),
    ("ideas", "/ideas"),
    ("scripts", "/scripts"),
    ("channel", f"/channels/{CHANNEL}"),
    ("production", "/production"),
    ("research", "/research"),
    ("teleprompter", f"/production/teleprompter/{IDEA}"),
    ("studio", "/studio"),
    ("settings", "/settings"),
    ("channels", "/channels"),
    ("library", "/library"),
    ("analytics", "/analytics"),
    ("discover", "/discover"),
]

SIZES = [("desktop", 1440, 900), ("phone", 390, 844)]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for size_name, width, height in SIZES:
            ctx = browser.new_context(viewport={"width": width, "height": height})
            page = ctx.new_page()
            page.goto(f"{BASE}/signin", wait_until="domcontentloaded")
            page.wait_for_timeout(2000)
            page.click('button:has-text("Continue as Admin")')
            page.wait_for_timeout(2500)
            if page.url.rstrip("/").endswith("/signin"):
                page.wait_for_timeout(1500)
                page.click('button:has-text("Continue as Admin")')
                page.wait_for_timeout(2500)
            if page.url.rstrip("/").endswith("/signin"):
                raise SystemExit("dev sign-in did not take")
            page.wait_for_timeout(1500)
            for name, path in SURFACES:
                for theme in ("light", "dark"):
                    sep = "&" if "?" in path else "?"
                    page.goto(f"{BASE}{path}{sep}theme={theme}", wait_until="domcontentloaded")
                    page.wait_for_timeout(1800)
                    if page.url.rstrip("/").endswith("/signin"):
                        raise SystemExit(f"session lost on {path}")
                    target = OUT / f"{name}-{size_name}-{theme}.png"
                    page.screenshot(path=str(target), full_page=True)
                    print(f"{target.name}  {page.title()}", flush=True)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
