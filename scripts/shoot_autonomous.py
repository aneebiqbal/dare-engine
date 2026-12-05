"""Browser certification for the dashboard's Autonomous controls.

Signs in through the real API against a dev stack, drives the real app, and
captures the operating surface at desktop and mobile in both themes. Every
number on screen comes from `GET /system/golden-time`; nothing is stubbed.

    DEV_API_PORT=8012 DEV_WEB_PORT=3112 .venv/bin/python scripts/shoot_autonomous.py

Screenshots land in benchmarks/screenshots/autonomous-<date>/ with a manifest,
and the script prints console errors so a silent failure cannot pass.
"""
from __future__ import annotations

import datetime
import json
import os
import pathlib
import sys

from playwright.sync_api import sync_playwright

API = f"http://127.0.0.1:{os.environ.get('DEV_API_PORT', '8012')}"
BASE = f"http://127.0.0.1:{os.environ.get('DEV_WEB_PORT', '3112')}"
OUT = (pathlib.Path(__file__).resolve().parents[1] / "benchmarks" / "screenshots"
       / ("autonomous-" + datetime.date.today().isoformat()))
OUT.mkdir(parents=True, exist_ok=True)

VIEWPORTS = [("desktop", 1440, 900), ("mobile", 390, 844)]


def api_sign_in(context, name: str) -> dict:
    csrf = context.request.get(f"{API}/auth/csrf").json()["csrf"]
    res = context.request.post(f"{API}/auth/dev/sign-in",
                               headers={"X-CSRF-Token": csrf},
                               data={"display_name": name})
    if not res.ok:
        raise SystemExit(f"sign-in failed: {res.status} {res.text()[:200]}")
    return res.json()["user"]


def main() -> int:
    report = {"console_errors": [], "shots": [], "golden_time": None}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        user = api_sign_in(context, "Reviewer")
        report["user"] = user["id"]

        page = context.new_page()
        page.on("console", lambda m: report["console_errors"].append(m.text)
                if m.type == "error" else None)
        page.on("pageerror", lambda e: report["console_errors"].append(str(e)))

        page.goto(f"{BASE}/?theme=light", wait_until="networkidle")
        page.wait_for_selector("text=Autonomous", timeout=20000)
        # An onboarding dialog may sit above the page; dismiss it so the capture
        # is the operating surface, not a first-run tour.
        for label in ("Skip", "Close", "Got it", "Dismiss", "Not now"):
            button = page.query_selector(f"button:has-text('{label}')")
            if button and button.is_visible():
                button.click()
                page.wait_for_timeout(300)
                break
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

        # The real payload the card renders, captured from the API the page used.
        csrf = context.request.get(f"{API}/auth/csrf").json()["csrf"]
        status = context.request.get(f"{API}/system/golden-time",
                                     headers={"X-CSRF-Token": csrf}).json()
        report["golden_time"] = {
            "mode": status.get("mode"),
            "available_gb": status.get("resources", {}).get("available_gb"),
            "swap_used_gb": status.get("resources", {}).get("swap_used_gb"),
            "power": status.get("resources", {}).get("power"),
            "resident_models": status.get("resources", {}).get("resident_models"),
            "blockers": status.get("blockers"),
        }

        def shot(name: str) -> None:
            path = OUT / f"{name}.png"
            page.screenshot(path=str(path), full_page=True)
            report["shots"].append(path.name)

        # The app's `?theme=` override is the deterministic switch; emulate_media
        # is the fallback when the query param is ignored.
        for name, width, height in VIEWPORTS:
            page.set_viewport_size({"width": width, "height": height})
            page.goto(f"{BASE}/?theme=dark", wait_until="networkidle")
            page.wait_for_timeout(700)
            shot(f"dashboard-{name}-dark")
            page.goto(f"{BASE}/?theme=light", wait_until="networkidle")
            page.wait_for_timeout(700)
            shot(f"dashboard-{name}-light")

        # The Autonomous card sits below the fold on mobile; capture it directly
        # rather than leaving its mobile layout unverified.
        def shot_viewport(name: str) -> None:
            # Not full_page: a position:fixed launcher is painted at its viewport
            # position in a full-page capture and looks like it overlaps content.
            path = OUT / f"{name}.png"
            page.screenshot(path=str(path), full_page=False)
            report["shots"].append(path.name)

        page.goto(f"{BASE}/?theme=light", wait_until="networkidle")
        page.locator("h2", has_text="Autonomous").scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        shot_viewport("autonomous-mobile-light")
        page.goto(f"{BASE}/?theme=dark", wait_until="networkidle")
        page.locator("h2", has_text="Autonomous").scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        shot_viewport("autonomous-mobile-dark")

        (OUT / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
        browser.close()
    print(json.dumps(report, indent=2))
    return 0 if not report["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
