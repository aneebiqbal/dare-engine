#!/usr/bin/env python3
"""Mission 008 full visual audit capture: primary surfaces at four viewports,
both themes, plus every inventoried route at desktop light."""
from __future__ import annotations
import pathlib, sys
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3210"
CH = "9b160d66-beed-4d63-adf6-4fc85f0b744b"
CH2 = "7ad3c69c-9322-4d48-b335-54d86a1c27a7"
IDEA = "8ac9ee25-66b4-4c9d-a9bc-22173f2622c0"
OUT = pathlib.Path(__file__).resolve().parents[1] / "docs" / "mission-008" / "audit"

PRIMARY = [
    ("today", "/"), ("brain", "/brain"), ("director", "/director"),
    ("ideas", "/ideas"), ("scripts", "/scripts"),
    ("channel", f"/channels/{CH}"), ("channel2", f"/channels/{CH2}"),
    ("production", "/production"), ("research", "/research"),
    ("research-idea", f"/research/ideas/{IDEA}"),
    ("director-idea", f"/director/{IDEA}"),
    ("teleprompter", f"/production/teleprompter/{IDEA}"),
    ("settings", "/settings"),
]
SIZES = [("d1440", 1440, 900), ("l1280", 1280, 800), ("t768", 768, 1024), ("p390", 390, 844)]
ROUTES = ["/", "/admin", "/admin/ai", "/admin/analytics", "/admin/audit", "/admin/brain",
 "/admin/calendar", "/admin/channels", "/admin/content", "/admin/creators", "/admin/games",
 "/admin/ideas", "/admin/invites", "/admin/jobs", "/admin/local-workers", "/admin/long-form",
 "/admin/models", "/admin/overview", "/admin/platform-rules", "/admin/pool", "/admin/projects",
 "/admin/research", "/admin/setup", "/admin/studio", "/admin/system", "/admin/templates",
 "/admin/tools", "/admin/topics", "/admin/users", "/admin/wizard", "/analytics", "/brain",
 "/channels", "/channels/new", "/clips", "/create", "/discover", "/help", "/history",
 "/ideas", "/lab", "/library", "/live", "/missions/x", "/pricing", "/privacy", "/production",
 "/remote", "/research", "/results", "/scripts", "/settings", "/settings/devices",
 "/settings/organization", "/settings/pipelines", "/signin", "/signup", "/studio",
 "/styleguide", "/terms", "/today"]

def slug(p: str) -> str:
    return (p.strip("/").replace("/", "_") or "root")

def login(pg):
    pg.goto(f"{BASE}/signin", wait_until="domcontentloaded")
    pg.wait_for_timeout(2000)
    pg.click('button:has-text("Continue as Admin")')
    pg.wait_for_timeout(2500)
    if pg.url.rstrip("/").endswith("/signin"):
        pg.wait_for_timeout(1500); pg.click('button:has-text("Continue as Admin")'); pg.wait_for_timeout(2500)
    if pg.url.rstrip("/").endswith("/signin"):
        raise SystemExit("dev sign-in did not take")

with sync_playwright() as p:
    b = p.chromium.launch()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, w, h in SIZES:
        ctx = b.new_context(viewport={"width": w, "height": h})
        pg = ctx.new_page()
        login(pg)
        for sname, path in PRIMARY:
            for theme in ("light", "dark"):
                sep = "&" if "?" in path else "?"
                pg.goto(f"{BASE}{path}{sep}theme={theme}", wait_until="domcontentloaded")
                pg.wait_for_timeout(1600)
                if pg.url.rstrip("/").endswith("/signin"):
                    raise SystemExit(f"session lost on {path}")
                t = OUT / f"{sname}-{name}-{theme}.png"
                pg.screenshot(path=str(t), full_page=True)
        ctx.close()
    # route sweep at desktop light
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page()
    login(pg)
    for r in ROUTES:
        pg.goto(f"{BASE}{r}", wait_until="domcontentloaded")
        pg.wait_for_timeout(900)
        t = OUT / f"route-{slug(r)}.png"
        pg.screenshot(path=str(t), full_page=False)
        print(f"{r}\t{pg.title()}\t{pg.url}", flush=True)
    ctx.close(); b.close()
