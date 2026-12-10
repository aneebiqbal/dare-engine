#!/usr/bin/env python3
"""Mission 010 frontend performance capture (production build).

Same method as the Mission 008 reference (`scripts/mission008_perf.py`):
initial load, LCP, cumulative layout shift, request count and client
navigation for the primary creator routes against the running dev stack.
Writes docs/mission-010/performance.json and compares against the Mission 008
baseline where the route names match.

Usage:
    scripts/mission009_perf.py [base_url]
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys
import time

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3210"
CHANNEL = "9b160d66-beed-4d63-adf6-6fc85f0b744b"
ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs" / "mission-008" / "performance.json"

ROUTES = [
    ("today", "/"),
    ("brain", "/brain"),
    ("director", "/director"),
    ("ideas", "/ideas"),
    ("scripts", "/scripts"),
    ("channel", f"/channels/{CHANNEL}"),
    ("production", "/production"),
    ("research", "/research"),
    ("settings", "/settings"),
]

INIT = """
window.__lcp = 0;
window.__cls = 0;
try {
  new PerformanceObserver((l) => {
    const e = l.getEntries();
    window.__lcp = e[e.length - 1].startTime;
  }).observe({type: 'largest-contentful-paint', buffered: true});
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value;
  }).observe({type: 'layout-shift', buffered: true});
} catch (e) {}
"""


def measure(page, reqs: list, path: str) -> dict:
    reqs.clear()
    start = time.perf_counter()
    page.goto(f"{BASE}{path}", wait_until="domcontentloaded")
    page.wait_for_timeout(1200)
    wall = (time.perf_counter() - start) * 1000
    nav = page.evaluate(
        """() => {
          const n = performance.getEntriesByType('navigation')[0];
          const paints = performance.getEntriesByType('paint');
          const fcp = paints.find(p => p.name === 'first-contentful-paint');
          return {
            domContentLoaded: n ? n.domContentLoadedEventEnd : null,
            load: n ? n.loadEventEnd : null,
            fcp: fcp ? fcp.startTime : null,
            lcp: window.__lcp || null,
            cls: window.__cls || 0,
            transfer: n ? n.transferSize : null,
          };
        }"""
    )
    return {
        "route": path,
        "wall_ms": round(wall, 1),
        "dom_content_loaded_ms": round(nav["domContentLoaded"] or 0, 1),
        "load_ms": round(nav["load"] or 0, 1),
        "fcp_ms": round(nav["fcp"] or 0, 1),
        "lcp_ms": round(nav["lcp"] or 0, 1),
        "cls": round(nav["cls"], 4),
        "requests": len(reqs),
        "transfer_kb": round((nav["transfer"] or 0) / 1024, 1),
    }


def main() -> None:
    out = ROOT / "docs" / "mission-010"
    out.mkdir(parents=True, exist_ok=True)
    results: dict[str, list] = {"routes": [], "client_navigation": []}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(INIT)
        page = ctx.new_page()
        reqs: list = []
        page.on("request", lambda r: reqs.append(r.url))
        page.goto(f"{BASE}/signin", wait_until="domcontentloaded")
        page.wait_for_timeout(2000)
        page.click('button:has-text("Continue as Admin")')
        page.wait_for_timeout(2500)
        if page.url.rstrip("/").endswith("/signin"):
            page.wait_for_timeout(1500)
            page.click('button:has-text("Continue as Admin")')
            page.wait_for_timeout(2500)
        page.wait_for_timeout(1500)

        for name, path in ROUTES:
            cold = measure(page, reqs, path)
            warm = measure(page, reqs, path)
            results["routes"].append({"name": name, "cold": cold, "warm": warm})
            print(
                f"{name:12s} cold load {cold['load_ms']:7.1f}ms  lcp {cold['lcp_ms']:7.1f}ms  "
                f"cls {cold['cls']:.3f}  req {cold['requests']:3d}  |  "
                f"warm load {warm['load_ms']:7.1f}ms  cls {warm['cls']:.3f}  req {warm['requests']:3d}",
                flush=True,
            )

        page.goto(f"{BASE}/", wait_until="domcontentloaded")
        page.wait_for_timeout(800)
        for label, href in (("director", "/director"), ("brain", "/brain"), ("ideas", "/ideas")):
            el = page.query_selector(f'a[href="{href}"]')
            if not el:
                continue
            t0 = time.perf_counter()
            el.click()
            page.wait_for_timeout(1200)
            results["client_navigation"].append(
                {"to": href, "ms": round((time.perf_counter() - t0) * 1000, 1)}
            )
            page.goto(f"{BASE}/", wait_until="domcontentloaded")
            page.wait_for_timeout(500)

        browser.close()

    baseline: dict[str, dict] = {}
    if BASELINE.exists():
        data = json.loads(BASELINE.read_text())
        baseline = {r["name"]: r for r in data.get("routes", [])}

    loads = [r["cold"]["load_ms"] for r in results["routes"]]
    cls = [r["warm"]["cls"] for r in results["routes"]]
    comparison = []
    for r in results["routes"]:
        b = baseline.get(r["name"])
        if not b:
            continue
        comparison.append(
            {
                "route": r["name"],
                "cold_load_ms": {"before": b["cold"]["load_ms"], "after": r["cold"]["load_ms"]},
                "warm_cls": {"before": b["warm"]["cls"], "after": r["warm"]["cls"]},
            }
        )
    results["summary"] = {
        "routes": len(results["routes"]),
        "median_cold_load_ms": round(statistics.median(loads), 1),
        "max_cold_load_ms": round(max(loads), 1),
        "max_warm_cls": round(max(cls), 4),
        "baseline": "docs/mission-008/performance.json",
        "comparison": comparison,
    }
    (out / "performance.json").write_text(json.dumps(results, indent=2))
    print("\nwrote", out / "performance.json")


if __name__ == "__main__":
    main()
