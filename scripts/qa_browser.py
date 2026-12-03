"""Browser QA of the signed-in product: real pages, real API, real clicks.

Run against an ISOLATED stack (an API with DEV_AUTH_ENABLED=true on a scratch
database, and a web build pointed at it). Never point it at production data.

    CLIPDESK_WEB_URL=http://localhost:3200 .venv/bin/python scripts/qa_browser.py

It signs in through the test-only identity provider, creates a planned channel
and an interest through the same API the buttons use, then visits every main
page at desktop and phone width. For each page it records: HTTP status,
console errors, failed API calls (status >= 500), whether the page rendered a
heading, and a screenshot. Prints one JSON summary line (QA_JSON ...).
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = os.environ.get("CLIPDESK_WEB_URL", "http://localhost:3200").rstrip("/")
OUT = pathlib.Path(os.environ.get("CLIPDESK_QA_DIR", ROOT / "docs" / "screens" / "qa")).resolve()
SIZES = [("desktop", 1440, 900), ("phone", 390, 844)]


def csrf_headers(context) -> dict:
    for c in context.cookies():
        if c["name"] == "clipdesk_csrf":
            return {"X-CSRF-Token": c["value"]}
    return {}


def api(context, method: str, path: str, body: dict | None = None):
    req = context.request
    headers = {"Content-Type": "application/json", **csrf_headers(context)}
    fn = {"GET": req.get, "POST": req.post, "PATCH": req.patch, "DELETE": req.delete}[method]
    kwargs = {"headers": headers}
    if body is not None:
        kwargs["data"] = json.dumps(body)
    res = fn(f"{BASE}/api{path}", **kwargs)
    try:
        data = res.json()
    except Exception:  # noqa: BLE001
        data = None
    return res.status, data


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    summary: dict = {"base": BASE, "pages": [], "setup": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for who in ("QA Creator", "admin"):
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            context.request.get(f"{BASE}/api/auth/csrf")  # sets the CSRF cookie
            res = context.request.post(f"{BASE}/api/auth/dev/sign-in",
                                       data=json.dumps({"display_name": who}),
                                       headers={"Content-Type": "application/json",
                                                **csrf_headers(context)})
            summary["setup"][f"sign_in:{who}"] = res.status
            if res.status != 200:
                print(f"sign-in failed for {who}: {res.status}", file=sys.stderr)
                continue
            channel_id = None
            if who == "QA Creator":
                t = time.monotonic()
                status, ch = api(context, "POST", "/me/channels", {
                    "display_name": "QA · Home cooking", "allow_draft": True,
                    "category": "Food", "niches": ["home cooking"],
                    "persona": {"niche": "Home cooking on a budget",
                                "audience": "students cooking for one",
                                "content_pillars": ["Air fryer", "Meal prep"]},
                })
                summary["setup"]["create_channel"] = {"status": status,
                                                      "ms": int((time.monotonic() - t) * 1000)}
                channel_id = (ch or {}).get("id")
                if channel_id:
                    t = time.monotonic()
                    status, _ = api(context, "POST", f"/me/channels/{channel_id}/interests",
                                    {"label": "Air fryer meal prep", "source": "user"})
                    summary["setup"]["add_interest"] = {"status": status,
                                                        "ms": int((time.monotonic() - t) * 1000)}
                    t = time.monotonic()
                    status, tr = api(context, "POST", f"/me/channels/{channel_id}/interests/trending")
                    summary["setup"]["trending"] = {
                        "status": status, "ms": int((time.monotonic() - t) * 1000),
                        "result": (tr or {}).get("status"), "items": len((tr or {}).get("items") or []),
                        "detail": (tr or {}).get("detail")}
            pages = [("dashboard", "/"), ("channels", "/channels"), ("research", "/research"),
                     ("production", "/production"), ("settings", "/settings"), ("help", "/help")]
            if channel_id:
                pages.insert(2, ("channel", f"/channels/{channel_id}"))
            if who == "admin":
                pages = [("admin", "/admin"), ("admin-jobs", "/admin/jobs"),
                         ("admin-local-workers", "/admin/local-workers"),
                         ("admin-topics", "/admin/topics"), ("production-admin", "/production")]
            for size, width, height in SIZES:
                page = context.new_page()
                page.set_viewport_size({"width": width, "height": height})
                console: list[str] = []
                failed: list[str] = []
                page.on("console", lambda m: console.append(m.text[:200]) if m.type == "error" else None)
                page.on("response", lambda r: failed.append(f"{r.status} {r.url.replace(BASE, '')[:120]}")
                        if "/api/" in r.url and r.status >= 500 else None)
                for name, path in pages:
                    console.clear()
                    failed.clear()
                    t = time.monotonic()
                    try:
                        resp = page.goto(f"{BASE}{path}", wait_until="networkidle", timeout=30000)
                        status = resp.status if resp else None
                    except Exception as exc:  # noqa: BLE001
                        status = f"error: {type(exc).__name__}"
                    load_ms = int((time.monotonic() - t) * 1000)
                    heading = page.locator("h1").first.inner_text(timeout=2000) \
                        if page.locator("h1").count() else None
                    shot = OUT / f"{'admin-' if who == 'admin' else ''}{name}-{size}.png"
                    page.screenshot(path=str(shot), full_page=size == "desktop")
                    summary["pages"].append({
                        "who": who, "page": name, "size": size, "status": status,
                        "load_ms": load_ms, "h1": heading, "console_errors": list(console)[:5],
                        "api_5xx": list(failed)[:5], "screenshot": str(shot.relative_to(ROOT)),
                    })
                page.close()
            context.close()
        browser.close()
    bad = [p for p in summary["pages"] if p["console_errors"] or p["api_5xx"]
           or not (isinstance(p["status"], int) and p["status"] < 400)]
    summary["problems"] = len(bad)
    print("QA_JSON " + json.dumps(summary))


if __name__ == "__main__":
    main()
