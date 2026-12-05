"""Capture a section at several scroll positions (for scroll-driven scenes).

usage: scrub.py <outdir> <WxH> <data-shot> <f1,f2,...> [--base URL] [--path /landing]
Each fraction f is progress through the element: 0 = its top at the viewport
top, 1 = its bottom at the viewport bottom. Negative values start earlier.
"""
import sys, pathlib
from playwright.sync_api import sync_playwright

out, size, shot = sys.argv[1], sys.argv[2], sys.argv[3]
fracs = [float(x) for x in sys.argv[4].split(",")]
base = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://127.0.0.1:3210"
path = sys.argv[sys.argv.index("--path") + 1] if "--path" in sys.argv else "/landing"
pathlib.Path(out).mkdir(parents=True, exist_ok=True)
w, h = map(int, size.split("x"))
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": w, "height": h}, is_mobile=w < 500, has_touch=w < 500)
    pg = ctx.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.goto(base + path, wait_until="load", timeout=120000)
    pg.wait_for_timeout(1500)
    for f in fracs:
        pg.evaluate(
            """([s, f]) => { const e = document.querySelector(`[data-shot='${s}']`); const r = e.getBoundingClientRect();
            const top = scrollY + r.top; const travel = Math.max(0, r.height - innerHeight);
            scrollTo({ top: top + travel * f + (travel === 0 ? (r.height - innerHeight) / 2 : 0), behavior: 'instant' }); }""",
            [shot, f],
        )
        pg.wait_for_timeout(1400)
        pg.screenshot(path=f"{out}/{shot}-{size}-p{f}.png")
    over = pg.evaluate("document.documentElement.scrollWidth - innerWidth")
    print(size, "h-overflow px:", over, "errors:", errs[:6])
    b.close()
