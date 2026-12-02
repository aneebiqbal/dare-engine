#!/usr/bin/env python3
"""Product-reset browser journey against the running dev stack.

    .venv/bin/python scripts/journey_product_reset.py [--base http://localhost:3100]
        [--out docs/screens/product-reset/after] [--report journey-report.json]

Drives the real UI (dev sign-in button, no credentials typed) through:
dashboard -> create channel plan wizard -> interests + start research ->
channel detail -> existing-channel resolve (never attached) -> research /
production / settings / local workers -> legacy deep-link redirects.

NOTE: every run creates one planned channel named CHANNEL_NAME and starts
research for it. Writes one PNG per step plus a JSON report (step results,
console errors, non-2xx API responses). Exit code 1 if any step failed.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import traceback

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHANNEL_NAME = "Money Explained (sprint check)"
FREE_INTEREST = "Who controls the worldwide money?"
NAV = ["Dashboard", "Channels", "Research", "Production", "Settings"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://localhost:3100")
    ap.add_argument("--out", default="docs/screens/product-reset/after")
    ap.add_argument("--report", default=None)
    ap.add_argument("--width", type=int, default=1440)
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    report_path = pathlib.Path(args.report) if args.report else out / "journey-report.json"

    steps: list[dict] = []
    console_errors: list[dict] = []
    bad_net: list[dict] = []
    api_log: list[dict] = []
    state: dict = {"channel_id": None, "runs": [], "resolve": []}
    current = {"step": "0"}

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": args.width, "height": 900})
        page = ctx.new_page()

        def on_console(m):
            if m.type == "error":
                console_errors.append({"step": current["step"], "text": m.text[:300], "url": page.url.replace(args.base, "")})

        def on_response(r):
            req = r.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            path = re.sub(r"^https?://[^/]+", "", r.url)
            if "_rsc=" in path or path.startswith("/_next"):
                return
            entry = {"step": current["step"], "method": req.method, "path": path[:160], "status": r.status}
            api_log.append(entry)
            if r.status >= 400:
                try:
                    entry["body"] = r.text()[:300]
                except Exception:
                    pass
                bad_net.append(entry)
            try:
                if req.method == "POST" and re.search(r"/me/channels/?$", path) and r.status < 300:
                    state["channel_id"] = r.json().get("id")
                elif req.method == "POST" and re.search(r"/me/channels/[^/]+/research$", path) and r.status < 300:
                    state["runs"] = r.json().get("runs", [])
                    state["waiting_for_worker"] = r.json().get("waiting_for_worker")
                elif path.endswith("/me/channels/resolve"):
                    body = r.json() if r.status < 300 else {"status": r.status, "body": r.text()[:200]}
                    state["resolve"].append({"ref": (req.post_data_json or {}).get("ref"), "response": body})
            except Exception:
                pass

        page.on("console", on_console)
        page.on("pageerror", lambda e: console_errors.append({"step": current["step"], "text": "pageerror: " + str(e)[:300]}))
        page.on("response", on_response)
        page.on("requestfailed", lambda r: r.resource_type in ("xhr", "fetch") and "_rsc=" not in r.url and bad_net.append(
            {"step": current["step"], "method": r.method, "path": re.sub(r"^https?://[^/]+", "", r.url)[:160], "status": "FAILED " + str(r.failure)}))

        def shot(name: str, full: bool = True):
            page.screenshot(path=str(out / name), full_page=full)

        def skip_tour():
            try:
                page.get_by_text("Skip tour", exact=True).first.click(timeout=1200)
            except Exception:
                pass

        def goto(route: str, settle: int = 3500):
            page.goto(args.base + route, wait_until="domcontentloaded", timeout=45000)
            skip_tour()
            page.wait_for_timeout(settle)

        def text() -> str:
            return page.inner_text("body")

        def btn(name, exact=True):
            return page.get_by_role("button", name=name, exact=exact).first

        def run(step_id: str, title: str, fn):
            current["step"] = step_id
            rec = {"step": step_id, "title": title, "status": "PASS", "notes": []}
            try:
                fn(rec)
            except Exception as exc:
                rec["status"] = "FAIL"
                rec["notes"].append(f"{type(exc).__name__}: {str(exc)[:400]}")
                rec["trace"] = traceback.format_exc()[-600:]
                try:
                    shot(f"zz-fail-step{step_id}.png")
                    rec["page_text"] = text()[:900]
                    rec["url"] = page.url.replace(args.base, "")
                except Exception:
                    pass
            steps.append(rec)
            print(f"[{rec['status']}] {step_id} {title}: {' | '.join(rec['notes'])[:900]}", flush=True)

        def check(rec, cond, label):
            rec["notes"].append(("ok " if cond else "MISSING ") + label)
            if not cond:
                rec["status"] = "FAIL"

        # ---- sign in
        page.goto(f"{args.base}/signin", wait_until="networkidle", timeout=45000)
        page.click('[data-testid="signin-admin"]', timeout=15000)
        for _ in range(60):
            if any(c["name"] == "clipdesk_session" for c in ctx.cookies()):
                break
            page.wait_for_timeout(500)
        else:
            print("sign-in failed", file=sys.stderr)
            return 2
        page.wait_for_timeout(1500)

        # ---- 1 dashboard
        def s1(rec):
            goto("/", 5000)
            t = text().lower()
            for label in ["create channel", "live execution", "local ai", "latest ideas", "recent work", "action required"]:
                check(rec, label in t, label)
            nav = [x.strip() for x in page.locator("aside nav a, nav[aria-label] a, aside a").all_inner_texts() if x.strip() and x.strip().lower() != "clipdesk"]
            rec["sidebar"] = nav
            check(rec, [n for n in nav if n in NAV] == NAV and all(n in NAV for n in nav), f"sidebar exactly 5 (got {nav})")
            shot("01-dashboard.png")

        run("1", "dashboard", s1)

        # ---- 2 wizard
        def s2(rec):
            page.evaluate("() => { try { for (const k of Object.keys(sessionStorage)) sessionStorage.removeItem(k) } catch (e) {} }")
            link = page.get_by_role("link", name=re.compile("create channel", re.I)).first
            if link.count() == 0:
                link = page.get_by_role("button", name=re.compile("create channel", re.I)).first
            link.click()
            page.wait_for_url("**/channels/new**", timeout=15000)
            skip_tour()
            page.get_by_text("Create a new channel plan", exact=True).click()
            shot("02a-wizard-start.png")
            btn("Continue").click()
            page.get_by_text("What is the channel broadly about?").wait_for(timeout=15000)
            page.wait_for_timeout(800)
            shot("02b-wizard-category.png")
            page.locator("main button", has=page.get_by_text("Finance", exact=True)).first.click()
            page.get_by_text("Which niches fit you?").wait_for(timeout=15000)
            cards = page.locator("main button:has(span.text-sm.font-medium)")
            cards.first.wait_for(timeout=30000)
            src = page.locator('p[role="status"]').first.inner_text() if page.locator('p[role="status"]').count() else "(no source line)"
            rec["notes"].append(f"niche source line: {src!r}; {cards.count()} suggestions")
            rec["niches"] = [cards.nth(i).inner_text().split("\n")[0] for i in range(min(cards.count(), 12))]
            cards.nth(0).click()
            cards.nth(1).click()
            shot("02c-wizard-niches.png")
            page.get_by_role("button", name=re.compile(r"^Continue with 2")).click()
            page.get_by_text("A few quick questions").wait_for(timeout=15000)
            asked = []
            for i in range(8):
                page.wait_for_timeout(900)
                if page.get_by_text("Pick a direction").count():
                    break
                grp = page.locator('main [role="group"]:not([aria-label="Steps"])').first
                try:
                    grp.wait_for(timeout=10000)
                except Exception:
                    break
                prompt = grp.get_attribute("aria-label") or "?"
                if i == 0:
                    shot("02d-wizard-question.png")
                if i == 1:
                    which = "Not sure" if btn("Not sure").count() else "Skip"
                    btn(which).click()
                    asked.append(f"{prompt} -> [{which}]")
                else:
                    opt = grp.locator("button").first
                    label = opt.inner_text().split("\n")[0]
                    opt.click()
                    asked.append(f"{prompt} -> {label}")
                    page.wait_for_timeout(300)
                    if btn("Next").count() and btn("Next").is_visible():
                        btn("Next").click()
            rec["questions"] = asked
            rec["notes"].append(f"{len(asked)} questions answered (1 skipped)")
            page.get_by_text("Pick a direction").wait_for(timeout=20000)
            sc = page.locator("main button:has(span.text-base.font-semibold)")
            sc.first.wait_for(timeout=45000)
            page.wait_for_timeout(1000)
            n = sc.count()
            src = page.locator('p[role="status"]').first.inner_text() if page.locator('p[role="status"]').count() else "(no source line)"
            rec["scenarios"] = [sc.nth(i).inner_text().split("\n")[0] for i in range(n)]
            check(rec, 3 <= n <= 4, f"3-4 scenarios (got {n}); source: {src!r}")
            sc.first.click()
            shot("02e-wizard-scenarios.png")
            btn("Use this direction").click()
            page.get_by_text("Review the persona").wait_for(timeout=20000)
            save = btn("Save channel")
            for _ in range(90):
                if save.is_enabled():
                    break
                page.wait_for_timeout(500)
            t = text()
            tags = [x for x in ["You chose", "You wrote", "AI suggested", "AI", "Curated", "Selected", "Suggested", "From channel"] if x in t]
            badges = sorted(set(x.strip() for x in page.locator("main span").all_inner_texts() if 2 < len(x.strip()) < 22 and re.search(r"select|suppl|suggest|observ|chose|wrote|your", x, re.I)))
            rec["provenance_badges"] = badges
            check(rec, bool(badges), f"provenance tags {badges[:6]}")
            page.get_by_placeholder("Name your channel plan").fill(CHANNEL_NAME)
            shot("02f-wizard-persona.png")
            save.click()
            page.get_by_text("What should we research for this channel?").wait_for(timeout=30000)
            check(rec, bool(state["channel_id"]), f"channel saved id={state['channel_id']}")

        run("2", "create channel wizard", s2)

        # ---- 3 interests + research
        def s3(rec):
            page.get_by_text("What should we research for this channel?").wait_for(timeout=5000)
            sug = page.locator('[role="group"][aria-label="Suggested interests"] button')
            try:
                sug.first.wait_for(timeout=20000)
                label = sug.first.inner_text()
                sug.first.click()
                rec["notes"].append(f"suggested interest picked: {label!r} ({sug.count()} offered)")
            except Exception:
                check(rec, False, "suggested interests offered")
            box = page.get_by_label("Add a topic or a question")
            box.fill(FREE_INTEREST)
            box.press("Enter")
            page.wait_for_timeout(600)
            check(rec, FREE_INTEREST in text(), "free-text interest chip added")
            shot("03a-wizard-interests.png")
            btn("Start research").click()
            page.wait_for_url(re.compile(re.escape(args.base) + r"/?(\?.*)?$"), timeout=45000)
            skip_tour()
            page.wait_for_timeout(6000)
            rec["runs"] = state["runs"]
            check(rec, bool(state["runs"]), f"research started runs={[r.get('run_id') for r in state['runs']]} waiting_for_worker={state.get('waiting_for_worker')}")
            t = text()
            i = t.lower().find("live execution")
            rec["live_execution_text"] = t[i:i + 700] if i >= 0 else None
            check(rec, i >= 0 and "Money Explained" in t[i:i + 1500], "run visible under Live execution")
            shot("03-dashboard-live-execution.png")

        run("3", "interests + start research", s3)

        # ---- 4 channel detail
        def s4(rec):
            if not page.url.rstrip("/").endswith(args.base.rstrip("/")[-4:]):
                goto("/", 4000)
            a = page.locator(f'a[href="/channels/{state["channel_id"]}"]').first if state["channel_id"] else page.get_by_role("link", name=re.compile("Money Explained")).first
            check(rec, a.count() > 0, "channel listed in dashboard Channels section")
            if a.count():
                a.click()
                page.wait_for_url("**/channels/*", timeout=15000)
            else:
                goto(f"/channels/{state['channel_id']}")
            skip_tour()
            page.wait_for_timeout(5000)
            t = text()
            rec["url"] = page.url.replace(args.base, "")
            check(rec, FREE_INTEREST in t, "free-text interest listed")
            check(rec, "hacker news" not in t.lower() and "hackernews" not in t.lower(), "no Hacker News in source plan")
            check(rec, bool(re.search(r"source", t, re.I)), "source plan shown")
            filt = [f for f in ["Latest", "Unread", "Recommended", "Approved", "Rejected", "In production", "All"] if re.search(rf"\b{f}\b", t)]
            check(rec, len(filt) >= 4, f"ideas filters {filt}")
            rec["page_text"] = t[:2500]
            shot("04-channel-detail.png")

        run("4", "channel detail", s4)

        # ---- 5 existing channel resolve (never attached)
        def s5(rec):
            goto("/channels/new?mode=existing", 2500)
            if not page.get_by_label("Channel handle, URL or ID").count():
                rec["notes"].append("?mode=existing did not preselect; clicked the card")
                page.get_by_text("Add an existing channel", exact=True).click()
            box = page.get_by_label("Channel handle, URL or ID")
            for ref, name in [("@YouTube", "05a-existing-youtube.png"), ("@zzqx-no-such-channel-918273", "05b-existing-nonexistent.png")]:
                box.fill(ref)
                with page.expect_response(lambda r: r.url.endswith("/me/channels/resolve"), timeout=45000):
                    btn("Find channel").click()
                page.wait_for_timeout(1500)
                shot(name)
                rec.setdefault("ui", {})[ref] = page.locator("main").inner_text()[:700]
            rec["resolve"] = state["resolve"]
            last = state["resolve"][-1]["response"] if state["resolve"] else {}
            t = text()
            check(rec, not last.get("found") and last.get("channel") is None, f"nonexistent handle not found (provider_status={last.get('provider_status')})")
            check(rec, "Confirmed" not in t and "Yes, this is the channel" not in t, "nonexistent handle not offered as verified/attachable")
            page.evaluate("() => { try { for (const k of Object.keys(sessionStorage)) sessionStorage.removeItem(k) } catch (e) {} }")

        run("5", "existing channel resolve", s5)

        # ---- 6 other pages
        def s6(rec):
            goto("/research", 4500)
            shot("06a-research.png")
            rec["research_text"] = text()[:600]
            idea = page.locator('a[href^="/research/ideas/"]').first
            if idea.count():
                href = idea.get_attribute("href")
                idea.click()
                page.wait_for_url("**/research/ideas/*", timeout=15000)
                for _ in range(25):  # GET /ideas/{id} takes ~6 s on the dev stack
                    if page.get_by_role("button", name=re.compile("research more", re.I)).count():
                        break
                    page.wait_for_timeout(1000)
                t = text()
                rec["idea"] = href
                rec["notes"].append(f"idea {href}: script={'script' in t.lower()} evidence={'evidence' in t.lower()}")
                check(rec, page.get_by_role("button", name=re.compile("research more", re.I)).count() > 0, "Research more button")
                shot("06b-research-idea.png")
            else:
                rec["notes"].append("no ideas listed on /research")
            for route, name in [("/production", "06c-production.png"), ("/settings", "06d-settings.png"), ("/admin/local-workers", "06e-local-workers.png")]:
                goto(route, 4000)
                shot(name)
                t = text()
                check(rec, page.url.replace(args.base, "").startswith(route) and "404" not in t[:200] and len(t) > 150, f"{route} renders")
                rec[route] = t[:400]

        run("6", "research/production/settings/workers", s6)

        # ---- 7 legacy redirects
        def s7(rec):
            rec["redirects"] = {}
            for route in ["/create", "/admin/games", "/today", "/admin/topics"]:
                resp = page.goto(args.base + route, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2500)
                final = page.url.replace(args.base, "")
                rec["redirects"][route] = final
                check(rec, final != route and (resp is None or resp.status < 400), f"{route} -> {final}")
            shot("07-legacy-redirect-last.png")

        run("7", "legacy redirects", s7)
        ctx.close()
        browser.close()

    report = {"steps": steps, "channel_id": state["channel_id"], "runs": state["runs"], "resolve": state["resolve"],
              "console_errors": console_errors, "bad_network": bad_net, "api_calls": len(api_log)}
    report_path.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(f"channel_id={state['channel_id']} runs={[r.get('run_id') for r in state['runs']]}")
    print(f"console errors: {len(console_errors)}; non-2xx/failed api: {len(bad_net)}; report: {report_path}")
    return 0 if all(s["status"] == "PASS" for s in steps) else 1


if __name__ == "__main__":
    sys.exit(main())
