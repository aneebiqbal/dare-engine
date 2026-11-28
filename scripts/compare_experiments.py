"""Compare two benchmark_generation result files.

    .venv/bin/python scripts/compare_experiments.py results/base.json results/opt.json

Prints comparable metrics only: latency on identical inputs (same task, variant,
dataset version and input fingerprint) and quality rates. It refuses to compare
different workloads rather than producing a flattering number.
"""
from __future__ import annotations

import json
import pathlib
import sys

METRICS = (
    ("median_wall_seconds", "latency"),
    ("min_wall_seconds", "best-case latency"),
    ("max_wall_seconds", "tail latency"),
    ("median_output_tokens", "output tokens"),
    ("json_valid_rate", "JSON valid rate"),
    ("schema_valid_rate", "schema valid rate"),
    ("assembled_complete_rate", "assembly completeness"),
)


def load(path: str) -> dict:
    return json.loads(pathlib.Path(path).read_text())


def comparable(a: dict, b: dict, allow_variant: bool = False) -> bool:
    if a["dataset_version"] != b["dataset_version"]:
        return False
    if a["configuration"]["task"] != b["configuration"]["task"]:
        return False
    if a["configuration"]["variant"] == b["configuration"]["variant"]:
        return a["input_fingerprint"] == b["input_fingerprint"]
    return allow_variant


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--allow-variant":
        path_a, path_b, allow = sys.argv[2], sys.argv[3], True
    elif len(sys.argv) == 3:
        path_a, path_b, allow = sys.argv[1], sys.argv[2], False
    else:
        print(__doc__)
        return 2
    base, cand = load(path_a), load(path_b)
    if not comparable(base, cand, allow):
        print("REFUSED: workloads differ (task/variant/dataset/input fingerprint).")
        return 1
    if not allow and base["configuration"]["variant"] != cand["configuration"]["variant"]:
        print("REFUSED: variants differ; pass --allow-variant only for a documented "
              "prompt-compression comparison.")
        return 1
    bs, cs = base["summary"], cand["summary"]
    n_base = len(base["runs"])
    n_cand = len(cand["runs"])
    print(f"task={base['configuration']['task']} variant={base['configuration']['variant']} "
          f"dataset=v{base['dataset_version']} fingerprint={base['input_fingerprint']}")
    print(f"models: {base['model']} -> {cand['model']}; samples: {n_base} vs {n_cand}")
    print()
    print(f"{'metric':28} {'baseline':>12} {'candidate':>12} {'delta':>12} {'relative':>10}")
    for key, label in METRICS:
        b, c = bs.get(key), cs.get(key)
        if b is None and c is None:
            continue
        if b is None or c is None:
            print(f"{label:28} {str(b):>12} {str(c):>12} {'n/a':>12} {'n/a':>10}")
            continue
        delta = c - b
        relative = (delta / b) if b else 0.0
        print(f"{label:28} {b:>12} {c:>12} {delta:>+12.3f} {relative:>+9.1%}")
    peak_b = bs.get("peak_resident_bytes")
    peak_c = cs.get("peak_resident_bytes")
    if peak_b or peak_c:
        print(f"{'peak resident bytes':28} {peak_b or 0:>12} {peak_c or 0:>12}")
    quality_drop = (
        cs.get("json_valid_rate", 1) < bs.get("json_valid_rate", 1)
        or cs.get("schema_valid_rate", 1) < bs.get("schema_valid_rate", 1)
    )
    print()
    print("quality regression:", "YES" if quality_drop else "no")
    print("decision: fill `decision` in the result files after human review; "
          "this script does not accept an experiment by itself.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
