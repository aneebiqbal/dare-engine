"""Mission 023 — durable production actions the Brain can actually perform.

The Brain's projection (``production_brain``) says what is true and what happens
next. This module is the work behind that sentence: one authorized, idempotent
action row per step, executed by the existing durable runner (the research
worker's ``production`` pool), with the job's retry, cancellation and failure
semantics.

Every runner uses an existing capability. Nothing here is a second scheduler:
the job is claimed by the same runner that claims research and scripts, under
the same contract, with the same fencing.
"""
from __future__ import annotations

import hashlib
import json
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db, production_brain, research_worker
from .ideas import load_for_viewer
from .users import current_user

router = APIRouter(tags=["production-actions"])


class Blocked(RuntimeError):
    """A real requirement is missing. Retrying cannot help."""


# Each action: who can start it, whether it needs the creative model, and the
# runner. ``automatic`` is the Brain's authority boundary: it may prepare work,
# never approve, publish or record on the creator's behalf.
ACTIONS: dict[str, dict] = {
    "prepare_demonstration": {
        "label": "Prepare the demonstration",
        "automatic": True, "requires_model": True, "run": "_prepare_demonstration",
    },
    "validate_demonstration": {
        "label": "Validate the demonstration",
        "automatic": True, "requires_model": False, "run": "_validate_demonstration",
    },
    "repair_demonstration": {
        "label": "Repair the demonstration",
        "automatic": True, "requires_model": True, "run": "_repair_demonstration",
    },
    "prepare_recording": {
        "label": "Prepare the recording direction",
        "automatic": True, "requires_model": False, "run": "_prepare_recording",
    },
    "analyse_footage": {
        "label": "Analyse the footage",
        "automatic": True, "requires_model": False, "run": "_analyse_footage",
    },
    "prepare_treatment": {
        "label": "Prepare the treatment",
        "automatic": True, "requires_model": False, "run": "_prepare_treatment",
    },
    "prepare_narration": {
        "label": "Prepare narration suggestions",
        "automatic": True, "requires_model": False, "run": "_prepare_narration",
    },
    "prepare_edit": {
        "label": "Prepare the editing proposal",
        "automatic": True, "requires_model": False, "run": "_prepare_edit",
    },
    # The creator's own steps. They are listed so the boundary is explicit: the
    # Brain names them, but only the creator can start them.
    "approve_demonstration": {"label": "Review the demonstration", "automatic": False},
    "record": {"label": "Record it", "automatic": False},
    "review_draft": {"label": "Review the draft", "automatic": False},
    "export": {"label": "Export the video", "automatic": False},
    "published": {"label": "This video is finished", "automatic": False},
}


def _idea_row(cur, idea_id: str) -> dict:
    cur.execute(
        "SELECT id, owner_id, channel_id, title, concept, script, updated_at "
        "FROM video_ideas WHERE id = %s", (idea_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, "idea not found")
    return {"id": str(row[0]), "owner_id": str(row[1]), "channel_id": row[2],
            "title": row[3], "concept": row[4] or {}, "script": row[5] or {},
            "updated_at": row[6].isoformat()}


def _revision(cur, idea: dict) -> str:
    """A stable identity for the inputs this action read."""
    cur.execute("SELECT count(*), max(created_at) FROM workshop_versions WHERE idea_id = %s",
                (idea["id"],))
    workshop = cur.fetchone()
    cur.execute("SELECT count(*) FROM idea_recordings WHERE idea_id = %s", (idea["id"],))
    recordings = int(cur.fetchone()[0])
    cur.execute("SELECT count(*), max(updated_at) FROM drafts WHERE idea_id = %s", (idea["id"],))
    drafts = cur.fetchone()
    raw = "|".join([str(idea.get("updated_at") or ""), str(workshop[0]), str(workshop[1]),
                    str(recordings), str(drafts[0]), str(drafts[1])])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _row(cur, action_id: str) -> dict:
    cur.execute(
        "SELECT id, user_id, idea_id, action, input_revision, state, attempts, "
        "job_id, result, error, created_at, updated_at "
        "FROM production_actions WHERE id = %s", (action_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, "action not found")
    return {"id": str(row[0]), "user_id": str(row[1]), "idea_id": str(row[2]) if row[2] else None,
            "action": row[3], "input_revision": row[4], "state": row[5],
            "attempts": row[6], "job_id": str(row[7]) if row[7] else None,
            "result": row[8], "error": row[9],
            "created_at": row[10].isoformat(), "updated_at": row[11].isoformat()}


def enqueue(user: dict, idea: dict, action: str | None = None) -> dict:
    """Queue the next automatic action, or the named one, exactly once."""
    with db.session() as conn:
        with conn.cursor() as cur:
            state = production_brain.state_for_idea(cur, idea)
            action = action or state["next_action"]["id"]
            spec = ACTIONS.get(action)
            if spec is None:
                raise HTTPException(422, f"unknown production action: {action}")
            if not spec["automatic"]:
                raise HTTPException(
                    409, "this step needs the creator; the Brain will not do it for them")
            revision = _revision(cur, idea)
            key = f"prod:{idea['id']}:{action}:{revision}"
            cur.execute(
                "SELECT id FROM production_actions WHERE idempotency_key = %s", (key,))
            existing = cur.fetchone()
            if existing:
                return _row(cur, str(existing[0]))
            cur.execute(
                "INSERT INTO production_actions "
                "(user_id, idea_id, action, input_revision, idempotency_key) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (user["id"], idea["id"], action, revision, key))
            action_id = str(cur.fetchone()[0])
            job_id = research_worker.enqueue(
                cur, research_worker.KIND_PRODUCTION,
                {"action_id": action_id, "user_id": user["id"], "idea_id": idea["id"],
                 "action": action, "input_revision": revision},
                key)
            cur.execute("UPDATE production_actions SET job_id = %s WHERE id = %s",
                        (job_id, action_id))
            return _row(cur, action_id)


def auto_prepare(user: dict, idea_ids: list[str], limit: int = 3) -> list[dict]:
    """Queue the next automatic production action for the strongest ideas.

    Mission 031/031.1: a qualified idea must not wait for the creator to
    navigate to the Workshop. The Brain walks the canonical chain —
    demonstration, then analysis, treatment, narration and edit once footage
    exists — and queues whatever the creator's step is not. The creator still
    approves, records, reviews and exports; the Brain never does those for
    them. The resource admission in the runner still applies, so a machine
    that cannot run the creative model defers rather than failing. Idempotent
    per input revision and owner-scoped.
    """
    queued: list[dict] = []
    for idea_id in list(idea_ids or [])[:max(0, int(limit))]:
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT title, concept, script FROM video_ideas "
                        "WHERE id = %s AND owner_id = %s",
                        (idea_id, user["id"]))
                    row = cur.fetchone()
                    if not row:
                        continue
                    idea = {"id": idea_id, "title": row[0] or "",
                            "concept": row[1] or {}, "script": row[2] or {}}
                    state = production_brain.state_for_idea(cur, idea)
            if not (state["next_action"] or {}).get("automatic"):
                continue
            queued.append(enqueue(user, idea, state["next_action"]["id"]))
        except Exception:  # noqa: BLE001 - one idea never stops the others
            continue
    return queued


def cancel(user: dict, action_id: str) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _row(cur, action_id)
            if row["user_id"] != user["id"]:
                raise HTTPException(404, "action not found")
            if row["state"] not in ("queued", "running"):
                raise HTTPException(409, "only a queued or running action can be cancelled")
            cur.execute(
                "UPDATE production_actions SET state = 'cancelled', updated_at = now() "
                "WHERE id = %s", (action_id,))
            cur.execute(
                "UPDATE jobs SET state = 'cancelled', locked_by = NULL, updated_at = now() "
                "WHERE id = %s AND state IN ('queued', 'running')", (row["job_id"],))
            return _row(cur, action_id)


def list_actions(user: dict, idea_id: str | None = None) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            if idea_id:
                cur.execute(
                    "SELECT id FROM production_actions WHERE user_id = %s AND idea_id = %s "
                    "ORDER BY created_at DESC LIMIT 50", (user["id"], idea_id))
            else:
                cur.execute(
                    "SELECT id FROM production_actions WHERE user_id = %s "
                    "ORDER BY created_at DESC LIMIT 50", (user["id"],))
            return [_row(cur, str(r[0])) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Runners
# ---------------------------------------------------------------------------

def _prepare_demonstration(user: dict, idea: dict, payload: dict) -> dict:
    from . import workshop

    try:
        html, meta = workshop.generate(user, workshop.concept_of(idea),
                                        title=idea.get("title"))
    except Exception as exc:  # noqa: BLE001 - the model's absence is a real block
        if getattr(exc, "status_code", None) == 503:
            raise Blocked("the creative model is unavailable: no local device is online") from exc
        raise
    with db.session() as conn:
        with conn.cursor() as cur:
            # preview_token is NOT NULL and is the capability URL the sandbox is
            # served from; without it the automatic preparation inserted an
            # unusable row and failed the action.
            version_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO workshop_versions "
                "(id, idea_id, user_id, html, kind, approved, preview_token) "
                "VALUES (%s, %s, %s, %s, 'generate', false, %s) RETURNING id",
                (version_id, idea["id"], user["id"], html,
                 workshop._token(version_id)))
            version_id = str(cur.fetchone()[0])
    return {"version_id": version_id, "gates": meta.get("gates") or [],
            "bytes": len(html)}


def _validate_demonstration(user: dict, idea: dict, payload: dict) -> dict:
    from . import workshop

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, html FROM workshop_versions WHERE idea_id = %s "
                "ORDER BY created_at DESC LIMIT 1", (idea["id"],))
            row = cur.fetchone()
    if not row:
        raise Blocked("no demonstration has been prepared yet")
    gates = (workshop.validate_demo(row[1])
             + workshop.validate_concept_demo(row[1], idea.get("concept") or {},
                                              idea.get("title")))
    return {"version_id": str(row[0]), "gates": gates, "ok": not gates}


def _repair_demonstration(user: dict, idea: dict, payload: dict) -> dict:
    from . import workshop

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, html FROM workshop_versions WHERE idea_id = %s "
                "ORDER BY created_at DESC LIMIT 1", (idea["id"],))
            row = cur.fetchone()
    if not row:
        raise Blocked("no demonstration has been prepared yet")
    gates = (workshop.validate_demo(row[1])
             + workshop.validate_concept_demo(row[1], idea.get("concept") or {},
                                              idea.get("title")))
    if not gates:
        return {"version_id": str(row[0]), "repaired": False, "gates": []}
    try:
        html, meta = workshop.generate(user, workshop.concept_of(idea),
                                        previous_html=row[1], title=idea.get("title"))
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", None) == 503:
            raise Blocked("the creative model is unavailable: no local device is online") from exc
        raise
    with db.session() as conn:
        with conn.cursor() as cur:
            version_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO workshop_versions "
                "(id, idea_id, user_id, html, kind, approved, preview_token) "
                "VALUES (%s, %s, %s, %s, 'repair', false, %s) RETURNING id",
                (version_id, idea["id"], user["id"], html,
                 workshop._token(version_id)))
            version_id = str(cur.fetchone()[0])
    return {"version_id": version_id, "repaired": True,
            "before": gates, "after": meta.get("gates") or []}


def _prepare_recording(user: dict, idea: dict, payload: dict) -> dict:
    from . import invention_package

    package = invention_package.invention_package(idea, None)
    return {"package": package}


def _analyse_footage(user: dict, idea: dict, payload: dict) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id, r.storage_key FROM idea_recordings ir "
                "JOIN studio_recordings r ON r.id = ir.recording_id "
                "WHERE ir.idea_id = %s ORDER BY ir.created_at DESC LIMIT 1", (idea["id"],))
            row = cur.fetchone()
            if not row:
                raise Blocked("no recording is attached to this idea yet")
            recording_id, key = str(row[0]), row[1]
            cur.execute(
                "INSERT INTO jobs (kind, payload, idempotency_key) "
                "VALUES ('detect_moments', %s, %s) ON CONFLICT (idempotency_key) DO NOTHING "
                "RETURNING id",
                (json.dumps({"recording_id": recording_id, "storage_key": key, "top_n": 6}),
                 f"detect:{recording_id}:m023"))
            job = cur.fetchone()
    return {"recording_id": recording_id, "detect_job": str(job[0]) if job else None,
            "state": "queued" if job else "already queued"}


def _prepare_treatment(user: dict, idea: dict, payload: dict) -> dict:
    from . import treatment

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT transcript, moments FROM studio_recordings r "
                "JOIN idea_recordings ir ON ir.recording_id = r.id "
                "WHERE ir.idea_id = %s ORDER BY ir.created_at DESC LIMIT 1", (idea["id"],))
            row = cur.fetchone()
    context = {"idea": idea, "transcript": (row[0] if row else None),
               "moments": (row[1] if row else None), "platform": "youtube_long",
               "aspect": "16:9"}
    return treatment.propose(context)


def _prepare_narration(user: dict, idea: dict, payload: dict) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT transcript FROM studio_recordings r "
                "JOIN idea_recordings ir ON ir.recording_id = r.id "
                "WHERE ir.idea_id = %s ORDER BY ir.created_at DESC LIMIT 1", (idea["id"],))
            row = cur.fetchone()
    transcript = (row[0] if row else None) or {}
    segments = transcript.get("segments") if isinstance(transcript, dict) else None
    if not segments:
        raise Blocked("no transcript yet: the footage must be analysed first")
    lines = []
    for seg in segments[:6]:
        text = str(seg.get("text") or "").strip()
        if len(text) < 12:
            continue
        lines.append({"start": round(float(seg.get("start") or 0), 2),
                      "text": " ".join(text.split()[:14])})
    if not lines:
        raise Blocked("the transcript has no usable spoken line yet")
    return {"lines": lines, "basis": "the real transcript; trimmed, not rewritten"}


def _prepare_edit(user: dict, idea: dict, payload: dict) -> dict:
    from . import draft

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id, r.filename, r.duration_seconds FROM studio_recordings r "
                "JOIN idea_recordings ir ON ir.recording_id = r.id "
                "WHERE ir.idea_id = %s ORDER BY ir.created_at DESC LIMIT 1", (idea["id"],))
            row = cur.fetchone()
    if not row:
        raise Blocked("no recording is attached to this idea yet")
    source = {"recording_id": str(row[0]), "filename": row[1],
              "duration_seconds": float(row[2] or 0)}
    plan = draft.plan_from_idea(idea, idea.get("script"), source)
    return {"plan": plan, "items": len(plan.get("items") or []),
            "missing": plan.get("missing") or []}


_RUNNERS = {
    "_prepare_demonstration": _prepare_demonstration,
    "_validate_demonstration": _validate_demonstration,
    "_repair_demonstration": _repair_demonstration,
    "_prepare_recording": _prepare_recording,
    "_analyse_footage": _analyse_footage,
    "_prepare_treatment": _prepare_treatment,
    "_prepare_narration": _prepare_narration,
    "_prepare_edit": _prepare_edit,
}


def execute(job_id: str, payload: dict) -> bool:
    """Run one claimed production action. Called by the durable runner."""
    action_id = str((payload or {}).get("action_id") or "")
    if not action_id:
        return True
    with db.session(direct=True) as conn:
        with conn.cursor() as cur:
            row = _row(cur, action_id)
            if row["state"] != "queued":
                return True
            cur.execute(
                "UPDATE production_actions SET state = 'running', attempts = attempts + 1, "
                "updated_at = now() WHERE id = %s", (action_id,))
    spec = ACTIONS.get(row["action"])
    if spec is None:
        with db.session(direct=True) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE production_actions SET state = 'failed', "
                            "error = %s, updated_at = now() WHERE id = %s",
                            (f"unknown action {row['action']}", action_id))
        return True
    with db.session(direct=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, angle, concept, script, editorial "
                        "FROM video_ideas WHERE id = %s", (row["idea_id"],))
            idea_row = cur.fetchone()
            cur.execute("SELECT id FROM users WHERE id = %s", (row["user_id"],))
            user_row = cur.fetchone()
    if not idea_row or not user_row:
        with db.session(direct=True) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE production_actions SET state = 'failed', "
                            "error = 'the idea or its owner no longer exists', "
                            "updated_at = now() WHERE id = %s", (action_id,))
        return True
    idea = {"id": str(idea_row[0]), "title": idea_row[1] or "",
            "angle": idea_row[2] or "", "concept": idea_row[3] or {},
            "script": idea_row[4] or {}, "editorial": idea_row[5] or {}}
    user = {"id": str(user_row[0])}
    try:
        result = _RUNNERS[spec["run"]](user, idea, payload)
        state, error = "done", None
    except Blocked as exc:
        result, state, error = None, "blocked", str(exc)
    except Exception as exc:  # noqa: BLE001 - recorded, then retried by the job
        result, state, error = None, "failed", f"{type(exc).__name__}: {exc}"
    with db.session(direct=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE production_actions SET state = %s, result = %s, error = %s, "
                "updated_at = now() WHERE id = %s",
                (state, json.dumps(result) if result is not None else None,
                 error, action_id))
    if state == "failed":
        raise RuntimeError(error)
    return True


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/execution/ideas/{idea_id}/brain/next")
def brain_next(idea_id: str, request: Request, payload: dict | None = None):
    """Ask the Brain to do the next automatic step. It never approves or records."""
    user, idea = load_for_viewer(request, idea_id)
    action = (payload or {}).get("action")
    return enqueue(user, idea, action)


@router.get("/execution/ideas/{idea_id}/actions")
def idea_actions(idea_id: str, request: Request):
    user, idea = load_for_viewer(request, idea_id)
    return {"items": list_actions(user, idea_id)}


@router.post("/execution/actions/{action_id}/cancel")
def cancel_action(action_id: str, request: Request):
    return cancel(current_user(request), action_id)

@router.get("/execution/brain/activity")
def brain_activity(request: Request):
    """The active video, its real chain, and the actions the Brain has queued.

    One read for the Brain page: no invented progress, no fake reasoning. An
    action's elapsed time is measured from its own timestamps.
    """
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM video_ideas WHERE owner_id = %s "
                "ORDER BY updated_at DESC LIMIT 1", (user["id"],))
            row = cur.fetchone()
            if not row:
                return {"idea": None, "state": None, "actions": []}
            idea_id = str(row[0])
            cur.execute("SELECT id, title, concept, script FROM video_ideas WHERE id = %s",
                        (idea_id,))
            idea_row = cur.fetchone()
            idea = {"id": idea_id, "title": idea_row[1],
                    "concept": idea_row[2] or {}, "script": idea_row[3] or {}}
            state = production_brain.state_for_idea(cur, idea)
            actions = list_actions(user, idea_id)
    return {"idea": {"id": idea_id, "title": idea["title"]}, "state": state,
            "actions": actions}
