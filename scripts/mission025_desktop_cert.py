#!/usr/bin/env python3
"""Mission 025 — the isolated desktop certification environment.

The installed Tauri application is launched with a private HOME, so it creates
its own data directory, PostgreSQL, ports and runtime. Nothing here touches the
owner's data. A test creator and one real project are seeded into that private
database, and the actual packaged web/API/worker are driven in a real browser.

    CERT_HOME=/tmp/clipdesk-cert \
    DATABASE_URL=postgresql://clipdesk:clipdesk@127.0.0.1:55433/clipdesk \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission025_desktop_cert.py
"""
from __future__ import annotations

import json
import os
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/mission-025/evidence/desktop"
WEB = os.environ.get("CERT_WEB", "http://127.0.0.1:3110")
API = os.environ.get("CERT_API", "http://127.0.0.1:3111")
TOKEN = os.environ.get("CERT_TOKEN", "cert-session-token-025")
IDEA = os.environ.get("CERT_IDEA", "8ba83771-e174-4f38-9a48-a2a16cea0cc5")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright

    routes = [
        ("today", "/"), ("brain", "/brain"), ("channels", "/channels"),
        ("ideas", "/ideas"), ("research", "/research"), ("scripts", "/scripts"),
        ("director", "/director"), ("record", f"/record/{IDEA}"),
        ("studio", f"/studio/{IDEA}"), ("production", "/production"),
        ("discover", "/discover"), ("settings", "/settings"),
    ]
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "clipdesk_session", "value": TOKEN,
                              "domain": "127.0.0.1", "path": "/"}])
        page = context.new_page()
        for name, path in routes:
            started = time.perf_counter()
            response = page.goto(f"{WEB}{path}", wait_until="domcontentloaded",
                                 timeout=30000)
            page.wait_for_timeout(1200)
            try:
                page.get_by_role("button", name="Skip tour").click(timeout=1200)
                page.wait_for_timeout(400)
            except Exception:  # noqa: BLE001
                pass
            elapsed = round(time.perf_counter() - started, 3)
            shot = OUT / f"{name}.jpeg"
            page.screenshot(path=str(shot), full_page=False)
            results.append({"surface": name, "path": path,
                            "status": response.status if response else None,
                            "load_seconds": elapsed,
                            "screenshot": str(shot.relative_to(ROOT))})
            print(f"[{name}] {elapsed:.2f}s {response.status if response else '-'}", flush=True)
        browser.close()

    (OUT / "surfaces.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    slow = [r for r in results if r["load_seconds"] > 2.0]
    print(json.dumps({"surfaces": len(results), "slow": [r["surface"] for r in slow]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())