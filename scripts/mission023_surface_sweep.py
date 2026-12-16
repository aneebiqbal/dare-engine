#!/usr/bin/env python3
"""Mission 023 — sweep every authenticated surface in the isolated stack.

Gate S. One signed-in test creator, one real project, every route the mission
names. Each surface is opened, its HTTP status recorded, and a screenshot
captured. A redirect to sign-in is a failure, not a pass.

    API=http://localhost:22376 WEB=http://localhost:22377 \
    DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:22379/clipdesk_iso_m023 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission023_surface_sweep.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/mission-023/evidence/ux/surfaces"
API = os.environ.get("API", "http://localhost:22376")
WEB = os.environ.get("WEB", "http://localhost:22377")

sys.path.insert(0, str(ROOT / "scripts"))
from mission023_audit_isolated import sign_in  # noqa: E402


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    session = sign_in()
    idea_id = json.loads(
        (ROOT / "docs/mission-023/evidence/ux/audit.json").read_text())["idea_id"]

    routes = [
        ("today", "/"), ("brain", "/brain"), ("channels", "/channels"),
        ("ideas", "/ideas"), ("research", "/research"), ("scripts", "/scripts"),
        ("director", "/director"), ("record", f"/record/{idea_id}"),
        ("studio", f"/studio/{idea_id}"), ("production", "/production"),
        ("discover", "/discover"), ("settings", "/settings"),
        ("library", "/library"), ("help", "/help"),
    ]

    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "clipdesk_session", "value": session.token,
                              "domain": "localhost", "path": "/"}])
        page = context.new_page()
        for name, path in routes:
            try:
                response = page.goto(f"{WEB}{path}", wait_until="domcontentloaded",
                                     timeout=30000)
                status = response.status if response else None
            except Exception as exc:  # noqa: BLE001
                status = f"error: {str(exc)[:80]}"
            page.wait_for_timeout(1800)
            try:
                page.get_by_role("button", name="Skip tour").click(timeout=800)
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                pass
            url = page.url
            signed_out = "/signin" in url
            shot = OUT / f"{name}.jpeg"
            page.screenshot(path=str(shot), full_page=False)
            results.append({"surface": name, "path": path, "status": status,
                            "url": url, "signed_out": signed_out,
                            "screenshot": str(shot.relative_to(ROOT))})
            print(f"[{name}] {status} {url}", flush=True)
        browser.close()

    (OUT / "sweep.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    failed = [r["surface"] for r in results if r["signed_out"]]
    print(json.dumps({"surfaces": len(results), "signed_out": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())