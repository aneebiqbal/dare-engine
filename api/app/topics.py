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


# --- topic workspaces and audience problem maps (round 4, agent C) ------------------
# A channel's topic workspaces are its interests (channel_interests, one per
# subject: "Video editing", "AI", "Programming" ...). Each researches through
# its own channel-scoped ``topics`` row, so runs, evidence, audience problem
# maps and ideas are grouped per workspace by ``topic_id``. Creating, renaming
# and deleting a workspace uses the existing interest API
# (/me/channels/{id}/interests); these routes read the grouped results.

def _owned_channel(channel_id: str, user: dict) -> str:
    import uuid

    try:
        channel_id = str(uuid.UUID(str(channel_id)))
    except (TypeError, ValueError):
        raise HTTPException(404, "channel not found")
    if not intelligence._channel_owned(channel_id, user["id"]):
        raise HTTPException(404, "channel not found")
    return channel_id


def _workspace_rows(channel_id: str, interest_id: str | None = None) -> list[dict]:
    sql = (
        "SELECT i.id, i.label, i.question, i.status, i.topic_id, i.last_researched_at, "
        "i.priority, "
        " (SELECT row_to_json(x) FROM (SELECT r.id, r.status, r.stage, r.detail, "
        "   r.created_at, r.finished_at, r.ideas_count FROM research_runs r "
        "   WHERE r.topic_id = i.topic_id AND r.channel_id = i.channel_id "
        "   ORDER BY r.created_at DESC LIMIT 1) x) AS last_run, "
        " (SELECT count(*) FROM research_runs r WHERE r.topic_id = i.topic_id "
        "   AND r.channel_id = i.channel_id) AS runs, "
        " (SELECT count(*) FROM video_ideas v WHERE v.topic_id = i.topic_id "
        "   AND v.channel_id = i.channel_id) AS ideas, "
        " (SELECT count(*) FROM evidence_items e WHERE e.topic_id = i.topic_id) AS evidence "
        "FROM channel_interests i WHERE i.channel_id = %s"
    )
    params: list = [channel_id]
    if interest_id:
        sql += " AND i.id = %s"
        params.append(interest_id)
    sql += " ORDER BY i.priority DESC, i.created_at, i.id"
    with intelligence.db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    out = []
    for r in rows:
        out.append({
            "interest_id": str(r[0]), "label": r[1], "question": r[2], "status": r[3],
            "topic_id": str(r[4]) if r[4] else None,
            "last_researched_at": r[5].isoformat() if r[5] else None,
            "priority": r[6], "last_run": r[7], "runs": int(r[8] or 0),
            "ideas": int(r[9] or 0), "evidence": int(r[10] or 0),
        })
    return out


def _problem_summary(found: dict | None) -> dict | None:
    if not found:
        return None
    problems = found.get("problems") or []
    return {"run_id": found.get("run_id"), "created_at": found.get("created_at"),
            "problems": len(problems), "reason": found.get("reason"),
            "top": [{"id": p.get("id"), "problem": p.get("problem"), "kind": p.get("kind")}
                    for p in problems[:3]]}


@router.get("/me/channels/{channel_id}/topic-workspaces")
def topic_workspaces(channel_id: str, request: Request):
    """Every topic workspace of the channel with its latest run, counts and
    the headline of its latest audience problem map."""
    from . import audience_problems

    user = current_user(request)
    channel_id = _owned_channel(channel_id, user)
    items = _workspace_rows(channel_id)
    for item in items:
        latest = audience_problems.latest_for_topic(item["topic_id"]) if item["topic_id"] else None
        item["audience_problems"] = _problem_summary(latest)
    return {"channel_id": channel_id, "items": items}


@router.get("/me/channels/{channel_id}/topic-workspaces/{interest_id}")
def topic_workspace_intel(channel_id: str, interest_id: str, request: Request,
                          run_id: str | None = None):
    """Topic Intelligence for one workspace: the research plan, the audience
    problem map (latest run, or ``run_id``) with its evidence, and the ideas
    of this workspace with the problem each one answers (when the idea says)."""
    import uuid

    from . import audience_problems
    from .sources import plan as research_plan

    user = current_user(request)
    channel_id = _owned_channel(channel_id, user)
    try:
        interest_id = str(uuid.UUID(str(interest_id)))
    except (TypeError, ValueError):
        raise HTTPException(404, "workspace not found")
    rows = _workspace_rows(channel_id, interest_id)
    if not rows:
        raise HTTPException(404, "workspace not found")
    workspace = rows[0]
    found = None
    if run_id:
        try:
            run_id = str(uuid.UUID(str(run_id)))
        except (TypeError, ValueError):
            raise HTTPException(404, "run not found")
        found = audience_problems.map_for_run(run_id)
        if found and found.get("topic_id") != workspace["topic_id"]:
            found = None
    elif workspace["topic_id"]:
        found = audience_problems.latest_for_topic(workspace["topic_id"])
    topic = (intelligence.get_topic(workspace["topic_id"]) if workspace["topic_id"]
             else {"name": workspace["label"], "keywords": []})
    ideas = []
    if workspace["topic_id"]:
        with intelligence.db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, title, status, created_at, "
                    "to_jsonb(v)->'concept'->>'audience_problem_id' "
                    "FROM video_ideas v WHERE topic_id = %s AND channel_id = %s "
                    "ORDER BY created_at DESC LIMIT 30",
                    (workspace["topic_id"], channel_id))
                ideas = [{"id": str(r[0]), "title": r[1], "status": r[2],
                          "created_at": r[3].isoformat() if r[3] else None,
                          "audience_problem_id": r[4]} for r in cur.fetchall()]
    return {
        "workspace": workspace,
        "plan": (found or {}).get("plan") or audience_problems.compact_plan(
            research_plan.build(topic or {"name": workspace["label"]})),
        "plan_is_preview": not bool(found),
        "map": None if not found else {
            "run_id": found["run_id"], "created_at": found["created_at"],
            "problems": found["problems"], "evidence": found["evidence"],
            "reason": found["reason"],
            "stats": {k: v for k, v in (found.get("stats") or {}).items()
                      if k not in ("sweep",)},
            "sources": ((found.get("stats") or {}).get("sweep") or {}).get("sources"),
        },
        "ideas": ideas,
    }


@router.get("/me/research-runs/{run_id}/audience-problems")
def run_audience_problems(run_id: str, request: Request):
    """Contract #3 over HTTP: the persisted problem map of one run."""
    from . import audience_problems

    import uuid

    user = current_user(request)
    try:
        run_id = str(uuid.UUID(str(run_id)))
    except (TypeError, ValueError):
        raise HTTPException(404, "run not found")
    run = intelligence.get_run(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    if not run.get("channel_id") or not intelligence._channel_owned(run["channel_id"], user["id"]):
        if user.get("role") != "admin":
            raise HTTPException(404, "run not found")
    found = audience_problems.map_for_run(run_id)
    if found is None:
        return {"run_id": run_id, "problems": [], "evidence": [], "plan": None,
                "reason": "this run has no audience problem map (not reached yet, or "
                          "made before audience mapping existed)"}
    return found
