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
import hashlib
import json
import re
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import creator_execution
from . import db
from .users import audit, current_user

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
_RECORDED_STATUSES = ("recorded", "editing", "review_required", "changes_requested")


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
        href = f"/production/{project['id']}#publish" if project else detail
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

    # The creator marked it recorded (or it is in edit/review) — work the
    # production lifecycle already records, so the card never sits in "Ready".
    if production in _RECORDED_STATUSES:
        if production == "changes_requested":
            blockers.append("Changes requested")
        label = {
            "review_required": "Awaiting review",
            "changes_requested": "Apply requested changes",
        }.get(production, "Attach footage")
        if project:
            return {"lane": "editing",
                    "action": _action(label, href=f"/production/{project['id']}"),
                    "blockers": blockers}
        return {"lane": "editing",
                "action": _action("Start production", method="POST",
                                  path="/projects/from-idea", kind="start"),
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

    # Which lanes each card may be dropped on (and why not), and which bulk
    # actions apply — so the client never offers a move the server would refuse.
    annotate_moves(cards, _scene_progress([c["id"] for c in cards]), user.get("role"))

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


# =====================================================================
# Recording plan + production checklist
# =====================================================================
#
# The plan is derived from the stored script (beats → scenes, visuals and the
# shot list → shots, B-roll, demo requirements, recording prep). Only the
# creator's ticks are stored: `video_ideas.checklist` maps a stable item key to
# true/false. Keys are content hashes, so a rewritten beat gets a fresh,
# unticked item instead of inheriting a tick that no longer applies.

# The same standard pre-record list the dossier prints.
SETUP_ITEMS = (
    "Audio device tested",
    "Video source selected",
    "Storage available",
    "Demonstration assets prepared",
)
CHECKLIST_KINDS = ("scene", "shot", "broll", "demo", "prep", "setup")
MAX_CHECKLIST_UPDATES = 100


def _h(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:10]


def scene_key(index: int, beat: dict) -> str:
    """Stable key for one scene: its position plus a hash of what is said."""
    return f"scene:{index}:{_h((beat.get('beat') or '') + '|' + (beat.get('narration') or ''))}"


def item_key(kind: str, text: str) -> str:
    return f"{kind}:{_h(text)}"


def _texts(values) -> list[str]:
    out: list[str] = []
    for v in values or []:
        if isinstance(v, dict):
            v = v.get("text") or v.get("item") or v.get("title")
        if isinstance(v, str) and v.strip() and v.strip() not in out:
            out.append(v.strip())
    return out


def _match_beat(text: str, beats: list[dict]) -> int | None:
    from .pdf import match_shot_to_beat

    return match_shot_to_beat(text, beats)


def integrity(idea: dict) -> dict:
    """Which exact script and evidence a production surface was built from.

    The recording plan (checklist and teleprompter), the export package and
    the dossier/PDF all read the idea's CURRENT script; this block says
    whether that is the approved version (same version number and the same
    content fingerprint), whether every claim was reviewed against this exact
    text, and which stored sources the claims rest on."""
    from . import ideas as idea_store

    script = idea.get("script") or {}
    fingerprint = idea_store.script_fingerprint(script) if script else ""
    claims = [c for c in idea.get("claims") or [] if isinstance(c, dict)]
    stale = [c.get("id") or c.get("text") for c in claims
             if c.get("script_fingerprint") and c.get("script_fingerprint") != fingerprint]
    sources = {}
    for claim in claims:
        source = claim.get("source") if isinstance(claim.get("source"), dict) else None
        if source and source.get("id"):
            sources[source["id"]] = {k: source.get(k) for k in
                                     ("id", "title", "url", "authority", "published_at")}
    return {
        "script_version": idea.get("current_version"),
        "script_fingerprint": fingerprint,
        "approved_version": idea.get("approved_version"),
        "approval_current": idea_store.approval_is_current(idea),
        "claims_reviewed_against_this_text": not stale,
        "stale_claims": stale[:10],
        "evidence": list(sources.values()),
    }


def recording_plan(idea: dict, prefs: dict | None = None) -> dict:
    """The scene-by-scene recording plan and checklist for one idea (pure)."""
    from . import ideas as idea_store

    script = idea.get("script") or {}
    prefs = prefs if prefs is not None else creator_execution.normalize_prefs(
        (idea.get("persona") or {}))
    beats = [b for b in (script.get("narrative") or []) if isinstance(b, dict)]
    ticks = idea.get("checklist") if isinstance(idea.get("checklist"), dict) else {}

    def done(key: str) -> bool:
        return ticks.get(key) is True

    shorts_by_beat: dict[int, list[str]] = {}
    for short in script.get("shorts") or []:
        if not isinstance(short, dict):
            continue
        name = _norm_name(short.get("from_beat"))
        for i, beat in enumerate(beats):
            if name and _norm_name(beat.get("beat")) == name:
                shorts_by_beat.setdefault(i, []).append(short.get("title") or short.get("hook") or "")

    shots = []
    for text in _texts(script.get("shot_list")):
        idx = _match_beat(text, beats)
        key = item_key("shot", text)
        shots.append({"key": key, "text": text,
                      "scene": idx + 1 if idx is not None else None, "done": done(key)})

    from .scripts import scene_direction

    face = creator_execution.face_state(idea, prefs, script)
    scenes = []
    start = 0
    for i, beat in enumerate(beats, start=1):
        dur = int(beat.get("duration_seconds") or 0)
        narration = (beat.get("narration") or "").strip()
        key = scene_key(i, beat)
        card = scene_direction(beat, i - 1, len(beats), face=face)
        scenes.append({
            "key": key, "index": i, "beat": beat.get("beat") or f"Beat {i}",
            "narration": narration, "visual": (beat.get("visual") or card["visual"] or "").strip(),
            "duration_seconds": dur, "start_seconds": start,
            "words": len(narration.split()),
            "shots": [s for s in shots if s["scene"] == i],
            "shorts": [t for t in shorts_by_beat.get(i - 1, []) if t],
            "recorded": done(key),
            "role": card["role"],
            "purpose": card["purpose"],
            "show": card["show"],
            "action": card["action"],
            "camera": card["camera"],
            "on_screen": card["on_screen"],
            "broll": card["broll"],
            "editing": card["editing"],
            "sound": card["sound"],
            "transition": card["transition"],
            "alternatives": creator_execution.scene_alternatives(
                {"narration": narration}, prefs),
        })
        start += dur

    def items(kind: str, texts: list[str]) -> list[dict]:
        return [{"key": item_key(kind, t), "text": t, "done": done(item_key(kind, t))}
                for t in texts]

    broll = items("broll", _texts(script.get("broll_requirements")))
    demo = items("demo", _texts(script.get("demo_requirements")))
    prep = items("prep", _texts(script.get("recording_prep")))
    setup = items("setup", list(SETUP_ITEMS))

    sections = [
        {"id": "prepare", "label": "Before recording",
         "items": [{**x, "kind": "prep"} for x in prep]
         + [{**x, "kind": "demo"} for x in demo]
         + [{**x, "kind": "setup"} for x in setup]},
        {"id": "scenes", "label": "Scenes to record",
         "items": [{"key": s["key"], "text": f"{s['index']}. {s['beat']}",
                    "done": s["recorded"], "kind": "scene"} for s in scenes]},
        {"id": "shots", "label": "Shots", "items": [{**s, "kind": "shot"} for s in shots]},
        {"id": "broll", "label": "B-roll", "items": [{**x, "kind": "broll"} for x in broll]},
    ]
    every = [x for sec in sections for x in sec["items"]]
    open_claims = len(idea_store.blocking_claims(idea))
    gates = [
        {"id": "script", "label": "Script written", "ok": bool(beats),
         "detail": None if beats else "No script beats are stored yet."},
        {"id": "claims", "label": "Claims resolved", "ok": open_claims == 0,
         "detail": None if open_claims == 0 else
         f"{open_claims} flagged claim{'s' if open_claims != 1 else ''} to resolve."},
        {"id": "approved", "label": "Script version approved",
         "ok": idea_store.approval_is_current(idea),
         "detail": None if idea_store.approval_is_current(idea) else
         "Approve the current script version on the idea page."},
        {"id": "recording", "label": "Recording attached",
         "ok": bool(idea.get("recording_id")),
         "detail": None if idea.get("recording_id") else
         "Attach the source recording on the production project."},
    ]
    return {
        "idea_id": idea.get("id"),
        "title": idea.get("title"),
        "language": idea.get("language"),
        "platform": idea.get("platform"),
        "status": idea.get("status"),
        "production_status": idea.get("production_status") or "idea",
        "script_version": idea.get("current_version"),
        "integrity": integrity(idea),
        "preferences": prefs,
        "approaches": creator_execution.approaches(
            idea, prefs, creator_execution.face_state(idea, prefs, script), script),
        "recording_profile": idea.get("recording_profile") or {},
        "hook": (script.get("hook") or "").strip(),
        "payoff": (script.get("payoff") or "").strip(),
        "experiment_status": (
            (idea.get("concept") or {}).get("experiment_status")
            or script.get("experiment_status")
            or "PROPOSED_EXPERIMENT"
        ),
        "planned_seconds": start,
        "scenes": scenes,
        "shots": shots,
        "broll": broll,
        "demo": demo,
        "prep": prep,
        "setup": setup,
        "sections": sections,
        "gates": gates,
        "simple_edit": creator_execution.simple_edit(script, idea),
        "assembly": creator_execution.assembly_plan(idea, script),
        "progress": {
            "done": sum(1 for x in every if x["done"]),
            "total": len(every),
            "scenes_recorded": sum(1 for s in scenes if s["recorded"]),
            "scenes_total": len(scenes),
        },
    }


def _norm_name(text) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def plan_keys(plan: dict) -> set[str]:
    return {x["key"] for sec in plan.get("sections") or [] for x in sec["items"]}


def checklist_patch(plan: dict, updates) -> dict:
    """Validate {key: bool} ticks against the plan. Raises ValueError."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("send {\"set\": {item_key: true|false}}")
    if len(updates) > MAX_CHECKLIST_UPDATES:
        raise ValueError(f"at most {MAX_CHECKLIST_UPDATES} items per request")
    valid = plan_keys(plan)
    out: dict[str, bool] = {}
    for key, value in updates.items():
        if not isinstance(value, bool):
            raise ValueError(f"{key}: value must be true or false")
        if key not in valid:
            raise ValueError(f"{key}: not an item of this script version's plan")
        out[key] = value
    return out


# =====================================================================
# Drag-and-drop moves and bulk actions — validated against real state
# =====================================================================

_LANE_ORDER = {lane: i for i, lane in enumerate(LANE_IDS)}
BULK_ACTIONS = ("start_production", "write_script")
BULK_MAX = 25
BULK_SCRIPT_MAX = 5


def production_path(current: str | None, target: str) -> list[str] | None:
    """Shortest path through ideas.TRANSITIONS (never via `archived`)."""
    from .ideas import TRANSITIONS

    current = current or "idea"
    if current == target:
        return []
    seen = {current}
    queue: list[tuple[str, list[str]]] = [(current, [])]
    while queue:
        node, path = queue.pop(0)
        for nxt in sorted(TRANSITIONS.get(node, set())):
            if nxt in seen or nxt == "archived":
                continue
            if nxt == target:
                return path + [nxt]
            seen.add(nxt)
            queue.append((nxt, path + [nxt]))
    return None


def _no(reason: str) -> dict:
    return {"allowed": False, "reason": reason, "label": None, "kind": None, "steps": []}


def move_check(card: dict, to_lane: str, *, scenes_total: int = 0,
               scenes_recorded: int = 0, role: str | None = None) -> dict:
    """May this card be dropped on `to_lane`, and what would the drop do?

    Lanes are derived from real state, so a drop is only valid when one real
    action produces that state: rewriting a flagged script (fact-check →
    script), declaring the video recorded once every scene is ticked (ready →
    editing, through ideas.TRANSITIONS), or a reviewer approving a submitted
    edit (editing → done). Every other drop explains what has to happen.
    """
    if to_lane not in LANE_IDS:
        return _no("Unknown lane.")
    from_lane = card.get("lane")
    if to_lane == from_lane:
        return _no("Already in this lane.")
    if card.get("project_only"):
        return _no("This project has no idea behind it. Open it to work on the footage.")
    if (card.get("action") or {}).get("kind") == "busy":
        return _no("The script is being written right now. Wait for it to finish.")
    open_claims = int(card.get("open_claims") or 0)
    production = card.get("production_status") or "approved"
    backwards = _LANE_ORDER.get(to_lane, 0) < _LANE_ORDER.get(from_lane, 0)

    if to_lane == "script":
        if from_lane == "fact_check":
            return {"allowed": True, "kind": "rewrite", "steps": [],
                    "label": "Rewrite the script from the stored evidence",
                    "reason": "Writes a new script version; your edited fields are kept."}
        return _no("This script is clear. Edit it on the idea page instead — "
                   "rewriting would invalidate the approval.")
    if to_lane == "fact_check":
        return _no("Claims are flagged by the validator after a script is written; "
                   "a card cannot be moved here by hand.")
    if backwards:
        return _no("The board follows real work and never moves a card backwards.")
    if to_lane == "ready":
        if from_lane == "script":
            return _no("Write the script first. It moves on by itself when it is ready.")
        return _no(f"Resolve {open_claims} open claim{'s' if open_claims != 1 else ''} "
                   "on the idea page first." if open_claims else
                   "Resolve the flagged claims on the idea page first.")
    if to_lane == "editing":
        if from_lane != "ready":
            return _no("Needs a clear script before it can be recorded.")
        path = production_path(production, "recorded")
        if path is None:
            return _no(f"Production status '{production}' cannot move to recorded.")
        if scenes_total == 0:
            return _no("The script has no scenes to record.")
        if scenes_recorded < scenes_total:
            left = scenes_total - scenes_recorded
            return _no(f"{left} of {scenes_total} scene{'s' if scenes_total != 1 else ''} "
                       "not marked recorded. Tick them in the teleprompter or the "
                       "recording plan, or upload the recording.")
        return {"allowed": True, "kind": "status", "steps": path,
                "label": "Mark the video recorded",
                "reason": f"All {scenes_total} scenes are ticked; moves production to recorded."}
    # to_lane == "done"
    if from_lane != "editing":
        return _no("Only recorded work can be exported or published.")
    if production == "review_required":
        if role in ("admin", "director", "editor"):
            return {"allowed": True, "kind": "review", "steps": ["ready_to_publish"],
                    "label": "Approve the edit for publishing",
                    "reason": "Records your review approval; needs an approved script "
                              "and an attached recording."}
        return _no("Waiting for a director or editor to approve the edit.")
    return _no("Export an approved clip from the project, or submit the edit for "
               "review. The card moves when that exists.")


def bulk_check(card: dict, action: str) -> str | None:
    """None when `action` is valid for this card, else the reason it is not."""
    if action not in BULK_ACTIONS:
        return "Unknown action."
    if card.get("project_only"):
        return "A project without an idea has no script or production to start."
    kind = (card.get("action") or {}).get("kind")
    if action == "start_production":
        if kind == "start":
            return None
        if card.get("project"):
            return "Production already started."
        if card.get("lane") == "script":
            return "Needs a script first."
        if card.get("lane") == "fact_check":
            return "Resolve the open claims first."
        return "Not ready to start production."
    # write_script
    if kind == "busy":
        return "Already writing."
    if card.get("lane") == "script" and kind == "post":
        return None
    return "Already has a script. Rewrite it from the idea page."


def _scene_progress(idea_ids: list[str]) -> dict[str, tuple[int, int]]:
    """{idea_id: (scenes_total, scenes_recorded)} in one light read (beat
    names and narration hashes are computed in SQL-free Python from just the
    two text fields per beat)."""
    ids = [i for i in idea_ids if i and not str(i).startswith("project:")]
    if not ids:
        return {}
    rows = db.read(
        "SELECT id, checklist, coalesce((SELECT jsonb_agg(jsonb_build_array("
        "b->>'beat', b->>'narration') ORDER BY o) FROM jsonb_array_elements("
        "CASE WHEN jsonb_typeof(script->'narrative') = 'array' "
        "THEN script->'narrative' ELSE '[]'::jsonb END) WITH ORDINALITY a(b, o)), "
        "'[]'::jsonb) FROM video_ideas WHERE id = ANY(%s::uuid[])",
        (ids,),
    )
    out: dict[str, tuple[int, int]] = {}
    for rid, checklist, beats in rows:
        ticks = checklist if isinstance(checklist, dict) else {}
        keys = [scene_key(i, {"beat": b[0], "narration": b[1]})
                for i, b in enumerate(beats or [], start=1)]
        out[str(rid)] = (len(keys), sum(1 for k in keys if ticks.get(k) is True))
    return out


def annotate_moves(cards: list[dict], progress: dict[str, tuple[int, int]],
                   role: str | None) -> None:
    """Attach every lane's drop verdict and the bulk eligibility to each card."""
    for card in cards:
        total, recorded = progress.get(str(card.get("id")), (0, 0))
        card["scenes"] = {"total": total, "recorded": recorded}
        card["moves"] = {
            lane: {k: v for k, v in move_check(
                card, lane, scenes_total=total, scenes_recorded=recorded, role=role,
            ).items() if k != "steps"}
            for lane in LANE_IDS if lane != card.get("lane")
        }
        card["bulk"] = {action: bulk_check(card, action) for action in BULK_ACTIONS}


def _card_for(user: dict, idea_id: str) -> dict:
    board = build_board(user)
    for card in board["cards"]:
        if card["id"] == idea_id:
            return card
    raise HTTPException(404, "this idea is not on your production board")


def _apply_status_steps(request: Request, idea_id: str, steps: list[str]) -> dict:
    """Walk production_status through ideas.patch_idea, one validated step at
    a time, so every existing gate (approval, recording, TRANSITIONS) applies."""
    from . import ideas as idea_store

    out: dict = {}
    for step in steps:
        out = idea_store.patch_idea(idea_id, request, {"production_status": step})
    return out


@router.post("/production/move")
def production_move(request: Request, payload: dict):
    """Drop a card on a lane. Valid only when real state allows (see move_check)."""
    user = current_user(request)
    idea_id = str((payload or {}).get("idea_id") or "")
    to_lane = (payload or {}).get("to_lane")
    card = _card_for(user, idea_id)
    progress = _scene_progress([idea_id]).get(idea_id, (0, 0))
    verdict = move_check(card, to_lane, scenes_total=progress[0],
                         scenes_recorded=progress[1], role=user.get("role"))
    if not verdict["allowed"]:
        raise HTTPException(409, verdict["reason"])
    from . import ideas as idea_store

    if verdict["kind"] == "rewrite":
        idea_store.regenerate_idea(idea_id, request, {})
    elif verdict["kind"] == "status":
        _apply_status_steps(request, idea_id, verdict["steps"])
    elif verdict["kind"] == "review":
        idea_store.review_production(idea_id, request, {
            "decision": "approve", "note": "approved from the production board",
        })
    audit(user["id"], "production.move", "video_idea", idea_id,
          {"from": card.get("lane"), "to": to_lane, "kind": verdict["kind"]})
    return {"ok": True, "moved": verdict["kind"], "board": build_board(user)}


@router.post("/production/bulk")
def production_bulk(request: Request, payload: dict):
    """Start production or write scripts for several cards at once.

    Each card is validated against the live board; ineligible cards are
    skipped with the reason, never forced.
    """
    user = current_user(request)
    action = (payload or {}).get("action")
    ids = (payload or {}).get("idea_ids")
    if action not in BULK_ACTIONS:
        raise HTTPException(422, f"action must be one of {', '.join(BULK_ACTIONS)}")
    if not isinstance(ids, list) or not ids:
        raise HTTPException(422, "idea_ids must be a non-empty list")
    ids = list(dict.fromkeys(str(i) for i in ids))
    if len(ids) > BULK_MAX:
        raise HTTPException(422, f"at most {BULK_MAX} cards at once")
    board = build_board(user)
    cards = {c["id"]: c for c in board["cards"]}
    from . import ideas as idea_store
    from .projects import create_from_idea

    results = []
    scripts_started = 0
    for idea_id in ids:
        card = cards.get(idea_id)
        reason = "Not on your production board." if card is None else bulk_check(card, action)
        if reason is None and action == "write_script" and scripts_started >= BULK_SCRIPT_MAX:
            reason = (f"At most {BULK_SCRIPT_MAX} scripts are written at once on your "
                      "computer; run the rest after these finish.")
        if reason:
            results.append({"id": idea_id, "ok": False, "reason": reason})
            continue
        try:
            if action == "start_production":
                with db.session() as conn, conn.cursor() as cur:
                    pid, duplicate = create_from_idea(cur, user, idea_id)
                results.append({"id": idea_id, "ok": True, "project_id": pid,
                                "duplicate": duplicate})
            else:
                idea_store.regenerate_idea(idea_id, request, {})
                scripts_started += 1
                results.append({"id": idea_id, "ok": True})
        except HTTPException as exc:
            results.append({"id": idea_id, "ok": False, "reason": str(exc.detail)})
        except ValueError as exc:
            results.append({"id": idea_id, "ok": False, "reason": str(exc)})
    audit(user["id"], "production.bulk", "video_idea", ",".join(ids)[:500], {
        "action": action, "requested": len(ids),
        "done": sum(1 for r in results if r["ok"]),
    })
    return {"action": action, "results": results, "board": build_board(user)}


def _owned_idea(request: Request, idea_id: str) -> tuple[dict, dict]:
    from . import ideas as idea_store

    user = current_user(request)
    if not idea_store._is_uuid(idea_id):
        raise HTTPException(404, "idea not found")
    idea = idea_store.get_idea(idea_id)
    if idea is None or not idea_store._can_view(user, idea):
        raise HTTPException(404, "idea not found")
    return user, idea


def _project_for_idea(user: dict, idea_id: str) -> dict | None:
    from .projects import project_states

    with db.session() as conn, conn.cursor() as cur:
        rows = project_states(cur, where="WHERE idea_id = %s AND user_id = %s",
                              params=(idea_id, user["id"]), limit=1)
    return rows[0] if rows else None


@router.get("/production/ideas/{idea_id}/plan")
def production_plan(idea_id: str, request: Request):
    """Scene-by-scene recording plan, checklist and gates (teleprompter source)."""
    from . import ideas as idea_store

    user, idea = idea_store.load_for_viewer(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT persona FROM creator_channels WHERE id = %s",
                        (idea.get("channel_id"),))
            prow = cur.fetchone()
    prefs = creator_execution.normalize_prefs(prow[0] if prow and prow[0] else {})
    plan = recording_plan(idea, prefs)
    plan["channel_name"] = idea.get("channel_name")
    # The canonical state, so the teleprompter and the PDF say the same thing
    # as every other page instead of inferring it from the presence of a body.
    # `load_for_viewer` selects IDEA_COLUMNS only, which omit the script marker,
    # so read it directly; otherwise a script being written reports "none".
    from . import scripts
    from .script_studio import script_job, script_parent

    plan["script_complete"] = scripts.completeness(idea.get("script"))[0]
    row = db.read("SELECT script_state, script_error FROM video_ideas WHERE id = %s",
                  (idea_id,))
    marker = row[0][0] if row else None
    plan["script_state"] = scripts.script_state(plan["script_complete"], None, marker)
    plan["script_error"] = row[0][1] if row else None
    if plan["script_state"] == "generating":
        # The session key and the device job writing it, so the teleprompter can
        # follow one continuous mission and show the narration as it is written.
        plan["script_parent_id"] = script_parent(user["id"], idea_id)
        plan["script_job_id"] = script_job(user["id"], idea_id)
        plan["script_progress"] = idea_store.load_script_progress(idea_id)
    return plan


@router.post("/production/ideas/{idea_id}/checklist")
def production_checklist(idea_id: str, request: Request, payload: dict):
    """Tick or untick plan items. Merged atomically into video_ideas.checklist,
    so the teleprompter and the project page never overwrite each other."""
    from . import ideas as idea_store

    user, idea = _owned_idea(request, idea_id)
    try:
        patch = checklist_patch(recording_plan(idea), (payload or {}).get("set"))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.session() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE video_ideas SET checklist = coalesce(checklist, '{}'::jsonb) || %s::jsonb "
            "WHERE id = %s",
            (json.dumps(patch), idea_id),
        )
    audit(user["id"], "production.checklist", "video_idea", idea_id,
          {"set": len(patch)})
    idea_store._invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    fresh = idea_store.get_idea(idea_id) or idea
    return recording_plan(fresh)


# =====================================================================
# Editing hand-off + publishing preparation, and the outcome review
# =====================================================================

_STOP = set("""a an and are as at be but by for from has have how i in is it its
my of on or our so that the this to was we were what when which who why will
with you your vs versus into than then them they their there here after before
about over under just only one two three four five six seven eight nine ten
each every all any more most new get got did does do make made can could not no
yes way ways much many very really should would""".split())

OUTCOME_INT_FIELDS = ("views", "likes", "comments", "shares", "subscribers_gained",
                      "avg_view_duration_seconds")
OUTCOME_FLOAT_FIELDS = {"ctr_percent": (0.0, 100.0), "watch_time_hours": (0.0, 1e7),
                        "avg_percentage_viewed": (0.0, 100.0)}
OUTCOME_TEXT_FIELDS = ("notes", "what_worked", "what_to_change")
OUTCOME_PLATFORMS = ("youtube_long", "youtube_shorts", "youtube_live", "tiktok",
                     "instagram_reels")
OUTCOME_MAX = 50


def chapters(beats: list[dict]) -> dict:
    """YouTube chapters from the planned beat timings.

    Planned, not measured: the editor re-times them against the final cut.
    YouTube needs the first at 0:00, at least three, each at least 10 s.
    """
    from .pdf import timecode

    items, start, problems = [], 0, []
    for beat in beats:
        dur = int(beat.get("duration_seconds") or 0)
        items.append({"start_seconds": start, "timecode": timecode(start),
                      "title": (beat.get("beat") or "").strip() or f"Part {len(items) + 1}",
                      "duration_seconds": dur})
        start += dur
    if len(items) < 3:
        problems.append("YouTube needs at least 3 chapters.")
    if any(c["duration_seconds"] < 10 for c in items):
        problems.append("Every chapter must be at least 10 seconds.")
    if items and not all(c["duration_seconds"] for c in items):
        problems.append("Some beats have no planned duration.")
    return {
        "items": items,
        "text": "\n".join(f"{c['timecode']} {c['title']}" for c in items),
        "valid": not problems,
        "problems": problems,
        "basis": "planned beat durations — re-time against the final cut",
    }


def suggested_tags(idea: dict, script: dict, software: list[str]) -> list[str]:
    """Tags taken from words already in the title, alternatives and detected
    software. Nothing is invented; the creator edits before use."""
    tags: list[str] = []

    def add(tag: str) -> None:
        tag = tag.strip(" -—–:;,.!?\"'()[]").lower()
        if len(tag) > 2 and tag not in _STOP and tag not in tags and not tag.isdigit():
            tags.append(tag)

    for s in software:
        add(s)
    texts = [idea.get("title") or ""] + list(script.get("alternative_titles") or [])
    for text in texts:
        words = [w for w in re.split(r"\s+", str(text)) if w]
        for w in words:
            add(w)
    return tags[:15]


def export_package(idea: dict, *, publishing: dict, dossier: dict,
                   project: dict | None, publications: list[dict],
                   outcomes: list[dict]) -> dict:
    """Everything the editor and the publisher need, from stored records only."""
    from . import ideas as idea_store

    script = idea.get("script") or {}
    beats = [b for b in (script.get("narrative") or []) if isinstance(b, dict)]
    claims = idea.get("claims") or []
    counts: dict[str, int] = {}
    for c in claims:
        counts[c.get("status") or "UNVALIDATED"] = counts.get(c.get("status") or "UNVALIDATED", 0) + 1
    thumbs = []
    for t in (script.get("thumbnail_concept"), idea.get("thumbnail_concept")):
        if t and t.strip() and t.strip() not in thumbs:
            thumbs.append(t.strip())
    shorts = [
        {"title": s.get("title"), "hook": s.get("hook"), "from_beat": s.get("from_beat"),
         "script": s.get("script")}
        for s in script.get("shorts") or [] if isinstance(s, dict)
    ]
    editing = dossier.get("editing_instructions") or {}
    preparation = dossier.get("preparation") or {}
    blocking = idea_store.blocking_claims(idea)
    # The treatment is part of the package. It is generated in the job now, so
    # the export no longer depends on a manual page; a missing or fallback
    # treatment is reported as missing, never presented as complete.
    from . import storytelling

    try:
        treatment_row = storytelling.treatment_version(idea.get("id"))
    except Exception:  # noqa: BLE001 - an unreadable treatment is reported missing
        treatment_row = None
    treatment = dict((treatment_row or {}).get("payload") or {})
    package_pending = list((script or {}).get("package_pending") or [])
    missing: list[str] = []
    if not script:
        missing.append("script")
    if package_pending:
        missing.extend(package_pending)
    if blocking:
        missing.append("open_claims")
    if not treatment_row:
        missing.append("treatment")
    elif treatment_row.get("fallback"):
        missing.append("treatment_fallback")
    return {
        "idea_id": idea.get("id"),
        "script_version": idea.get("current_version"),
        "approved": idea_store.approval_is_current(idea),
        "integrity": integrity(idea),
        "production_status": idea.get("production_status") or "idea",
        "format": publishing.get("format"),
        "title": publishing.get("title"),
        "alternative_titles": publishing.get("alternative_titles") or [],
        "description": publishing.get("description") or "",
        "chapters": chapters(beats),
        "tags": suggested_tags(idea, script, (dossier.get("preparation") or {}).get("software") or []),
        "thumbnail_concepts": thumbs,
        "shorts_candidates": shorts,
        "project": ({"id": project["id"], "stage": project["stage"],
                     "clips": project["clips"], "recording_id": project.get("recording_id")}
                    if project else None),
        "claims": {
            "total": len(claims),
            "by_status": counts,
            "open": [{"text": c.get("text"), "status": c.get("status"),
                      "reason": c.get("reason")} for c in blocking],
            "readiness": idea_store.readiness(idea),
        },
        "handoff": {
            "cut_order": [b.get("beat") for b in beats],
            "important_moments": [b.get("visual") for b in beats if b.get("visual")],
            "visual_rhythm": editing.get("visual_rhythm"),
            "captions": editing.get("captions"),
            "delivery": dossier.get("delivery_requirements") or {},
            # Mission 013 §20: a plain-language clip list a beginner can follow.
            "simple_edit": creator_execution.simple_edit(script, idea),
            "assembly": creator_execution.assembly_plan(idea, script),
        },
        "requirements": publishing.get("requirements") or {},
        # The recording side, from stored records only: what to bring, what to
        # prepare, the four standard checks, the software, and the demo and
        # B-roll the script asks for. Without this the handoff had the edit but
        # not the shoot, so an editor could not tell what a record needed.
        "preparation": {
            "hardware": preparation.get("hardware") or [],
            "software": preparation.get("software") or [],
            "recording_prep": preparation.get("recording_prep") or [],
            "setup_checklist": preparation.get("setup_checklist") or [],
            "demo_requirements": preparation.get("demo_requirements") or [],
            "broll_requirements": preparation.get("broll_requirements") or [],
        },
        "publication_checklist": publishing.get("publication_checklist") or [],
        "disclosure_checklist": publishing.get("disclosure_checklist") or [],
        "treatment": {
            "present": bool(treatment_row),
            "version": (treatment_row or {}).get("version"),
            "fallback": bool((treatment_row or {}).get("fallback")),
            "source": (treatment_row or {}).get("source"),
            "creative_direction": {
                "premise": treatment.get("premise"),
                "viewer_promise": treatment.get("viewer_promise"),
                "tone": treatment.get("tone"),
                "hook": script.get("hook") or idea.get("hook"),
                "humor_beats": treatment.get("humor_beats") or [],
                "twist_beat": treatment.get("twist_beat") or "",
            } if treatment_row else None,
            "title_options": treatment.get("title_options") or [],
        },
        "complete": not missing,
        "missing": missing,
        "ready_to_publish": bool(publishing.get("ready")),
        "publications": publications,
        "outcomes": outcomes,
        "can_record_outcome": bool(publications),
    }


def _num(value, *, kind=int, lo: float = 0, hi: float | None = None, field: str = ""):
    if value in (None, ""):
        return None
    try:
        out = kind(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number")
    if isinstance(out, float) and out != out:  # NaN
        raise ValueError(f"{field} must be a number")
    if out < lo or (hi is not None and out > hi):
        raise ValueError(f"{field} must be between {lo} and {hi}" if hi is not None
                         else f"{field} cannot be negative")
    return out


def validate_outcome(payload: dict, publications: list[dict]) -> dict:
    """A creator-entered outcome review. Only what the creator typed is kept;
    blank metrics stay null — nothing is estimated or filled in."""
    if not publications:
        raise ValueError("record the publication first; an outcome belongs to a "
                         "real published video")
    payload = payload or {}
    pub_id = payload.get("publication_id")
    pub = None
    if pub_id:
        pub = next((p for p in publications if p.get("id") == str(pub_id)), None)
        if pub is None:
            raise ValueError("unknown publication_id for this idea")
    else:
        pub = publications[0]
    platform = payload.get("platform") or pub.get("platform")
    if platform not in OUTCOME_PLATFORMS:
        raise ValueError("unknown platform")
    entry: dict = {
        "publication_id": pub.get("id"), "platform": platform, "url": pub.get("url"),
    }
    for field in OUTCOME_INT_FIELDS:
        entry[field] = _num(payload.get(field), kind=int, hi=10**12, field=field)
    for field, (lo, hi) in OUTCOME_FLOAT_FIELDS.items():
        entry[field] = _num(payload.get(field), kind=float, lo=lo, hi=hi, field=field)
    for field in OUTCOME_TEXT_FIELDS:
        text = payload.get(field)
        if text is not None and not isinstance(text, str):
            raise ValueError(f"{field} must be text")
        entry[field] = (text or "").strip()[:4000] or None
    measured = payload.get("measured_at")
    if measured:
        try:
            when = datetime.datetime.fromisoformat(str(measured).replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("measured_at must be an ISO date")
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        if when > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1):
            raise ValueError("measured_at cannot be in the future")
        entry["measured_at"] = when.isoformat()
    else:
        entry["measured_at"] = None
    has_metric = any(entry.get(f) is not None for f in OUTCOME_INT_FIELDS) or any(
        entry.get(f) is not None for f in OUTCOME_FLOAT_FIELDS)
    has_note = any(entry.get(f) for f in OUTCOME_TEXT_FIELDS)
    if not (has_metric or has_note):
        raise ValueError("enter at least one number or a note")
    return entry


_FEEDBACK_MISSING = (
    "production feedback storage is not migrated yet (0071_production_feedback); "
    "restart the API to apply it"
)


def _read_feedback(idea_id: str) -> list[dict]:
    try:
        rows = db.read("SELECT production_feedback FROM video_ideas WHERE id = %s", (idea_id,))
    except Exception as exc:  # column missing before the migration runs
        if "production_feedback" in str(exc):
            return []
        raise
    return list((rows[0][0] if rows else None) or [])


def _publications(idea_id: str) -> list[dict]:
    from . import publishing as publishing_store

    with db.session() as conn, conn.cursor() as cur:
        return publishing_store.publications_for(cur, idea_id)


@router.get("/production/ideas/{idea_id}/package")
def production_package(idea_id: str, request: Request):
    """The editing hand-off and publishing preparation for one idea."""
    from . import dossier as dossier_store
    from . import ideas as idea_store
    from . import publishing as publishing_store

    user, idea = idea_store.load_for_viewer(request, idea_id)
    channel, creator, records = idea_store._production_context(user, idea)
    return export_package(
        idea,
        publishing=publishing_store.build(idea, records=records, channel=channel),
        dossier=dossier_store.build(idea, channel=channel, creator=creator, records=records),
        project=_project_for_idea(user, idea_id),
        publications=_publications(idea_id),
        outcomes=_read_feedback(idea_id),
    )


@router.post("/production/ideas/{idea_id}/outcome")
def production_outcome(idea_id: str, request: Request, payload: dict):
    """Record what actually happened after publishing, as the creator reports it.

    Stored on the idea (`video_ideas.production_feedback`) and exposed through
    GET /production/feedback for channel intelligence. A published idea moves to
    `learning` (ideas.TRANSITIONS) once its first outcome is recorded.
    """
    from . import ideas as idea_store

    user, idea = _owned_idea(request, idea_id)
    publications = _publications(idea_id)
    try:
        entry = validate_outcome(payload, publications)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    existing = _read_feedback(idea_id)
    if len(existing) >= OUTCOME_MAX:
        raise HTTPException(409, f"at most {OUTCOME_MAX} outcome reviews per idea")
    entry.update({
        "id": str(uuid.uuid4()),
        "source": "creator_entered",
        "recorded_by": user["id"],
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "script_version": idea.get("approved_version") or idea.get("current_version"),
    })
    try:
        with db.session() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET production_feedback = "
                "coalesce(production_feedback, '[]'::jsonb) || %s::jsonb, "
                "production_status = CASE WHEN production_status = 'published' "
                "THEN 'learning' ELSE production_status END, updated_at = now() "
                "WHERE id = %s",
                (json.dumps([entry]), idea_id),
            )
    except Exception as exc:
        if "production_feedback" in str(exc):
            raise HTTPException(503, _FEEDBACK_MISSING)
        raise
    audit(user["id"], "production.outcome", "video_idea", idea_id,
          {"platform": entry["platform"], "views": entry.get("views")})
    idea_store._invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    return {"outcome": entry, "outcomes": _read_feedback(idea_id)}


def feedback_for(user: dict, channel_id: str | None = None, limit: int = 200) -> list[dict]:
    """Creator-entered production outcomes, one row per review, newest first.

    For channel intelligence: each row carries the idea's channel, format,
    opportunity type and script version, plus the creator's numbers and notes.
    `id` is stable and unique (use it as a source id).
    """
    params: dict = {"user": user["id"], "limit": max(1, min(int(limit), 500))}
    where = ("(v.owner_id = %(user)s::uuid OR v.assignee_id = %(user)s::uuid "
             "OR %(admin)s)")
    params["admin"] = user.get("role") == "admin"
    if channel_id:
        where += " AND v.channel_id = %(channel)s::uuid"
        params["channel"] = channel_id
    try:
        rows = db.read(
            "SELECT v.id, v.title, v.channel_id, v.platform, v.opportunity_type, "
            "v.production_status, f.item FROM video_ideas v, "
            "jsonb_array_elements(coalesce(v.production_feedback, '[]'::jsonb)) f(item) "
            f"WHERE {where} ORDER BY f.item->>'recorded_at' DESC LIMIT %(limit)s",
            params,
        )
    except Exception as exc:
        if "production_feedback" in str(exc):
            return []
        raise
    return [
        {**(item or {}), "idea_id": str(rid), "idea_title": title,
         "channel_id": str(ch) if ch else None, "format": platform,
         "opportunity_type": opp, "production_status": status}
        for rid, title, ch, platform, opp, status, item in rows
    ]


@router.get("/production/feedback")
def production_feedback(request: Request, channel_id: str | None = None, limit: int = 200):
    """Outcome reviews the creator recorded after publishing (never estimated)."""
    from . import ideas as idea_store

    user = current_user(request)
    if channel_id and not idea_store._is_uuid(channel_id):
        raise HTTPException(422, "channel_id must be a uuid")
    return {"items": feedback_for(user, channel_id, limit)}
