"""Mission 030.3: understandable, capability-aware resource policies.

The Mac being on battery must not make Clipdesk useless: a small local model may
still serve a suitable task, while a large model defers. Memory, swap and load
safety are never bypassed, including in Manual mode.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import golden_time, model_router  # noqa: E402

AC = {"power": "ac", "available_gb": 64.0, "swap_used_gb": 1.0, "load": 1.0}
BATTERY = {"power": "battery", "available_gb": 64.0, "swap_used_gb": 1.0, "load": 1.0}
SMALL_BATTERY = {"power": "battery", "available_gb": 16.0, "swap_used_gb": 1.0,
                 "load": 1.0}


def _policy(mode, capability, sample, monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: mode)
    return golden_time.inference_policy(capability, sample=sample)


def test_the_creator_facing_modes_exist():
    for name in ("battery_saver", "balanced", "performance", "hybrid", "manual"):
        assert name in golden_time.OPERATING_MODES
        assert golden_time.normalise_mode(name) == name
        assert golden_time.MODE_LABELS[name]
    assert golden_time.normalise_mode("Maximum") == "maximum"  # legacy still resolves
    assert golden_time.normalise_mode("nonsense") == golden_time.DEFAULT_MODE


def test_a_lightweight_call_runs_on_battery(monkeypatch):
    policy = _policy("battery_saver", "reasoning", SMALL_BATTERY, monkeypatch)
    assert policy["allowed"] is True
    assert policy["workload"] == "lightweight"


def test_a_heavy_call_runs_on_ac(monkeypatch):
    policy = _policy("balanced", "creative", AC, monkeypatch)
    assert policy["allowed"] is True
    assert policy["workload"] == "heavyweight"


def test_a_large_model_defers_on_battery(monkeypatch):
    policy = _policy("balanced", "creative", BATTERY, monkeypatch)
    assert policy["allowed"] is False
    assert "battery" in policy["reason"]


def test_a_small_model_still_runs_on_battery(monkeypatch):
    """A capability whose chain can fall back to a small model (coding) runs it
    on battery; the router never silently downgrades a creative task."""
    policy = _policy("balanced", "coding", SMALL_BATTERY, monkeypatch)
    assert policy["allowed"] is True
    assert policy["resident_gb"] <= golden_time._BATTERY_SMALL_MODEL_GB


def test_battery_saver_defers_a_large_model(monkeypatch):
    policy = _policy("battery_saver", "creative", BATTERY, monkeypatch)
    assert policy["allowed"] is False


def test_manual_permits_a_large_model_on_battery(monkeypatch):
    policy = _policy("manual", "creative", BATTERY, monkeypatch)
    assert policy["allowed"] is True


def test_manual_never_bypasses_memory_safety(monkeypatch):
    crowded = {"power": "battery", "available_gb": 1.0, "swap_used_gb": 1.0,
               "load": 1.0}
    policy = _policy("manual", "creative", crowded, monkeypatch)
    assert policy["allowed"] is False
    assert "memory" in policy["reason"]


def test_manual_never_bypasses_load_or_swap(monkeypatch):
    loaded = {"power": "ac", "available_gb": 64.0, "swap_used_gb": 40.0,
              "load": 40.0}
    policy = _policy("manual", "creative", loaded, monkeypatch)
    assert policy["allowed"] is False


def test_paused_denies_even_a_lightweight_call(monkeypatch):
    policy = _policy("paused", "fast", AC, monkeypatch)
    assert policy["allowed"] is False


def test_hybrid_without_a_remote_provider_defers(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "hybrid")
    monkeypatch.setattr("app.ai.longcat_available", lambda: False)
    policy = golden_time.inference_policy("creative", sample=BATTERY)
    assert policy["allowed"] is False
    assert policy["remote"] is False


def test_hybrid_uses_an_authorized_remote_when_configured(monkeypatch):
    monkeypatch.setattr(golden_time, "mode", lambda: "hybrid")
    monkeypatch.setattr("app.ai.longcat_available", lambda: True)
    policy = golden_time.inference_policy("creative", sample=BATTERY)
    assert policy["allowed"] is True
    assert policy["remote"] is True


def test_no_model_that_fits_is_an_honest_deferral(monkeypatch):
    """A machine too small for even the mid-tier creative model is told so
    honestly. Mission 031 added qwen3:8b (measured 5.8 GB), so a 16 GB machine
    now gets a real creative model; a 4 GB one still gets nothing rather than a
    silent non-creative downgrade."""
    tiny = {"power": "battery", "available_gb": 7.0, "swap_used_gb": 1.0,
            "load": 1.0}
    monkeypatch.setattr(model_router, "resident_models", lambda: ())
    policy = _policy("manual", "creative", tiny, monkeypatch)
    assert policy["allowed"] is False
    assert "fits" in policy["reason"]
    assert _policy("manual", "creative", SMALL_BATTERY, monkeypatch)["allowed"] is True


def test_the_router_is_still_consulted_for_the_model():
    model = model_router.select("reasoning", available_gb=16.0)
    assert model in model_router.models()
    # A 16 GB machine has a measured-fit creative model (qwen3:8b); a 4 GB one
    # does not, and the router says None instead of degrading.
    assert model_router.select("creative", available_gb=16.0) == "qwen3:8b"
    assert model_router.select("creative", available_gb=4.0) is None


def test_a_producer_may_reclassify_a_job_purpose(monkeypatch):
    """The daily pipeline's channel audit is scheduled feed work, not competitor
    intelligence, so Balanced admits it and a fresh channel gets its context."""
    audit = "channel_audit.v2"
    assert golden_time.job_class(audit, {"priority": 2}) == golden_time.P5_INTELLIGENCE
    hinted = {"priority": 2, "class_hint": golden_time.P4_SCHEDULED}
    assert golden_time.job_class(audit, hinted) == golden_time.P4_SCHEDULED
    assert golden_time.job_class(audit, {"priority": 2, "class_hint": 99}) \
        == golden_time.P5_INTELLIGENCE


def test_the_footprint_uses_the_window_the_call_will_request():
    """A footprint measured at the 65,536-token default is not the cost of the
    same model at the 8,192-token window the pipeline uses."""
    model = model_router.models()["qwen3:4b"]
    assert model_router.footprint_gb(model, 8192) < \
        model_router.footprint_gb(model) / 2


def test_a_kind_without_a_table_entry_is_budgeted_at_the_configured_window():
    """The client falls back to OLLAMA_NUM_CTX, so the router must too; otherwise
    the opportunities slate is priced at 12.6 GB when it requests 5 GB."""
    assert model_router.context_budget("opportunity_slate") == 16384
    footprint = model_router.footprint_gb(
        model_router.models()["qwen3:4b"],
        model_router.context_budget("opportunity_slate"))
    assert footprint < 6.0


def test_an_explicit_small_creative_model_is_permitted_on_battery(monkeypatch):
    """An owner's CREATIVE_MODEL is a deliberate choice; the gate evaluates that
    model's real footprint instead of the router's quality-first default."""
    monkeypatch.setattr(golden_time, "mode", lambda: "battery_saver")
    policy = golden_time.inference_policy(
        kind="ideate", model="qwen3:4b", sample=SMALL_BATTERY)
    assert policy["allowed"] is True
    assert policy["footprint_gb"] <= golden_time._BATTERY_SMALL_MODEL_GB


def test_a_resident_model_does_not_need_cold_start_free_memory(monkeypatch):
    """Measured 2026-12-18: the 35B was resident and only 5.4 GB was free,
    because the model itself held the rest. Every heavy call deferred as "only
    5.4 GB is free". A warm model has already paid its weights; it needs KV
    headroom, not another cold start."""
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    monkeypatch.setattr(model_router, "resident_models",
                        lambda: ("qwen3.6:35b-mlx",))
    tight = {"power": "ac", "available_gb": 5.4, "swap_used_gb": 20.0,
             "load": 6.4}
    policy = golden_time.inference_policy("creative", sample=tight)
    assert policy["allowed"] is True, policy
    assert policy["model"] == "qwen3.6:35b-mlx"
    # A cold model with the same free memory still defers.
    monkeypatch.setattr(model_router, "resident_models", lambda: ())
    cold = golden_time.inference_policy("creative", sample=tight)
    assert cold["allowed"] is False
