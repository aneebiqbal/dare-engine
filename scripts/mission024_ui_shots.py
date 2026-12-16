#!/usr/bin/env python3
"""Mission 024 — capture the editor and the feedback dialog in the real app.

    API=http://localhost:22376 WEB=http://localhost:22377 \
    DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:22379/clipdesk_iso_m023 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission024_ui_shots.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/mission-024/evidence/ux"
WEB = os.environ.get("WEB", "http://localhost:22377")

sys.path.insert(0, str(ROOT / "scripts"))
from mission023_audit_isolated import sign_in  # noqa: E402


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    c = sign_in()
    idea = json.loads(
        (ROOT / "docs/mission-023/evidence/ux/audit.json").read_text())["idea_id"]

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "clipdesk_session", "value": c.token,
                              "domain": "localhost", "path": "/"}])
        page = context.new_page()

        page.goto(f"{WEB}/studio/{idea}/edit")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / "editor.jpeg"), full_page=False)
        print("editor", page.url)

        page.goto(f"{WEB}/studio/{idea}")
        page.wait_for_timeout(2500)
        try:
            page.get_by_role("button", name="Moments", exact=True).click(timeout=5000)
            page.wait_for_timeout(2500)
        except Exception:  # noqa: BLE001
            pass
        page.screenshot(path=str(OUT / "studio-moments.jpeg"), full_page=False)

        # The feedback dialog, opened from the shell.
        try:
            page.get_by_role("button", name="Feedback", exact=True).click(timeout=5000)
            page.wait_for_timeout(800)
            page.get_by_role("button", name="The automatic edit is poor.").click(timeout=3000)
            page.wait_for_timeout(400)
            page.screenshot(path=str(OUT / "feedback-dialog.jpeg"), full_page=False)
            print("feedback dialog captured")
        except Exception as exc:  # noqa: BLE001
            print("feedback dialog failed", str(exc)[:120])
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())