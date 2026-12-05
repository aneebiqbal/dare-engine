"""Mechanical checks on the built landing page: clipped text, off-screen elements,
small touch targets, broken in-page links, and the working flows (menu, demo,
FAQ, signup). usage: audit.py [--base URL]"""
import sys, json
from playwright.sync_api import sync_playwright

base = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://127.0.0.1:3210"
LAYOUT = """() => {
  const vw = innerWidth, out = { clipped: [], offscreen: [], small: [], deadLinks: [], h1: document.querySelectorAll('h1').length, imgsNoAlt: 0 };
  const scrollerOf = (e) => { for (let p = e.parentElement; p; p = p.parentElement) { const s = getComputedStyle(p); if (/(auto|scroll)/.test(s.overflowX) || s.position === 'fixed' && p.classList.contains('cd-menu')) return true; } return false; };
  for (const e of document.querySelectorAll('.cd h1,.cd h2,.cd h3,.cd p,.cd li,.cd a,.cd button,.cd span,.cd strong,.cd summary')) {
    if (e.closest('[aria-hidden="true"]') || e.closest('.cd-sr') || e.classList.contains('cd-sr') || e.closest('.cd-menu')) continue;
    const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const s = getComputedStyle(e); if (s.visibility === 'hidden' || s.display === 'none') continue;
    if (e.children.length === 0 && e.scrollWidth > e.clientWidth + 2 && /(hidden|clip)/.test(s.overflowX) && s.textOverflow !== 'ellipsis') out.clipped.push((e.className || e.tagName) + ': ' + e.textContent.trim().slice(0, 40));
    if ((r.right > vw + 2 || r.left < -2) && !scrollerOf(e) && s.position !== 'fixed' && s.opacity !== '0') out.offscreen.push((e.className || e.tagName) + ': ' + e.textContent.trim().slice(0, 30) + ' @' + Math.round(r.left) + '..' + Math.round(r.right));
  }
  if (matchMedia('(pointer: coarse)').matches || vw < 500) for (const e of document.querySelectorAll('.cd a[href], .cd button')) {
    if (e.closest('.cd-menu') || e.closest('[aria-hidden="true"]')) continue;
    const r = e.getBoundingClientRect(); if (!r.width) continue; const s = getComputedStyle(e); if (s.visibility === 'hidden') continue;
    const inline = s.display === 'inline' ; if (!inline && (r.height < 40 || r.width < 40)) out.small.push((e.className || e.tagName) + ': ' + (e.textContent.trim() || e.getAttribute('aria-label') || '').slice(0, 24) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  for (const a of document.querySelectorAll('.cd a[href^="#"]')) { const id = a.getAttribute('href').slice(1); if (id && !document.getElementById(id)) out.deadLinks.push(a.getAttribute('href')); }
  out.imgsNoAlt = [...document.querySelectorAll('.cd img')].filter(i => !i.hasAttribute('alt')).length;
  for (const k of ['clipped','offscreen','small']) out[k] = [...new Set(out[k])].slice(0, 14);
  return out; }"""

with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in [(1440, 900), (768, 1024), (390, 844)]:
        ctx = b.new_context(viewport={"width": w, "height": h}, is_mobile=w < 500, has_touch=w < 500)
        pg = ctx.new_page(); pg.goto(base + "/landing", wait_until="load", timeout=120000); pg.wait_for_timeout(1200)
        # Walk the page so every reveal has run.
        H = pg.evaluate("document.documentElement.scrollHeight")
        for y in range(0, H, h): pg.evaluate("y => scrollTo({top:y,behavior:'instant'})", y); pg.wait_for_timeout(120)
        pg.wait_for_timeout(900)
        print(f"--- {w}x{h}", json.dumps(pg.evaluate(LAYOUT), indent=1))
        ctx.close()

    # Flows, desktop.
    ctx = b.new_context(viewport={"width": 1440, "height": 900}); pg = ctx.new_page(); errs = []
    pg.on("console", lambda m: errs.append(m.text[:140]) if m.type == "error" else None)
    pg.goto(base + "/landing", wait_until="load"); pg.wait_for_timeout(1500)
    res = {}
    pg.locator("#demo").scroll_into_view_if_needed(); pg.wait_for_timeout(600)
    run = pg.get_by_role("button", name="Run the demo")
    res["demo_run_button"] = run.count()
    if run.count(): run.first.click(); pg.wait_for_timeout(5500); res["demo_tabs"] = pg.locator("#demo [role=tab]").count(); res["demo_hash"] = pg.evaluate("location.hash")
    pg.locator("#faq summary").first.scroll_into_view_if_needed(); pg.locator("#faq summary").first.focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(500)
    res["faq_first_open"] = pg.evaluate("document.querySelector('#faq details').open"); res["faq_count"] = pg.locator("#faq details").count()
    form = pg.locator("#get form"); form.scroll_into_view_if_needed()
    email = form.locator("input[type=email]")
    email.fill("not-an-email"); form.locator("button[type=submit]").click(); pg.wait_for_timeout(700)
    res["signup_invalid_msg"] = (form.locator("[aria-live], [role=status], [role=alert]").first.inner_text() or "")[:80]
    import time; addr = f"audit-{int(time.time())}@example.com"
    email.fill(addr); form.locator("button[type=submit]").click(); pg.wait_for_timeout(1800)
    res["signup_ok_msg"] = (pg.locator("#get [aria-live], #get [role=status]").first.inner_text() or "")[:90]
    # Keyboard: first tab stops.
    pg.evaluate("scrollTo(0,0)"); stops = []
    for _ in range(9):
        pg.keyboard.press("Tab"); stops.append(pg.evaluate("(document.activeElement.textContent||document.activeElement.getAttribute('aria-label')||'').trim().slice(0,22)"))
    res["tab_order"] = stops; res["console_errors"] = errs[:5]
    print("--- flows", json.dumps(res, indent=1)); ctx.close()

    # Reduced motion: page must be readable with no scroll.
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce"); pg = ctx.new_page()
    pg.goto(base + "/landing", wait_until="load"); pg.wait_for_timeout(1500)
    print("--- reduced motion", json.dumps(pg.evaluate("""() => ({ hidden: [...document.querySelectorAll('.cd [data-reveal]')].filter(e => getComputedStyle(e).opacity === '0').length,
       reveals: document.querySelectorAll('.cd [data-reveal]').length, heroPhase: document.querySelector('[data-brain-stage]').dataset.phase })""")))
    b.close()
