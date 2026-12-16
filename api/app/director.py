"""Director Today: one decision-oriented read of everything that needs a human.

This is not a metric wall. Every section is a queue of actual decisions, and
each row links to the surface that acts on it. Counts come from the same
persisted rows the actions use, so a number can never disagree with the list.
"""
from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Request

from . import db
from .users import current_user, require_role

router = APIRouter()

# Production states that mean a person still has work to do.
_ACTIVE_ASSIGNMENT_STATES = (
    "assigned", "preparing", "ready_to_record", "recording", "recorded",
    "editing", "review_required", "changes_requested",
)
_UNASSIGNED_STATES = ("approved", "ready_to_record")


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# Tenant scope: ``peers`` is the list of user ids that share an organization
# with the viewer, or None for the platform admin (global). Every query below
# is filtered by it, so a director or editor never sees another tenant's work.
_PEER_CHANNELS = ("SELECT c2.id FROM creator_channels c2 JOIN creator_profiles p2 "
                  "ON p2.id = c2.profile_id WHERE p2.user_id = ANY(%s::uuid[])")
_IDEA_SCOPE = ("(%s::uuid[] IS NULL OR owner_id = ANY(%s::uuid[]) OR channel_id IN ("
               + _PEER_CHANNELS + "))")


def _channel_row(cur, limit: int = 50, peers: list[str] | None = None) -> list[dict]:
    cur.execute(
        "SELECT c.id, c.platform, c.display_name, c.persona, c.strategy, "
        "c.persona_version, c.strategy_version, p.display_name, u.email "
        "FROM creator_channels c "
        "JOIN creator_profiles p ON p.id = c.profile_id "
        "LEFT JOIN users u ON u.id = p.user_id "
        "WHERE (%s::uuid[] IS NULL OR p.user_id = ANY(%s::uuid[])) "
        "ORDER BY c.created_at DESC LIMIT %s",
        (peers, peers, limit),
    )
    return [
        {
            "id": str(r[0]), "platform": r[1], "display_name": r[2],
            "persona": r[3] or {}, "strategy": r[4] or {},
            "persona_version": r[5] or 0, "strategy_version": r[6] or 0,
            "profile_name": r[7], "owner_email": r[8],
        }
        for r in cur.fetchall()
    ]


def _last_runs(cur, channel_ids: list[str]) -> dict[str, dict]:
    if not channel_ids:
        return {}
    cur.execute(
        "SELECT DISTINCT ON (channel_id) channel_id, id, status, stage, detail, "
        "created_at, counters FROM research_runs "
        "WHERE channel_id = ANY(%s::uuid[]) "
        "ORDER BY channel_id, created_at DESC",
        (channel_ids,),
    )
    return {
        str(r[0]): {
            "id": str(r[1]), "status": r[2], "stage": r[3], "detail": r[4],
            "created_at": r[5].isoformat() if r[5] else None,
            "evidence": (r[6] or {}).get("evidence"),
        }
        for r in cur.fetchall()
    }


def _ideas(cur, where: str, params, limit: int = 50,
           peers: list[str] | None = None) -> list[dict]:
    cur.execute(
        "SELECT id, channel_id, title, angle, promise, editorial, qualification, "
        "status, production_status, assignee_id, due_date, priority, "
        "opportunity_type, concept, "
        "(script IS NOT NULL AND script::text NOT IN ('', '{}', 'null')) FROM video_ideas "
        + where + " AND " + _IDEA_SCOPE
        + " ORDER BY (editorial->>'score')::numeric DESC NULLS LAST, "
        "created_at DESC LIMIT %s",
        (*params, peers, peers, peers, limit),
    )
    out = []
    for r in cur.fetchall():
        editorial = r[5] or {}
        qual = r[6] or {}
        out.append({
            "id": str(r[0]), "channel_id": str(r[1]) if r[1] else None,
            "title": r[2], "angle": r[3], "promise": r[4],
            "editorial_score": editorial.get("score"),
            "gates": qual.get("gates") or [],
            "creative_defects": (qual.get("creative") or {}).get("defects") or [],
            "outcome_pending": bool(qual.get("outcome_pending")),
            "status": r[7], "production_status": r[8],
            "assignee_id": str(r[9]) if r[9] else None,
            "due_date": r[10].isoformat() if r[10] else None,
            "priority": r[11], "opportunity_type": r[12],
            "experiment_status": (r[13] or {}).get("experiment_status"),
            "has_script": bool(r[14]),
        })
    return out


def today(user: dict | None = None) -> dict:
    from . import orgs

    # No user = an internal caller with the old global view; every route
    # passes the viewer.
    peers = orgs.peer_user_ids(user) if user is not None else None
    with db.session() as conn:
        with conn.cursor() as cur:
            channels = _channel_row(cur, peers=peers)
            channel_ids = [c["id"] for c in channels]
            last_runs = _last_runs(cur, channel_ids)
            for c in channels:
                c["last_run"] = last_runs.get(c["id"])
                c["needs_attention"] = (
                    c["last_run"] is None
                    or c["last_run"].get("status") in ("failed", "interrupted")
                    or not (c["persona"] or {}).get("niche")
                )

            candidates = _ideas(
                cur, "WHERE status = 'candidate'", (), peers=peers
            )
            by_channel: dict[str, list[dict]] = {}
            for item in candidates:
                by_channel.setdefault(item["channel_id"], []).append(item)
            leading = []
            for c in channels:
                items = by_channel.get(c["id"]) or []
                pick = next(
                    (i for i in items if not i["gates"] and not i["creative_defects"]),
                    None,
                )
                leading.append({
                    "channel_id": c["id"], "channel": c["display_name"],
                    "opportunity": pick,
                    "state": "VIABLE" if pick else (
                        "NEEDS_MORE_RESEARCH" if items else "NO_QUALIFIED_OPPORTUNITY"
                    ),
                })

            needs_review = [i for i in candidates if i["gates"] or i["creative_defects"]]
            # An approved idea with a recording or a draft is an active video,
            # even if its production_status label has not advanced yet. The
            # Director must not say "no video in the pipeline" while the
            # creator has one open.
            unassigned = _ideas(
                cur,
                "WHERE status = 'approved' AND assignee_id IS NULL "
                "AND (production_status IN ('approved', 'ready_to_record') "
                "  OR EXISTS (SELECT 1 FROM idea_recordings ir "
                "             WHERE ir.idea_id = video_ideas.id) "
                "  OR EXISTS (SELECT 1 FROM drafts d WHERE d.idea_id = video_ideas.id))",
                (), peers=peers,
            )
            active = _ideas(
                cur,
                "WHERE assignee_id IS NOT NULL AND production_status IN ("
                + ",".join(["%s"] * len(_ACTIVE_ASSIGNMENT_STATES)) + ")",
                tuple(_ACTIVE_ASSIGNMENT_STATES), peers=peers,
            )
            overdue = [i for i in active if i["due_date"] and i["due_date"] < _now()]
            publish_ready = _ideas(
                cur, "WHERE production_status = 'ready_to_publish'", (), peers=peers
            )
            review_queue = _ideas(
                cur,
                "WHERE production_status IN ('review_required','changes_requested')",
                (), peers=peers,
            )
            cur.execute(
                "SELECT id, channel_id, topic_id, status, stage, detail, created_at "
                "FROM research_runs WHERE status IN ('running','queued') "
                "AND (%s::uuid[] IS NULL OR channel_id IN (" + _PEER_CHANNELS + ")) "
                "ORDER BY created_at DESC LIMIT 10",
                (peers, peers),
            )
            running_runs = [
                {
                    "id": str(r[0]), "channel_id": str(r[1]) if r[1] else None,
                    "topic_id": str(r[2]) if r[2] else None, "status": r[3],
                    "stage": r[4], "detail": r[5],
                    "created_at": r[6].isoformat() if r[6] else None,
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                "SELECT r.id, r.user_id, r.filename, r.duration_seconds, "
                "r.width, r.height, r.created_at, "
                "(SELECT count(*) FROM studio_candidates c WHERE c.recording_id = r.id) "
                "FROM studio_recordings r "
                "WHERE (%s::uuid[] IS NULL OR r.user_id = ANY(%s::uuid[])) "
                "ORDER BY r.created_at DESC LIMIT 20",
                (peers, peers),
            )
            recordings = [
                {
                    "id": str(r[0]), "user_id": str(r[1]), "filename": r[2],
                    "duration_seconds": r[3], "width": r[4], "height": r[5],
                    "created_at": r[6].isoformat() if r[6] else None,
                    "candidates": int(r[7]),
                    "awaiting_processing": int(r[7]) == 0,
                }
                for r in cur.fetchall()
            ]
            cur.execute(
                "SELECT id, title, state, created_at FROM clips "
                "WHERE state IN ('ready','rendering') "
                "AND (%s::uuid[] IS NULL OR assignment_id IN "
                "(SELECT a.id FROM assignments a WHERE a.user_id = ANY(%s::uuid[]))) "
                "ORDER BY created_at DESC LIMIT 20",
                (peers, peers),
            )
            clips = [
                {
                    "id": str(r[0]), "title": r[1], "state": r[2],
                    "created_at": r[3].isoformat() if r[3] else None,
                }
                for r in cur.fetchall()
            ]

    return {
        "generated_at": _now(),
        "channels_requiring_attention": [c for c in channels if c["needs_attention"]],
        "channels": channels,
        "leading_by_channel": leading,
        "leading_overall": next(
            (l["opportunity"] for l in leading if l["opportunity"]), None
        ) or next(
            (i for i in candidates if not i["gates"] and not i["creative_defects"]),
            None,
        ),
        "review_queue": candidates,
        "needs_review": needs_review,
        "running_research": running_runs,
        "unassigned_approved": unassigned,
        "active_assignments": active,
        "overdue": overdue,
        "publish_ready": publish_ready,
        "review_queue": review_queue,
        "recordings_awaiting_processing": [r for r in recordings if r["awaiting_processing"]],
        "clips_awaiting_review": clips,
        "worker": {"state": "OFFLINE", "detail": "no local worker paired"},
    }


@router.get("/director/today")
def director_today(request: Request):
    # The Director is the creator's own project destination. `today()` is
    # already scoped to the viewer's organisation, so a creator must be able to
    # open it; the staff-only decisions stay gated on their own routes.
    return today(current_user(request))


@router.post("/director/compare", dependencies=[require_role("director", "editor")])
def compare_opportunities(request: Request, payload: dict):
    """Bounded head-to-head ranking for a shortlist. Comparative, not absolute."""
    from . import ideas as idea_store
    from . import pairwise

    user = current_user(request)
    ids = payload.get("idea_ids") or []
    items = []
    for idea_id in ids[: pairwise.MAX_SHORTLIST]:
        idea = idea_store.get_idea(idea_id)
        if idea is None or not idea_store._can_view(user, idea):
            continue
        items.append(idea)
    return pairwise.compare(user, items)
