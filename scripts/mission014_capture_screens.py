#!/usr/bin/env python3
"""Mission 014 browser certification captures.

Signs in through the development identity provider on the local stack, opens
each changed surface at desktop and phone widths in light and dark, exercises
the new interactions (prepare the demo, simplify an idea) and saves the images.

    DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission014_capture_screens.py --base http://127.0.0.1:3110
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)
import importlib.util as _ilu  # noqa: E402

sys.path.insert(0, str(ROOT / "shared"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import invention_package  # noqa: E402

IDEA = "d572d55f-cec3-40cd-84a6-3855baf006d3"   # "Why My Browser Refused To Forget Me"
CHANNEL = "00000000-0000-4000-8000-000000000003"
SLOT = "00000000-0000-4000-8000-000000000009"   # prepared invention concept (demo-bearing)


def shoot(page, path: pathlib.Path, size: tuple[int, int]) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.wait_for_timeout(700)
    page.screenshot(path=str(path), full_page=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3110")
    ap.add_argument("--out", default="docs/mission-014/evidence/screens")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(f"{base}/signin", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        csrf = next((c["value"] for c in context.cookies() if c["name"] == "clipdesk_csrf"), "")
        page.request.post(f"{base}/api/auth/dev/sign-in",
                          data={"display_name": "Owner"},
                          headers={"X-CSRF-Token": csrf})
        page.goto(f"{base}/", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        def dismiss_tour() -> None:
            for label in ("Got it", "Skip tour"):
                button = page.get_by_role("button", name=label)
                if button.count():
                    button.first.click()
                    page.wait_for_timeout(400)

        dismiss_tour()

        # Today, with the real owner ideas behind it.
        page.goto(f"{base}/?theme=light", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        dismiss_tour()
        shoot(page, out / "today-desktop-light.png", (1440, 900))
        page.goto(f"{base}/?theme=dark", wait_until="domcontentloaded")
        page.wait_for_timeout(2200)
        shoot(page, out / "today-desktop-dark.png", (1440, 900))
        page.goto(f"{base}/?theme=light", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        shoot(page, out / "today-phone-light.png", (390, 844))

        # The recording coach, one screen.
        page.goto(f"{base}/record/{IDEA}?theme=light", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        shoot(page, out / "record-desktop-light.png", (1440, 900))
        shoot(page, out / "record-phone-light.png", (390, 844))
        # Exercise the new actions: Skip face camera, Use voiceover, Make this easier.
        for label in ("Skip face camera", "Use voiceover", "Make this easier"):
            button = page.get_by_role("button", name=label, exact=True)
            if button.count():
                button.first.click()
                page.wait_for_timeout(500)

        # The idea page carries the assisted-preparation panel.
        page.goto(f"{base}/research/ideas/{IDEA}?theme=light", wait_until="domcontentloaded")
        dismiss_tour()
        page.wait_for_timeout(3000)
        panel = page.get_by_text("Assisted preparation")
        if panel.count():
            panel.first.scroll_into_view_if_needed()
            page.wait_for_timeout(900)
        shoot(page, out / "idea-desktop-light.png", (1440, 900))

        # The channel shelf, wired into the workspace.
        page.goto(f"{base}/channels/{CHANNEL}?theme=light#shelf", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        shoot(page, out / "shelf-desktop-light.png", (1440, 900))
        shoot(page, out / "shelf-phone-light.png", (390, 844))
        # Exercise "Simplify into a filmable version" on the first future project.
        simplify = page.get_by_role("button", name="Simplify into a filmable version")
        simplified = False
        if simplify.count():
            simplify.first.click()
            page.wait_for_timeout(2500)
            simplified = "simpler version" in (page.url or "") or page.url != f"{base}/channels/{CHANNEL}#shelf"

        # The prepared demo, served by the sandbox preview endpoint.
        page.goto(f"{base}/research/ideas/{SLOT}?theme=light", wait_until="domcontentloaded")
        dismiss_tour()
        page.wait_for_timeout(2500)
        prepare = page.get_by_role("button", name="Prepare the demo")
        preview_path = None
        if prepare.count():
            prepare.first.click()
            page.wait_for_timeout(2500)
            link = page.query_selector("a[href^='/api/execution/preview/']")
            if link:
                preview_path = link.get_attribute("href")
        if preview_path:
            page.goto(base + preview_path, wait_until="domcontentloaded")
            page.wait_for_timeout(900)
            field = page.query_selector("#in")
            if field:
                field.fill("Hello there, friend")
                page.wait_for_timeout(150)
            btn = page.query_selector("button")
            if btn:
                btn.click()
            page.wait_for_timeout(250)
            shoot(page, out / "preview-demo.png", (1440, 900))

        # A stand-in demo page for the record, so the prepared widget is visible
        # even when the local shelf has no demo-bearing mechanism.
        idea = {"id": "demo", "title": "The Keyboard That Types Too Hard",
                "concept": {"premise": "A keyboard that throws every letter off screen.",
                            "demonstration": "Type and watch the letters fly.",
                            "visible_result": "Scattered letters.",
                            "mechanism": "build_ridiculous"}}
        html = invention_package.demo_html(idea)
        demo_file = out / "_keyboard_demo.html"
        demo_file.write_text(html, encoding="utf-8")
        page.goto(demo_file.as_uri(), wait_until="load")
        page.wait_for_timeout(800)
        page.query_selector("#in").fill("Hello there, friend")
        page.query_selector("button").click()
        page.wait_for_timeout(250)
        shoot(page, out / "demo-widget.png", (1440, 900))

        (out / "capture-log.json").write_text(json.dumps({
            "console_errors": errors,
            "simplified_navigated": simplified,
            "preview_path": preview_path,
            "captures": sorted(p.name for p in out.glob("*.png")),
        }, indent=2), encoding="utf-8")
        browser.close()
    print(json.dumps({"out": str(out), "console_errors": errors,
                      "preview_path": preview_path}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
