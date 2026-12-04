"""Summarise a benchmark JSONL into a markdown table.

    .venv/bin/python scripts/summarize_bench.py benchmarks/results/model_router_2026-12-05.jsonl
"""
from __future__ import annotations

import argparse
import json
import pathlib
import statistics


def _mean(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return round(statistics.mean(values), 2) if values else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--per-capability", action="store_true")
    args = ap.parse_args()
    rows = [json.loads(line) for line in
            pathlib.Path(args.results).read_text().splitlines() if line.strip()]
    models = sorted({r["model"] for r in rows})
    print("| Model | Tasks | Valid JSON | TTFT s (mean) | Gen tok/s (mean) | Wall s (mean) |")
    print("| --- | --- | --- | --- | --- | --- |")
    for model in models:
        group = [r for r in rows if r["model"] == model]
        valid = sum(1 for r in group if r.get("schema_valid"))
        print(f"| `{model}` | {len(group)} | {valid}/{len(group)} | "
              f"{_mean([r.get('first_token_s') for r in group])} | "
              f"{_mean([r.get('tokens_per_s') for r in group])} | "
              f"{_mean([r.get('wall_s') for r in group])} |")
    if args.per_capability:
        print("\n| Capability | Model | Tasks | Valid | Gen tok/s |")
        print("| --- | --- | --- | --- | --- |")
        for cap in sorted({r.get("capability") for r in rows}):
            for model in models:
                group = [r for r in rows
                         if r["model"] == model and r.get("capability") == cap]
                if not group:
                    continue
                valid = sum(1 for r in group if r.get("schema_valid"))
                print(f"| {cap} | `{model}` | {len(group)} | {valid}/{len(group)} | "
                      f"{_mean([r.get('tokens_per_s') for r in group])} |")


if __name__ == "__main__":
    main()
