"""The production board: every approved idea, where it is, and its next action.

One request answers "what do I do next to get a video out?". It replaces the
five separate list fetches the production page used to make (approved ideas,
assignments, projects, clips, exports) with one read that is derived from the
canonical state: the idea row (script, claims, assignment, production status),
its linked project (recording, clips, exports) and the live research activity.

The lane and next action are a pure function of that state (`place`), so the
board never shows a stage the data does not support and is unit-testable
without a database.
"""
from __future__ import annotations

import datetime

from fastapi import APIRouter, Request

from . import db
from .users import current_user

router = APIRouter()

BOARD_LIMIT = 120

# Left to right: what has to happen next to get a video out.
LANES = (
    ("script", "Needs script", "Write or repair the script."),
    ("fact_check", "Fact-check", "Resolve flagged claims before recording."),
    ("ready", "Ready to record", "Script and claims are clear. Record it."),
    ("editing", "Recording & edit", "Footage is in. Cut and review clips."),
    ("done", "Exported", "Exported or published."),
)
LANE_IDS = tuple(lane[0] for lane in LANES)

_PUBLISHED = ("ready_to_publish", "published", "learning")
_EDITING_STAGES = ("recording", "imported", "analyzing", "clips_ready", "reviewed")


def _action(label: str, *, href: str | None = None, method: str | None = None,
            path: str | None = None, kind: str = "link") -> dict:
    return {"label": label, "href": href, "method": method, "path": path, "kind": kind}


def place(idea: dict, project: dict | None) -> dict:
    """The lane, the single next action and the blockers for one board card.

    ``idea`` is a feed summary plus ``production_status``/``due_date``;
    ``project`` is the linked project state or None. Highest reached lane wins,
    so a recorded video is never sent back to "Needs script".
    """
    iid = idea["id"]
    detail = f"/research/ideas/{iid}"
    script = idea.get("script_state") or "none"
    open_claims = int(idea.get("open_claims") or 0)
    production = idea.get("production_status") or "approved"
    stage = (project or {}).get("stage")
    blockers: list[str] = []

    due = idea.get("due_date")
    if due:
        try:
            when = datetime.datetime.fromisoformat(str(due).replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=datetime.timezone.utc)
            if when < datetime.datetime.now(datetime.timezone.utc):
                blockers.append("Overdue")
        except ValueError:
            pass

    if stage == "exported" or production in _PUBLISHED:
        href = f"/production/{project['id']}" if project else detail
        return {"lane": "done", "action": _action("Open export package", href=href),
                "blockers": blockers}

    if stage in _EDITING_STAGES:
        clips = (project or {}).get("clips") or {}
        if stage == "analyzing":
            label = "Analysing footage…"
        elif clips.get("ready"):
            label = f"Review {clips['ready']} clip{'s' if clips['ready'] != 1 else ''}"
        else:
            label = "Open project"
        return {"lane": "editing",
                "action": _action(label, href=f"/production/{project['id']}"),
                "blockers": blockers}

    if script == "generating":
        return {"lane": "script",
                "action": _action("Writing script…", href=detail, kind="busy"),
                "blockers": blockers}
    if script == "failed":
        blockers.append("Script failed")
        return {"lane": "script",
                "action": _action("Retry script", method="POST",
                                  path=f"/ideas/{iid}/regenerate", kind="post"),
                "blockers": blockers}
    if script != "ready":
        return {"lane": "script",
                "action": _action("Write script", method="POST",
                                  path=f"/ideas/{iid}/regenerate", kind="post"),
                "blockers": blockers}

    if open_claims > 0:
        blockers.append(f"{open_claims} open claim{'s' if open_claims != 1 else ''}")
        return {"lane": "fact_check",
                "action": _action(
                    f"Resolve {open_claims} claim{'s' if open_claims != 1 else ''}",
                    href=f"{detail}#claims"),
                "blockers": blockers}

    if project:
        return {"lane": "ready",
                "action": _action("Upload recording", href=f"/production/{project['id']}"),
                "blockers": blockers}
    return {"lane": "ready",
            "action": _action("Start production", method="POST",
                              path="/projects/from-idea", kind="start"),
            "blockers": blockers}


def _due_within(due, *, days: int) -> bool:
    if not due:
        return False
    try:
        when = datetime.datetime.fromisoformat(str(due).replace("Z", "+00:00"))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when <= datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)


def build_board(user: dict) -> dict:
    from . import dashboard
    from .projects import project_states

    params = dashboard._params(user, limit=BOARD_LIMIT)
    rows = dashboard._read(
        "SELECT now(), " + dashboard._agg(
            dashboard._IDEA_COLS + ("due_date", "priority", "open_claims_n"),
            "SELECT v.*, vi.due_date, vi.priority, v.open_claims AS open_claims_n "
            f"FROM ({dashboard._IDEA_SELECT} WHERE {dashboard._IDEA_VISIBLE} "
            "AND i.status NOT IN ('archived', 'rejected') "
            f"AND (i.status = 'approved' OR {dashboard._IN_PRODUCTION}) "
            "ORDER BY i.created_at DESC, i.id DESC LIMIT %(limit)s) v "
            "JOIN video_ideas vi ON vi.id = v.id",
        ),
        params,
    )
    now, raw = rows[0]
    ideas = dashboard._rows(
        dashboard._IDEA_COLS + ("due_date", "priority", "open_claims_n"), raw)

    with db.session() as conn:
        with conn.cursor() as cur:
            projects = project_states(
                cur, where="WHERE user_id = %s", params=(user["id"],), limit=BOARD_LIMIT,
            )
    by_idea = {p["idea_id"]: p for p in projects if p.get("idea_id")}

    activity = dashboard.build_activity(user, None)
    busy_runs = {a.get("id") for a in activity.get("active") or []}

    cards: list[dict] = []
    for row in ideas:
        summary = dashboard._summary(row, now)
        project = by_idea.get(summary["id"])
        card = {
            **summary,
            "production_status": row.get("production_status"),
            "due_date": row.get("due_date"),
            "priority": row.get("priority") or "medium",
            "open_claims": int(row.get("open_claims_n") or 0),
            "claims_total": int(row.get("claims_total") or 0),
            "assigned": bool(row.get("assigned")),
            "project": (
                {"id": project["id"], "stage": project["stage"],
                 "progress": project["progress"], "clips": project["clips"],
                 "pipeline_state": (project.get("pipeline") or {}).get("state")}
                if project else None
            ),
            "running": bool(summary.get("run_id") in busy_runs
                            and summary.get("script_state") == "generating"),
            "pdf": f"/ideas/{summary['id']}/pdf" if summary.get("has_script") else None,
        }
        card.update(place(card, project))
        cards.append(card)

    # Projects started without an idea (an imported recording) still belong on
    # the board; they have no script or claims to clear.
    for p in projects:
        if p.get("idea_id"):
            continue
        stage = p["stage"]
        lane = "done" if stage == "exported" else ("editing" if stage != "planned" else "ready")
        cards.append({
            "id": f"project:{p['id']}", "project_only": True, "title": p["name"],
            "channel_id": p.get("channel_id"), "channel_name": None,
            "created_at": p.get("created_at"), "updated_at": p.get("updated_at"),
            "status": "approved", "display_status": stage, "script_state": "none",
            "has_script": False, "open_claims": 0, "claims_total": 0,
            "evidence_count": 0, "score": None, "priority": "medium",
            "due_date": None, "assigned": False, "running": False, "pdf": None,
            "project": {"id": p["id"], "stage": stage, "progress": p["progress"],
                        "clips": p["clips"],
                        "pipeline_state": (p.get("pipeline") or {}).get("state")},
            "lane": lane,
            "action": _action("Upload recording" if stage == "planned" else "Open project",
                              href=f"/production/{p['id']}"),
            "blockers": [],
        })

    counts = {lane: 0 for lane in LANE_IDS}
    for card in cards:
        counts[card["lane"]] += 1
    return {
        "generated_at": now.isoformat() if hasattr(now, "isoformat") else str(now),
        "lanes": [{"id": i, "label": label, "hint": hint, "count": counts[i]}
                  for i, label, hint in LANES],
        "cards": cards,
        "summary": {
            "total": len(cards),
            "blocked": sum(1 for c in cards if c["blockers"]),
            "due_soon": sum(1 for c in cards if _due_within(c.get("due_date"), days=7)),
            "running": sum(1 for c in cards if c.get("running")),
        },
        "active": activity.get("active") or [],
        "worker": activity.get("worker"),
    }


@router.get("/production/board")
def production_board(request: Request):
    """Everything the production page needs, in one request."""
    return build_board(current_user(request))
