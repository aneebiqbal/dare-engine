"""Topics: general-purpose creator intelligence, independent of games."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from . import connectors, intelligence
from .users import current_user, require_admin

router = APIRouter()


@router.get("/admin/topics", dependencies=[Depends(require_admin)])
def admin_topics(request: Request):
    return {"items": intelligence.list_topics()}


@router.post("/admin/topics", dependencies=[Depends(require_admin)])
def create_topic(request: Request, payload: dict):
    user = current_user(request)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "name required")
    return intelligence.create_topic(
        user["id"], name,
        categories=payload.get("categories"),
        keywords=payload.get("keywords"),
        region=payload.get("region"),
        language=payload.get("language"),
    )


@router.patch("/admin/topics/{topic_id}", dependencies=[Depends(require_admin)])
def patch_topic(topic_id: str, payload: dict):
    topic = intelligence.update_topic(topic_id, **payload)
    if topic is None:
        raise HTTPException(404, "topic not found")
    return topic


@router.delete("/admin/topics/{topic_id}", dependencies=[Depends(require_admin)])
def delete_topic(topic_id: str):
    with intelligence.db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM topics WHERE id = %s RETURNING id", (topic_id,))
            if cur.fetchone() is None:
                raise HTTPException(404, "topic not found")
    return {"deleted": True}


@router.get("/admin/topics/{topic_id}", dependencies=[Depends(require_admin)])
def topic_detail(topic_id: str):
    topic = intelligence.get_topic(topic_id)
    if topic is None:
        raise HTTPException(404, "topic not found")
    return {
        "topic": topic,
        "evidence": intelligence.evidence_for(topic_id),
        "runs": intelligence.recent_runs(topic_id),
        "qualification": intelligence.qualify(topic_id),
    }


@router.post("/admin/topics/{topic_id}/research", dependencies=[Depends(require_admin)])
def research_topic(topic_id: str, request: Request, payload: dict | None = None):
    user = current_user(request)
    try:
        return intelligence.start_topic_run(
            topic_id, user, (payload or {}).get("channel_id"),
            (payload or {}).get("mode", "daily"),
            force=bool((payload or {}).get("force")),
        )
    except ValueError as exc:
        if "mode" in str(exc):
            raise HTTPException(422, str(exc))
        raise HTTPException(404, "topic not found")


@router.post("/admin/research-runs/{run_id}/resume", dependencies=[Depends(require_admin)])
def resume_research_run(run_id: str, request: Request):
    user = current_user(request)
    try:
        return intelligence.resume_topic_run(run_id, user)
    except ValueError as exc:
        if "not found" in str(exc):
            raise HTTPException(404, str(exc))
        raise HTTPException(409, str(exc))


@router.post("/admin/research-runs/{run_id}/cancel", dependencies=[Depends(require_admin)])
def cancel_research_run(run_id: str, request: Request):
    user = current_user(request)
    try:
        return intelligence.cancel_topic_run(run_id, user)
    except ValueError as exc:
        if "not found" in str(exc):
            raise HTTPException(404, str(exc))
        raise HTTPException(409, str(exc))


# `/admin/research/runs` is shadowed by the older `/admin/research/{run_id}`
# route in games.py, so the list lives under the plural `research-runs` path.
@router.get("/admin/research-runs", dependencies=[Depends(require_admin)])
def research_runs(channel_id: str | None = None):
    return {"items": intelligence.recent_runs(channel_id=channel_id)}


@router.get("/admin/research/health", dependencies=[Depends(require_admin)])
def research_health(request: Request):
    """Honest provider status: only what the connectors actually observed."""
    return {"providers": connectors.health()}


@router.get("/admin/research/quota", dependencies=[Depends(require_admin)])
def research_quota(request: Request):
    with intelligence.db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT provider, day::text, requests, units FROM provider_usage "
                "WHERE day >= current_date - 7 ORDER BY day DESC, provider"
            )
            rows = cur.fetchall()
    return {
        "defaults": {
            "youtube_search_units": 100,
            "daily_unit_budget": 10000,
            "note": "project quotas may differ; verify in Google Cloud Console",
        },
        "usage": [
            {"provider": r[0], "day": r[1], "requests": r[2], "units": r[3]}
            for r in rows
        ],
    }


@router.get("/admin/research-runs/{run_id}", dependencies=[Depends(require_admin)])
def research_run(run_id: str):
    run = intelligence.get_run(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    return run


@router.get("/topics")
def enabled_topics(request: Request):
    current_user(request)
    return {"items": intelligence.list_topics(only_enabled=True)}
