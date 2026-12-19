#!/usr/bin/env python3
"""Mission 032.3 — Firefox and WebKit compatibility for supported web flows.

Chromium stays the certified browser. This exercises the same real flows in
Firefox and WebKit and reports what genuinely works and what does not, rather
than assuming a browser is equivalent.

    CLIPDESK_WEB_URL=http://localhost:21177 \
      python3 docs/mission-032/browser_compat.py
"""
from __future__ import annotations

import json
import pathlib

from playwright.sync_api import sync_playwright

WEB = "http://localhost:21177"
EDIT = "9ff4ea56-d76c-4ae8-9e64-e864b3f3b48f"
OUT = pathlib.Path(__file__).resolve().parent / "evidence"


def check(browser, name: str) -> dict:
    result: dict[str, object] = {"browser": name}
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.set_default_timeout(60000)
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    try:
        page.goto(f"{WEB}/signin", wait_until="domcontentloaded")
        page.click('[data-testid="signin-alice"]')
        try:
            page.wait_for_url("**/", timeout=30000)
        except Exception:  # noqa: BLE001 - reported below
            pass
        page.wait_for_timeout(5000)
        result["auth_lands_on_discover"] = page.locator("text=/What is worth making today/").count() > 0
        result["url"] = page.url

        page.goto(f"{WEB}/library", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        result["library_rows"] = page.locator("a[href^='/create?idea=']").count()

        page.goto(f"{WEB}/studio/{EDIT}/edit", wait_until="domcontentloaded")
        page.wait_for_timeout(9000)
        result["editor_export_button"] = page.locator("header button:has-text('Export'), header button:has-text('Render again')").count()
        result["editor_video"] = page.locator("video").count()
        result["editor_timeline"] = page.locator("text=Timeline").count() + page.locator("text=/clips · .* zooms/").count()

        # The export control must be a real download in every browser.
        link = page.locator("a:has-text('Download MP4')")
        result["download_attribute"] = link.first.get_attribute("download") if link.count() else "absent"
        result["console_errors"] = errors[:3]
    except Exception as exc:  # noqa: BLE001 - reported per browser
        result["error"] = f"{type(exc).__name__}: {exc}"
    ctx.close()
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        for name, launcher in (("chromium", p.chromium),
                               ("firefox", p.firefox),
                               ("webkit", p.webkit)):
            try:
                browser = launcher.launch()
            except Exception as exc:  # noqa: BLE001
                results.append({"browser": name, "error": f"launch: {exc}"})
                continue
            results.append(check(browser, name))
            browser.close()
            print(json.dumps(results[-1]))
    (OUT / "browser-compat.json").write_text(json.dumps(results, indent=1))
    print(f"\nwrote {OUT / 'browser-compat.json'}")


if __name__ == "__main__":
    main()
