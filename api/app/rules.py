"""Platform Intelligence API: versioned rules, publication and evaluation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from . import platform_rules
from .users import current_user, require_admin

router = APIRouter()


@router.get("/platform-rules")
def public_rules(request: Request):
    """Published rules with sources and review state — what the UI explains."""
    return {"items": platform_rules.list_versions(status="published")}


@router.get("/admin/platform-rules", dependencies=[Depends(require_admin)])
def admin_rules(request: Request):
    return {
        "items": platform_rules.list_versions(),
        "statuses": list(platform_rules.STATUSES),
        "enforcement_types": list(platform_rules.ENFORCEMENT),
    }


@router.post("/admin/platform-rules", dependencies=[Depends(require_admin)])
def create_rule(request: Request, payload: dict):
    user = current_user(request)
    try:
        return platform_rules.create_draft(user["id"], **payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/admin/platform-rules/{rule_id}/versions", dependencies=[Depends(require_admin)])
def propose_version(rule_id: str, payload: dict):
    if platform_rules.get_rule(rule_id) is None:
        raise HTTPException(404, "rule not found")
    if not payload.get("statement"):
        raise HTTPException(422, "statement required")
    fields = {
        "statement": payload.get("statement"),
        "evidence_level": payload.get("evidence_level", "E"),
        "source_urls": payload.get("source_urls") or [],
        "verified_at": payload.get("verified_at"),
        "review_due_at": payload.get("review_due_at"),
        "applicability": payload.get("applicability") or {},
        "default_weight": payload.get("default_weight", 1.0),
        "configurable_weight": payload.get("configurable_weight", 1.0),
        "enforcement_type": payload.get("enforcement_type", "EDITORIAL_GUIDELINE"),
        "limitations": payload.get("limitations"),
        "change_note": payload.get("change_note", "proposed edit"),
    }
    # A proposal is a new draft version on the same stable identity.
    with platform_rules.db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT slug, platform, format, category FROM platform_rules WHERE id = %s",
                (rule_id,),
            )
            row = cur.fetchone()
            slug, platform, format_, category = row
    created = platform_rules.create_draft(
        None, slug=slug, platform=platform, format=format_, category=category, **fields
    )
    return created


@router.post("/admin/platform-rules/{rule_id}/publish", dependencies=[Depends(require_admin)])
def publish(rule_id: str, payload: dict | None = None):
    if platform_rules.get_rule(rule_id) is None:
        raise HTTPException(404, "rule not found")
    try:
        return platform_rules.publish(
            rule_id, (payload or {}).get("change_note")
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/admin/platform-rules/{rule_id}/versions", dependencies=[Depends(require_admin)])
def rule_versions(rule_id: str):
    if platform_rules.get_rule(rule_id) is None:
        raise HTTPException(404, "rule not found")
    items = [
        v for v in platform_rules.list_versions()
        if v["rule_id"] == rule_id
    ]
    return {"rule": platform_rules.get_rule(rule_id), "items": items}


@router.post("/admin/platform-rules/evaluate", dependencies=[Depends(require_admin)])
def evaluate(payload: dict):
    versions = platform_rules.evaluate(
        payload.get("subject_type"),
        payload.get("subject_id"),
        platform=payload.get("platform"),
        format=payload.get("format"),
        decision=payload.get("decision", "applied"),
    )
    return {
        "applied": [
            {"slug": v["slug"], "version": v["version"],
             "enforcement_type": v["enforcement_type"]}
            for v in versions
        ]
    }


@router.get("/admin/platform-rule-evaluations", dependencies=[Depends(require_admin)])
def evaluations(subject_type: str | None = None, subject_id: str | None = None):
    return {"items": platform_rules.evaluations_for(subject_type, subject_id)}
