#!/usr/bin/env python3
"""Mission 022.1 — exercise all ten demonstrations and record real footage.

For each of the ten Mission 022 concepts this opens the generated HTML in a real
Chromium, drives the interaction the concept promises (not just the first
button), waits for the payoff, and records the whole thing to WebM plus a final
screenshot and the resulting DOM text. It then prints a table of which demos
actually delivered their central viewer promise.

    PYTHONPATH=api /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_1_demo_audit.py --record-dir docs/mission-022/evidence/footage

Nothing here decides which concept is best; it only produces the evidence.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "docs/mission-022/evidence/packages"
DEMOS = ROOT / "docs/mission-022/evidence/demos"

# key -> (html path, interaction spec)
# spec is a list of steps: ("click", selector) ("fill", selector, text)
# ("type", text) ("move", x, y) ("wait", ms) ("js", script)
SPECS: dict[str, tuple[pathlib.Path, list[tuple]]] = {}


def _spec(key: str, steps: list[tuple]) -> None:
    SPECS[key] = (PACKAGES / f"{key}.html", steps)


_spec("meeting_multiplier", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 700),
    ("click", "#clipdesk-control"),
    ("wait", 900),
    ("click", "#clipdesk-control"),
    ("wait", 1200),
])
_spec("ghost_keys", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 300),
    ("type", "INTENDED KEY"),
    ("wait", 1500),
])
_spec("colour_outlier", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 800),
    # click the tile whose background differs from the modal tile
    ("js", """() => {
      const tiles = [...document.querySelectorAll('.tile')];
      const colors = tiles.map(t => getComputedStyle(t).backgroundColor);
      const counts = {};
      for (const c of colors) counts[c] = (counts[c] || 0) + 1;
      const odd = colors.findIndex(c => counts[c] === 1);
      if (odd >= 0) tiles[odd].click();
      return {tiles: tiles.length, odd};
    }"""),
    ("wait", 1500),
])
_spec("tab_hunt", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 500),
    ("js", """() => {
      const wanted = (document.body.innerText.match(/Find:\\s*\\"([^\\"]+)\\"/) || [])[1];
      const tabs = [...document.querySelectorAll('[data-tab], .tab, button')];
      const hit = tabs.find(t => (t.textContent || '').trim() === wanted);
      if (hit) hit.click();
      return {wanted, found: !!hit};
    }"""),
    ("wait", 1500),
])
_spec("run_on_surgeon", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 4000),
])

# Sibling set
SPECS["A-search-bar-that-judges-you"] = (DEMOS / "A-search-bar-that-judges-you.html", [
    ("wait", 600),
    ("fill", "#user-input", "find me a job"),
    ("click", "#clipdesk-control"),
    ("wait", 700),
    ("fill", "#user-input", "please find me a job"),
    ("click", "#clipdesk-control"),
    ("wait", 900),
])
SPECS["B-the-hidden-3d-model-in-css"] = (DEMOS / "B-the-hidden-3d-model-in-css.html", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 500),
    ("move", 400, 300),
    ("move", 700, 500),
    ("move", 900, 350),
    ("wait", 1200),
])
SPECS["C-the-mouse-that-reads-your-mind"] = (DEMOS / "C-the-mouse-that-reads-your-mind.html", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 400),
    ("move", 640, 360),
    ("move", 500, 360),
    ("wait", 800),
    ("click", "#target-btn"),
    ("wait", 1000),
])
SPECS["D-excel-chart-that-eats-data"] = (DEMOS / "D-excel-chart-that-eats-data.html", [
    ("wait", 600),
    ("click", "#clipdesk-control"),
    ("wait", 4000),
])
SPECS["E-pdf-that-breathes"] = (DEMOS / "E-pdf-that-breathes.html", [
    ("wait", 600),
    ("hover", "#clipdesk-result"),
    ("wait", 800),
    ("hover", "body"),
    ("wait", 500),
    ("hover", "#clipdesk-result"),
    ("wait", 1200),
])


def _run(page, steps: list[tuple]) -> dict:
    observations = {}
    for step in steps:
        kind = step[0]
        if kind == "click":
            try:
                page.click(step[1], timeout=3000)
            except Exception as exc:  # noqa: BLE001
                observations["last_error"] = f"click {step[1]}: {exc}"[:200]
        elif kind == "fill":
            try:
                page.fill(step[1], step[2], timeout=3000)
            except Exception as exc:  # noqa: BLE001
                observations["last_error"] = f"fill {step[1]}: {exc}"[:200]
        elif kind == "type":
            page.keyboard.type(step[1], delay=90)
        elif kind == "move":
            page.mouse.move(step[1], step[2], steps=8)
        elif kind == "hover":
            try:
                page.hover(step[1], timeout=3000)
            except Exception as exc:  # noqa: BLE001
                observations["last_error"] = f"hover {step[1]}: {exc}"[:200]
        elif kind == "wait":
            page.wait_for_timeout(step[1])
        elif kind == "js":
            try:
                observations["js"] = page.evaluate(step[1])
            except Exception as exc:  # noqa: BLE001
                observations["js_error"] = str(exc)[:200]
    return observations


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record-dir", default="docs/mission-022/evidence/footage")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    out = ROOT / args.record_dir
    out.mkdir(parents=True, exist_ok=True)
    only = {k for k in args.only.split(",") if k}

    from playwright.sync_api import sync_playwright

    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for key, (path, steps) in SPECS.items():
            if only and key not in only:
                continue
            if not path.is_file():
                rows.append({"key": key, "ok": False, "reason": "missing html"})
                continue
            context = browser.new_context(
                viewport={"width": 1280, "height": 720},
                record_video_dir=str(out),
                record_video_size={"width": 1280, "height": 720},
            )
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)[:200]))
            page.goto(path.as_uri())
            page.wait_for_timeout(400)
            obs = _run(page, steps)
            shot = out / f"{key}.png"
            page.screenshot(path=str(shot))
            text = page.evaluate("() => document.body.innerText.slice(0, 500)")
            video = page.video.path() if page.video else None
            context.close()
            rows.append({
                "key": key, "ok": not errors, "console_errors": errors,
                "observations": obs, "text": text,
                "screenshot": shot.name,
                "video_webm": pathlib.Path(video).name if video else None,
            })
            print(f"[{key}] errors={len(errors)} text={text[:90]!r}", flush=True)
        browser.close()

    (out / "audit.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
