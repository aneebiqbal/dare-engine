#!/usr/bin/env python3
"""Verify the deployed site end to end: every route renders real content.

Signs in as the given user, walks the public and signed-in routes in a real
browser, and fails if any page shows the Next.js client exception, a blank
document, a 4xx asset or a console page error.

    .venv/bin/python scripts/verify_site.py
    .venv/bin/python scripts/verify_site.py --email a@b.c --password x --base https://host
"""
from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

PUBLIC = ["/", "/landing", "/signin", "/signup", "/pricing", "/privacy", "/terms", "/help", "/styleguide"]
SIGNED_IN = [
    "/", "/today", "/channels", "/research", "/lab", "/production", "/clips",
    "/settings", "/settings/devices", "/settings/organization", "/settings/pipelines",
    "/admin/overview", "/help",
]
RETIRED_EXPECTED_404 = ["/welcome"]


def check(pg, url: str) -> tuple[bool, str]:
    # One retry: a concurrent deploy can replace the serving directory between
    # requests, which looks like a broken route for a moment.
    for attempt in (0, 1):
        ok, detail = _check_once(pg, url)
        if ok or attempt == 1:
            return ok, detail
        pg.wait_for_timeout(2000)
    return False, "unreachable"


def _check_once(pg, url: str) -> tuple[bool, str]:
    errs: list[str] = []
    bad: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:80]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:80]) if m.type == "error" else None)
    pg.on("response", lambda r: bad.append(f"{r.status}") if r.status >= 400 else None)
    try:
        resp = pg.goto(url, wait_until="load", timeout=60000)
        pg.wait_for_timeout(1800)
    except Exception as exc:  # noqa: BLE001
        return False, f"nav failed: {exc}"[:90]
    body = pg.locator("body").inner_text() or ""
    if "Application error" in body:
        return False, "client exception"
    if len(body.strip()) < 40:
        return False, f"blank ({len(body.strip())} chars)"
    if bad:
        return False, f"http {','.join(bad[:3])}"
    if errs and any("cloudflare" not in e.lower() for e in errs):
        return False, f"js: {errs[0]}"
    return True, f"{resp.status if resp else '?'} {len(body)} chars"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://clipdesk.bpulse.dev")
    ap.add_argument("--email", default="aneeb@bpulse.dev")
    ap.add_argument("--password", default="173d023317b3edc5ddaa00f43ad9ea9f990d")
    args = ap.parse_args()

    failures = 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()

        # Public pages first, while signed out.
        print("== public ==")
        for path in PUBLIC:
            ok, detail = check(pg, args.base + path)
            failures += 0 if ok else 1
            print(f"  {'ok ' if ok else 'FAIL'} {path:16} {detail}")

        # Sign in.
        pg.goto(args.base + "/signin", wait_until="load", timeout=60000)
        pg.wait_for_timeout(1500)
        for sel, val in (("[data-testid=email]", args.email), ("input[type=email]", args.email)):
            if pg.locator(sel).count():
                pg.fill(sel, val)
                break
        for sel, val in (("[data-testid=password]", args.password), ("input[type=password]", args.password)):
            if pg.locator(sel).count():
                pg.fill(sel, val)
                break
        for sel in ("[data-testid=signin-submit]", "button[type=submit]"):
            if pg.locator(sel).count():
                pg.locator(sel).first.click()
                break
        pg.wait_for_timeout(5000)
        if "/signin" in pg.url:
            print(f"FAIL sign-in did not land on the app ({pg.url})")
            return 2
        print(f"== signed in as {args.email} ({pg.url}) ==")

        for path in SIGNED_IN:
            ok, detail = check(pg, args.base + path)
            failures += 0 if ok else 1
            print(f"  {'ok ' if ok else 'FAIL'} {path:22} {detail}")

        print("== retired ==")
        for path in RETIRED_EXPECTED_404:
            resp = pg.goto(args.base + path, wait_until="load", timeout=60000)
            code = resp.status if resp else 0
            ok = code == 404
            failures += 0 if ok else 1
            print(f"  {'ok ' if ok else 'FAIL'} {path:16} {code}")

        b.close()
    print(f"\n{'PASS' if failures == 0 else 'FAIL'} — {failures} failing route(s)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
