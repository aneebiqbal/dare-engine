#!/usr/bin/env python3
"""Mission 015 UI evidence: the automatic first draft in a real browser.

Signs in through the development identity provider on the local stack, opens the
production project's Draft tab (desktop light/dark, phone light), exercises the
create/remove/render controls and saves the images. Screenshot-first: the images
are the evidence, not the source.

    .venv/bin/python scripts/mission015_ui_evidence.py --base http://127.0.0.1:3115
"""
from __future__ import annotations

import argparse
import pathlib

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROJECT = "00000000-0000-4000-8000-00000000001a"
IDEA = "00000000-0000-4000-8000-000000000018"


def shoot(page, path: pathlib.Path, size: tuple[int, int]) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.wait_for_timeout(900)
    page.screenshot(path=str(path), full_page=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3115")
    ap.add_argument("--out", default="docs/mission-015/evidence/screens")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(f"{base}/signin", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        csrf = next((c["value"] for c in context.cookies() if c["name"] == "clipdesk_csrf"), "")
        page.request.post(f"{base}/api/auth/dev/sign-in",
                          data={"display_name": "Aneeb"},
                          headers={"X-CSRF-Token": csrf})
        page.goto(f"{base}/?theme=light", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        for label in ("Got it", "Skip tour"):
            button = page.get_by_role("button", name=label)
            if button.count():
                button.first.click()
                page.wait_for_timeout(400)

        shoot(page, out / "today-desktop-light.png", (1440, 900))

        page.goto(f"{base}/production/{PROJECT}?theme=light#draft", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        shoot(page, out / "draft-desktop-light.png", (1440, 900))

        page.goto(f"{base}/production/{PROJECT}#draft", wait_until="domcontentloaded")
        page.wait_for_timeout(2000)
        shoot(page, out / "draft-desktop-dark.png", (1440, 900))

        page.goto(f"{base}/production/{PROJECT}?theme=light#draft", wait_until="domcontentloaded")
        page.wait_for_timeout(2000)
        shoot(page, out / "draft-phone-light.png", (390, 844))
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(600)

        # The playable file itself, scrolled into view.
        video = page.query_selector("video")
        if video:
            video.scroll_into_view_if_needed()
            page.wait_for_timeout(1200)
        shoot(page, out / "draft-playable-light.png", (1440, 900))

        # Exercise the real control: remove the last clip, then render.
        remove = page.get_by_role("button", name="Remove")
        if remove.count():
            remove.last.click()
            page.wait_for_timeout(500)
            page.get_by_role("button", name="Render this plan").click()
            page.wait_for_timeout(6000)
        shoot(page, out / "draft-after-revision.png", (1440, 900))

        browser.close()

    print(f"captured {len(list(out.glob('*.png')))} screens in {out}")
    print("console errors:", json_dumps(errors) if errors else "none")
    return 0 if not errors else 1


def json_dumps(value) -> str:
    import json
    return json.dumps(value)


if __name__ == "__main__":
    raise SystemExit(main())
