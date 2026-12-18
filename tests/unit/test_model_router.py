"""Adaptive model routing: capability, profile, memory and residency."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import model_router  # noqa: E402


def test_registry_is_verified_and_licensed():
    reg = model_router.registry()
    assert reg["version"] == 1
    for name, model in reg["models"].items():
        assert model["license"], f"{name} has no licence"
        assert model["capabilities"], f"{name} declares no capabilities"
        assert model["size_gb"] > 0
        assert model["verified"]


def test_creative_kinds_map_to_the_creative_capability():
    for kind in ("video_script", "ideate", "hook_rewrite", "opportunity_slate"):
        assert model_router.capability_for_kind(kind) == "creative"
    assert model_router.capability_for_kind("claim_verify") == "reasoning"
    assert model_router.capability_for_kind("clip_review") == "vision"
    assert model_router.capability_for_kind("something_new") == "reasoning"


def test_explicit_model_wins():
    assert model_router.select_for_kind(
        "ideate", requested="qwen2.5-coder:14b") == "qwen2.5-coder:14b"


def test_unavailable_models_are_never_selected():
    # muse-glimmer and the 27B qwen3.6 are registered but not pulled; the 35B
    # MoE is installed and benchmarked, so it is a legitimate pick.
    unavailable = {n for n, m in model_router.models().items()
                   if not m.get("available", True)}
    assert {"muse-glimmer:30b-mlx", "qwen3.6:27b-mlx"} <= unavailable
    for _ in range(20):
        picked = model_router.select_for_kind("ideate")
        assert picked not in unavailable


def test_fast_profile_picks_the_small_model():
    picked = model_router.select("fast", profile="fast", available_gb=36)
    assert picked == "qwen3:4b"


def test_memory_limit_excludes_large_models():
    # The 27B/35B MLX models do not fit in 8 GB. The mid-tier 8B does (measured
    # 5.8 GB at the pipeline window), so an 8 GB machine gets a real creative
    # model; below that the router still says None rather than degrade.
    assert model_router.select("creative", profile="quality", available_gb=8) == "qwen3:8b"
    assert model_router.select("creative", profile="quality", available_gb=4) is None


def test_admission_includes_the_measured_generation_working_set():
    """The 27B's resident footprint is 18.5 GB but it reached 22.2 GB while
    generating a long script. Admitting it on the base alone would let it
    thrash; the measured margin must be part of the fit check."""
    model = model_router.models()["qwen3.8:27b-mlx"]
    base = model_router.footprint_gb(model, 8192)
    need = model_router.admission_gb(model, 8192)
    assert need > base + 3.0
    # A machine that can hold the base but not the generation working set must
    # not be admitted; one that can hold both gets the stronger model.
    assert model_router.select("creative", profile="quality",
                               available_gb=need - 1, context=8192,
                               headroom_gb=0) == "qwen3:8b"
    assert model_router.select("creative", profile="quality",
                               available_gb=need, context=8192,
                               headroom_gb=0) == "qwen3.8:27b-mlx"


def test_resident_model_is_reused_over_a_better_cold_one():
    # Both can reason; the cold 27B scores higher, but the warm 14B must win so
    # the batch does not pay a model switch.
    picked = model_router.select(
        "reasoning", profile="quality", available_gb=36,
        resident=("qwen2.5-coder:14b",))
    assert picked == "qwen2.5-coder:14b", "a warm model must not be evicted"


def test_automatic_uses_the_strongest_model_that_fits():
    picked = model_router.select("creative", profile="automatic", available_gb=36)
    # The best *available* creative model is the installed, benchmarked 35B MoE
    # (30/30 schema, 87.7 tok/s median vs the 27B's 27.1).
    assert picked == "qwen3.6:35b-mlx"
    # Under a tight budget it still gets a declared creative model when one
    # fits, and says None rather than degrading to a non-creative model when
    # none does.
    assert model_router.select("creative", profile="automatic", available_gb=10) == "qwen3:8b"
    assert model_router.select("creative", profile="automatic", available_gb=4) is None


def test_vision_fallback_is_not_a_text_model():
    picked = model_router.select("vision", profile="quality", available_gb=36)
    assert "vision" in model_router.models()[picked]["capabilities"]


def test_creative_never_downgrades_to_a_non_creative_model():
    # A creative stage that cannot fit the creative model must stop, not hand
    # the job to a coding or fast model that will produce a bad script.
    assert model_router.registry()["capability_fallback"]["creative"] == ["creative"]
    # Even a huge budget never selects a model without the creative capability.
    for available in (2, 8, 12, 36):
        picked = model_router.select("creative", profile="quality", available_gb=available)
        assert picked is None or "creative" in model_router.models()[picked]["capabilities"]


def test_embedding_model_is_never_used_for_creative_work():
    picked = model_router.select("creative", profile="quality", available_gb=36)
    assert "embedding" not in model_router.models()[picked]["capabilities"]


def test_available_memory_is_measured_without_a_dependency():
    value = model_router.measure_available_gb()
    assert value is None or value > 0


def test_summary_lists_verified_models():
    s = model_router.summary()
    assert "qwen3.8:27b-mlx" in s["models"]
    assert s["models"]["qwen3.8:27b-mlx"]["license"] == "Apache-2.0"


def test_plan_batch_groups_by_model_and_keeps_a_resident_model_together():
    requests = [
        {"kind": "ideate"},
        {"kind": "claim_verify"},
        {"kind": "hook_rewrite"},
        {"kind": "ideate"},
    ]
    plan = model_router.plan_batch(requests, profile="quality", available_gb=36,
                                   resident=("qwen3.8:27b-mlx",))
    assert len(plan) < len(requests), "compatible requests must share a model"
    assert all(len(group["requests"]) >= 1 for group in plan)
    # Every request appears exactly once.
    assert sum(len(g["requests"]) for g in plan) == len(requests)


def test_plan_batch_puts_the_resident_model_first():
    requests = [{"kind": "claim_verify"}, {"kind": "editor"}]
    plan = model_router.plan_batch(requests, profile="balanced", available_gb=36,
                                   resident=("qwen2.5-coder:14b",))
    assert plan[0]["model"] == "qwen2.5-coder:14b"


def test_an_explicit_stage_model_is_never_overridden():
    assert model_router.for_stage("ideate", "qwen3:4b") == "qwen3:4b"
    assert model_router.for_stage("suggest", "qwen2.5-coder:14b") == "qwen2.5-coder:14b"


def test_an_unset_stage_model_is_routed_by_job_kind():
    """Before this, an unset stage model fell through to settings.llm_model for
    every stage, so the router was only consulted on the remote-worker path."""
    # 36 GB available, so the choice is about the capability, not the memory.
    fast = model_router.for_stage("suggest", available_gb=36.0)
    creative = model_router.for_stage("ideate", available_gb=36.0)
    assert fast and creative
    reg = model_router.registry()["models"]
    # A fast stage must not pick the 23 GB creative model when a small one is
    # installed; a creative stage must keep the creative capability.
    assert reg[fast]["resident_gb"] <= reg[creative]["resident_gb"]
    assert "fast" in reg[fast]["capabilities"] or "reasoning" in reg[fast]["capabilities"]
    assert "creative" in reg[creative]["capabilities"]


def _used_kinds():
    """Every job kind the codebase actually passes to run_ai/complete_json."""
    import ast

    root = pathlib.Path(__file__).resolve().parents[2]
    kinds = set()
    for path in (root / "api").rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (
                fn.attr if isinstance(fn, ast.Attribute) else "")
            if name not in ("run_ai", "complete_json", "worker_model",
                            "select_for_kind"):
                continue
            if name == "run_ai" and len(node.args) > 2:
                arg = node.args[2]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    kinds.add(arg.value)
            for kw in node.keywords:
                if (kw.arg == "kind" and isinstance(kw.value, ast.Constant)
                        and isinstance(kw.value.value, str)):
                    kinds.add(kw.value.value)
    return kinds


def test_every_job_kind_in_the_codebase_has_a_capability():
    """A kind missing from the map silently routes as generic "reasoning".

    That is exactly how `premise_tournament` and `topic_candidates` — the two
    flagship creative calls — were routed to a small model.
    """
    known = set(model_router.registry().get("kind_capability", {}))
    missing = _used_kinds() - known
    assert not missing, f"job kinds with no capability mapping: {sorted(missing)}"


def test_helper_owned_kinds_are_mapped():
    """Kinds held in a module constant and passed through a helper.

    The AST scan above only sees literal arguments, so `opportunity_angle` and
    `channel_profile_followups` — both passed as variables — were unmapped and
    silently ran on the text model.
    """
    from app import channel_profile, opportunities

    known = set(model_router.registry()["kind_capability"])
    for kind in (opportunities.KIND_SLATE, opportunities.KIND_ANGLE,
                 channel_profile.FOLLOWUP_KIND):
        assert kind in known, f"{kind} has no capability mapping"


def test_every_registry_creative_kind_routes_as_creative():
    """The device's creative set must be the registry's, not a hand-written list.

    A hardcoded set drifted and left 21 creative kinds routing as
    TEXT_INFERENCE, so the Mac reloaded the 27B and 35B between stages of one
    research run or script.
    """
    from app import remote_inference

    reg = model_router.registry().get("kind_capability", {})
    creative = {k for k, cap in reg.items() if cap == "creative"}
    assert creative, "the registry names no creative kind"
    assert creative <= remote_inference.creative_kinds()
    for kind in ("topic_candidates", "production_package_fill",
                 "story_treatment", "video_script_part", "video_script"):
        assert remote_inference._capability(kind) == "CREATIVE_INFERENCE", kind


def test_a_resident_model_is_reusable_even_when_it_exceeds_free_memory():
    """A loaded model is already paid for; rejecting it because the machine now
    has less free RAM than the model's size would throw away a warm model."""
    reg = model_router.registry()["models"]
    big = "qwen3.6:35b-mlx"
    assert big in reg
    chosen = model_router.select_for_kind(
        "ideate", resident=(big,), available_gb=reg[big]["resident_gb"] - 1)
    assert chosen == big
    # A fast stage still must not be pushed onto the big model by residency.
    assert model_router.select_for_kind(
        "suggest", resident=(big,), available_gb=reg[big]["resident_gb"] - 1) != big


def test_for_stage_reads_the_real_resident_set(monkeypatch):
    monkeypatch.setattr(model_router, "resident_models", lambda: ("qwen3.6:35b-mlx",))
    monkeypatch.setattr(model_router, "measure_available_gb", lambda: 10.0)
    assert model_router.for_stage("ideate") == "qwen3.6:35b-mlx"
    # An explicit stage model still wins over residency.
    assert model_router.for_stage("ideate", "qwen3:4b") == "qwen3:4b"


def test_resident_model_details_report_context_and_memory(monkeypatch):
    """Activity shows the real allocation, not just a name: the same model at
    Ollama's 65,536 default holds several times its bounded-window memory."""
    import io
    import json as _json

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    payload = _json.dumps({"models": [
        {"name": "qwen3:4b", "size": 12555963596, "context_length": 65536},
        {"name": "qwen2.5vl:7b", "size": 2300000000, "context_length": 16384},
    ]}).encode()
    monkeypatch.setattr(model_router, "_resident_detail_cache", None)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _Resp(payload))
    rows = model_router.resident_model_details()
    assert [row["name"] for row in rows] == ["qwen2.5vl:7b", "qwen3:4b"]
    assert rows[1]["context"] == 65536
    assert rows[1]["size_gb"] == 12.6

    # An unreachable Ollama is an empty tuple, never a raised error.
    def _boom(*a, **k):
        raise OSError("no ollama")

    monkeypatch.setattr(model_router, "_resident_detail_cache", None)
    monkeypatch.setattr("urllib.request.urlopen", _boom)
    assert model_router.resident_model_details() == ()


def test_the_fit_check_uses_the_real_load_footprint_not_the_weights(monkeypatch):
    """Measured 2026-12-05: qwen3:4b has 2.5 GB of weights but occupied
    12.56 GB resident (`/api/ps` size_vram) at its 65,536-token window. Fitting
    on weights alone let the router choose a model the machine cannot hold."""
    reg = model_router.registry()
    four_b = reg["models"]["qwen3:4b"]
    assert four_b["resident_gb"] < 4
    assert model_router.footprint_gb(four_b) >= 12.0

    # A 10 GB machine fits the small model but not the 4B, whose weights fit.
    tiny = {"resident_gb": 0.6, "size_gb": 0.6, "available": True,
            "capabilities": ["reasoning"], "quality": {"reasoning": 0.5}}
    monkeypatch.setattr(model_router, "registry",
                        lambda: {**reg, "models": {"tiny": tiny, "qwen3:4b": four_b}})
    chosen = model_router.select("reasoning", profile="balanced", available_gb=10.0)
    assert chosen == "tiny"

    # An unmeasured model is grossed up rather than trusted at its weight size.
    unmeasured = {"resident_gb": 18, "size_gb": 18, "available": True,
                  "capabilities": ["creative"], "quality": {"creative": 0.8}}
    assert model_router.footprint_gb(unmeasured) > 18


def test_measured_footprint_replaces_the_generic_margin():
    """Measured 2026-12-17 on the certification Mac: the 27B MLX model holds
    18.16 GB at the 8,192-token window the pipeline requests. The old generic
    margin priced it at 27 GB, so a machine that could hold it refused every
    creative model."""
    reg = model_router.registry()
    big = reg["models"]["qwen3.8:27b-mlx"]
    assert model_router.footprint_gb(big, 8192) < 20.0
    assert model_router.footprint_gb(big, 8192) >= 18.0
    assert model_router.footprint_gb(big, 16384) >= model_router.footprint_gb(big, 8192)


def test_hardware_tiers_match_total_memory():
    assert model_router.hardware_tier(8) == "8"
    assert model_router.hardware_tier(16) == "16"
    assert model_router.hardware_tier(24) == "24"
    assert model_router.hardware_tier(38.7) == "36"
    assert model_router.hardware_tier(64) == "48+"
    prof = model_router.recommended_profile(16)
    assert prof["router_profile"] == "balanced"
    assert prof["heavy_creative"] == "small_only"


def test_admission_keeps_headroom_over_the_model():
    # 5.8 GB footprint + 2 GB headroom does not fit in 6 GB free.
    assert model_router.select(
        "creative", profile="automatic", available_gb=6.0,
        context=8192, headroom_gb=model_router.headroom_gb()) is None
    # The 27B's resident base is 18.5 GB but its measured generation working
    # set is 22.2 GB; 21 GB free cannot hold that plus headroom, so the 8B is
    # the strongest model that fits. 25 GB can.
    assert model_router.select(
        "creative", profile="automatic", available_gb=21.0,
        context=8192, headroom_gb=model_router.headroom_gb()) == "qwen3:8b"
    picked = model_router.select(
        "creative", profile="automatic", available_gb=25.0,
        context=8192, headroom_gb=model_router.headroom_gb())
    assert picked == "qwen3.8:27b-mlx"
    # A resident model has already been paid for, so headroom does not evict it.
    assert model_router.select(
        "creative", profile="automatic", available_gb=5.0,
        context=8192, resident=("qwen3.8:27b-mlx",),
        headroom_gb=model_router.headroom_gb()) == "qwen3.8:27b-mlx"


def test_summary_reports_the_machine_and_what_fits(monkeypatch):
    monkeypatch.setattr(model_router, "measure_available_gb", lambda: 30.0)
    monkeypatch.setattr(model_router, "resident_models", lambda: ())
    summary = model_router.summary()
    hw = summary["hardware"]
    assert hw["total_gb"] > 0
    assert hw["tier"] in ("8", "16", "24", "32", "36", "48+")
    big = next(r for r in hw["models"] if r["model"] == "qwen3.8:27b-mlx")
    assert big["fits_now"] is True
