"""Admin model manager: the real local engine, never a fake gauge.

The host bridge (`local/mlx_bridge.py`) owns Ollama and MLX. This router proxies
it so the Models page can show every local model, pull with progress, unload or
free all, and read live memory. When the bridge is down the page says so.
"""
from __future__ import annotations

import json
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request

from .config import settings
from .keys import resolve
from .users import require_admin

router = APIRouter(dependencies=[Depends(require_admin)])
BRIDGE = settings.model_bridge_url.rstrip("/")


def _get(path: str, timeout: float = 10):
    try:
        with urllib.request.urlopen(BRIDGE + path, timeout=timeout) as resp:
            return json.loads(resp.read()), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _post(path: str, payload: dict, timeout: float = 60):
    req = urllib.request.Request(
        BRIDGE + path,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read()), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _usage_by_model() -> dict:
    """What the installed models have actually been used for, from ai_usage.

    Count, tokens, last use, mean latency and fallback rate per model over the
    last 30 days — real usage, so the page can show which model is doing the
    work and what it cost, rather than which one is merely installed.
    """
    from . import db

    rows = db.read(
        "SELECT model, count(*), COALESCE(sum(prompt_tokens + completion_tokens), 0), "
        "max(created_at)::text, "
        "COALESCE(round(avg(latency_ms)), 0), "
        "COALESCE(round(avg(prompt_tokens)), 0), "
        "COALESCE(round(avg(completion_tokens)), 0), "
        "COALESCE(round(100.0 * count(*) FILTER (WHERE fallback) / nullif(count(*), 0)), 0) "
        "FROM ai_usage WHERE created_at > now() - interval '30 days' "
        "GROUP BY model", ()) or []
    return {
        r[0]: {"calls": int(r[1] or 0), "tokens": int(r[2] or 0),
               "last_used": r[3], "mean_latency_ms": int(r[4] or 0),
               "mean_prompt_tokens": int(r[5] or 0),
               "mean_completion_tokens": int(r[6] or 0),
               "fallback_pct": int(r[7] or 0)}
        for r in rows if r[0]
    }


@router.get("/admin/models")
def models(request: Request):
    from .settings_store import get as stored
    from . import model_router

    engine, error = _get("/models")
    provider = stored("llm_provider") or settings.llm_provider
    base_url = stored("llm_base_url") or settings.llm_base_url
    model = stored("llm_model") or settings.llm_model
    registry = model_router.registry()
    known = registry.get("models") or {}
    installed = [m.get("name") for m in ((engine or {}).get("ollama", {}) or {}).get("models", [])]
    usage = _usage_by_model()
    # What the router would pick right now, per job kind, so the page shows the
    # live assignment rather than a static wish.
    assignments = []
    for kind, capability in (registry.get("kind_capability") or {}).items():
        # The live choice, not a default-assumes-36-GB wish: the same path the
        # pipeline takes, with the memory actually free and the models actually
        # resident, so the page cannot claim a model the machine cannot run.
        chosen = model_router.for_stage(kind)
        assignments.append({"kind": kind, "capability": capability,
                            "model": chosen,
                            "context": model_router.context_budget(kind)})
    inventory = {}
    for name in sorted(set(known) | set(installed)):
        entry = dict(known.get(name, {}))
        footprint = entry.get("footprint_gb")
        inventory[name] = {
            **entry,
            "installed": name in installed,
            "usage": usage.get(name),
            # What loading it actually costs, and whether that number was
            # measured or estimated (the router grosses up unmeasured models).
            "footprint_gb": (model_router.footprint_gb(entry) if entry else None),
            "footprint_measured": isinstance(footprint, (int, float)),
        }
    return {
        "bridge": "up" if error is None else "down",
        "error": error,
        "provider": {
            "llm_provider": provider,
            "llm_model": model,
            "llm_base_url": base_url,
            "configured": bool(provider == "openai" and base_url and model and resolve("llm")),
            "asr": "mlx" if settings.mlx_whisper_url else "cpu",
            "mlx_model": settings.mlx_whisper_model,
            "vision_model": settings.vision_model,
        },
        "engine": engine,
        # The definitive inventory: what the registry claims, what is actually
        # installed here, what loading it really costs, and what each model has
        # actually been used for.
        "inventory": inventory,
        "assignments": sorted(assignments, key=lambda a: a["kind"]),
        "profiles": model_router.profiles(),
        # The context window each job kind is allowed, and the configured
        # default for anything unlisted. Exposed so Activity can show the real
        # allocation instead of Ollama's 65,536 default.
        "context_budgets": model_router.context_budgets(),
        "context_default": settings.ollama_num_ctx,
        # Why the assignments are what they are: the memory actually free and
        # the models actually resident, measured just now.
        "router": {
            "available_gb": model_router.measure_available_gb(),
            "resident_models": list(model_router.resident_models()),
        },
    }


@router.post("/admin/models/pull")
def pull(request: Request, payload: dict):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "name required")
    task, error = _post("/models/pull", {"name": name})
    if error:
        raise HTTPException(502, error)
    return task


@router.get("/admin/models/pull/{task_id}")
def pull_status(request: Request, task_id: str):
    task, error = _get(f"/models/pull/{task_id}")
    if error:
        raise HTTPException(502, error)
    return task or {"error": "unknown task"}


@router.post("/admin/models/unload")
def unload(request: Request, payload: dict):
    name = (payload.get("name") or "").strip()
    result, error = _post("/models/unload", {"name": name})
    if error:
        raise HTTPException(502, error)
    return result


@router.post("/admin/models/free")
def free_all(request: Request):
    result, error = _post("/models/free", {})
    if error:
        raise HTTPException(502, error)
    return result
