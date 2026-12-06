"""HTTP surface for skills: catalog with real execution statistics, the
benchmark, and the owner-gated improvement pipeline."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from . import evaluation, improvement, registry, stats

router = APIRouter(tags=["skills"])


def _user(request: Request) -> dict:
    from ..users import current_user

    return current_user(request)


def _admin(request: Request) -> dict:
    from ..users import require_admin

    return require_admin(request)


def _audit(user: dict, action: str, target: str, meta: dict) -> None:
    try:
        from ..users import audit

        audit(user["id"], action, "skill", target, meta)
    except Exception:  # noqa: BLE001
        pass


@router.get("/skills")
def list_skills(request: Request, days: int = 30):
    _user(request)
    return stats.catalog(max(1, min(int(days), 365)))


@router.get("/skills/{name}")
def skill_detail(name: str, request: Request):
    _user(request)
    skill = registry.get(name)
    if skill is None:
        raise HTTPException(404, "skill not registered")
    recent = []
    try:
        from .. import db

        rows = db.read(
            "SELECT version, purpose, outcome, duration_ms, model, provider_calls, error, "
            "quality, run_id, created_at FROM skill_executions WHERE skill = %s "
            "ORDER BY created_at DESC LIMIT 25", (name,))
        recent = [{"version": r[0], "purpose": r[1], "outcome": r[2], "duration_ms": r[3],
                   "model": r[4], "provider_calls": r[5], "error": r[6], "quality": r[7] or {},
                   "run_id": r[8], "at": r[9].isoformat() if r[9] else None} for r in rows]
        vrows = db.read(
            "SELECT version, status, params, parent_version, proposal, evaluation, review, "
            "created_at, activated_at FROM skill_versions WHERE skill = %s "
            "ORDER BY created_at DESC LIMIT 20", (name,))
        versions = [{"version": r[0], "status": r[1], "params": r[2] or {}, "parent": r[3],
                     "proposal": r[4], "evaluation": (r[5] or {}).get("summary"),
                     "review": r[6], "created_at": r[7].isoformat() if r[7] else None,
                     "activated_at": r[8].isoformat() if r[8] else None} for r in vrows]
    except Exception:  # noqa: BLE001 - before migration 0096
        versions = []
    cases, problem = evaluation.load_cases(name)
    return {
        **skill.public(),
        "recent_executions": recent, "versions": versions,
        "benchmark": {"cases": len(cases),
                      "train": sum(1 for c in cases if c.get("split", "train") == "train"),
                      "eval": sum(1 for c in cases if c.get("split") == "eval"),
                      "problem": problem},
    }


@router.post("/admin/skills/{name}/evaluate")
def skill_evaluate(name: str, request: Request):
    """Run the fixed eval split against the active version (recorded as
    purpose=evaluation executions)."""
    user = _admin(request)
    if registry.get(name) is None:
        raise HTTPException(404, "skill not registered")
    result = evaluation.evaluate(name, None, split="eval", record=True)
    _audit(user, "skill.evaluate", name, {"accuracy": result.get("accuracy")})
    return result


@router.get("/admin/skills/improvement")
def skill_improvement(request: Request, days: int = 30):
    _admin(request)
    return {"items": improvement.detect(None, max(1, min(int(days), 365)))}


@router.post("/admin/skills/{name}/proposals")
def skill_propose(name: str, request: Request, payload: dict | None = None):
    user = _admin(request)
    try:
        result = improvement.propose(name, user["id"], int((payload or {}).get("days") or 30))
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    _audit(user, "skill.propose", name, {k: result.get(k) for k in ("version", "status", "proposed")})
    return result


@router.post("/admin/skills/{name}/versions/{version}/activate")
def skill_activate(name: str, version: str, request: Request, payload: dict | None = None):
    user = _admin(request)
    if not (payload or {}).get("confirm"):
        raise HTTPException(422, "activation needs explicit owner confirmation: {\"confirm\": true}")
    try:
        result = improvement.activate(name, version, user["id"])
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except PermissionError as exc:
        raise HTTPException(409, str(exc))
    _audit(user, "skill.activate", name, {"version": version})
    return result


@router.post("/admin/skills/{name}/versions/{version}/reject")
def skill_reject(name: str, version: str, request: Request):
    user = _admin(request)
    try:
        result = improvement.reject(name, version, user["id"])
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    _audit(user, "skill.reject", name, {"version": version})
    return result


@router.post("/admin/skills/{name}/rollback")
def skill_rollback(name: str, request: Request):
    user = _admin(request)
    try:
        result = improvement.rollback(name, user["id"])
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    _audit(user, "skill.rollback", name, result)
    return result
