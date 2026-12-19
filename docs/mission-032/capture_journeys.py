#!/usr/bin/env python3
"""Mission 032.3 — the three creator journeys, re-run on the final source.

Every step is a real browser interaction against the isolated runtime. Each
journey prints what it actually observed and writes a screenshot per stage, so
the report can be evidence-first rather than a claim.

    CLIPDESK_API_URL=http://localhost:21176 CLIPDESK_WEB_URL=http://localhost:21177 \
      python3 docs/mission-032/capture_journeys.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
FOOTAGE = ROOT / "docs" / "mission-032" / "footage"
OUT = ROOT / "docs" / "mission-032" / "evidence"
API = "http://localhost:21176"
WEB = "http://localhost:21177"

SHORT = FOOTAGE / "m032_b_comparison.mp4"
LONG = FOOTAGE / "m032_long_take.mp4"


def shot(page, name: str) -> None:
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)


def sign_in(page) -> None:
    for _ in range(3):
        page.goto(f"{WEB}/signin", wait_until="domcontentloaded")
        # The dev sign-in is a state-changing route: it needs the double-submit
        # CSRF cookie, which the page fetches on mount. Clicking before it
        # lands is a real 403, so wait for the cookie.
        for _ in range(40):
            if any(c.get("name") == "clipdesk_csrf" for c in page.context.cookies()):
                break
            page.wait_for_timeout(250)
        page.click('[data-testid="signin-alice"]')
        try:
            page.wait_for_url("**/", timeout=30000)
            page.wait_for_timeout(4000)
            return
        except Exception:  # noqa: BLE001 - a retry is cheaper than a failed journey
            continue
    raise RuntimeError("sign-in did not land on the workspace")


def wait_text(page, text: str, timeout: float = 120000) -> bool:
    try:
        page.wait_for_selector(f"text={text}", timeout=timeout)
        return True
    except Exception:  # noqa: BLE001 - reported, never fatal
        return False


def import_file(page, path: pathlib.Path) -> None:
    page.locator('input[type="file"]').first.set_input_files(str(path))


def understand_and_wait(page, log: list[str]) -> None:
    # Wait for the imported recording's card, then press its real button.
    try:
        page.wait_for_selector("button:has-text('Understand this recording')", timeout=60000)
    except Exception:  # noqa: BLE001 - reported below
        log.append("understand: no recording card appeared")
        return
    page.locator("button:has-text('Understand this recording')").first.click()
    page.wait_for_timeout(1500)
    # The honest state line: wait for a real result, never a queued job.
    for _ in range(240):
        detail = page.locator("[data-testid='analysis-detail']").first
        try:
            text = detail.inner_text()
        except Exception:  # noqa: BLE001
            text = ""
        if "found" in text or "No speech" in text:
            log.append(f"analysis: {text}")
            return
        page.wait_for_timeout(2000)
    log.append("analysis: TIMEOUT")


def open_editor_and_export(page, log: list[str]) -> None:
    page.locator("ol button").filter(has_text="Edit").first.click()
    page.wait_for_timeout(1500)
    page.locator("button:has-text('Open the editor')").first.click()
    page.wait_for_url("**/studio/*/edit", timeout=60000)
    page.wait_for_selector("button:has-text('Export'), button:has-text('Render again')", timeout=120000)
    page.wait_for_timeout(2500)
    page.locator("button:has-text('Export'), button:has-text('Render again')").first.click()
    for _ in range(120):
        if page.locator("text=Export ready").count() or page.locator("button:has-text('Render again')").count():
            log.append("export: ready")
            return
        page.wait_for_timeout(2000)
    log.append("export: TIMEOUT")


def journey_a(page, log: list[str]) -> None:
    sign_in(page)
    page.goto(f"{WEB}/", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    shot(page, "journey-A-1-discover")
    page.locator("button:has-text('Make this video')").first.click()
    page.wait_for_url("**/create?idea=*", timeout=60000)
    page.wait_for_timeout(6000)
    shot(page, "journey-A-2-prepare")
    log.append(f"A prepare url: {page.url}")
    page.locator("button:has-text('Record')").first.click()
    page.wait_for_timeout(2500)
    import_file(page, SHORT)
    page.wait_for_timeout(6000)
    shot(page, "journey-A-3-imported")
    understand_and_wait(page, log)
    shot(page, "journey-A-4-understood")
    open_editor_and_export(page, log)
    shot(page, "journey-A-5-editor-export")


def journey_b(page, log: list[str]) -> None:
    sign_in(page)
    page.goto(f"{WEB}/create", wait_until="domcontentloaded")
    page.wait_for_timeout(3500)
    shot(page, "journey-B-1-create")
    page.locator("button:has-text('Import footage')").first.click()
    page.wait_for_url("**/create?idea=*", timeout=60000)
    page.wait_for_timeout(6000)
    shot(page, "journey-B-2-record")
    import_file(page, SHORT)
    page.wait_for_timeout(6000)
    understand_and_wait(page, log)
    shot(page, "journey-B-3-understood")
    open_editor_and_export(page, log)
    shot(page, "journey-B-4-editor-export")


def journey_c(page, log: list[str]) -> None:
    sign_in(page)
    page.goto(f"{WEB}/create", wait_until="domcontentloaded")
    page.wait_for_timeout(3500)
    page.locator("button:has-text('Start with an idea')").first.click()
    page.wait_for_timeout(1200)
    page.locator("#custom-idea").fill("Show how a paper bridge collapses under coins.")
    page.locator("button:has-text('Start creating')").first.click()
    page.wait_for_url("**/create?idea=*", timeout=60000)
    page.wait_for_timeout(6000)
    shot(page, "journey-C-1-custom-prepare")
    log.append(f"C prepare url: {page.url}")
    page.locator("button:has-text('Record')").first.click()
    page.wait_for_timeout(2500)
    import_file(page, LONG)
    page.wait_for_timeout(8000)
    shot(page, "journey-C-2-imported")
    understand_and_wait(page, log)
    shot(page, "journey-C-3-analysed")
    open_editor_and_export(page, log)
    shot(page, "journey-C-4-editor-export")


def main() -> None:
    import sys
    only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict[str, list[str]] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, fn in (("A", journey_a), ("B", journey_b), ("C", journey_c)):
            if only and name not in only:
                continue
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(60000)
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            log: list[str] = []
            try:
                fn(page, log)
            except Exception as exc:  # noqa: BLE001 - a journey reports, never aborts
                log.append(f"ERROR: {type(exc).__name__}: {exc}")
            log.append(f"console errors: {errors[:3]}")
            report[name] = log
            ctx.close()
            print(f"--- journey {name} ---")
            for line in log:
                print("  ", line)
        # Restart persistence: the last idea's recording survives a reload.
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(60000)
        page.goto(f"{WEB}/signin", wait_until="domcontentloaded")
        page.click('[data-testid="signin-alice"]')
        page.wait_for_timeout(2500)
        page.goto(f"{WEB}/create", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        # Journey C's custom idea must still be listed after a full reload.
        listed = page.locator("text=/paper bridge/").count()
        report["restart"] = [f"journey C idea still listed after reload: {listed > 0}"]
        print("--- restart ---")
        print("  ", report["restart"][0])
        ctx.close()
        browser.close()
    (OUT / "journeys-report.json").write_text(json.dumps(report, indent=1))
    print(f"\nwrote {OUT / 'journeys-report.json'}")


if __name__ == "__main__":
    main()
