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
import time

_DEFAULT_REGISTRY_PATHS = (
    os.environ.get("MODEL_REGISTRY_PATH"),
    # Docker image: api/Dockerfile copies it next to the app package.
    "/app/app/model_registry.json",
    str(pathlib.Path(__file__).resolve().parent / "model_registry.json"),
    # Repository checkout: shared/ beside api/.
    str(pathlib.Path(__file__).resolve().parents[2] / "shared" / "model_registry.json"),
)
REGISTRY_PATH = next(
    (p for p in _DEFAULT_REGISTRY_PATHS if p and pathlib.Path(p).exists()),
    _DEFAULT_REGISTRY_PATHS[-1],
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


# A loaded model costs far more than its weights: Ollama allocates the whole
# context window up front. Measured 2026-12-05: `qwen3:4b` (2.5 GB of weights)
# occupied **12.56 GB** (`/api/ps` `size_vram`) at its 65,536-token window. A
# fit check on weights alone would load a model the machine cannot hold.
_KV_MARGIN_GB = 8.0
_KV_MARGIN_RATIO = 0.5


def _measured_context(model: dict) -> int | None:
    """The context window a measured ``footprint_gb`` was taken at."""
    for key, value in (model or {}).items():
        if not key.startswith("measured_") or not isinstance(value, dict):
            continue
        footprint = value.get("footprint") or {}
        ctx = footprint.get("context_length")
        if isinstance(ctx, int) and ctx > 0:
            return ctx
    ctx = (model or {}).get("context")
    return ctx if isinstance(ctx, int) and ctx > 0 else None


def footprint_gb(model: dict, context: int | None = None) -> float:
    """What loading this model actually costs, in GB.

    A registry may carry a measured ``footprint_gb``; otherwise the weights are
    grossed up by a KV-cache margin (a fixed floor plus a share of the weights,
    which is how the one measured model behaves). This is an estimate, and the
    admin inventory labels it as one.

    ``context`` is the window Clipdesk will actually request for this call. A
    footprint measured at the model's 65,536-token default is not the cost of the
    same model at the 8,192-token window the pipeline uses (measured: the 4B cost
    12.56 GB at 65,536 and 3.88 GB at 8,192), so the KV portion is scaled to the
    requested window. Passing the real window keeps a small model from being
    refused on a machine that can easily hold it.
    """
    measured = model.get("footprint_gb")
    if isinstance(measured, (int, float)) and float(measured) > 0:
        measured = float(measured)
        if context:
            measured_ctx = _measured_context(model)
            if measured_ctx and context < measured_ctx:
                weights = float(model.get("resident_gb")
                                or model.get("size_gb") or 0)
                kv = max(0.0, measured - weights)
                return round(weights + kv * float(context) / float(measured_ctx), 1)
        return measured
    size = float(model.get("resident_gb") or model.get("size_gb") or 8)
    return round(size + max(_KV_MARGIN_GB, size * _KV_MARGIN_RATIO), 1)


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
           requested: str | None = None, context: int | None = None) -> str | None:
    """Pick a model for ``capability``. Returns an Ollama tag or None.

    ``context`` is the window this call will request; it makes the fit check use
    the memory the call actually needs (see ``footprint_gb``).
    """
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
            size = footprint_gb(model, context)
            # A model already resident has already been paid for: its memory
            # is not part of what this call still needs, so it is reusable even
            # when the measured free memory is smaller than it. Without this, a
            # loaded creative model was rejected the moment the machine had
            # less free RAM than the model's size.
            if size > float(available_gb) and name not in resident:
                continue
            candidates.append((name, model))
        if candidates:
            break

    if not candidates:
        # Nothing in the capability's chain fits. Returning the smallest model
        # here was a silent fallback: a creative stage asked for a 23 GB model
        # and quietly got the 4B, which the benchmark measured as unusable
        # (it echoed the prompt). None lets the caller park or fail honestly.
        return None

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
                  available_gb=available_gb, requested=requested,
                  context=context_budget(kind))


# Which routing profile each capability gets. A "fast" or "reasoning" stage must
# not pay for a 23 GB creative model when a 2.5 GB one meets its quality bar;
# a creative stage keeps the quality-weighted choice.
_CAPABILITY_PROFILE = {
    "fast": "fast",
    "reasoning": "balanced",
    "coding": "balanced",
    "creative": "automatic",
    "vision": "automatic",
    "embedding": "fast",
}


def for_stage(kind: str | None, explicit: str | None = None, *,
              resident: tuple[str, ...] = (),
              available_gb: float | None = None) -> str | None:
    """The model for one pipeline stage.

    An explicitly configured stage model (``CREATIVE_MODEL``, ``SCRIPT_MODEL``,
    …) always wins — an owner's choice is not overridden. When nothing is
    configured, the stage is routed by its job kind, so a small task can use a
    small model and a creative one keeps the creative model. Before this, an
    unset stage model fell through to ``settings.llm_model`` for every stage,
    which meant the router was only consulted on the remote-worker path.
    """
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    capability = capability_for_kind(kind)
    if not resident:
        resident = resident_models()
    return select(
        capability,
        profile=_CAPABILITY_PROFILE.get(capability, "automatic"),
        resident=resident,
        available_gb=(measure_available_gb() if available_gb is None
                      else available_gb),
        requested=None,
        context=context_budget(kind),
    )


_resident_cache: tuple[float, tuple[str, ...]] | None = None
_RESIDENT_TTL = 5.0


def resident_models() -> tuple[str, ...]:
    """The models Ollama currently holds in memory, cached for a few seconds.

    Reused because a resident model costs nothing to call again, so the router
    can prefer it. A failure (no Ollama, Docker without a host bridge) yields
    an empty tuple, which is exactly the old behaviour.
    """
    global _resident_cache
    now = time.monotonic()
    if _resident_cache and now - _resident_cache[0] < _RESIDENT_TTL:
        return _resident_cache[1]
    names: tuple[str, ...] = ()
    try:
        import urllib.request

        base = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        with urllib.request.urlopen(base + "/api/ps", timeout=2) as resp:
            data = json.loads(resp.read())
        names = tuple(sorted(m.get("name", "") for m in data.get("models", [])
                            if m.get("name")))
    except Exception:  # noqa: BLE001 - residency is an optimisation, never a blocker
        names = ()
    _resident_cache = (now, names)
    return names


_resident_detail_cache: tuple[float, tuple[dict, ...]] | None = None


def resident_model_details() -> tuple[dict, ...]:
    """Resident models with the context window and memory each is holding.

    Activity shows the real allocation: the same model at Ollama's 65,536-token
    default holds several times the memory it does at Clipdesk's largest
    budget, and that difference is the gap between a free machine and swap.
    """
    global _resident_detail_cache
    now = time.monotonic()
    if _resident_detail_cache and now - _resident_detail_cache[0] < _RESIDENT_TTL:
        return _resident_detail_cache[1]
    rows: tuple[dict, ...] = ()
    try:
        import urllib.request

        base = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        with urllib.request.urlopen(base + "/api/ps", timeout=2) as resp:
            data = json.loads(resp.read())
        rows = tuple(sorted(
            ({"name": m.get("name"), "context": m.get("context_length"),
              "size_gb": round((m.get("size") or 0) / 1e9, 1)}
             for m in data.get("models", []) if m.get("name")),
            key=lambda row: str(row["name"]),
        ))
    except Exception:  # noqa: BLE001 - residency is informational, never a blocker
        rows = ()
    _resident_detail_cache = (now, rows)
    return rows


def invalidate_resident_cache() -> None:
    """For tests and after an explicit pull/unload."""
    global _resident_cache, _resident_detail_cache
    _resident_cache = None
    _resident_detail_cache = None


def measure_available_gb() -> float | None:
    """Actually available unified memory, or None when it cannot be measured.

    Linux reads /proc/meminfo; macOS sums free + inactive + speculative pages
    (both are reclaimable). No dependency, no secret.
    """
    try:
        if pathlib.Path("/proc/meminfo").exists():
            info: dict[str, float] = {}
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for line in fh:
                    key, _, value = line.partition(":")
                    parts = value.strip().split()
                    if parts:
                        info[key] = float(parts[0]) * 1024
            avail = info.get("MemAvailable")
            return round(avail / 1e9, 1) if avail else None
        import subprocess

        out = subprocess.run(["vm_stat"], capture_output=True, text=True,
                             timeout=5).stdout
        page = 4096.0
        counts: dict[str, float] = {}
        for line in out.splitlines():
            key, _, value = line.partition(":")
            digits = "".join(ch for ch in value if ch.isdigit())
            if digits:
                counts[key.strip()] = float(digits)
        if "page size of" in out:
            for line in out.splitlines():
                if "page size of" in line:
                    digits = "".join(ch for ch in line if ch.isdigit())
                    if digits:
                        page = float(digits)
        avail = sum(counts.get(k, 0.0) for k in
                    ("Pages free", "Pages inactive", "Pages speculative")) * page
        return round(avail / 1e9, 1) if avail > 0 else None
    except Exception:  # noqa: BLE001 - a measurement must never break routing
        return None


def plan_batch(requests: list[dict], *, profile: str = "automatic",
               resident: tuple[str, ...] = (), available_gb: float = 36.0) -> list[dict]:
    """Group a set of inference requests so each model is loaded once.

    ``requests`` are dicts with a ``kind`` and an optional ``requested`` model.
    The result is ordered so a model already resident runs first, then the
    largest group, so a batch pays the fewest expensive model switches.
    """
    resident_set = {str(r) for r in resident if r}
    groups: dict[str, list[dict]] = {}
    for req in requests:
        kind = req.get("kind")
        model = select_for_kind(kind, profile=profile, resident=resident_set,
                                available_gb=available_gb,
                                requested=req.get("requested"))
        groups.setdefault(model or "", []).append(req)
    order = sorted(groups, key=lambda m: (m not in resident_set,
                                          -len(groups[m]), m))
    return [{"model": m, "requests": groups[m]} for m in order]


def _llm_shared():
    """The shared chat client, under either layout (dev shim or Docker copy)."""
    try:
        import llm_shared

        return llm_shared
    except Exception:  # noqa: BLE001 - fall through to the repository path
        pass
    try:
        import importlib.util

        path = pathlib.Path(__file__).resolve().parents[2] / "shared" / "llm.py"
        spec = importlib.util.spec_from_file_location("_clipdesk_llm_shared", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001
        return None


def context_budget(kind: str | None) -> int | None:
    """The context window one job kind is allowed, from the shared client.

    The window is a memory decision: a 65,536-token window is 12.56 GB of
    resident memory where 8,192 is 3.88 GB. The table lives in
    `shared/llm.py` so the client, the router and the UI cannot disagree.
    """
    mod = _llm_shared()
    if mod is None:
        return None
    try:
        from .config import settings

        # The client falls back to OLLAMA_NUM_CTX for a kind with no table entry,
        # so the router must budget the same window; otherwise a kind absent from
        # the table is priced at the model's 65,536-token default.
        return mod.task_num_ctx(kind, getattr(settings, "ollama_num_ctx", None))
    except Exception:  # noqa: BLE001 - the budget is informational
        return None


def context_budgets() -> dict:
    """Every job kind's window, for the Models page and Activity."""
    mod = _llm_shared()
    if mod is None:
        return {}
    try:
        return {str(k): int(v) for k, v in mod.CONTEXT_BUDGETS.items()}
    except Exception:  # noqa: BLE001
        return {}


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
