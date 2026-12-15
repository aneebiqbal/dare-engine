#!/usr/bin/env python3
"""Mission 022: write the five creative packages and their recording packages.

Reads the real demonstrations (and their screenshots) and writes one concise,
honest package per selected concept: what the viewer sees, the payoff, the
originality analysis, the exact recording actions, optional short narration and
the editing treatment. Nothing here invents a result the demo did not show.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission022_creative_packages.py \
        --demos docs/mission-022/evidence/demos \
        --out docs/mission-022/creative-packages
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]

ROLE_LABEL = {
    "A": "Entertaining software invention",
    "B": "Surprising technology discovery",
    "C": "Visual challenge",
    "D": "Useful experiment",
    "E": "Satisfying transformation",
}


def control_label(html: str) -> str:
    match = re.search(r'<button[^>]*id="clipdesk-control"[^>]*>(.*?)</button>',
                      html, re.S | re.I)
    if not match:
        match = re.search(r"<button[^>]*>(.*?)</button>", html, re.S | re.I)
    if not match:
        return "the large control"
    return re.sub(r"<[^>]+>", "", match.group(1)).strip() or "the large control"


def sentences(text: str, limit: int = 3) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", str(text or "")) if p.strip()]
    return parts[:limit]


def write_package(role: str, record: dict, out: pathlib.Path, demos_dir: pathlib.Path,
                  narration: dict | None = None) -> None:
    concept = record["concept"]
    title = record["title"]
    key = record["key"]
    shots = record.get("screenshots") or {}
    html_path = demos_dir / f"{key}.html"
    control = control_label(html_path.read_text(encoding="utf-8")) if html_path.is_file() else "the large control"
    demo = record.get("validation") or {}
    lines = [
        f"# {role} · {title}",
        "",
        f"**Category:** {concept.get('category')} · "
        f"**Mechanism:** {concept.get('mechanism')}",
        "",
        "## What you will make",
        "",
        str(concept.get("premise") or ""),
        "",
        "## What the viewer actually sees",
        "",
        str(concept.get("viewer_sees") or ""),
        "",
        "## Why it is interesting",
        "",
        str(concept.get("why_interesting") or ""),
        "",
        "## The payoff",
        "",
        str(concept.get("payoff") or ""),
        "",
        "## What changes during the video",
        "",
        str(concept.get("change") or ""),
        "",
        "## Originality analysis",
        "",
        f"- Mechanism: {concept.get('mechanism')} — a different trick from the "
        "owner's existing shelf (slot machine, browser forgetting, router pension, "
        "VFX price comparison, 2011 forum plea, dance extraction, voice coding, "
        "text-only game, $0 AI film).",
        f"- The honest result is {concept.get('honest_result')}. No outcome is invented.",
        f"- Independent critic selection: {record.get('critic', {}).get('why', '')}",
        "",
        "## Working demonstration",
        "",
        f"- HTML: `docs/mission-022/evidence/demos/{key}.html` "
        f"({record.get('bytes')} bytes, {demo.get('attempts')} model attempt(s), "
        f"repaired={demo.get('repaired')})",
    ]
    for label, paths in shots.items():
        lines.append(f"- {label}: before `{paths['before']}`, after `{paths['after']}`")
    lines += [
        "",
        "## Visual direction",
        "",
        "Dark graphite canvas, one high-contrast accent, large readable type for a "
        "phone screen. The demonstration is the visual personality; no generic "
        "dashboard, no decorative cards.",
        "",
        "## Exact recording actions",
        "",
        f"1. Open the demonstration: `docs/mission-022/evidence/demos/{key}.html`.",
    ]
    lines.append(f"2. The large control is labelled **{control}**; keep it in frame.")
    for i, step in enumerate(concept.get("creator_does") or [], start=3):
        lines.append(f"{i}. {step}")
    lines += [
        "",
        "## Which moment matters",
        "",
        str(concept.get("payoff") or "The first visible change."),
        "",
        "## When to stop recording",
        "",
        "After the result has settled and the counter/status has changed at least once.",
        "",
        "## Optional words to say",
        "",
    ]
    say = (narration or {}).get(role) or {}
    if say:
        lines += [
            f"- Exact: {say.get('exact')}",
            f"- Simpler: {say.get('simpler')}",
            f"- Shortest: {say.get('shortest')}",
        ]
        points = say.get("talking_points") or []
        if isinstance(points, list):
            lines.append("- Talking points: " + "; ".join(str(p) for p in points))
        if say.get("urdu"):
            lines.append(f"- Urdu: {say['urdu']}")
        if say.get("mixed"):
            lines.append(f"- Mixed: {say['mixed']}")
    else:
        lines += [f"- Exact: {s}" for s in sentences(concept.get("why_interesting"), 1)]
        lines += [f"- Simpler: {s}" for s in sentences(concept.get("viewer_sees"), 1)]
        lines += [f"- Shortest: {s}" for s in sentences(concept.get("payoff"), 1)]
        lines.append("- Talking points: " + "; ".join(sentences(concept.get("change"), 2)))
    lines += [
        "- Record first, decide what to say afterwards; the screen carries the idea.",
        "",
        "## Editing treatment",
        "",
        "Open on the result, hold on the interaction, end on the payoff. Use the "
        "existing ten treatments; for this experience the Director should prefer a "
        "tight, curious treatment with one title placed away from the source content.",
        "",
        "## Estimated production effort",
        "",
        f"- Preparation: ~{concept.get('prep_minutes')} minutes.",
        f"- Face camera: {concept.get('face_camera')}.",
        f"- Narration: {concept.get('narration')}.",
        "- Editing: one take, one result, one payoff.",
        "",
        "## Completion conditions",
        "",
        "- The demonstration was opened and exercised in a real browser.",
        "- The visible result changed on screen.",
        "- The recording shows the result, not a promise of one.",
        "",
    ]
    (out / f"{key}.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demos", default="docs/mission-022/evidence/demos")
    ap.add_argument("--out", default="docs/mission-022/creative-packages")
    args = ap.parse_args()
    summary = json.loads((ROOT / args.demos / "summary.json").read_text(encoding="utf-8"))
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    narration_path = ROOT / "docs/mission-022/evidence/narration.json"
    narration = None
    if narration_path.is_file():
        raw_lines = json.loads(narration_path.read_text(encoding="utf-8"))
        summary_roles = {r["role"] for r in summary if "error" not in r}
        # narration.json is a list in role order A..E
        order = [r for r in ("A", "B", "C", "D", "E") if r in summary_roles]
        narration = {role: line for role, line in zip(order, raw_lines)
                     if isinstance(line, dict)}
    for record in summary:
        if "error" in record:
            continue
        write_package(record["role"], record, out, ROOT / args.demos, narration)
        print(f"wrote {record['key']}.md", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
