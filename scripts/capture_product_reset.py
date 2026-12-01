#!/usr/bin/env python3
"""Product-reset BEFORE/AFTER screenshots against the running stack.

    .venv/bin/python scripts/capture_product_reset.py \
        --out docs/screens/product-reset/after \
        [--base http://localhost:3100] [--theme dark|light] [--width 1440] \
        [--viewport-only] [ROUTE ...]

Signs in through the existing development sign-in button
(`[data-testid="signin-admin"]`, the same path `scripts/capture_gamer.py`
uses) so no account is created and no credential is typed or stored here.
Read-only: it only navigates and screenshots.

With no ROUTE arguments the AFTER route list is used. Each capture is written
as `<name>.png` plus a `manifest.json` recording the requested route, the
final URL (so redirects are visible) and the HTTP status.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]

BEFORE_ROUTES = ["/", "/create", "/admin", "/channels", "/channels/new", "/admin/games", "/admin/topics"]
AFTER_ROUTES = ["/", "/channels", "/channels/new", "/research", "/production", "/settings",
                "/create", "/admin", "/admin/games", "/admin/topics"]


def slug(route: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", route.lower()).strip("-")
    return name or "dashboard"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="output directory for PNGs + manifest.json")
    ap.add_argument("--base", default="http://localhost:3100")
    ap.add_argument("--theme", choices=["dark", "light"], default=None, help="omit to use the app default")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--settle-ms", type=int, default=5000, help="wait after navigation before the shot")
    ap.add_argument("--viewport-only", action="store_true", help="capture the viewport instead of the full page")
    ap.add_argument("--before", action="store_true", help="use the BEFORE route list when no routes are given")
    ap.add_argument("routes", nargs="*", help="routes such as / /channels /research")
    args = ap.parse_args()

    routes = args.routes or (BEFORE_ROUTES if args.before else AFTER_ROUTES)
    out = pathlib.Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"base": args.base, "captured_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "viewport": [args.width, args.height], "theme": args.theme, "shots": []}

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": args.width, "height": args.height})
        page = context.new_page()
        page.goto(f"{args.base}/signin", wait_until="networkidle", timeout=45000)
        try:
            page.click('[data-testid="signin-admin"]', timeout=15000)
        except Exception:
            print("dev sign-in button not found (is dev auth enabled on this stack?)", file=sys.stderr)
            browser.close()
            return 2
        signed_in = False
        for _ in range(60):
            if any(c["name"] == "clipdesk_session" for c in context.cookies()):
                signed_in = True
                break
            page.wait_for_timeout(500)
        if not signed_in:
            print("sign-in did not produce a session cookie", file=sys.stderr)
            browser.close()
            return 2
        page.wait_for_timeout(1500)

        for route in routes:
            name = slug(route)
            url = f"{args.base}{route}"
            if args.theme:
                url += ("&" if "?" in url else "?") + f"theme={args.theme}"
            status = None
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
                status = resp.status if resp else None
            except Exception as exc:  # keep going: a missing route is itself evidence
                print(f"{route}: navigation error {type(exc).__name__}", file=sys.stderr)
            try:
                page.get_by_text("Skip tour", exact=True).first.click(timeout=1500)
            except Exception:
                pass
            page.wait_for_timeout(args.settle_ms)
            target = out / f"{name}.png"
            page.screenshot(path=str(target), full_page=not args.viewport_only)
            final = page.url.replace(args.base, "")
            manifest["shots"].append({"route": route, "file": target.name, "status": status, "final_url": final})
            print(f"{route} -> {target.name} (status {status}, final {final})")
        context.close()
        browser.close()

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
