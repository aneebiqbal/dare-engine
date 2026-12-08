#!/usr/bin/env python3
"""Render a journey's stored idea into a creator-facing Markdown deliverable.

    .venv/bin/python scripts/mission003_export_deliverable.py \
        --journey docs/mission-003/breakthrough-pulse
"""
from __future__ import annotations

import argparse
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def line(text, indent=0) -> str:
    return " " * indent + str(text or "").replace("\n", "\n" + " " * indent)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--journey", required=True)
    args = ap.parse_args()
    d = ROOT / args.journey
    detail = json.loads((d / "idea-detail.json").read_text())
    journey = json.loads((d / "journey.json").read_text())
    script = detail.get("script") or {}
    narrative = script.get("narrative") or []
    claims = detail.get("claims") or []
    delivery = detail.get("delivery") or {}

    out = [f"# {detail.get('title')}", ""]
    meta = {
        "Score": (detail.get("editorial") or {}).get("score"),
        "Verdict": (detail.get("editorial") or {}).get("verdict"),
        "Narration state": delivery.get("narration"),
        "Package state": delivery.get("package"),
        "Recordable": delivery.get("recordable"),
        "Readiness": detail.get("readiness"),
        "Words": script.get("word_count"),
        "Beats": len(narrative),
        "Experiment status": script.get("experiment_status"),
        "Estimated minutes": script.get("estimated_minutes"),
        "Production effort": script.get("production_effort"),
        "Run": journey.get("run_id"),
        "Run status": journey.get("status"),
    }
    out += ["| Field | Value |", "| --- | --- |"]
    out += [f"| {k} | {v} |" for k, v in meta.items()]
    out += ["", f"**Angle:** {detail.get('angle')}", "",
            f"**Audience:** {detail.get('audience')}", "",
            f"**Why now:** {detail.get('why_now')}", "",
            f"**Hook:** {script.get('hook') or detail.get('hook')}", "",
            f"**Intended payoff (verified on camera, not claimed here):** "
            f"{script.get('payoff') or detail.get('promise')}", ""]

    out += ["## Script", ""]
    for i, beat in enumerate(narrative, 1):
        out.append(f"### Scene {i} — {beat.get('beat')}")
        out.append("")
        out.append(f"- **Purpose:** {beat.get('purpose')}")
        out.append(f"- **Say:** {beat.get('narration')}")
        out.append(f"- **Show:** {beat.get('show')}")
        out.append(f"- **Action:** {beat.get('action')}")
        out.append(f"- **Camera:** {beat.get('camera')}")
        out.append(f"- **B-roll:** {beat.get('broll')}")
        out.append(f"- **Editing:** {beat.get('editing')}")
        out.append(f"- **Sound:** {beat.get('sound')}")
        out.append(f"- **Transition:** {beat.get('transition')}")
        out.append("")

    out += ["## Production package", ""]
    for key, label in (
        ("thumbnail_concept", "Thumbnail direction"),
        ("alternative_titles", "Alternative titles"),
        ("publishing_description", "Description"),
        ("shot_list", "Shot list"),
        ("broll_requirements", "B-roll requirements"),
        ("recording_prep", "Recording preparation"),
        ("shorts", "Shorts"),
    ):
        value = script.get(key)
        if value in (None, [], ""):
            continue
        out.append(f"### {label}")
        out.append("")
        if isinstance(value, list):
            for item in value:
                out.append(f"- {item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)}")
        else:
            out.append(str(value))
        out.append("")

    out += ["## Claims", ""]
    if claims:
        for c in claims:
            out.append(f"- [{c.get('status')}] {c.get('text')} "
                       f"(sources: {', '.join(str(s) for s in (c.get('sources') or []))})")
    else:
        out.append("No sourced claims were recorded for this concept.")
    out.append("")
    out += ["## Evidence", "",
            f"- Run evidence items: {journey.get('counters', {}).get('evidence')}",
            f"- Providers: {list((journey.get('counters', {}).get('providers') or {}).keys())}",
            f"- Observed demand signals: {journey.get('counters', {}).get('demand_observed')}",
            f"- Indirect demand signals: {journey.get('counters', {}).get('demand_indirect')}",
            ""]
    (d / "deliverable.md").write_text("\n".join(out))
    print(f"wrote {d / 'deliverable.md'} ({len(out)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
