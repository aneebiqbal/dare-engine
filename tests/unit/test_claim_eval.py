"""The claim evaluation dataset and validator metrics are part of the contract."""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_dataset_is_versioned_and_large_enough():
    data = json.loads((ROOT / "fixtures" / "claim_eval" / "dataset.json").read_text())
    assert data["version"] >= 1
    synthetic = [i for i in data["items"] if i["provenance"] == "synthetic"]
    real = [i for i in data["items"] if i["provenance"] != "synthetic"]
    assert len(synthetic) >= 100
    assert real, "real examples must be stored separately, never folded into accuracy"
    assert all(i["provenance"] == "real_pending_human_review" for i in real)


def test_validator_metrics_meet_thresholds():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evaluate_claim_validator.py")],
        capture_output=True, text=True, check=True,
    )
    metrics = json.loads(result.stdout)
    assert metrics["unsupported_recall"] >= 0.9
    assert metrics["false_acceptance"] <= 0.1
    assert metrics["unsupported_precision"] >= 0.8
    assert metrics["exact_accuracy"] >= 0.85
