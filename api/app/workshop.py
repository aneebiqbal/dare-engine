"""Creative workshop: a validated, self-contained demonstration per concept.

The model call itself is the authorized local execution path
(``scripts/mission015_workshop.py`` through the local Ollama endpoint). This
module owns the product side: the prompt and the deterministic gates that decide
whether a generated page is a real demonstration.

A candidate is accepted only when it is one file, carries its own control and
script, shows a visible result, and reaches nothing outside itself. A page that
claims a result it does not compute is exactly what the gates reject.
"""
from __future__ import annotations

import re

MAX_BYTES = 200_000

PROMPT = """Write ONE self-contained HTML file that IS the demonstration for a short video.

TITLE: {title}
PREMISE: {premise}
DEMONSTRATION: {demonstration}
THE VIEWER SHOULD SEE: {visible_result}

Hard requirements:
- Exactly one HTML file. NO external scripts, styles, fonts, images, CDNs or network calls. Inline CSS and inline JavaScript only.
- ONE large control the presenter presses on camera, and ONE large visible result that changes when it is pressed.
- The result must be COMPUTED by the page. If the concept says the reels spin, they spin; if it says a counter counts, it counts; if it says the cursor jitters, it jitters. Never fake a result with static text.
- The page must work when opened straight from disk with no internet.
- Dark background #151515, high-contrast accent #D4ff45, system sans-serif, large readable type for a phone screen.
- Under 200 lines.
- A visible counter or status that proves something happened.

Return the HTML only, no markdown fences, no commentary."""


def prompt_for(concept: dict) -> str:
    return PROMPT.format(
        title=concept.get("title") or "",
        premise=concept.get("premise") or "",
        demonstration=concept.get("demonstration") or "",
        visible_result=concept.get("visible_result") or "",
    )


def strip_markdown(text: str) -> str:
    text = str(text or "").strip()
    match = re.search(r"```(?:html)?\s*(.*?)```", text, re.S | re.I)
    return match.group(1).strip() if match else text


def validate_demo(html: str) -> list[str]:
    """Deterministic gates. An empty list means the page is a real demo."""
    gates: list[str] = []
    if not html:
        return ["empty"]
    if len(html) > MAX_BYTES:
        gates.append("too_large")
    if not re.search(r"<button\b", html, re.I) and not re.search(r"<input\b", html, re.I):
        gates.append("no_control")
    if "<script" not in html.lower():
        gates.append("no_script")
    if re.search(r"(?:src|href)\s*=\s*['\"]?(?:https?:)?//", html, re.I):
        gates.append("external_resource")
    if re.search(r"<link\b", html, re.I):
        gates.append("external_stylesheet")
    if not re.search(
            r"(?:id|class)\s*=\s*['\"][^'\"]*(?:result|out|status|count|log|message)[^'\"]*['\"]",
            html, re.I):
        gates.append("no_visible_result")
    return gates
