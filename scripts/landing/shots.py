"""Capture landing screenshots. usage: shots.py <outdir> [--full] [--sizes 1440x900,...] [--path /landing]"""
import sys, pathlib, argparse
from playwright.sync_api import sync_playwright
ap = argparse.ArgumentParser()
ap.add_argument("out"); ap.add_argument("--sizes", default="1440x900,390x844")
ap.add_argument("--path", default="/landing"); ap.add_argument("--full", action="store_true")
ap.add_argument("--sections", action="store_true"); ap.add_argument("--base", default="http://127.0.0.1:3210")
ap.add_argument("--only", default="")
a = ap.parse_args()
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    for s in a.sizes.split(","):
        w, h = map(int, s.split("x"))
        ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, is_mobile=w < 500, has_touch=w < 500)
        pg = ctx.new_page(); errs = []
        pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        pg.on("requestfailed", lambda r: errs.append("reqfail:" + r.url))
        pg.on("response", lambda r: errs.append(f"http{r.status}:" + r.url) if r.status >= 400 else None)
        pg.goto(a.base + a.path, wait_until="load", timeout=120000)
        pg.wait_for_timeout(1200)
        if a.full:
            pg.screenshot(path=str(out / f"full-{s}.png"), full_page=True)
        if a.sections:
            ids = pg.eval_on_selector_all("[data-shot]", "els => els.map(e => e.getAttribute('data-shot'))")
            for i in ids:
                if a.only and i not in a.only.split(","): continue
                el = pg.locator(f"[data-shot='{i}']")
                el.scroll_into_view_if_needed(); 
                pg.evaluate("(i) => { const e = document.querySelector(`[data-shot='${i}']`); const r = e.getBoundingClientRect(); window.scrollTo(0, window.scrollY + r.top + Math.max(0, (r.height - innerHeight) / 2)); }", i)
                pg.wait_for_timeout(1500)
                pg.screenshot(path=str(out / f"{i}-{s}.png"))
        if not a.full and not a.sections:
            pg.screenshot(path=str(out / f"top-{s}.png"))
        print(s, "errors:", errs[:8])
        ctx.close()
    b.close()
