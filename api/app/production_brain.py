"""The proactive production Brain: what is true, and what happens next.

Mission 022.1. The Brain is only useful if it reflects the creator's real
production state. This module derives one honest chain from persisted records
only — the selected idea, its Workshop versions, its recordings and their
analysis, its voiceovers and its drafts — and names the single next action the
creator or the Brain can take. It never invents a stage: a missing transcript
stays missing, an unapproved demonstration stays unapproved, and a draft that
has not been rendered stays unrendered.

Nothing here performs work. It is the projection the Brain page and the
completion-first scheduler read, so the two can never disagree.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import db
from .ideas import load_for_viewer
from .users import current_user

router = APIRouter(tags=["production-brain"])


def _last_workshop(cur, idea_id: str) -> dict | None:
    cur.execute(
        "SELECT id, kind, approved, instruction IS NOT NULL, created_at "
        "FROM workshop_versions WHERE idea_id = %s ORDER BY created_at DESC LIMIT 1",
        (idea_id,))
    row = cur.fetchone()
    if not row:
        return None
    return {"id": str(row[0]), "kind": row[1], "approved": bool(row[2]),
            "revised": bool(row[3]), "created_at": row[4].isoformat()}


def _recordings(cur, idea_id: str) -> list[dict]:
    cur.execute(
        "SELECT r.id, r.duration_seconds, r.transcript IS NOT NULL, "
        "r.moments IS NOT NULL, ir.kind, ir.created_at "
        "FROM idea_recordings ir JOIN studio_recordings r ON r.id = ir.recording_id "
        "WHERE ir.idea_id = %s ORDER BY ir.created_at DESC",
        (idea_id,))
    return [{"id": str(r[0]), "duration_seconds": float(r[1] or 0),
             "transcript": bool(r[2]), "moments": bool(r[3]),
             "kind": r[4], "created_at": r[5].isoformat()} for r in cur.fetchall()]


def _last_draft(cur, idea_id: str) -> dict | None:
    cur.execute(
        "SELECT id, state, duration_seconds, video_key IS NOT NULL, created_at "
        "FROM drafts WHERE idea_id = %s ORDER BY created_at DESC LIMIT 1",
        (idea_id,))
    row = cur.fetchone()
    if not row:
        return None
    return {"id": str(row[0]), "state": row[1],
            "duration_seconds": float(row[2] or 0) if row[2] else None,
            "exported": bool(row[3]), "created_at": row[4].isoformat()}


def preparation(chain: dict, idea: dict) -> dict:
    """The canonical preparation contract for recording.

    ``script_state=ready`` alone is not ready: a concept with narration and no
    approved demonstration has nothing to show the camera. The contract names
    every missing asset instead of reporting a green word, and it is the same
    chain the Brain queues from, so a ready idea is ready for a real reason.
    """
    script = idea.get("script") or {}
    missing = []
    if not script.get("narrative"):
        missing.append("recording_direction")
    if not chain.get("demonstration_prepared"):
        missing.append("demonstration")
    elif not chain.get("demonstration_approved"):
        missing.append("demonstration_approval")
    return {
        "state": "READY_TO_RECORD" if not missing else "PREPARING",
        "ready": not missing,
        "missing": missing,
        "assets": {
            "narration": bool(script.get("narrative")),
            "demonstration": bool(chain.get("demonstration_prepared")),
            "demonstration_approved": bool(chain.get("demonstration_approved")),
            "footage": bool(chain.get("footage_recorded")),
        },
    }


def state_for_idea(cur, idea: dict) -> dict:
    """The real production chain for one idea, and the one next action."""
    idea_id = str(idea.get("id"))
    workshop = _last_workshop(cur, idea_id)
    recordings = _recordings(cur, idea_id)
    draft = _last_draft(cur, idea_id)
    cur.execute("SELECT count(*) FROM idea_voiceovers WHERE idea_id = %s", (idea_id,))
    voiceovers = int(cur.fetchone()[0])

    analysed = any(r["transcript"] or r["moments"] for r in recordings)
    footage = len(recordings) > 0
    approved = bool(workshop and workshop["approved"])

    # The chain is reported in order; each stage is true only from its own record.
    chain = {
        "idea_selected": bool(idea.get("id")),
        "demonstration_prepared": workshop is not None,
        "demonstration_approved": approved,
        "footage_recorded": footage,
        "footage_analysed": analysed,
        "narration_recorded": voiceovers > 0,
        "editing_proposal": draft is not None,
        "draft_ready": bool(draft and draft["state"] == "ready"),
        "exported": bool(draft and draft["exported"]),
    }

    if workshop is None:
        next_action = {
            "id": "prepare_demonstration",
            "label": "Prepare the demonstration",
            "detail": "The Workshop writes and validates a real demonstration for this idea.",
            "automatic": True,
        }
    elif not approved:
        next_action = {
            "id": "approve_demonstration",
            "label": "Review the demonstration",
            "detail": "Open the prepared demonstration, exercise it, and approve it.",
            "automatic": False,
        }
    elif not footage:
        next_action = {
            "id": "record",
            "label": "Record it",
            "detail": "The demonstration is ready; capture the recording actions.",
            "automatic": False,
        }
    elif not analysed:
        next_action = {
            "id": "analyse_footage",
            "label": "Analyse the footage",
            "detail": "Find the transcript, the moments and the real outcome in what you recorded.",
            "automatic": True,
        }
    elif draft is None:
        next_action = {
            "id": "editing_proposal",
            "label": "Prepare the editing proposal",
            "detail": "Build an evidence-carrying professional proposal from the footage.",
            "automatic": True,
        }
    elif draft["state"] != "ready":
        next_action = {
            "id": "review_draft",
            "label": "Review the draft",
            "detail": "The draft is not ready yet; inspect its state before applying it.",
            "automatic": False,
        }
    elif not draft["exported"]:
        next_action = {
            "id": "export",
            "label": "Export the video",
            "detail": "Render the approved draft to a playable file.",
            "automatic": False,
        }
    else:
        next_action = {
            "id": "published",
            "label": "This video is finished",
            "detail": "The export exists. Nothing is pending.",
            "automatic": False,
        }

    return {
        "idea_id": idea_id,
        "title": idea.get("title") or "Untitled",
        "chain": chain,
        "workshop": workshop,
        "recordings": recordings,
        "draft": draft,
        "voiceovers": voiceovers,
        "preparation": preparation(chain, idea),
        "next_action": next_action,
    }


@router.get("/execution/ideas/{idea_id}/production-state")
def production_state(idea_id: str, request: Request):
    """The real production chain and next action for one idea."""
    user, idea = load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            return state_for_idea(cur, idea)
