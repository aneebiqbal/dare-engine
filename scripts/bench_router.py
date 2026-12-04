"""Benchmark the shortlisted models on the 30 representative Clipdesk tasks.

Reuses the safety guard and the measured-call helper from ``bench_models.py``:
the run refuses to start while a real inference job is queued, holds the worker's
heavy lock, and aborts the moment a real job appears.

    .venv/bin/python scripts/bench_router.py \
        --models qwen3.8:27b-mlx,qwen3.6:35b-mlx,muse-glimmer:30b-mlx,qwen3:4b \
        --out benchmarks/results/model_router_2026-12-05.jsonl

Each row records the task, capability, the model actually used, what the router
would have picked for that kind, time to first token, prompt tok/s, generation
tok/s, wall time, load time and JSON-schema validity.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import bench_models as bm  # noqa: E402
from app import model_router  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--models", required=True,
                    help="comma-separated Ollama tags to compare")
    ap.add_argument("--tasks",
                    default=str(ROOT / "benchmarks" / "datasets" / "model_router_tasks.json"))
    ap.add_argument("--limit", type=int, default=0, help="first N tasks only")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.loads(pathlib.Path(args.tasks).read_text())
    tasks = data["tasks"][:args.limit or None]
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    out = open(args.out, "a", encoding="utf-8")
    try:
        with bm.Guard() as guard:
            for model in models:
                guard.check()
                for task in tasks:
                    guard.check()
                    res = bm.call(guard, model, task["system"], task["prompt"],
                                  task["schema"], label=task["id"])
                    res.update(
                        task_id=task["id"], capability=task["capability"],
                        kind=task["kind"],
                        router_pick=model_router.select_for_kind(
                            task["kind"], profile="automatic"),
                        **bm.score_json(res["text"], task["schema"]),
                    )
                    bm._emit(out, res)
                    print(f"{model:24} {task['id']:12} "
                          f"ttft={res['first_token_s']}s "
                          f"tok/s={res['tokens_per_s']} "
                          f"valid={res.get('schema_valid')}", flush=True)
    finally:
        out.close()


if __name__ == "__main__":
    main()
