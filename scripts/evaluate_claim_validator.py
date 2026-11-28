"""Evaluate the deterministic claim validator against the versioned dataset.

    .venv/bin/python scripts/evaluate_claim_validator.py

Writes docs/claim-validation-evaluation.md and prints the headline metrics.
Synthetic pairs are scored; real pairs are pending human review and are
reported separately, never folded into accuracy.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys
import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, _src)
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import scripts  # noqa: E402

DATASET = ROOT / "fixtures" / "claim_eval" / "dataset.json"
OUT = ROOT / "docs" / "claim-validation-evaluation.md"


def evaluate() -> dict:
    data = json.loads(DATASET.read_text())
    items = data["items"]
    rows = []
    for item in items:
        records = item.get("evidence") or []
        claim = {"text": item["claim"], "source_ids": item.get("source_ids") or []}
        actual = scripts.validate_claims([claim], records)[0]["status"]
        rows.append({
            "id": item["id"], "category": item["category"],
            "provenance": item["provenance"],
            "expected": item["expected_status"], "actual": actual,
        })
    synthetic = [r for r in rows if r["provenance"] == "synthetic"]
    unsupported_expected = [r for r in synthetic if r["expected"] == "UNSUPPORTED"]
    supported_expected = [r for r in synthetic if r["expected"] in ("SUPPORTED", "PARTIALLY_SUPPORTED")]
    tp = sum(1 for r in unsupported_expected if r["actual"] == "UNSUPPORTED")
    fn = sum(1 for r in unsupported_expected if r["actual"] in ("SUPPORTED", "PARTIALLY_SUPPORTED"))
    fp = sum(1 for r in supported_expected if r["actual"] == "UNSUPPORTED")
    false_acceptance = sum(
        1 for r in unsupported_expected if r["actual"] in ("SUPPORTED", "PARTIALLY_SUPPORTED")
    ) / len(unsupported_expected) if unsupported_expected else 0.0
    recall = tp / len(unsupported_expected) if unsupported_expected else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    exact = sum(1 for r in synthetic if r["actual"] == r["expected"]) / len(synthetic) if synthetic else 0.0
    false_rejection = (
        fp / len(supported_expected) if supported_expected else 0.0
    )
    per_category = {}
    for category in sorted({r["category"] for r in synthetic}):
        subset = [r for r in synthetic if r["category"] == category]
        per_category[category] = {
            "n": len(subset),
            "exact": sum(1 for r in subset if r["actual"] == r["expected"]) / len(subset),
        }
    return {
        "version": data["version"],
        "synthetic_n": len(synthetic),
        "real_pending": len(rows) - len(synthetic),
        "unsupported_recall": round(recall, 3),
        "unsupported_precision": round(precision, 3),
        "false_acceptance": round(false_acceptance, 3),
        "false_rejection": round(false_rejection, 3),
        "exact_accuracy": round(exact, 3),
        "per_category": per_category,
        "rows": rows,
    }


def render(metrics: dict) -> str:
    lines = [
        "# Claim validation evaluation",
        "",
        f"Dataset version {metrics['version']}; generated {datetime.date.today().isoformat()}.",
        "Reproduce:",
        "",
        "```sh",
        ".venv/bin/python scripts/build_claim_eval_dataset.py",
        ".venv/bin/python scripts/evaluate_claim_validator.py",
        "```",
        "",
        f"Synthetic pairs: {metrics['synthetic_n']}. Real pairs pending human review: "
        f"{metrics['real_pending']} (excluded from accuracy).",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Unsupported recall | {metrics['unsupported_recall']} |",
        f"| Unsupported precision | {metrics['unsupported_precision']} |",
        f"| False acceptance (unsupported judged supported/partial) | {metrics['false_acceptance']} |",
        f"| False rejection (supported judged unsupported) | {metrics['false_rejection']} |",
        f"| Exact accuracy | {metrics['exact_accuracy']} |",
        "",
        "| Category | n | exact |",
        "| --- | --- | --- |",
    ]
    for category, stats in metrics["per_category"].items():
        lines.append(f"| {category} | {stats['n']} | {stats['exact']:.2f} |")
    lines += [
        "",
        "Labels are heuristics, not human judgments. Real pairs remain",
        "`real_pending_human_review`, are excluded from accuracy, and are never",
        "used to tune this report.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    metrics = evaluate()
    OUT.write_text(render(metrics))
    print(json.dumps({k: v for k, v in metrics.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
