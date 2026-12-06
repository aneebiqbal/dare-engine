#!/usr/bin/env python3
"""Capture UI screenshots for the Clipdesk restyle without blowing the image budget.

One route costs 4 PNGs (light/dark at 1440x900 and 390x844). Every PNG is written
to disk; nothing is printed to stdout except progress lines. A manifest records
the route, theme, size, file, final URL and any console errors.

Signs in ONCE through the development identity provider button (`signin-admin`)
and reuses the session via Playwright storage_state, so the API auth rate limit
is never hit and every capture is authenticated.

    .venv/bin/python scripts/ui_capture.py --base http://127.0.0.1:3000 \
        --out docs/ui/screenshots/after \
        --spec 'home=/' 'channels=/channels' 'idea=/research/ideas/<id>'
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIZES = [("1440x900", 1440, 900), ("1024x768", 1024, 768), ("768x1024", 768, 1024), ("390x844", 390, 844)]
THEMES = ["light", "dark"]


def slug(path: str, name: str | None) -> str:
    if name:
        return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    raw = path.split("?")[0]
    raw = re.sub(r"\[([^\]]+)\]", r"--\1", raw)
    raw = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    return raw or "home"


def has_session(context) -> bool:
    return any(c["name"] == "clipdesk_session" for c in context.cookies())


def sign_in(browser, base: str):
    """Sign in through the dev identity provider, retrying until the session
    cookie exists. On a busy dev server a click can land before React hydrates,
    so a single click is not enough."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    if not ensure_auth(ctx, base):
        raise SystemExit("could not establish a dev session")
    return ctx


def ensure_auth(context, base: str) -> bool:
    page = context.new_page()
    for _ in range(8):
        page.goto(f"{base}/signin", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="signin-admin"]', timeout=45000)
        page.wait_for_timeout(1200)
        page.click('[data-testid="signin-admin"]')
        for _ in range(24):
            if has_session(context):
                page.close()
                return True
            page.wait_for_timeout(500)
        page.wait_for_timeout(1000)
    page.close()
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:3000")
    ap.add_argument("--out", required=True)
    ap.add_argument("--spec", nargs="*", default=[], help="name=path (name optional)")
    ap.add_argument("--sizes", nargs="*", default=["1440x900", "390x844"])
    ap.add_argument("--themes", nargs="*", default=["light", "dark"])
    ap.add_argument("--settle-ms", type=int, default=2500)
    ap.add_argument("--no-signin", action="store_true")
    ap.add_argument("--viewport-only", action="store_true")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"

    entries: list[dict] = []
    if manifest_path.exists():
        try:
            entries = json.loads(manifest_path.read_text())
        except Exception:
            entries = []

    spec = []
    for item in args.spec:
        if "=" in item:
            name, path = item.split("=", 1)
        else:
            name, path = None, item
        spec.append((slug(path, name), path))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        state = None
        if not args.no_signin:
            ctx = sign_in(browser, args.base)
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
                fh.write(json.dumps(ctx.storage_state()))
                state = fh.name
            ctx.close()

        for slug_name, path in spec:
            for size_name, width, height in SIZES:
                if size_name not in args.sizes:
                    continue
                for theme in THEMES:
                    if theme not in args.themes:
                        continue
                    context = browser.new_context(
                        viewport={"width": width, "height": height},
                        storage_state=state,
                        color_scheme=theme,
                    )
                    page = context.new_page()
                    console_errors: list[str] = []
                    page.on("console", lambda m: console_errors.append(m.text[:300]) if m.type == "error" else None)
                    target = out / f"{slug_name}-{theme}-{size_name}.png"
                    sep = "&" if "?" in path else "?"
                    url = f"{args.base}{path}{sep}theme={theme}"
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=45000)
                        if "/signin" in page.url and not args.no_signin:
                            # The session did not survive; re-authenticate and retry.
                            ensure_auth(context, args.base)
                            page.goto(url, wait_until="domcontentloaded", timeout=45000)
                        try:
                            page.get_by_text("Skip tour", exact=True).first.click(timeout=1500)
                        except Exception:
                            pass
                        page.wait_for_timeout(args.settle_ms)
                        page.screenshot(path=str(target), full_page=not args.viewport_only)
                        entries = [e for e in entries if e["file"] != str(target)]
                        entries.append({
                            "route": path,
                            "slug": slug_name,
                            "theme": theme,
                            "size": size_name,
                            "file": str(target),
                            "final_url": page.url,
                            "auth_fail": "/signin" in page.url,
                            "errors": list(console_errors),
                        })
                        manifest_path.write_text(json.dumps(entries, indent=2))
                        print(f"ok {target.name} errors={len(console_errors)}", flush=True)
                    except Exception as exc:  # keep going; record the failure
                        entries = [e for e in entries if e["file"] != str(target)]
                        entries.append({
                            "route": path,
                            "slug": slug_name,
                            "theme": theme,
                            "size": size_name,
                            "file": str(target),
                            "final_url": page.url,
                            "error": str(exc)[:300],
                            "errors": list(console_errors),
                        })
                        manifest_path.write_text(json.dumps(entries, indent=2))
                        print(f"FAIL {target.name}: {exc}", flush=True)
                    context.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
