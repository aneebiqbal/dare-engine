#!/usr/bin/env python3
"""Mission 005 browser audit: every route, overflow, console, touch targets.

Signs in through the development identity provider, visits each route at desktop
and phone widths in light and dark, and records horizontal overflow, console
errors and the exact controls below the 40px touch threshold. Screenshots land
in the output directory. This is the evidence behind the visual certification.

    CLIPDESK_WEB_URL=http://127.0.0.1:3120 .venv/bin/python \
        scripts/mission005_browser_audit.py --out docs/mission-005/browser
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIZES = [("desktop", 1440, 900), ("laptop", 1280, 800), ("tablet", 768, 1024),
         ("phone", 390, 844)]

ROUTES = [
    "/", "/today", "/scripts", "/discover", "/ideas", "/research",
    "/research/ideas/21902dd3-5032-47ac-8805-4995be373618",
    "/production", "/production/teleprompter/21902dd3-5032-47ac-8805-4995be373618",
    "/clips", "/library", "/brain", "/channels", "/channels/new",
    "/create", "/studio", "/lab", "/analytics", "/settings", "/help",
    "/history", "/results", "/director", "/live", "/remote",
]

TOUCH_JS = """
() => {
  const els=[...document.querySelectorAll('button,a,input,select,textarea,[role=button]')];
  return els.map(e=>{const r=e.getBoundingClientRect();
    return {tag:e.tagName.toLowerCase(),
            text:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,40),
            cls:(e.className||'').toString().slice(0,80),
            w:Math.round(r.width), h:Math.round(r.height)};})
    .filter(x=>x.w>0&&x.h>0&&(x.w<44||x.h<44));
}
"""


def has_session(context) -> bool:
    return any(c["name"] == "clipdesk_session" for c in context.cookies())


def sign_in(browser, base: str):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    for _ in range(8):
        page.goto(f"{base}/signin", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="signin-admin"]', timeout=45000)
        page.wait_for_timeout(1000)
        page.click('[data-testid="signin-admin"]')
        for _ in range(24):
            if has_session(ctx):
                page.close()
                return ctx
            page.wait_for_timeout(500)
        page.wait_for_timeout(800)
    page.close()
    raise SystemExit("could not establish a dev session")


def audit(page, base: str, route: str, size: str, theme: str, shot: bool,
          out: pathlib.Path) -> dict:
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    sep = "&" if "?" in route else "?"
    page.goto(f"{base}{route}{sep}theme={theme}", wait_until="domcontentloaded")
    page.wait_for_timeout(1400)
    overflow = page.evaluate(
        "() => ({scrollWidth: document.documentElement.scrollWidth,"
        " clientWidth: document.documentElement.clientWidth})")
    small = page.evaluate(TOUCH_JS)
    h1 = page.evaluate("() => document.querySelector('h1')?.innerText || null")
    if shot:
        slug = route.strip("/").replace("/", "_") or "home"
        page.screenshot(path=str(out / f"{slug}-{size}-{theme}.png"),
                        full_page=False)
    return {
        "route": route, "size": size, "theme": theme, "h1": h1,
        "overflow_x": overflow["scrollWidth"] > overflow["clientWidth"],
        "scroll_width": overflow["scrollWidth"],
        "client_width": overflow["clientWidth"],
        "touch_small": len(small), "small_controls": small[:12],
        "console_errors": errors[:8],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("CLIPDESK_WEB_URL", "http://127.0.0.1:3120"))
    ap.add_argument("--out", default="docs/mission-005/browser")
    ap.add_argument("--routes", default="")
    ap.add_argument("--no-shots", action="store_true")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    routes = [r for r in args.routes.split(",") if r] or ROUTES

    report: list[dict] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = sign_in(browser, base)
        for size, w, h in SIZES:
            for theme in ("light", "dark"):
                page = ctx.new_page()
                page.set_viewport_size({"width": w, "height": h})
                for route in routes:
                    try:
                        row = audit(page, base, route, size, theme,
                                    not args.no_shots, out)
                    except Exception as exc:  # noqa: BLE001 - record and continue
                        row = {"route": route, "size": size, "theme": theme,
                               "error": f"{type(exc).__name__}: {exc}"[:200]}
                    report.append(row)
                    flag = "OVERFLOW" if row.get("overflow_x") else "ok"
                    print(f"{size:8} {theme:5} {route:60} {flag} "
                          f"touch<{44}:{row.get('touch_small')}", flush=True)
                page.close()
        browser.close()

    (out / "audit.json").write_text(json.dumps(report, indent=2))
    print(f"\nwrote {out / 'audit.json'} ({len(report)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
