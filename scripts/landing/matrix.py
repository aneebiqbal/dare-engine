"""Screenshot every mounted section at one viewport, at several scroll positions.

usage: matrix.py <outdir> <WxH> [--base URL] [--fracs 0.15,0.6,1]
Writes <shot>-<WxH>-p<f>.png per section and prints overflow / console errors.
"""
import sys, pathlib
from playwright.sync_api import sync_playwright

out, size = pathlib.Path(sys.argv[1]), sys.argv[2]
base = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://127.0.0.1:3210"
fracs = [float(x) for x in (sys.argv[sys.argv.index("--fracs") + 1] if "--fracs" in sys.argv else "0.15,0.6,1").split(",")]
out.mkdir(parents=True, exist_ok=True)
w, h = map(int, size.split("x"))
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": w, "height": h}, is_mobile=w < 500, has_touch=w < 500)
    pg = ctx.new_page(); errs = []
    pg.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    pg.on("response", lambda r: errs.append(f"{r.status} {r.url[-60:]}") if r.status >= 400 else None)
    pg.goto(base + "/landing", wait_until="load", timeout=120000); pg.wait_for_timeout(1500)
    shots = pg.eval_on_selector_all("[data-shot]", "els => els.map(e => [e.getAttribute('data-shot'), e.getBoundingClientRect().height])")
    for name, height in shots:
        tall = height > h * 1.6
        for f in (fracs if tall else [0.5]):
            pg.evaluate("""([s, f, tall]) => { const e = document.querySelector(`[data-shot='${s}']`); const r = e.getBoundingClientRect();
              const top = scrollY + r.top; const travel = r.height - innerHeight;
              scrollTo({ top: tall ? top + travel * f : top + travel / 2, behavior: 'instant' }); }""", [name, f, tall])
            pg.wait_for_timeout(1300)
            pg.screenshot(path=str(out / f"{name}-{size}-p{f}.png"))
    print(size, "sections:", len(shots), "h-overflow:", pg.evaluate("document.documentElement.scrollWidth - innerWidth"), "errors:", errs[:5])
    b.close()
