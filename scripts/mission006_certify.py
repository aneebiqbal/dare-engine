#!/usr/bin/env python3
"""Mission 006 browser certification: real routes, real sizes, inspected images.

Signs in through the development identity provider, opens each creator route at
desktop and phone widths in light and dark, and records horizontal overflow,
console errors and sub-44px controls. Screenshots land in the output directory
for visual inspection. This is the evidence behind the Mission 006 certification.

    CLIPDESK_WEB_URL=http://127.0.0.1:3120 .venv/bin/python \
        scripts/mission006_certify.py --out docs/mission-006/browser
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

# The creator-facing routes Mission 006 changed or certified. The production
# project is the real project created for the Breakthrough Pulse idea; the
# #visuals hash opens the new asset workspace.
BP_IDEA = "8ac9ee25-66b4-4c9d-a9bc-22173f2622c0"
BP_PROJECT = "159c181e-e006-4437-b6d4-18f650bc0391"
HOMELAB = "c1f92190-357d-41b0-9563-c6a2b37074cc"

ROUTES = [
    "/",
    "/scripts",
    "/discover",
    f"/research/ideas/{BP_IDEA}",
    "/production",
    f"/production/{BP_PROJECT}",
    f"/production/{BP_PROJECT}#visuals",
    f"/production/teleprompter/{BP_IDEA}",
    "/brain",
    "/channels",
    f"/channels/{HOMELAB}",
    "/settings",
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
        page.wait_for_timeout(800)
        page.click('[data-testid="signin-admin"]')
        for _ in range(24):
            if has_session(ctx):
                page.close()
                return ctx
            page.wait_for_timeout(500)
        page.wait_for_timeout(800)
    page.close()
    raise SystemExit("could not establish a dev session")


def with_theme(route: str, theme: str) -> str:
    """Append the theme query without breaking a #hash deep link."""
    if "#" in route:
        path, frag = route.split("#", 1)
        sep = "&" if "?" in path else "?"
        return f"{path}{sep}theme={theme}#{frag}"
    sep = "&" if "?" in route else "?"
    return f"{route}{sep}theme={theme}"


def audit(page, base: str, route: str, size: str, theme: str, shot: bool,
          out: pathlib.Path) -> dict:
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(f"{base}{with_theme(route, theme)}", wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    overflow = page.evaluate(
        "() => ({scrollWidth: document.documentElement.scrollWidth,"
        " clientWidth: document.documentElement.clientWidth})")
    small = page.evaluate(TOUCH_JS)
    h1 = page.evaluate("() => document.querySelector('h1')?.innerText || null")
    if shot:
        slug = route.strip("/").replace("/", "_").replace("#", "-") or "home"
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
    ap.add_argument("--out", default="docs/mission-006/browser")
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
