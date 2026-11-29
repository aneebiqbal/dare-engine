"""Self-checks for the Cycle 7 unit economics model.

Two properties matter most:

1. Costs scale monotonically with users.
2. A large *local* user base does NOT imply a large number of concurrent cloud
   inference sessions. Cloud concurrency is bounded by an explicit assumption
   (``max_concurrent_cloud_sessions``), because local users run on their own
   machines and only opt-in cloud scripts consume cloud inference.
"""
import importlib.util
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "unit_economics.py"

_spec = importlib.util.spec_from_file_location("unit_economics", SCRIPT)
ue = importlib.util.module_from_spec(_spec)
sys.modules["unit_economics"] = ue
_spec.loader.exec_module(ue)

SCALES = [100, 1_000, 10_000, 100_000, 1_000_000]


def model(scale: int, **overrides):
    return ue.build_model(ue.Assumptions(scale=scale, **overrides))


def test_parse_scale_suffixes():
    assert ue.parse_scale("1k") == 1_000
    assert ue.parse_scale("10K") == 10_000
    assert ue.parse_scale("100k") == 100_000
    assert ue.parse_scale("1M") == 1_000_000
    assert ue.parse_scale("1000") == 1_000


def test_monotonic_scaling():
    results = [model(s) for s in SCALES]
    totals = [r["costs"]["operator_total_usd"] for r in results]
    per_creator = [r["metrics"]["cost_per_active_creator_usd"] for r in results]
    cloud_scripts = [r["derived"]["cloud_scripts"] for r in results]
    concurrency = [r["derived"]["cloud_inference_concurrent_sessions"] for r in results]

    assert totals == sorted(totals), "operator total cost must not fall as users grow"
    assert per_creator == sorted(per_creator, reverse=True), (
        "fixed-cost dilution should lower cost per active creator"
    )
    assert cloud_scripts == sorted(cloud_scripts)
    assert concurrency == sorted(concurrency)
    for r in results:
        cap = r["assumptions"]["max_concurrent_cloud_sessions"]
        assert r["derived"]["cloud_inference_concurrent_sessions"] <= cap


def test_one_million_local_users_do_not_imply_one_million_cloud_sessions():
    r = model(1_000_000)
    cap = r["assumptions"]["max_concurrent_cloud_sessions"]

    # Bounded by the explicit capacity assumption, and nowhere near the user count.
    assert r["derived"]["cloud_inference_concurrent_sessions"] == cap
    assert r["derived"]["cloud_inference_concurrent_sessions"] < 100
    assert r["derived"]["cloud_inference_sessions"] < r["assumptions"]["scale"]

    # The uncapped peak is still tiny next to a million local users.
    assert r["derived"]["uncapped_peak_concurrency"] < 100


def test_cloud_concurrency_is_bounded_by_explicit_assumption():
    for cap in (1, 8, 64):
        r = model(1_000_000, max_concurrent_cloud_sessions=cap)
        uncapped = r["derived"]["uncapped_peak_concurrency"]
        assert r["derived"]["cloud_inference_concurrent_sessions"] == min(cap, uncapped)
        assert r["derived"]["cloud_inference_concurrent_sessions"] <= cap


def test_local_compute_is_user_borne_and_excluded_from_operator_cost():
    r = model(1_000_000)
    local = r["costs"]["local_compute"]
    operator = r["costs"]["operator_total_usd"]
    cloud = r["costs"]["clipdesk_cloud"]["total_usd"]
    third_party = r["costs"]["third_party_provider"]["total_usd"]

    assert local["borne_by"] == "user"
    assert local["total_usd"] > 0
    assert operator == pytest.approx(cloud + third_party)
    assert local["total_usd"] not in (operator, cloud, third_party)


def test_payment_fee_placeholder_is_documented():
    r = model(1000)
    assert r["assumptions"]["payment_fee_percent"] == 2.9
    assert r["assumptions"]["payment_fee_fixed"] == 0.30
    source = r["sources"]["payment_fee"]
    assert "stripe.com/pricing" in source
    assert "checked 2026-11-29" in source


def test_metrics_are_finite_and_break_even_reported():
    for scale in SCALES:
        m = model(scale)["metrics"]
        for key in ("cost_per_active_creator_usd", "cost_per_completed_brief_usd",
                    "cost_per_cloud_script_usd", "contribution_margin_percent"):
            assert m[key] == m[key], f"{key} is NaN at scale {scale}"  # NaN != NaN
        assert m["cost_per_active_creator_usd"] > 0
    assert model(1000)["metrics"]["break_even_active_creators"] is not None
