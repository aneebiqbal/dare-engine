"""Opportunity-quality evaluation: automated metrics + a blind review queue.

Usage:
    python scripts/evaluate_opportunities.py --run <run_id> [--run <run_id>] \
        --out benchmarks/opportunity_eval/latest.json

The automated half measures structure (specificity, generic frequency,
duplicates, demand evidence, coverage). It does not decide human preference;
the review queue exists so a person can judge blind, without the model's name
or score influencing them.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative, db  # noqa: E402


def fetch_run(run_id: str) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id, r.topic_id, r.channel_id, r.status, r.counters, "
                "r.ai_fallback, t.name FROM research_runs r "
                "LEFT JOIN topics t ON t.id = r.topic_id WHERE r.id = %s",
                (run_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise SystemExit(f"run not found: {run_id}")
            cur.execute(
                "SELECT id, title, angle, promise, hook, sources, editorial, "
                "qualification, opportunity_type, demand_signal_ids, angles, concept "
                "FROM video_ideas WHERE run_id = %s ORDER BY created_at",
                (run_id,),
            )
            ideas = [
                {
                    "id": str(r[0]), "title": r[1], "angle": r[2], "promise": r[3],
                    "hook": r[4], "sources": r[5] or [], "editorial": r[6] or {},
                    "qualification": r[7] or {}, "opportunity_type": r[8],
                    "demand_signal_ids": r[9] or [], "angles": r[10] or [],
                    "concept": r[11] or {},
                }
                for r in cur.fetchall()
            ]
    return {
        "run_id": str(row[0]), "topic_id": str(row[1]) if row[1] else None,
        "channel_id": str(row[2]) if row[2] else None, "status": row[3],
        "counters": row[4] or {}, "ai_fallback": bool(row[5]), "topic": row[6],
        "ideas": ideas,
    }


def evaluate(run: dict) -> dict:
    ideas = run["ideas"]
    titles = [i["title"] for i in ideas]
    duplicates = 0
    seen = set()
    for title in titles:
        key = " ".join(title.lower().split())
        if key in seen:
            duplicates += 1
        seen.add(key)
    # Generic frequency uses the same labelled heuristic the pipeline gates on,
    # so the metric cannot be improved by redefining the detector.
    generic = [
        i["title"] for i in ideas
        if creative.GENERIC_TITLE.search(i["title"])
        and creative.title_specificity(i["title"]) < 3
    ]
    specific = [
        i["title"] for i in ideas if creative.title_specificity(i["title"]) >= 3
    ]
    concept_complete = [i for i in ideas if creative.concept_score(i) >= 3]
    with_demand = [i for i in ideas if i.get("demand_signal_ids")]
    coverages = [
        (i.get("editorial") or {}).get("coverage") for i in ideas
        if (i.get("editorial") or {}).get("coverage") is not None
    ]
    scores = [
        (i.get("editorial") or {}).get("score") for i in ideas
        if (i.get("editorial") or {}).get("score") is not None
    ]
    return {
        "run_id": run["run_id"],
        "topic": run["topic"],
        "status": run["status"],
        "ai_fallback": run["ai_fallback"],
        "counters": run["counters"],
        "ideas": len(ideas),
        "generic_titles": generic,
        "generic_frequency": round(len(generic) / len(ideas), 3) if ideas else 0.0,
        "specific_titles": len(specific),
        "concept_complete": len(concept_complete),
        "concept_frequency": round(len(concept_complete) / len(ideas), 3) if ideas else 0.0,
        "duplicates": duplicates,
        "with_demand_evidence": len(with_demand),
        "mean_coverage": round(sum(coverages) / len(coverages), 3) if coverages else 0.0,
        "mean_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "verdicts": {
            v: sum(1 for i in ideas if (i.get("editorial") or {}).get("verdict") == v)
            for v in { (i.get("editorial") or {}).get("verdict") for i in ideas }
        },
    }


def review_queue(run: dict) -> list[dict]:
    """Blind rows: no model name, no score, no run id. A person judges these."""
    return [
        {
            "title": i["title"],
            "angle": i["angle"],
            "promise": i["promise"],
            "hook": i["hook"],
            "opportunity_type": i["opportunity_type"],
            "sources": i["sources"][:4],
            "angles": [a.get("angle") for a in i.get("angles") or []],
            "concept": i.get("concept") or {},
        }
        for i in run["ideas"]
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="append", required=True)
    parser.add_argument("--out", default="benchmarks/opportunity_eval/latest.json")
    args = parser.parse_args()
    report = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "runs": [],
        "review_queue": [],
    }
    for run_id in args.run:
        run = fetch_run(run_id)
        report["runs"].append(evaluate(run))
        report["review_queue"].append({"run_id": run_id, "items": review_queue(run)})
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report["runs"], indent=2, ensure_ascii=False))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
