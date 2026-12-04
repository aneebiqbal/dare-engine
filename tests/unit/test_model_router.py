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
    # qwen3.6 / muse-glimmer are registered but not pulled yet.
    for _ in range(20):
        picked = model_router.select_for_kind("ideate")
        assert picked not in ("qwen3.6:35b-mlx", "muse-glimmer:30b-mlx")


def test_fast_profile_picks_the_small_model():
    picked = model_router.select("fast", profile="fast", available_gb=36)
    assert picked == "qwen3:4b"


def test_memory_limit_excludes_large_models():
    picked = model_router.select("creative", profile="quality", available_gb=8)
    assert model_router.models()[picked]["resident_gb"] <= 8


def test_resident_model_is_reused_over_a_better_cold_one():
    # Both can reason; the cold 27B scores higher, but the warm 14B must win so
    # the batch does not pay a model switch.
    picked = model_router.select(
        "reasoning", profile="quality", available_gb=36,
        resident=("qwen2.5-coder:14b",))
    assert picked == "qwen2.5-coder:14b", "a warm model must not be evicted"


def test_automatic_uses_the_strongest_model_that_fits():
    picked = model_router.select("creative", profile="automatic", available_gb=36)
    # The best *available* creative model in the registry is the installed 27B.
    assert picked == "qwen3.8:27b-mlx"
    # Under a tight budget it falls back rather than picking a model that will not fit.
    tight = model_router.select("creative", profile="automatic", available_gb=10)
    assert model_router.models()[tight]["resident_gb"] <= 10


def test_vision_fallback_is_not_a_text_model():
    picked = model_router.select("vision", profile="quality", available_gb=36)
    assert "vision" in model_router.models()[picked]["capabilities"]


def test_embedding_model_is_never_used_for_creative_work():
    picked = model_router.select("creative", profile="quality", available_gb=36)
    assert "embedding" not in model_router.models()[picked]["capabilities"]
