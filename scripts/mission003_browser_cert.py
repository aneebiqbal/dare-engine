#!/usr/bin/env python3
"""Mission 003 browser certification: script reader, teleprompter, mobile.

Signs in through the development identity provider, opens a real saved idea's
script reader and teleprompter at desktop and phone widths, and records console
errors, horizontal overflow and touch-target sizes. Screenshots land in
``docs/mission-003/browser``.

    CLIPDESK_WEB_URL=http://127.0.0.1:3120 .venv/bin/python \
        scripts/mission003_browser_cert.py --idea-id <uuid>
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import tempfile

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIZES = [("desktop", 1440, 900), ("phone", 390, 844)]


def has_session(context) -> bool:
    return any(c["name"] == "clipdesk_session" for c in context.cookies())


def sign_in(browser, base: str):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    for _ in range(8):
        page.goto(f"{base}/signin", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="signin-admin"]', timeout=45000)
        page.wait_for_timeout(1200)
        page.click('[data-testid="signin-admin"]')
        for _ in range(24):
            if has_session(ctx):
                page.close()
                return ctx
            page.wait_for_timeout(500)
        page.wait_for_timeout(800)
    page.close()
    raise SystemExit("could not establish a dev session")


def overflow(page) -> dict:
    return page.evaluate(
        "() => ({scrollWidth: document.documentElement.scrollWidth, "
        "clientWidth: document.documentElement.clientWidth})")


def touch_targets(page) -> dict:
    return page.evaluate(
        "() => {const els=[...document.querySelectorAll('button,a,input,select,textarea')];"
        "const small=els.filter(e=>{const r=e.getBoundingClientRect();"
        "return r.width>0&&r.height>0&&(r.width<40||r.height<40);}).length;"
        "return {total: els.length, small};}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("CLIPDESK_WEB_URL", "http://127.0.0.1:3120"))
    ap.add_argument("--idea-id", required=True)
    ap.add_argument("--out", default="docs/mission-003/browser")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    report: dict = {"base": base, "idea_id": args.idea_id, "pages": []}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = sign_in(browser, base)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write(json.dumps(ctx.storage_state()))
            state = fh.name
        ctx.close()

        pages = [
            ("today", "/today"),
            ("discover", "/discover"),
            ("scripts", "/scripts"),
            ("idea-script", f"/research/ideas/{args.idea_id}?tab=script"),
            ("teleprompter", f"/production/teleprompter/{args.idea_id}"),
            ("production", "/production"),
        ]
        for size, width, height in SIZES:
            context = browser.new_context(viewport={"width": width, "height": height},
                                          storage_state=state)
            page = context.new_page()
            console: list[str] = []
            page.on("console", lambda m: console.append(m.text[:200]) if m.type == "error" else None)
            for name, path in pages:
                console.clear()
                try:
                    resp = page.goto(f"{base}{path}", wait_until="networkidle", timeout=30000)
                    status = resp.status if resp else None
                except Exception as exc:  # noqa: BLE001
                    status = f"error: {type(exc).__name__}"
                page.wait_for_timeout(1200)
                ov = overflow(page)
                shot = out / f"{name}-{size}.png"
                page.screenshot(path=str(shot), full_page=(size == "desktop"))
                report["pages"].append({
                    "size": size, "page": name, "status": status,
                    "h1": (page.locator("h1").first.inner_text(timeout=1500)
                           if page.locator("h1").count() else None),
                    "overflow_x": ov["scrollWidth"] > ov["clientWidth"] + 1,
                    "scroll_width": ov["scrollWidth"], "client_width": ov["clientWidth"],
                    "touch": touch_targets(page) if size == "phone" else None,
                    "console_errors": list(console)[:5],
                    "screenshot": str(shot.relative_to(ROOT)),
                })
            context.close()
        browser.close()
    (out / "browser-certification.json").write_text(json.dumps(report, indent=2))
    bad = [p for p in report["pages"] if p["console_errors"] or p["overflow_x"]
           or not (isinstance(p["status"], int) and p["status"] < 400)]
    print(json.dumps({"pages": len(report["pages"]), "problems": len(bad),
                      "bad": bad}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
