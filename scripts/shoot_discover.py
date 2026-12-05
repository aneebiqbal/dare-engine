"""Browser certification for the Discover workspace.

Signs in through the real API, drives the real app, and captures the states the
mission asks for: populated, reference detail, loading, empty (no channel /
no references), partial result, rate-limited and error.

Loading / rate-limited / error states are produced by intercepting the
`discovery` HTTP call in Playwright. That is a UI-state test: it proves the
screen says the right thing when the backend is slow or refuses. It is never
presented as real provider data.
"""
import json
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:3110"
API = "http://127.0.0.1:8010"
OUT = pathlib.Path(__file__).resolve().parents[1] / "benchmarks" / "screenshots" / "discover-2026-12-05"
OUT.mkdir(parents=True, exist_ok=True)

VIEWPORTS = [(1440, 900), (1920, 1080), (1280, 800), (1024, 768), (390, 844)]


def api_sign_in(context, name):
    csrf = context.request.get(f"{API}/auth/csrf").json()["csrf"]
    res = context.request.post(
        f"{API}/auth/dev/sign-in",
        headers={"X-CSRF-Token": csrf},
        data={"display_name": name},
    )
    if not res.ok:
        raise SystemExit(f"sign-in failed: {res.status} {res.text()[:200]}")
    return res.json()["user"]


def api_post(context, path, payload):
    csrf = context.request.get(f"{API}/auth/csrf").json()["csrf"]
    res = context.request.post(f"{API}{path}", headers={"X-CSRF-Token": csrf}, data=payload)
    return res


def main() -> int:
    report = {"console_errors": 0, "states": {}, "shots": []}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        user = api_sign_in(context, "Creator")
        report["user"] = user["id"]

        page = context.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        def shot(name):
            path = OUT / f"{name}.png"
            page.screenshot(path=str(path), full_page=True)
            report["shots"].append(path.name)
            print(f"  shot {path.name}")

        # --- populated -----------------------------------------------------
        page.goto(f"{BASE}/discover", wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(2500)
        cards = page.locator("article").count()
        report["states"]["populated_cards"] = cards
        print(f"populated: {cards} reference cards")
        shot("01-discover-populated-1440")

        # --- reference detail ---------------------------------------------
        href = page.locator('a[href^="/discover/"]').first.get_attribute("href")
        if href:
            page.goto(f"{BASE}{href}", wait_until="networkidle", timeout=60_000)
            page.wait_for_timeout(1500)
            report["states"]["detail"] = href
            shot("02-reference-detail-1440")

        # --- loading -------------------------------------------------------
        def slow(route):
            # A plain sleep, not a nested Playwright call: the handler runs on
            # Playwright's own dispatcher thread.
            time.sleep(5)
            route.continue_()

        page.goto(f"{BASE}/discover", wait_until="domcontentloaded", timeout=60_000)
        page.route("**/me/channels/*/discovery*", slow)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        shot("03-discover-loading-1440")
        page.unroute("**/me/channels/*/discovery*")

        # --- partial result: filters that match nothing --------------------
        page.goto(f"{BASE}/discover", wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(1500)
        before = page.locator("article").count()
        page.get_by_label("Filter references").fill("zzz-no-such-reference")
        page.wait_for_timeout(800)
        after = page.locator("article").count()
        report["states"]["partial_before"] = before
        report["states"]["partial_after"] = after
        report["states"]["partial_message"] = page.locator("text=No references match").count()
        shot("04-discover-partial-1440")
        page.get_by_label("Filter references").fill("")
        page.wait_for_timeout(500)

        # --- rate limited (UI state, intercepted) --------------------------
        def rate_limited(route):
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({
                    "videos": [], "channels": [], "count": 0, "briefs": [],
                    "quota": {
                        "used_units": 9400, "remaining_units": 0,
                        "reserved_units": 2000, "daily_units": 10000,
                        "units_per_query": 100, "allowed_queries": 0,
                        "note": "units are the project's documented 10,000/day",
                    },
                }),
            )

        page.route("**/me/channels/*/discovery*", rate_limited)
        page.goto(f"{BASE}/discover", wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(1200)
        shot("05-discover-rate-limited-1440")
        page.unroute("**/me/channels/*/discovery*")

        # --- error (UI state, intercepted) --------------------------------
        page.route("**/me/channels/*/discovery*",
                   lambda route: route.fulfill(status=500, body='{"detail":"boom"}'))
        page.goto(f"{BASE}/discover", wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(1200)
        shot("06-discover-error-1440")
        page.unroute("**/me/channels/*/discovery*")

        # --- viewport matrix on the populated grid ------------------------
        for w, h in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.goto(f"{BASE}/discover", wait_until="networkidle", timeout=60_000)
            page.wait_for_timeout(1200)
            shot(f"07-discover-{w}x{h}")

        # --- empty: a user with no channel -------------------------------
        page.set_viewport_size({"width": 1440, "height": 900})
        # A brand-new identity has no channel, which is the honest empty state.
        fresh = browser.new_context(viewport={"width": 1440, "height": 900})
        api_sign_in(fresh, "Newcomer")
        fp = fresh.new_page()
        fp.goto(f"{BASE}/discover", wait_until="networkidle", timeout=60_000)
        fp.wait_for_timeout(1200)
        report["states"]["no_channel"] = fp.locator("text=Add a channel").count()
        fp.screenshot(path=str(OUT / "08-discover-no-channel-1440.png"), full_page=True)
        report["shots"].append("08-discover-no-channel-1440.png")
        fresh.close()

        report["console_errors"] = len(errors)
        report["console_error_samples"] = errors[:8]
        print(f"console errors: {len(errors)}")
        for e in errors[:8]:
            print("  -", e[:180])
        browser.close()

    (OUT / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report["states"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
