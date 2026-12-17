"""Report the real-world claim collections, separate from the synthetic score.

    .venv/bin/python scripts/evaluate_real_world_claims.py [--write]

Two real-world sources, never folded into one number:

* ``real_labelled_v1.json`` — 129 real sentences from stored scripts, each
  labelled by hand with a reason. This is the only real-world set with
  human-certified labels, so it is the only one that yields accuracy.
* ``real_world_v1.json`` — the held-out collection built from sources fetched
  for this mission. Every label is ``pending_human_review``; the script reports
  coverage and the deterministic triage status, and never an accuracy.

Synthetic accuracy (``dataset.json``) is reported by
``scripts/evaluate_claim_validator.py`` and is a mechanics check, not
real-world evidence.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys
from collections import Counter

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

from app import claims  # noqa: E402

LABELLED = ROOT / "fixtures" / "claim_eval" / "real_labelled_v1.json"
HELDOUT = ROOT / "fixtures" / "claim_eval" / "real_world_v1.json"
BLOCKING = ("UNSUPPORTED", "DISPUTED")


def labelled_metrics() -> dict:
    data = json.loads(LABELLED.read_text())
    tp = fp = fn = tn = exact = 0
    for item in data["items"]:
        label = item["label"]["status"]
        row = claims.review_sentence(
            item["sentence"], item.get("evidence") or [],
            cited_ids=item["before"].get("source_ids") or [],
            topic_name=item.get("topic") or "",
            outcome_supported=item.get("experiment_status") in claims._OUTCOME_OK,
        )
        actual = row["status"] if row else "NOT_A_CLAIM"
        flagged, should = actual in BLOCKING, label in BLOCKING
        tp += flagged and should
        fp += flagged and not should
        fn += should and not flagged
        tn += not flagged and not should
        exact += actual == label
    n = len(data["items"])
    return {
        "n": n,
        "exact": round(exact / n, 3) if n else 0.0,
        "false_positives": fp,
        "false_negatives": fn,
        "fp_rate": round(fp / n, 3) if n else 0.0,
        "fn_rate": round(fn / n, 3) if n else 0.0,
        "provenance": data["provenance"],
    }


def heldout_coverage() -> dict:
    data = json.loads(HELDOUT.read_text())
    statuses: Counter = Counter()
    rows = []
    for item in data["items"]:
        row = claims.review_sentence(
            item["claim"], item.get("evidence") or [],
            cited_ids=item["source_ids"] or [],
            topic_name="", outcome_supported=False,
        )
        status = row["status"] if row else "NOT_A_CLAIM"
        statuses[status] += 1
        rows.append({"id": item["id"], "category": item["category"],
                     "slice": item["slice"], "heuristic_status": status,
                     "label": item["label"]})
    return {
        "n": len(rows),
        "slices": dict(Counter(r["slice"] for r in rows)),
        "categories": dict(Counter(r["category"] for r in rows)),
        "heuristic_status_counts": dict(statuses),
        "accuracy": "not reported: every label is pending human review",
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true",
                        help="write the JSON report next to the held-out fixture")
    args = parser.parse_args()
    report = {
        "synthetic": "see scripts/evaluate_claim_validator.py (mechanics, not real-world)",
        "real_labelled": labelled_metrics(),
        "real_world_heldout": heldout_coverage(),
    }
    print(json.dumps({k: v for k, v in report.items() if k != "real_world_heldout"},
                     indent=2, ensure_ascii=False))
    print("held-out heuristic status counts:",
          report["real_world_heldout"]["heuristic_status_counts"])
    if args.write:
        out = HELDOUT.with_name("real_world_v1_report.json")
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
        print("wrote", out)


if __name__ == "__main__":
    main()
