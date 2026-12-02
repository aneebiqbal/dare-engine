"""Projects: one stream/recording moving through the clip pipeline.

A project is the unit of work. Its stage is *derived* from real artifacts
(the recording, the analysis jobs, the clips and the exports), never stored, so
the dashboard cannot drift from what actually happened.

Stages, in order:

    planned → recording → imported → analyzing → clips_ready → reviewed → exported

The heavy half is the analysis queue. `POST /projects/{id}/queue` marks a
project queued and enqueues a `run_project` job; the worker runs those one at a
time (a Postgres advisory lock) so two projects never load models at once.
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db
from .users import current_user
from platforms import is_valid as platform_valid

# Every route below scopes by the signed-in user (or checks ownership), so this
# router is authenticated rather than admin-only: creators must see their own
# production work. `/admin/projects` remains the cross-user admin overview.
router = APIRouter()

STAGES = [
    "planned",
    "recording",
    "imported",
    "analyzing",
    "clips_ready",
    "reviewed",
    "exported",
]

# A flat progress number per stage, shown on the dashboard. Real work inside a
# stage (job progress, candidate counts) is returned alongside it.
STAGE_PROGRESS = {
    "planned": 0,
    "recording": 10,
    "imported": 25,
    "analyzing": 50,
    "clips_ready": 75,
    "reviewed": 90,
    "exported": 100,
}


def derive_stage(
    *,
    live: bool = False,
    recording: bool = False,
    analyzing: bool = False,
    ready_clips: int = 0,
    total_clips: int = 0,
    reviewed_clips: int = 0,
    exported: bool = False,
) -> str:
    """The project's stage from real state. Highest reached stage wins."""
    if exported:
        return "exported"
    if total_clips and reviewed_clips >= total_clips:
        return "reviewed"
    if ready_clips:
        return "clips_ready"
    if analyzing:
        return "analyzing"
    if recording:
        return "imported"
    if live:
        return "recording"
    return "planned"


_PROJECT_COLUMNS = (
    "id, user_id, name, game_id, recording_id, stream_id, vision, "
    "stage_note, queued_at, created_at, updated_at, platform, "
    "channel_id, idea_id, idea_version, script_version"
)


def _pipeline_state(row) -> dict:
    return {
        "run_id": str(row[0]), "state": row[1], "stage": row[2],
        "progress": row[3], "action": row[4], "eta_seconds": row[5],
        "remaining_seconds": row[6], "model_loaded": row[7],
        "stage_timings": row[8], "compute_path": row[9], "error": row[10],
        "no_speech": row[11],
        "created_at": row[12].isoformat() if row[12] else None,
        "finished_at": row[13].isoformat() if row[13] else None,
    }


def project_states(cur, *, where: str = "", params=(), limit: int = 50) -> list[dict]:
    """Derive live state for many projects in a fixed number of queries.

    Every project used to cost ~6 round trips; on a managed database with
    hundreds of milliseconds of latency that made the overview take 40+ seconds.
    The aggregates are fetched once per list instead.
    """
    cur.execute(
        f"SELECT {_PROJECT_COLUMNS} FROM projects {where} "
        "ORDER BY created_at DESC LIMIT %s",
        (*params, limit),
    )
    rows = cur.fetchall()
    if not rows:
        return []
    pids = [str(r[0]) for r in rows]
    rids = [str(r[4]) for r in rows if r[4]]
    sids = [str(r[5]) for r in rows if r[5]]

    analyzing: dict[str, int] = {}
    candidates: dict[str, int] = {}
    clips: dict[str, tuple[int, int, int]] = {}
    exported: dict[str, int] = {}
    pipeline_jobs: dict[str, int] = {}
    pipeline: dict[str, dict] = {}
    live: dict[str, bool] = {}

    if rids:
        cur.execute(
            "SELECT payload->>'recording_id', count(*) FROM jobs "
            "WHERE kind IN ('detect_moments', 'suggest_clips') "
            "AND state IN ('queued', 'running') "
            "AND payload->>'recording_id' = ANY(%s) GROUP BY 1", (rids,),
        )
        analyzing = {r[0]: int(r[1]) for r in cur.fetchall()}
        cur.execute(
            "SELECT recording_id, count(*) FROM studio_candidates "
            "WHERE recording_id = ANY(%s::uuid[]) GROUP BY 1", (rids,),
        )
        candidates = {str(r[0]): int(r[1]) for r in cur.fetchall()}
        # Clips are linked to the recording by the storage key the render used.
        cur.execute(
            "SELECT r.id, count(*), count(*) FILTER (WHERE c.state = 'ready'), "
            "count(*) FILTER (WHERE c.state IN ('approved', 'posted')) "
            "FROM clips c JOIN studio_recordings r ON r.storage_key = c.recording_key "
            "WHERE r.id = ANY(%s::uuid[]) GROUP BY r.id", (rids,),
        )
        clips = {str(r[0]): (int(r[1]), int(r[2]), int(r[3])) for r in cur.fetchall()}
        cur.execute(
            "SELECT r.id, count(*) FROM exports e JOIN clips c ON c.id = e.clip_id "
            "JOIN studio_recordings r ON r.storage_key = c.recording_key "
            "WHERE r.id = ANY(%s::uuid[]) GROUP BY r.id", (rids,),
        )
        exported = {str(r[0]): int(r[1]) for r in cur.fetchall()}
    if pids:
        cur.execute(
            "SELECT payload->>'project_id', count(*) FROM jobs "
            "WHERE kind = 'run_pipeline' AND state IN ('queued', 'running') "
            "AND payload->>'project_id' = ANY(%s) GROUP BY 1", (pids,),
        )
        pipeline_jobs = {r[0]: int(r[1]) for r in cur.fetchall()}
        cur.execute(
            "SELECT DISTINCT ON (project_id) id, project_id, state, stage, progress, "
            "action, eta_seconds, remaining_seconds, model_loaded, stage_timings, "
            "compute_path, error, no_speech, created_at, finished_at "
            "FROM pipeline_runs WHERE project_id = ANY(%s::uuid[]) "
            "ORDER BY project_id, created_at DESC", (pids,),
        )
        pipeline = {str(r[1]): _pipeline_state(r) for r in cur.fetchall()}
    if sids:
        cur.execute(
            "SELECT id, ended_at FROM streams WHERE id = ANY(%s::uuid[])", (sids,),
        )
        live = {str(r[0]): r[1] is None for r in cur.fetchall()}

    # Queue position comes from one ordered read of every queued project.
    cur.execute(
        "SELECT id FROM projects WHERE queued_at IS NOT NULL "
        "ORDER BY queued_at, created_at"
    )
    position = {str(r[0]): i + 1 for i, r in enumerate(cur.fetchall())}

    out: list[dict] = []
    for row in rows:
        (pid, user_id, name, game_id, recording_id, stream_id, vision,
         stage_note, queued_at, created_at, updated_at, platform,
         channel_id, idea_id, idea_version, script_version) = row
        pid = str(pid)
        recording_id = str(recording_id) if recording_id else None
        stream_id = str(stream_id) if stream_id else None
        is_analyzing = pipeline_jobs.get(pid, 0) > 0
        ready_clips = total_clips = reviewed_clips = 0
        candidates_count = 0
        is_exported = False
        if recording_id:
            is_analyzing = is_analyzing or analyzing.get(recording_id, 0) > 0
            candidates_count = candidates.get(recording_id, 0)
            total_clips, ready_clips, reviewed_clips = clips.get(
                recording_id, (0, 0, 0)
            )
            is_exported = exported.get(recording_id, 0) > 0
        stage = derive_stage(
            live=live.get(stream_id, False) if stream_id else False,
            recording=bool(recording_id),
            analyzing=is_analyzing,
            ready_clips=ready_clips,
            total_clips=total_clips,
            reviewed_clips=reviewed_clips,
            exported=is_exported,
        )
        out.append({
            "id": pid,
            "name": name,
            "game_id": str(game_id) if game_id else None,
            "recording_id": recording_id,
            "stream_id": stream_id,
            "vision": bool(vision),
            "platform": platform or "youtube_shorts",
            "channel_id": str(channel_id) if channel_id else None,
            "idea_id": str(idea_id) if idea_id else None,
            "idea_version": idea_version,
            "script_version": script_version,
            "stage": stage,
            "stage_index": STAGES.index(stage),
            "progress": STAGE_PROGRESS[stage],
            "stage_note": stage_note,
            "candidates": candidates_count,
            "clips": {"ready": ready_clips, "total": total_clips,
                      "reviewed": reviewed_clips},
            "pipeline": pipeline.get(pid),
            "queued": queued_at is not None,
            "queue_position": position.get(pid),
            "created_at": created_at.isoformat() if created_at else None,
            "updated_at": updated_at.isoformat() if updated_at else None,
        })
    return out


def project_state(cur, project_id: str) -> dict | None:
    """Derive one project's live state. Returns None when it does not exist."""
    rows = project_states(cur, where="WHERE id = %s", params=(project_id,), limit=1)
    return rows[0] if rows else None


def create_for_recording(cur, user_id: str, recording_id: str, name: str, platform: str | None = None) -> str:
    """A recording starts a project. Called by upload and SSD import."""
    cur.execute(
        "INSERT INTO projects (user_id, name, recording_id, platform) VALUES (%s, %s, %s, %s) "
        "RETURNING id",
        (user_id, name[:120] or "Untitled project", recording_id,
         platform if platform_valid(platform) else "youtube_shorts"),
    )
    return str(cur.fetchone()[0])


def create_from_idea(cur, user: dict, idea_id: str) -> tuple[str, bool]:
    """Create, or return the existing, canonical project for an approved idea.

    Idempotent: one project per idea (also enforced by a unique index), so
    repeated "Start production" clicks cannot create duplicates. The project
    records the approved idea/script version, so a later AI revision never
    silently overwrites what was approved.
    """
    cur.execute(
        "SELECT id FROM projects WHERE idea_id = %s ORDER BY created_at LIMIT 1",
        (idea_id,),
    )
    existing = cur.fetchone()
    if existing:
        return str(existing[0]), True
    cur.execute(
        "SELECT title, channel_id, platform, approved_version, current_version, "
        "owner_id, status FROM video_ideas WHERE id = %s",
        (idea_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise ValueError("idea not found")
    title, channel_id, platform, approved_version, current_version, owner_id, status = row
    if str(owner_id) != str(user["id"]) and user.get("role") != "admin":
        raise ValueError("idea not found")
    if status != "approved":
        raise ValueError("idea is not approved")
    version = approved_version if approved_version is not None else current_version
    cur.execute(
        "INSERT INTO projects (user_id, name, channel_id, idea_id, idea_version, "
        "script_version, platform) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (user["id"], (title or "Untitled production")[:120], channel_id, idea_id,
         version, version, platform if platform_valid(platform) else "youtube_long"),
    )
    return str(cur.fetchone()[0]), False


def attach_stream(cur, storage_key: str, stream_id: str) -> None:
    """Link the stream a render created back to its recording's project."""
    cur.execute(
        "UPDATE projects SET stream_id = %s, updated_at = now() "
        "WHERE recording_id = (SELECT id FROM studio_recordings WHERE storage_key = %s)",
        (stream_id, storage_key),
    )


@router.get("/projects")
def list_projects(request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            items = project_states(
                cur, where="WHERE user_id = %s", params=(user["id"],), limit=50
            )
    return {"items": [i for i in items if i]}


@router.post("/projects")
def create_project(request: Request, payload: dict):
    user = current_user(request)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "name required")
    game_id = payload.get("game_id")
    platform = payload.get("platform")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO projects (user_id, name, game_id, platform) VALUES (%s, %s, %s, %s) "
                "RETURNING id",
                (
                    user["id"], name[:120], game_id or None,
                    platform if platform_valid(platform) else "youtube_shorts",
                ),
            )
            pid = str(cur.fetchone()[0])
            state = project_state(cur, pid)
    return state


@router.post("/projects/from-idea")
def create_project_from_idea(request: Request, payload: dict):
    """Start production from an approved idea, idempotently."""
    user = current_user(request)
    idea_id = payload.get("idea_id")
    if not idea_id:
        raise HTTPException(422, "idea_id required")
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                pid, duplicate = create_from_idea(cur, user, str(idea_id))
                state = project_state(cur, pid)
    except ValueError as exc:
        raise HTTPException(404 if "not found" in str(exc) else 409, str(exc))
    return {**state, "duplicate": duplicate}


@router.get("/projects/{project_id}")
def get_project(request: Request, project_id: str):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM projects WHERE id = %s", (project_id,))
            row = cur.fetchone()
            if row is None or str(row[0]) != str(user["id"]):
                raise HTTPException(404, "project not found")
            state = project_state(cur, project_id)
    return state


@router.post("/projects/{project_id}/attach")
def attach(request: Request, project_id: str, payload: dict):
    """Attach a studio recording to a project (one recording = one project)."""
    user = current_user(request)
    recording_id = payload.get("recording_id")
    if not recording_id:
        raise HTTPException(422, "recording_id required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM projects WHERE id = %s", (project_id,))
            row = cur.fetchone()
            if row is None or str(row[0]) != str(user["id"]):
                raise HTTPException(404, "project not found")
            cur.execute(
                "SELECT user_id FROM studio_recordings WHERE id = %s", (recording_id,)
            )
            rec = cur.fetchone()
            if rec is None or str(rec[0]) != str(user["id"]):
                raise HTTPException(404, "recording not found")
            cur.execute(
                "UPDATE projects SET recording_id = %s, stage_note = NULL, "
                "updated_at = now() WHERE id = %s",
                (recording_id, project_id),
            )
            state = project_state(cur, project_id)
    return state


@router.post("/projects/{project_id}/vision")
def set_vision(request: Request, project_id: str, payload: dict):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM projects WHERE id = %s", (project_id,))
            row = cur.fetchone()
            if row is None or str(row[0]) != str(user["id"]):
                raise HTTPException(404, "project not found")
            cur.execute(
                "UPDATE projects SET vision = %s, updated_at = now() WHERE id = %s",
                (bool(payload.get("vision")), project_id),
            )
            state = project_state(cur, project_id)
    return state


@router.post("/projects/{project_id}/queue")
def queue(request: Request, project_id: str, payload: dict | None = None):
    """Mark the project queued and enqueue one analysis run.

    The worker claims the oldest queued project under an advisory lock, so two
    projects never analyse (and never load models) at the same time.
    """
    user = current_user(request)
    payload = payload or {}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id, queued_at FROM projects WHERE id = %s", (project_id,))
            row = cur.fetchone()
            if row is None or str(row[0]) != str(user["id"]):
                raise HTTPException(404, "project not found")
            if "vision" in payload:
                cur.execute(
                    "UPDATE projects SET vision = %s WHERE id = %s",
                    (bool(payload["vision"]), project_id),
                )
            if platform_valid(payload.get("platform")):
                cur.execute(
                    "UPDATE projects SET platform = %s WHERE id = %s",
                    (payload["platform"], project_id),
                )
            cur.execute(
                "UPDATE projects SET queued_at = now(), updated_at = now() WHERE id = %s",
                (project_id,),
            )
            # One active analysis per project: a repeated click (or a retry
            # after a reconnect) must not enqueue a second heavy job.
            cur.execute(
                "SELECT 1 FROM jobs WHERE kind = 'run_project' "
                "AND payload->>'project_id' = %s AND state IN ('queued', 'running') "
                "LIMIT 1",
                (project_id,),
            )
            already = cur.fetchone() is not None
            if not already:
                cur.execute(
                    "INSERT INTO jobs (kind, payload, idempotency_key) "
                    "VALUES ('run_project', %s, %s)",
                    (
                        json.dumps({"project_id": project_id}),
                        f"run-project:{project_id}:{uuid.uuid4().hex}",
                    ),
                )
            state = project_state(cur, project_id)
    return {"queued": True, "project_id": project_id, "state": state}


@router.delete("/projects/{project_id}")
def delete_project(request: Request, project_id: str):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM projects WHERE id = %s AND user_id = %s RETURNING id",
                (project_id, user["id"]),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "project not found")
    return {"deleted": True}


@router.get("/platforms")
def list_platforms():
    """The shared platform registry. Adding a target is a data change here."""
    from platforms import public_list

    return {"items": public_list(), "default": "youtube_shorts"}
