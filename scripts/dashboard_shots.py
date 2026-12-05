"""Screenshot the admin and creator dashboards on an ISOLATED stack.

    CLIPDESK_WEB_URL=http://127.0.0.1:3230 .venv/bin/python scripts/dashboard_shots.py \
        --role admin --out /tmp/shots /admin/overview /admin/channels

Signs in through the development identity provider (refused in production),
captures each path at 1440x900 and 390x844 in light and dark, and prints
console errors and horizontal overflow for every capture. Never point this at
production.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import sys

from playwright.sync_api import sync_playwright

WEB = os.environ.get("CLIPDESK_WEB_URL", "http://127.0.0.1:3230")
NAMES = {"admin": "Admin", "creator": "Maya Chen", "creator2": "Omar Ali"}
SIZES = {"desktop": (1440, 900), "phone": (390, 844)}


def sign_in(context, name: str) -> None:
    context.request.get(f"{WEB}/api/auth/csrf")
    token = next((c["value"] for c in context.cookies() if c["name"] == "clipdesk_csrf"), "")
    res = context.request.post(f"{WEB}/api/auth/dev/sign-in", data={"display_name": name},
                               headers={"X-CSRF-Token": token})
    if res.status != 200:
        raise SystemExit(f"dev sign-in failed: {res.status}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", default="creator", choices=sorted(NAMES))
    ap.add_argument("--out", required=True)
    ap.add_argument("--themes", default="light,dark")
    ap.add_argument("--sizes", default="desktop,phone")
    ap.add_argument("--full", action="store_true", help="full-page capture")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for size in args.sizes.split(","):
            w, h = SIZES[size]
            context = browser.new_context(viewport={"width": w, "height": h})
            sign_in(context, NAMES[args.role])
            page = context.new_page()
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)[:200]))
            for path in args.paths:
                for theme in args.themes.split(","):
                    errors.clear()
                    base, _, frag = path.partition("#")
                    sep = "&" if "?" in base else "?"
                    target = f"{WEB}{base}{sep}theme={theme}" + (f"#{frag}" if frag else "")
                    page.goto(target, wait_until="networkidle", timeout=60000)
                    try:
                        skip = page.get_by_role("button", name="Skip tour")
                        if skip.count():
                            skip.first.click(timeout=2000)
                    except Exception:  # noqa: BLE001
                        pass
                    page.wait_for_timeout(900)
                    overflow = page.evaluate(
                        "document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    h1 = page.locator("h1").count()
                    slug = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-") or "home"
                    file = out / f"{args.role}-{slug}-{size}-{theme}.png"
                    page.screenshot(path=str(file), full_page=args.full)
                    final = page.url.replace(WEB, "")
                    flag = "OK " if not errors and overflow <= 0 and h1 == 1 else "BAD"
                    bad += flag == "BAD"
                    print(f"{flag} {file.name} url={final} overflow={overflow} h1={h1} errors={errors[:3]}")
            context.close()
        browser.close()
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
