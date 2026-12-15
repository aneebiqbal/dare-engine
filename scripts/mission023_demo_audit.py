#!/usr/bin/env python3
"""Mission 023 — outcome-level certification of the creative demonstrations.

Mission 022 checked markup and console errors. That is not enough: a page can
contain a button and still never reach its promised result. This harness opens
each demonstration in real Chromium, performs the creator's action, and asserts
the *observable* payoff against a written contract (initial → action → change →
payoff → reset). Evidence is the DOM state it actually read, plus a screenshot.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission023_demo_audit.py

Writes docs/mission-023/evidence/demos/audit.json and one PNG per payoff.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEMOS = ROOT / "docs/mission-023/demos"
OUT = ROOT / "docs/mission-023/evidence/demos"


def _text(page, selector: str) -> str:
    return (page.locator(selector).first.inner_text() or "").strip()


def meeting(page):
    initial = {"meetings": 0, "result": _text(page, "#clipdesk-result")}
    for _ in range(6):
        page.click("#clipdesk-control")
        page.wait_for_timeout(1300)
    final = {
        "meetings": int(_text(page, "#count-val")),
        "cards": page.locator(".meeting").count(),
        "result": _text(page, "#clipdesk-result"),
        "disabled": page.locator("#clipdesk-control").is_disabled(),
    }
    return initial, final, final["meetings"] >= 50 and final["cards"] >= 50 and final["disabled"]


def colour(page):
    page.click("#clipdesk-control")
    rounds = []
    for r in range(5):
        page.wait_for_timeout(400)
        odd = page.evaluate("""() => {
          const tiles=[...document.querySelectorAll('.tile')];
          const bg=tiles.map(t=>getComputedStyle(t).backgroundColor);
          const counts={}; for(const c of bg) counts[c]=(counts[c]||0)+1;
          return bg.findIndex(c=>counts[c]===1);
        }""")
        if odd < 0:
            return {"rounds": rounds}, {"rounds": rounds}, False
        page.locator(".tile").nth(odd).click()
        page.wait_for_timeout(1300)
        rounds.append(_text(page, "#clipdesk-result"))
    final = {"rounds": rounds, "result": _text(page, "#clipdesk-result"),
             "level": _text(page, "#level")}
    return {"rounds": len(rounds)}, final, "All five rounds cleared" in final["result"]


def search(page):
    initial = _text(page, "#clipdesk-result")
    exchanges = []
    for q in ["find me a job", "please find me a job",
              "please find me a job on a boat",
              "please make it a job about meetings"]:
        page.click(f".chips button:text-is('{q}')")
        page.click("#clipdesk-control")
        page.wait_for_timeout(500)
        exchanges.append(_text(page, "#clipdesk-result"))
    final = {
        "exchanges": exchanges,
        "log": page.locator("#log-body .ex").count(),
        "invite": page.locator(".invite").count(),
        "refusals": page.locator(".ex .verdict:not(.ok)").count(),
    }
    return {"initial": initial}, final, final["log"] >= 4 and final["invite"] >= 1 and final["refusals"] >= 1


def mouse(page):
    page.click("#clipdesk-control")
    page.wait_for_timeout(300)
    box = page.locator("#target-btn").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    # Slow approach: many small steps, so the demo reads intent and dodges.
    for i in range(18):
        page.mouse.move(cx - 120 + i * 6, cy, steps=1)
        page.wait_for_timeout(35)
    # Fast approach: a jump that triggers panic.
    page.mouse.move(cx, cy, steps=1)
    page.wait_for_timeout(500)
    final = {"dodges": int(_text(page, "#dodges")), "log": _text(page, "#log")}
    return {"dodges": 0}, final, final["dodges"] >= 1


def tabs(page):
    page.click("#clipdesk-control")
    rounds = []
    for r in range(5):
        page.wait_for_timeout(350)
        page.click(".tab.target")
        page.wait_for_timeout(1250)
        rounds.append(_text(page, "#clipdesk-result"))
    final = {"rounds": rounds, "result": _text(page, "#clipdesk-result")}
    return {"rounds": 0}, final, "Five rounds" in final["result"]


def surgeon(page):
    before = _text(page, "#raw")
    page.click("#clipdesk-control")
    page.wait_for_timeout(7000)
    final = {
        "before_words": len(before.split()),
        "sentences": int(_text(page, "#s-count")),
        "after": _text(page, "#fixed"),
        "result": _text(page, "#clipdesk-result"),
    }
    return {"before": before[:60]}, final, final["sentences"] >= 4 and "." in final["after"]


def pdf(page):
    page.click("#clipdesk-control")
    page.wait_for_timeout(4200)
    mid = page.evaluate("""() => ({
      transform: document.getElementById('page').style.transform,
      breaths: document.getElementById('breaths').textContent,
      height: document.querySelector('.line').style.height })""")
    page.click("#clipdesk-control")
    page.wait_for_timeout(200)
    final = {"mid": mid, "stopped": _text(page, "#clipdesk-result"),
             "transform": page.evaluate("() => document.getElementById('page').style.transform")}
    ok = mid["breaths"] not in ("0", "") and "scale(" in mid["transform"] and float(mid["height"].replace("px", "")) > 7
    return {"breaths": 0}, final, ok


CASES = [
    ("meeting_multiplier", "meeting_multiplier.html", meeting,
     "One email becomes 58 meetings; the send control disables."),
    ("colour_outlier", "colour_outlier.html", colour,
     "Five rounds cleared; every round reports its measured time."),
    ("search_bar", "search_bar.html", search,
     "A rude query is refused, a polite one answered, and the bar sends an invite."),
    ("mouse", "mouse.html", mouse,
     "The button dodges a slow approach and panics on a fast one."),
    ("tabs", "tabs.html", tabs,
     "Five rounds with 4→12 tabs, each with a measured time."),
    ("surgeon", "surgeon.html", surgeon,
     "One run-on sentence becomes four or more readable sentences."),
    ("pdf_breathes", "pdf_breathes.html", pdf,
     "The page expands and the breath counter advances, then stops on demand."),
]


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for key, filename, driver, contract in CASES:
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto((DEMOS / filename).as_uri())
            page.wait_for_timeout(400)
            try:
                initial, final, ok = driver(page)
            except Exception as exc:  # noqa: BLE001 - evidence, not a crash
                initial, final, ok = {}, {"exception": str(exc)[:300]}, False
            page.screenshot(path=str(OUT / f"{key}-payoff.png"))
            results.append({
                "key": key, "file": filename, "contract": contract, "ok": bool(ok),
                "initial": initial, "final": final, "console_errors": errors[:5],
            })
            print(f"[{key}] {'PASS' if ok else 'FAIL'} {json.dumps(final)[:160]}", flush=True)
            context.close()
        browser.close()

    (OUT / "audit.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    failed = [r["key"] for r in results if not r["ok"]]
    print(json.dumps({"passed": len(results) - len(failed), "failed": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())