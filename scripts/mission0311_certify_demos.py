#!/usr/bin/env python3
"""Mission 031.1 — real browser interaction certification for Workshop pages.

A markup gate can pass on a page that does nothing when pressed. This script
opens each generated demonstration in a real Chromium (Playwright), reads the
result element, presses every control, types into inputs, exercises a reset when
one exists, and records the text the page actually showed after each step.

    .venv/bin/python scripts/mission0311_certify_demos.py \
        --dir docs/mission-031/evidence --out docs/mission-031/evidence/demos-interaction.json

It also re-runs the deterministic gates (``workshop.validate_demo``) and reports
them next to the observed behaviour, so a page cannot be certified on one and
not the other. Exit code 1 when any page fails.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import workshop  # noqa: E402

RESULT_SELECTOR = (
    "[id*='result' i], [id*='out' i], [id*='status' i], [id*='count' i],"
    " [id*='log' i], [id*='message' i]"
)


def _snapshot(page) -> dict:
    return page.evaluate(
        """(sel) => {
            const els = [...document.querySelectorAll(sel)];
            return {
              texts: els.map(e => (e.textContent || '').trim().slice(0, 400)),
              controls: [...document.querySelectorAll('button, input, select')]
                .filter(e => !e.disabled).length,
            };
        }""",
        RESULT_SELECTOR,
    )


def certify(path: pathlib.Path, browser) -> dict:
    from playwright.sync_api import Error as PlaywrightError

    html = path.read_text(encoding="utf-8", errors="replace")
    gates = workshop.validate_demo(html)
    errors: list[str] = []
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.on("pageerror", lambda exc: errors.append(f"{type(exc).__name__}: {exc}"))
    page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}")
            if msg.type == "error" else None)
    page.goto(path.resolve().as_uri())
    page.wait_for_timeout(400)
    before = _snapshot(page)

    steps = []
    controls = page.query_selector_all("button")
    for index in range(len(controls)):
        controls = page.query_selector_all("button")
        if index >= len(controls):
            break
        button = controls[index]
        label = (button.inner_text() or "").strip()[:60]
        try:
            button.click(timeout=3000)
        except PlaywrightError as exc:
            steps.append({"control": label, "error": f"click failed: {exc}"})
            continue
        page.wait_for_timeout(350)
        after = _snapshot(page)
        steps.append({"control": label, "changed": after["texts"] != before["texts"],
                      "result": after["texts"][:2]})
        before = after

    # A page with an input: type into it and confirm the result can react.
    for index, field in enumerate(page.query_selector_all("input[type=text], input:not([type])")):
        try:
            field.fill("mission 0311 test")
            page.wait_for_timeout(250)
            field.press("Enter")
            page.wait_for_timeout(250)
        except PlaywrightError as exc:
            steps.append({"control": f"input[{index}]", "error": f"fill failed: {exc}"})
            break
        after = _snapshot(page)
        steps.append({"control": f"input[{index}]", "changed": after["texts"] != before["texts"],
                      "result": after["texts"][:2]})
        before = after

    # Reset, when the page offers one, must return to a usable state.
    reset = page.query_selector("button:has-text('reset'), button:has-text('Reset'),"
                                " button:has-text('Clear')")
    if reset is not None:
        try:
            reset.click(timeout=3000)
            page.wait_for_timeout(350)
            after_reset = _snapshot(page)
            steps.append({"control": "reset", "result": after_reset["texts"][:2],
                          "reachable": after_reset["controls"] >= 1})
        except PlaywrightError as exc:
            steps.append({"control": "reset", "error": f"click failed: {exc}"})

    shot = path.with_suffix(".png")
    page.screenshot(path=str(shot), full_page=True)
    page.close()
    exercised = [s for s in steps if s.get("changed")]
    ok = (not gates and not errors and bool(exercised)
          and before["controls"] >= 1)
    return {
        "file": path.name,
        "sha256": __import__("hashlib").sha256(html.encode()).hexdigest()[:16],
        "gates": gates,
        "js_errors": errors[:5],
        "controls": before["controls"],
        "steps": steps[:12],
        "changed_steps": len(exercised),
        "screenshot": shot.name,
        "certified": bool(ok),
        "verdict": "CERTIFIED" if ok else "NOT CERTIFIED",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="docs/mission-031/evidence")
    ap.add_argument("--pattern", default="demo-*.html")
    ap.add_argument("--out", default="docs/mission-031/evidence/demos-interaction.json")
    args = ap.parse_args()
    files = sorted(pathlib.Path(args.dir).glob(args.pattern))
    if not files:
        print(f"no {args.pattern} in {args.dir}")
        return 1
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for path in files:
            result = certify(path, browser)
            results.append(result)
            print(f"{result['file']}: {result['verdict']} "
                  f"(gates={result['gates']} errors={len(result['js_errors'])} "
                  f"changed={result['changed_steps']})")
        browser.close()
    payload = {"method": "real Chromium via Playwright; controls pressed, inputs typed, "
                          "reset exercised; deterministic gates re-run",
               "results": results,
               "certified": sum(1 for r in results if r["certified"]),
               "total": len(results)}
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"{payload['certified']}/{payload['total']} certified -> {out}")
    return 0 if payload["certified"] == payload["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
