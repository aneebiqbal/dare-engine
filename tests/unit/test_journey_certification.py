"""Hermetic tests for the Phase 9 journey certification harness."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "shared"))

from journey_certification import (  # noqa: E402
    JOURNEY_LETTERS,
    JOURNEYS,
    LiveContext,
    dry_run_report,
    evaluate_criteria,
    missing_prerequisites,
    validate_definitions,
)

SCRIPT = ROOT / "scripts" / "certify_journeys.py"
SCHEMA = ROOT / "benchmarks" / "certification" / "report.schema.json"


def test_journey_registry_covers_a_through_j():
    assert validate_definitions() == []
    assert set(JOURNEYS.keys()) == set(JOURNEY_LETTERS)
    for letter in JOURNEY_LETTERS:
        defn = JOURNEYS[letter]
        assert defn.steps, letter
        assert defn.criteria, letter


def test_journey_j_skips_without_e2e_flag():
    miss = missing_prerequisites(
        JOURNEYS["J"], LiveContext(api_url="http://127.0.0.1:1", allow_long=True)
    )
    assert miss and "--e2e" in miss


def test_dry_run_report_is_never_certified():
    report = dry_run_report()
    assert report["mode"] == "dry_run"
    assert report["certified"] is False
    assert report["summary"]["total"] == 10
    assert report["summary"]["dry_run_only"] == 10
    for journey in report["journeys"]:
        assert journey["status"] == "dry_run_only"
        assert journey["certified"] is False
        assert journey.get("evidence_kind") == "unit"
        assert all(cr["passed"] for cr in journey["criteria_results"])


def test_f_journey_honest_empty_criterion_live():
    defn = JOURNEYS["F"]
    bad = {"ideas_count": 0, "outcome": "COMPLETE", "evidence_count": 0}
    results, ok = evaluate_criteria(defn, "live", bad)
    honest = next(r for r in results if r["id"] == "f_honest")
    assert honest["passed"] is False
    assert ok is False
    good = {"ideas_count": 0, "outcome": "NO_QUALIFIED_OPPORTUNITY", "evidence_count": 0}
    results, ok = evaluate_criteria(defn, "live", good)
    assert next(r for r in results if r["id"] == "f_honest")["passed"] is True
    assert ok is True


def test_certify_journeys_cli_dry_run_no_network(tmp_path):
    out = tmp_path / "dry.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--dry-run", "--out", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(out.read_text())
    assert payload["certified"] is False
    assert payload["mode"] == "dry_run"
    assert "certified=false" in proc.stdout.lower() or "certified=false" in proc.stdout


def test_report_matches_documented_schema_shape():
    report = dry_run_report(("A", "G"))
    assert SCHEMA.exists()
    # Lightweight structural check without jsonschema dependency in unit tests.
    for key in ("schema_version", "mode", "certified", "generated_at", "summary", "journeys"):
        assert key in report
    assert report["schema_version"] == 1
    for journey in report["journeys"]:
        for key in ("id", "title", "status", "certified", "criteria_results"):
            assert key in journey