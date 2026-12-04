"""Adaptive, model-independent routing.

The registry (`shared/model_registry.json`) describes every model Clipdesk can
use: size, context, license, capabilities and measured quality per capability.
Nothing in the pipeline hardcodes a model name any more; a skill declares a
*capability* (``kind_capability``) and the router picks a concrete model from the
active profile, the memory that is actually free and what is already resident.

Selection rules:

* an explicit ``requested`` model always wins (a stage override or an older
  caller that names a tag), so existing configuration keeps working;
* a model must fit in ``available_gb`` (weights + a KV-cache margin);
* a model already resident on the device is preferred, so a batch does not pay
  a reload;
* the profile decides the quality/speed trade-off, and ``automatic`` uses the
  strongest model that fits, falling back to balanced when it does not.
"""
from __future__ import annotations

import json
import os
import pathlib
import threading

REGISTRY_PATH = os.environ.get(
    "MODEL_REGISTRY_PATH",
    str(pathlib.Path(__file__).resolve().parents[2] / "shared" / "model_registry.json"),
)
_PROFILES = ("fast", "balanced", "quality", "automatic")

_cache: dict | None = None
_lock = threading.Lock()


def registry() -> dict:
    global _cache
    if _cache is None:
        with _lock:
            if _cache is None:
                with open(REGISTRY_PATH, encoding="utf-8") as fh:
                    _cache = json.load(fh)
    return _cache


def reload() -> None:
    global _cache
    with _lock:
        _cache = None


def profiles() -> dict:
    return registry().get("profiles", {})


def models() -> dict:
    return registry().get("models", {})


def capability_for_kind(kind: str | None) -> str:
    """The capability a job kind needs. Unknown kinds are plain text."""
    return registry().get("kind_capability", {}).get(str(kind or ""), "reasoning")


def _fallback_chain(capability: str) -> list[str]:
    return registry().get("capability_fallback", {}).get(
        capability, [capability, "reasoning", "fast"])


def _score(model: dict, capability: str, profile: str) -> float:
    quality = (model.get("quality") or {}).get(capability, 0.3)
    speed = (model.get("quality") or {}).get("speed", 0.3)
    size = float(model.get("resident_gb") or model.get("size_gb") or 8)
    if profile == "fast":
        return speed * 1.0 - size / 100.0
    if profile == "quality":
        return quality
    # balanced / automatic fallback
    return quality * 0.7 + speed * 0.3 - size / 200.0


def select(capability: str, *, profile: str = "automatic",
           resident: tuple[str, ...] = (), available_gb: float = 36.0,
           requested: str | None = None) -> str | None:
    """Pick a model for ``capability``. Returns an Ollama tag or None."""
    reg = registry()
    if requested:
        # An explicit model (a stage override) wins, known or not.
        return requested.strip() or None
    profile = profile if profile in _PROFILES else "automatic"
    resident = {str(r) for r in resident if r}
    chain = _fallback_chain(capability)

    candidates: list[tuple[str, dict]] = []
    for cap in chain:
        for name, model in reg.get("models", {}).items():
            if cap not in (model.get("capabilities") or []):
                continue
            if not model.get("available", True):
                continue
            size = float(model.get("resident_gb") or model.get("size_gb") or 8)
            if size > float(available_gb):
                continue
            candidates.append((name, model))
        if candidates:
            break

    if not candidates:
        # Nothing fits: the smallest available model, whatever it can do.
        fitted = [(n, m) for n, m in reg.get("models", {}).items()
                  if m.get("available", True)]
        if not fitted:
            return None
        return min(fitted, key=lambda kv: float(kv[1].get("size_gb") or 8))[0]

    effective = profile
    if profile == "automatic":
        best_quality = max(
            (float((m.get("quality") or {}).get(capability, 0.0))
             for _, m in candidates), default=0.0)
        effective = "quality" if best_quality >= 0.8 else "balanced"

    # A resident model is free to reuse; only switch when it is clearly worse.
    resident_candidates = [(n, m) for n, m in candidates if n in resident]
    pool = resident_candidates or candidates
    return max(pool, key=lambda kv: (_score(kv[1], capability, effective), kv[0]))[0]


def select_for_kind(kind: str | None, *, profile: str = "automatic",
                    resident: tuple[str, ...] = (), available_gb: float = 36.0,
                    requested: str | None = None) -> str | None:
    """Pick a model for a job kind (the pipeline's entry point)."""
    return select(capability_for_kind(kind), profile=profile, resident=resident,
                  available_gb=available_gb, requested=requested)


def summary() -> dict:
    """For the runtime status endpoint: what the router can use right now."""
    reg = registry()
    return {
        "path": REGISTRY_PATH,
        "profiles": list(reg.get("profiles", {})),
        "models": {
            name: {
                "size_gb": m.get("size_gb"),
                "license": m.get("license"),
                "capabilities": m.get("capabilities"),
                "available": m.get("available", True),
            }
            for name, m in reg.get("models", {}).items()
        },
    }
