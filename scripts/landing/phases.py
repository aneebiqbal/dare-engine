"""Capture a selector at several times after load. usage: phases.py out size sel t1,t2,.. [path]"""
import sys, pathlib
from playwright.sync_api import sync_playwright
out, size, sel, times = sys.argv[1], sys.argv[2], sys.argv[3], [float(x) for x in sys.argv[4].split(",")]
path = sys.argv[5] if len(sys.argv) > 5 else "/landing"
pathlib.Path(out).mkdir(parents=True, exist_ok=True)
w, h = map(int, size.split("x"))
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": w, "height": h}, is_mobile=w < 500, has_touch=w < 500)
    pg = ctx.new_page(); pg.goto("http://127.0.0.1:3210" + path, wait_until="load", timeout=120000); 
    if sel != "top":
        pg.locator(sel).first.scroll_into_view_if_needed()
        pg.evaluate("(s)=>{const e=document.querySelector(s);const r=e.getBoundingClientRect();scrollTo(0,scrollY+r.top-Math.max(0,(innerHeight-r.height)/2))}", sel)
    t = 0
    for x in times:
        pg.wait_for_timeout(int((x - t) * 1000)); t = x
        pg.screenshot(path=f"{out}/t{x}-{size}.png")
    b.close()
