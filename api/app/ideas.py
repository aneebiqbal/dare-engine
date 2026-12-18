"""Persistent video ideas, versioned scripts and claim gates.

An idea is a first-class row so it can be opened, inspected, edited, approved
and archived. Scripts are immutable versions: a regeneration appends a version
instead of overwriting one, and a creator-edited field is never silently
replaced by the model.
"""
from __future__ import annotations

import datetime
import json
import threading
import time
import uuid

import jsonschema
from fastapi import APIRouter, Depends, HTTPException, Request

from . import claims as claim_plan
from . import db, platform_rules, scripts, personalization
from .ai import run_ai
from .config import settings
from .users import (
    audit, current_user, require_admin, require_role, session_token_hash,
)

REVIEW_SYSTEM = (
    "You are a senior editorial reviewer. Rate each dimension 0-4 against its "
    "anchor, give a short rationale and cite the evidence ids you used. Where "
    "the creator must verify something, say so under limitations. Never invent "
    "demand, growth or audience statistics. Return JSON only."
)

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "ratings": {
            "type": "object",
            "properties": {
                dim: {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "rating": {"type": "number", "minimum": 0, "maximum": 4},
                        "rationale": {"type": "string", "minLength": 10},
                        "evidence_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
                        "limitations": {"type": "string"},
                    },
                    "required": ["rating", "rationale"],
                }
                for dim in (
                    "audience_relevance", "verified_current_demand",
                    "originality_differentiation", "hook_packaging_potential",
                    "viewer_value_payoff", "creator_production_fit", "timeliness",
                    "evidence_quality",
                )
            },
        }
    },
    "required": ["ratings"],
}

router = APIRouter()

IDEA_COLUMNS = (
    "id, topic_id, run_id, fingerprint, title, angle, audience, why_now, hook, "
    "promise, platform, duration_seconds, language, production_effort, "
    "thumbnail_concept, alternative_titles, sources, editorial, rules_applied, "
    "claims, script, status, current_version, edited_fields, created_at, "
    "updated_at, production_status, production_notes, checklist, "
    "platform_drafts, recording_id, owner_id, editorial_review, "
    "claim_resolutions, rejection_reason, channel_id, approved_version, "
    "approval_fingerprint, opportunity_type, demand_signal_ids, angles, "
    "gaps, qualification, concept, assignee_id, assigned_by, assigned_at, "
    "due_date, priority"
)

EDITABLE = {
    "title", "angle", "audience", "why_now", "hook", "promise", "platform",
    "duration_seconds", "language", "production_effort", "thumbnail_concept",
    "alternative_titles", "status", "script", "production_status",
    "production_notes", "checklist", "platform_drafts", "recording_id",
}
STATUSES = ("candidate", "approved", "rejected", "archived")
PRODUCTION_STATUSES = (
    "idea", "approved", "assigned", "preparing", "ready_to_record",
    "recorded", "editing", "review_required", "changes_requested",
    "ready_to_publish", "published", "learning", "archived",
)
# Explicit, auditable ways a creator may deal with a flagged claim. None of them
# turns an unsupported assertion into externally verified evidence.
CLAIM_ACTIONS = (
    "removed", "rewritten", "creator_supplied", "personally_verified",
    "opinion_hypothesis", "attached_evidence",
)
GATE_RESOLVING_ACTIONS = set(CLAIM_ACTIONS) | {"acknowledged"}
# Formats that legitimately carry no externally checkable factual claim.
CLAIM_FREE_REASONS = (
    "personal_story", "comedy_sketch", "opinion", "creative_demo", "other",
)
# Allowed forward transitions. `archived` is reachable from any state and can
# be recovered back to `idea`; publishing is never automatic.
TRANSITIONS = {
    "idea": {"approved", "rejected", "archived"},
    "approved": {"assigned", "ready_to_record", "archived"},
    "assigned": {"preparing", "ready_to_record", "archived"},
    "preparing": {"ready_to_record", "archived"},
    "ready_to_record": {"recorded", "archived"},
    "recorded": {"editing", "archived"},
    "editing": {"review_required", "archived"},
    "review_required": {"ready_to_publish", "changes_requested", "archived"},
    "changes_requested": {"editing", "archived"},
    "ready_to_publish": {"published", "archived"},
    "published": {"learning", "archived"},
    "learning": {"archived"},
    "archived": {"idea"},
}


def _idea(row) -> dict:
    return {
        "id": str(row[0]),
        "topic_id": str(row[1]) if row[1] else None,
        "run_id": str(row[2]) if row[2] else None,
        "fingerprint": row[3],
        "title": row[4],
        "angle": row[5],
        "audience": row[6],
        "why_now": row[7],
        "hook": row[8],
        "promise": row[9],
        "platform": row[10],
        "duration_seconds": row[11],
        "language": row[12],
        "production_effort": row[13],
        "thumbnail_concept": row[14],
        "alternative_titles": row[15] or [],
        "sources": row[16] or [],
        "editorial": row[17] or {},
        "rules_applied": row[18] or [],
        "claims": row[19] or [],
        "script": row[20],
        "status": row[21],
        "current_version": row[22],
        "edited_fields": row[23] or [],
        "created_at": row[24].isoformat() if row[24] else None,
        "updated_at": row[25].isoformat() if row[25] else None,
        "production_status": row[26],
        "production_notes": row[27],
        "checklist": row[28] or {},
        "platform_drafts": row[29] or {},
        "recording_id": str(row[30]) if row[30] else None,
        "owner_id": str(row[31]) if row[31] else None,
        "editorial_review": row[32],
        "claim_resolutions": row[33] or [],
        "rejection_reason": row[34],
        "channel_id": str(row[35]) if len(row) > 35 and row[35] else None,
        "approved_version": row[36] if len(row) > 36 else None,
        "approval_fingerprint": row[37] if len(row) > 37 else None,
        "opportunity_type": row[38] if len(row) > 38 else None,
        "demand_signal_ids": row[39] or [] if len(row) > 39 else [],
        "angles": row[40] or [] if len(row) > 40 else [],
        "gaps": row[41] or [] if len(row) > 41 else [],
        "qualification": row[42] or {} if len(row) > 42 else {},
        "concept": row[43] or {} if len(row) > 43 else {},
        "assignee_id": str(row[44]) if len(row) > 44 and row[44] else None,
        "assigned_by": str(row[45]) if len(row) > 45 and row[45] else None,
        "assigned_at": row[46].isoformat() if len(row) > 46 and row[46] else None,
        "due_date": row[47].isoformat() if len(row) > 47 and row[47] else None,
        "priority": row[48] if len(row) > 48 else "medium",
    }


def get_idea(idea_id: str) -> dict | None:
    # A single read-only statement: one round trip in autocommit.
    rows = db.read(f"SELECT {IDEA_COLUMNS} FROM video_ideas WHERE id = %s", (idea_id,))
    return _idea(rows[0]) if rows else None


_IDEA_COLUMN_COUNT = len(IDEA_COLUMNS.split(","))
_V_COLUMNS = ", ".join(f"v.{c.strip()}" for c in IDEA_COLUMNS.split(","))

# The whole idea page in ONE statement: the session and its user, the idea (only
# if this viewer may see it), the channel name, the version list (metadata only;
# old scripts load on demand) and the published statements of the applied rules.
# Opening an idea therefore costs one round trip, runs no validator and calls no
# model or provider.
_VIEWER_IDEA_SQL = f"""
WITH me AS (
    SELECT u.id, u.email, u.display_name, u.role
    FROM sessions s JOIN users u ON u.id = s.user_id
    WHERE s.token = %s AND s.expires_at > now()
)
SELECT me.id, me.email, me.display_name, me.role, i.*
FROM me
LEFT JOIN LATERAL (
    SELECT {_V_COLUMNS},
        (SELECT c.display_name FROM creator_channels c
          WHERE c.id = v.channel_id) AS channel_name,
        (SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'id', x.id, 'version', x.version, 'edit_note', x.edit_note,
                    'created_at', x.created_at) ORDER BY x.version), '[]'::jsonb)
           FROM video_idea_versions x WHERE x.idea_id = v.id) AS versions,
        (SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'slug', r.slug, 'version', pv.version,
                    'platform', r.platform, 'format', r.format,
                    'statement', pv.statement,
                    'evidence_level', pv.evidence_level,
                    'source_urls', coalesce(to_jsonb(pv.source_urls), '[]'::jsonb),
                    'enforcement_type', pv.enforcement_type,
                    'limitations', pv.limitations) ORDER BY a.ord), '[]'::jsonb)
           FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(v.rules_applied) = 'array'
                         THEN v.rules_applied ELSE '[]'::jsonb END
                ) WITH ORDINALITY AS a(item, ord)
           JOIN platform_rules r ON r.slug = a.item->>'slug'
           JOIN platform_rule_versions pv
             ON pv.rule_id = r.id AND pv.status = 'published'
            AND pv.version::text = a.item->>'version') AS rules
    FROM video_ideas v
    WHERE v.id = %s
      AND (me.role = 'admin' OR v.owner_id = me.id OR v.assignee_id = me.id)
) i ON true
"""


def _is_uuid(value: str) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def _script_complete(idea: dict) -> bool:
    """A stored script that passes the completeness bar (narration + words)."""
    from . import scripts

    script = idea.get("script")
    if not script:
        return False
    ok, _reason = scripts.completeness(script)
    return ok


# What a finished recommendation contains (owner, 2026-12-03). Content only:
# whether its facts hold is `readiness`, a separate state.
RECOMMENDATION_ITEMS = (
    "title", "premise", "audience", "evidence", "hook", "spoken_script",
    "narrative", "scenes", "examples", "visual_instructions", "shot_list",
    "recording_prep", "thumbnail_concepts", "publishing_description", "shorts",
)
RECOMMENDATION_STATES = ("complete", "incomplete")


def recommendation(idea: dict) -> dict:
    """``{"state": complete|incomplete, "missing": [{item, reason}], "checks"}``.

    A recommendation is complete only when every item of
    ``RECOMMENDATION_ITEMS`` is present in the stored idea and its current
    script. Package fields still pending are missing, never assumed."""
    idea = idea or {}
    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    beats = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
    pending = set(script.get("package_pending") or [])
    missing: list[dict] = []

    def need(item: str, ok: bool, reason: str) -> None:
        if not ok:
            missing.append({"item": item, "reason": reason})

    def filled(value, n: int = 3) -> bool:
        return len(" ".join(str(value or "").split())) >= n

    complete, why = scripts.completeness(script) if script else (False, "no script yet")
    need("title", filled(idea.get("title"), 8), "no title")
    need("premise", filled(concept.get("premise") or idea.get("promise"), 15), "no premise")
    need("audience", filled(script.get("audience") or idea.get("audience"), 5), "no audience")
    need("evidence", bool([s for s in idea.get("sources") or [] if s]), "cites no source")
    need("hook", filled(script.get("hook") or idea.get("hook"), 8), "no hook")
    need("spoken_script", complete, why or "no complete spoken script")
    need("narrative", len([s for s in script.get("structure") or [] if (s or {}).get("point")])
         >= scripts.SCRIPT_MIN_BEATS or len(beats) >= scripts.SCRIPT_MIN_BEATS,
         "no beat-by-beat narrative")
    need("scenes", len(beats) >= scripts.SCRIPT_MIN_BEATS, "fewer scenes than beats needed")
    need("examples", filled(concept.get("demonstration") or concept.get("visible_result"), 15)
         or bool(script.get("demo_requirements")), "no worked example or demonstration")
    blind = [b.get("beat") for b in beats if not filled(b.get("visual"), 5)]
    need("visual_instructions", bool(beats) and not blind,
         f"beat(s) without visual instructions: {', '.join(map(str, blind[:3]))}"
         if blind else "no visual instructions")
    need("shot_list", len(script.get("shot_list") or []) >= 2, "no shot list")
    need("recording_prep", len(script.get("recording_prep") or []) >= 2
         and "recording_prep" not in pending, "no recording preparation")
    need("thumbnail_concepts", filled(script.get("thumbnail_concept")
                                      or idea.get("thumbnail_concept"), 10)
         and "thumbnail_concept" not in pending, "no thumbnail concept (or still pending)")
    need("publishing_description", filled(script.get("publishing_description"), 40)
         and "publishing_description" not in pending,
         "no publishing description (or still pending)")
    need("shorts", bool(script.get("shorts")), "no Shorts opportunity")
    checks = {item: not any(m["item"] == item for m in missing) for item in RECOMMENDATION_ITEMS}
    return {"state": "incomplete" if missing else "complete",
            "missing": missing, "checks": checks}


def delivery_state(idea: dict) -> dict:
    """The three delivery states a creator watches, kept distinct.

    ``narration`` is the spoken script (``scripts.completeness``: enough beats,
    words and a hook). ``package`` is the judgement fields (thumbnail, titles,
    description, effort) that fill after the save. ``recordable`` is both:
    a saved narration whose package is complete. Never inferred from a run
    status, and never raised by a marker."""
    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    complete, _why = scripts.completeness(script) if script else (False, "no script yet")
    pending = [k for k in (script.get("package_pending") or []) if k]
    if not script:
        narration = "none"
    elif complete:
        narration = "ready"
    else:
        narration = "generating"
    package = "none" if not complete else ("pending" if pending else "complete")
    return {"narration": narration, "package": package,
            "recordable": bool(complete and not pending),
            "pending_fields": pending}


_recommendation_of = recommendation


def _recording_owned(user_id: str, recording_id) -> bool:
    """True only when the recording exists and belongs to this user.

    `video_ideas.recording_id` has no foreign key, so the gate that marks a
    video ready to publish must verify ownership rather than trust a non-null
    value.
    """
    if not recording_id or not _is_uuid(str(recording_id)):
        return False
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id FROM studio_recordings WHERE id = %s", (str(recording_id),)
            )
            row = cur.fetchone()
    return row is not None and str(row[0]) == str(user_id)


def load_for_viewer(request: Request, idea_id: str) -> tuple[dict, dict]:
    """(user, idea) for a read endpoint, in one round trip.

    Collapses the session lookup, the idea read and the visibility check that
    each read route used to do as separate transactions. Raises 401 without a
    live session and 404 when the idea does not exist or is not this viewer's
    (same isolation rule as `_can_view`). The idea carries three extra keys:
    `channel_name`, `versions` (metadata) and `rules`.
    """
    token_hash = session_token_hash(request)
    if not _is_uuid(idea_id):
        # Still authenticate, so an anonymous caller gets 401, not 404.
        current_user(request)
        raise HTTPException(404, "idea not found")
    rows = db.read(_VIEWER_IDEA_SQL, (token_hash, idea_id))
    if not rows:
        raise HTTPException(status_code=401, detail="session expired")
    row = rows[0]
    user = {
        "id": str(row[0]), "email": row[1], "display_name": row[2], "role": row[3],
    }
    idea_row = row[4:]
    if idea_row[0] is None:
        raise HTTPException(404, "idea not found")
    idea = _idea(idea_row[:_IDEA_COLUMN_COUNT])
    extra = idea_row[_IDEA_COLUMN_COUNT:]
    idea["channel_name"] = extra[0]
    idea["versions"] = extra[1] or []
    idea["rules"] = extra[2] or []
    return user, idea


def _can_view(user: dict, idea: dict) -> bool:
    """Cross-creator isolation: staff, the owner, or the assigned creator.

    An ownerless legacy row is admin-only; it is never world-readable.
    """
    if user.get("role") == "admin":
        return True
    return idea.get("owner_id") == user["id"] or idea.get("assignee_id") == user["id"]


def list_ideas(status: str | None = None, topic_id: str | None = None,
               run_id: str | None = None, owner_id: str | None = None,
               channel_id: str | None = None, limit: int = 50) -> list[dict]:
    where, params = [], []
    if status:
        where.append("status = %s")
        params.append(status)
    if owner_id:
        where.append("owner_id = %s")
        params.append(owner_id)
    if channel_id:
        where.append("channel_id = %s")
        params.append(channel_id)
    if topic_id:
        where.append("topic_id = %s")
        params.append(topic_id)
    if run_id:
        where.append("run_id = %s")
        params.append(run_id)
    query = f"SELECT {IDEA_COLUMNS} FROM video_ideas "
    query += f"WHERE {' AND '.join(where)} " if where else ""
    # A missing or malformed score sorts last; never invented.
    query += "ORDER BY (editorial->>'score')::numeric DESC NULLS LAST, created_at DESC LIMIT %s"
    params.append(limit)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return [_idea(r) for r in rows]


def count_for_run(run_id: str) -> int:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM video_ideas WHERE run_id = %s", (run_id,))
            return int(cur.fetchone()[0])


def _refresh_execution(cur, idea_id: str, creator: dict | None = None) -> None:
    """Store the deterministic filmability verdict + create-first plan.

    Reads through the caller's cursor so it sees the script/concept this
    transaction has just written; advisory product state only, so every error is
    swallowed by design and can never lose the idea or its script.

    The work runs on a savepoint. A failure used to leave the caller's
    transaction aborted (a database migrated before 0105 has no ``filmability``
    column), so an advisory write silently poisoned the real write that called
    it. Rolling back to the savepoint keeps the caller's transaction usable.
    """
    try:
        from . import creator_execution
    except Exception:  # noqa: BLE001 - advisory state never blocks a real write
        return
    try:
        cur.execute("SAVEPOINT refresh_execution")
    except Exception:  # noqa: BLE001 - the caller's transaction is already unusable
        return
    try:
        cur.execute(
            "SELECT title, angle, promise, production_effort, concept, script, "
            "channel_id, status FROM video_ideas WHERE id = %s", (idea_id,))
        row = cur.fetchone()
        if row is None:
            return
        title, angle, promise, effort, concept, script, channel_id, status = row
        persona = {}
        cur.execute("SELECT persona FROM creator_channels WHERE id = %s", (channel_id,))
        prow = cur.fetchone()
        if prow and prow[0]:
            persona = prow[0]
        ctx = dict(creator or {})
        ctx["persona"] = persona
        idea = {
            "id": idea_id, "title": title, "angle": angle, "promise": promise,
            "production_effort": effort, "concept": concept or {},
            "script": script if isinstance(script, dict) else {},
            "channel_id": channel_id, "status": status,
        }
        film = creator_execution.filmability(idea, ctx)
        plan = film.pop("plan")
        cur.execute(
            "UPDATE video_ideas SET filmability = %s, action_plan = %s "
            "WHERE id = %s",
            (json.dumps(film), json.dumps(plan), idea_id),
        )
        cur.execute("RELEASE SAVEPOINT refresh_execution")
    except Exception:  # noqa: BLE001 - advisory state never blocks a real write
        cur.execute("ROLLBACK TO SAVEPOINT refresh_execution")


def save_idea(cur, *, topic_id, run_id, candidate: dict, script: dict,
              claims: list, editorial: dict, rules_applied: list,
              creator: dict | None = None, owner_id: str | None = None,
              channel_id: str | None = None, opportunity_type: str | None = None,
              demand_signal_ids: list | None = None, angles: list | None = None,
              gaps: list | None = None, qualification: dict | None = None,
               concept: dict | None = None):
    """Insert the opportunity and its first script version. Idempotent.

    Returns (idea_id, created). A resumed run finds the existing row and does
    not duplicate the recommendation. `claims` are already validated against
    stored evidence by the caller.
    """
    fingerprint = scripts.idea_fingerprint(
        topic_id, candidate.get("title", ""), candidate.get("angle", "")
    )
    # Traceability: every stored validation names the validator, the exact
    # script version and the content fingerprint it was checked against.
    validation_fingerprint = script_fingerprint(script)
    for claim in claims:
        claim["script_version"] = 1
        claim["script_fingerprint"] = validation_fingerprint
    cur.execute(
        "INSERT INTO video_ideas (topic_id, run_id, fingerprint, title, angle, "
        "audience, why_now, hook, promise, platform, duration_seconds, language, "
        "production_effort, thumbnail_concept, alternative_titles, sources, "
        "editorial, rules_applied, claims, script, status, current_version, "
        "owner_id, channel_id, opportunity_type, demand_signal_ids, angles, "
        "gaps, qualification, concept) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
        "'candidate',1,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (fingerprint) DO NOTHING RETURNING id",
        (
            topic_id, run_id, fingerprint,
            candidate.get("title"), candidate.get("angle"),
            candidate.get("audience"), candidate.get("why_now"),
            script.get("hook") or candidate.get("hook"),
            candidate.get("promise"),
            candidate.get("platform") or "youtube_long",
            script.get("estimated_minutes"),
            (creator or {}).get("language"),
            script.get("production_effort"),
            script.get("thumbnail_concept"),
            json.dumps(script.get("alternative_titles") or []),
            json.dumps(candidate.get("sources") or []),
            json.dumps(editorial or {}),
            json.dumps(rules_applied or []),
            json.dumps(claims),
            json.dumps(script),
            owner_id,
            channel_id,
            opportunity_type or (candidate.get("qualification") or {}).get("classification"),
            json.dumps(demand_signal_ids or (candidate.get("qualification") or {}).get("signals") or []),
            json.dumps(angles if angles is not None else candidate.get("angles") or []),
            json.dumps(gaps or []),
            json.dumps(qualification or candidate.get("qualification") or {}),
            json.dumps(concept or candidate.get("concept") or {}),
        ),
    )
    row = cur.fetchone()
    if row is None:
        cur.execute("SELECT id FROM video_ideas WHERE fingerprint = %s", (fingerprint,))
        existing = cur.fetchone()
        return (str(existing[0]) if existing else None), False
    idea_id = str(row[0])
    cur.execute(
        "INSERT INTO video_idea_versions (idea_id, version, script, claims, edit_note) "
        "VALUES (%s, 1, %s, %s, %s)",
        (idea_id, json.dumps(script), json.dumps(claims), "generated"),
    )
    _refresh_execution(cur, idea_id, creator)
    return idea_id, True


# --- progressive research writes -------------------------------------------
#
# A research run saves a concept the moment it qualifies, then writes its
# script. The idea row is the same one throughout: `script_state` moves
# generating -> ready | failed (`none` for a concept-only run), and a failure
# keeps the real reason in `script_error`. Columns come from migration 0060;
# before it is applied the state is simply not stored and readers derive it
# from the script body and the run, as they always did.

SCRIPT_STATES = ("none", "generating", "ready", "failed")


def _set_script_state(cur, idea_id: str, state: str, error: str | None = None) -> bool:
    """Store the script state on the idea. False when 0060 is not applied."""
    cur.execute("SAVEPOINT script_state")
    try:
        cur.execute(
            "UPDATE video_ideas SET script_state = %s, script_error = %s, "
            "script_updated_at = now(), updated_at = now() WHERE id = %s",
            (state, (error or None) and str(error)[:500], idea_id),
        )
        cur.execute("RELEASE SAVEPOINT script_state")
        return True
    except Exception:  # noqa: BLE001 - the column does not exist yet
        cur.execute("ROLLBACK TO SAVEPOINT script_state")
        return False


def save_concept(cur, *, topic_id, run_id, candidate: dict, editorial: dict,
                 rules_applied: list, creator: dict | None = None,
                 owner_id: str | None = None, channel_id: str | None = None,
                 demand_signal_ids: list | None = None, gaps: list | None = None,
                 script_state: str = "generating"):
    """Insert a qualified concept before its script exists. Idempotent.

    Returns (idea_id, created). No script and no version row are written: the
    first version is the first real script (``attach_script``). A resumed run
    finds the row by fingerprint and never duplicates it.
    """
    fingerprint = scripts.idea_fingerprint(
        topic_id, candidate.get("title", ""), candidate.get("angle", "")
    )
    qualification = candidate.get("qualification") or {}
    cur.execute(
        "INSERT INTO video_ideas (topic_id, run_id, fingerprint, title, angle, "
        "audience, why_now, hook, promise, platform, language, sources, "
        "editorial, rules_applied, claims, script, status, current_version, "
        "owner_id, channel_id, opportunity_type, demand_signal_ids, angles, "
        "gaps, qualification, concept) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'[]',NULL,"
        "'candidate',0,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (fingerprint) DO NOTHING RETURNING id",
        (
            topic_id, run_id, fingerprint,
            candidate.get("title"), candidate.get("angle"),
            candidate.get("audience") or "", candidate.get("why_now") or "",
            candidate.get("hook") or "", candidate.get("promise") or "",
            candidate.get("platform") or "youtube_long",
            (creator or {}).get("language"),
            json.dumps(candidate.get("sources") or []),
            json.dumps(editorial or {}),
            json.dumps(rules_applied or []),
            owner_id, channel_id,
            qualification.get("classification"),
            json.dumps(demand_signal_ids or qualification.get("signals") or []),
            json.dumps(candidate.get("angles") or []),
            json.dumps(gaps or []),
            json.dumps(qualification),
            json.dumps(candidate.get("concept") or {}),
        ),
    )
    row = cur.fetchone()
    if row is None:
        cur.execute(
            "SELECT id::text, run_id::text FROM video_ideas WHERE fingerprint = %s",
            (fingerprint,))
        existing = cur.fetchone()
        idea_id = str(existing[0]) if existing else None
        owner = str(existing[1]) if existing and existing[1] else None
        if idea_id and owner == str(run_id):
            # A reordered tournament or a resumed run saves the same concept
            # again. Keep this run's row; refresh only its script state.
            # A row owned by an earlier run is left untouched.
            _set_script_state(cur, idea_id, script_state)
        return idea_id, False
    idea_id = str(row[0])
    _set_script_state(cur, idea_id, script_state)
    _refresh_execution(cur, idea_id, creator)
    return idea_id, True


def concept_run_id(cur, idea_id: str) -> str | None:
    """The run that owns an existing concept row, or None.

    A resumed run finds its own row. A later run that collides with an
    earlier fingerprint must not treat that row as a new idea.
    """
    cur.execute("SELECT run_id::text FROM video_ideas WHERE id = %s", (idea_id,))
    found = cur.fetchone()
    return str(found[0]) if found and found[0] else None


def set_idea_angles(cur, idea_id: str, angles: list) -> None:
    cur.execute(
        "UPDATE video_ideas SET angles = %s, updated_at = now() WHERE id = %s",
        (json.dumps(angles or []), idea_id),
    )


def attach_script(cur, idea_id: str, script: dict, claims: list,
                  creator: dict | None = None) -> bool:
    """Write a finished generated script, as version 1 or the next version.

    Returns False when a complete script is already stored (a resumed run, or a
    creator who regenerated in the meantime): nothing is overwritten.

    A recovered concept is saved at version 1 with an empty body (see
    candidate_recovery). That is not a script, so the first real script becomes
    version 2. Before 2026-12-06 the write required `current_version = 0`, so
    every regeneration of a recovered idea returned 409 and the script never
    landed: the idea stayed "generating" forever.
    """
    from . import scripts

    # The canonical gate, applied to the body being written: a script is only
    # ever stored as "ready" when it is recordable (scripts.completeness).
    # Honesty repair converts "I built…" on a proposed experiment to future tense
    # before the gate, so a worker that still narrates past tense can land.
    script = scripts.repair_unrun_narration(script)
    complete, _reason = scripts.completeness(script)
    if not complete:
        return False

    cur.execute("SELECT current_version, script FROM video_ideas WHERE id = %s",
                (idea_id,))
    row = cur.fetchone()
    if row is None:
        return False
    current_version = int(row[0] or 0)
    existing = row[1] if isinstance(row[1], dict) else {}
    if scripts.completeness(existing)[0]:
        return False
    version = current_version + 1 if current_version >= 1 else 1
    validation_fingerprint = script_fingerprint(script)
    for claim in claims:
        claim["script_version"] = version
        claim["script_fingerprint"] = validation_fingerprint
    cur.execute(
        "UPDATE video_ideas SET script = %s, claims = %s, current_version = %s, "
        "hook = COALESCE(%s, hook), duration_seconds = %s, production_effort = %s, "
        "thumbnail_concept = %s, alternative_titles = %s, "
        "approved_version = NULL, approval_fingerprint = NULL, updated_at = now() "
        "WHERE id = %s AND current_version = %s RETURNING id",
        (
            json.dumps(script), json.dumps(claims), version,
            script.get("hook"),
            script.get("estimated_minutes"), script.get("production_effort"),
            script.get("thumbnail_concept"),
            json.dumps(script.get("alternative_titles") or []), idea_id,
            current_version,
        ),
    )
    if cur.fetchone() is None:
        return False
    cur.execute(
        "INSERT INTO video_idea_versions (idea_id, version, script, claims, edit_note) "
        "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (idea_id, version, json.dumps(script), json.dumps(claims), "generated"),
    )
    _set_script_state(cur, idea_id, "ready")
    save_script_progress(cur, idea_id, None)
    _refresh_execution(cur, idea_id, creator)
    return True


def fail_script(cur, idea_id: str, error: str) -> None:
    """Record that this idea's script could not be written, and why. The
    concept stays; the creator can retry through the regenerate route."""
    _set_script_state(cur, idea_id, "failed", error)


def fail_pending_scripts(run_id: str, error: str) -> int:
    """A run that stops leaves no idea claiming its script is still coming,
    except the scripts a bounded background continuation is writing now."""
    continuing = continuing_ids()
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas SET script_state = 'failed', "
                    "script_error = %s, script_updated_at = now() "
                    "WHERE run_id = %s AND script_state = 'generating' "
                    "AND NOT (id::text = ANY(%s))",
                    (str(error)[:500], run_id, continuing),
                )
                return cur.rowcount
    except Exception:  # noqa: BLE001 - pre-0060: nothing was stored to correct
        return 0


# --- script continuation ----------------------------------------------------
# A research run that runs out of time before or during a script no longer
# fails it: the script is handed to ONE bounded background continuation
# (intelligence.continue_scripts) that writes the run's remaining scripts one
# at a time, each under SCRIPT_DEADLINE_SECONDS. The idea stays "generating"
# while it does. The registry is per process (the continuation runs in the
# process that ran the research); a process that dies leaves the marker to
# fail_stranded_scripts, and Regenerate then resumes from script_progress.

_CONTINUING: set[str] = set()
_CONTINUING_LOCK = threading.Lock()


def continuing_ids() -> list[str]:
    with _CONTINUING_LOCK:
        return sorted(_CONTINUING)


def mark_continuing(idea_ids, on: bool = True) -> None:
    with _CONTINUING_LOCK:
        for idea_id in idea_ids:
            if on:
                _CONTINUING.add(str(idea_id))
            else:
                _CONTINUING.discard(str(idea_id))


def save_script_progress(cur, idea_id: str, progress: dict | None) -> bool:
    """Store the parts of a script written so far (migration 0086). False
    when the column does not exist yet: the writer then starts over."""
    cur.execute("SAVEPOINT script_progress")
    try:
        cur.execute(
            "UPDATE video_ideas SET script_progress = %s, "
            "script_updated_at = now() WHERE id = %s",
            (json.dumps(progress, default=str) if progress else None, idea_id),
        )
        cur.execute("RELEASE SAVEPOINT script_progress")
        return True
    except Exception:  # noqa: BLE001 - pre-0086
        cur.execute("ROLLBACK TO SAVEPOINT script_progress")
        return False


def load_script_progress(idea_id: str) -> dict | None:
    try:
        rows = db.read("SELECT script_progress FROM video_ideas WHERE id = %s", (idea_id,))
    except Exception:  # noqa: BLE001 - pre-0086
        return None
    value = rows[0][0] if rows else None
    return value if isinstance(value, dict) else None


def restamp_generating(cur, idea_id: str) -> None:
    """Keep a continuing script visibly alive (and out of the stranded sweep)."""
    cur.execute(
        "UPDATE video_ideas SET script_state = 'generating', script_error = NULL, "
        "script_updated_at = now() WHERE id = %s AND script_state IN "
        "('generating', 'failed') AND (script IS NULL OR script = '{}'::jsonb)",
        (idea_id,),
    )


# A regeneration runs inside one request; well past this, a "generating" marker
# with no live run behind it is a leftover from a process that died.
STRANDED_SCRIPT_MINUTES = 20
# A script whose device never came back must not be re-queued forever: the
# reconcile sweep re-stamps the marker each time, so the grace above never
# fires and the creator sees "Generating…" with no job behind it. After this
# many attempts the marker fails clearly; a deliberate rewrite starts a fresh
# generation (generation 0) and is unaffected.
MAX_SCRIPT_REQUEUES = 3
STRANDED_SCRIPT_ERROR = (
    "the research run stopped before this script was written; "
    "Regenerate writes it now"
)


def fail_stranded_scripts(grace_minutes: int = STRANDED_SCRIPT_MINUTES) -> int:
    """Fail "generating" scripts nothing is still writing. Never raises.

    The run-level cleanup (`fail_pending_scripts`) only fires on the paths that
    know a run stopped; an interrupted, orphaned or crashed run left its ideas
    showing "Generating script" forever. A marker is stranded when its run is
    not running/waiting/paused (or is gone) and it has not moved for the grace
    period, so a live regeneration, which re-stamps the marker, is untouched.
    """
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas v SET script_state = 'failed', "
                    "script_error = %s, script_updated_at = now() "
                    "WHERE v.script_state = 'generating' "
                    "AND COALESCE(v.script_updated_at, v.created_at) "
                    "    < now() - make_interval(mins => %s) "
                    "AND NOT EXISTS (SELECT 1 FROM research_runs r "
                    "  WHERE r.id = v.run_id "
                    "  AND r.status IN ('running', 'waiting', 'paused')) "
                    # A durable script_write job is the real health signal: while
                    # it is queued or running the script is being written, however
                    # stale its timestamp looks (a long prompt, a slow model).
                    "AND NOT EXISTS (SELECT 1 FROM jobs j "
                    "  WHERE j.payload->>'idea_id' = v.id::text "
                    "  AND j.kind = %s AND j.state IN ('queued', 'running'))",
                    (STRANDED_SCRIPT_ERROR, grace_minutes, _script_job_kind()),
                )
                return cur.rowcount
    except Exception:  # noqa: BLE001 - pre-0060, or a sweep is best effort
        return 0


def _script_job_kind() -> str:
    from . import research_worker

    return research_worker.KIND_SCRIPT


def reconcile_stranded_scripts() -> int:
    """Queue a durable write for a ``generating`` script with no live job.

    Health comes from a real job lease, never from a timestamp: a script whose
    ``script_write`` job is queued or running is being written, however stale its
    ``script_updated_at`` looks. Only a script with no job at all — or whose job
    already finished or failed — is re-queued, and the generation counter keeps
    the idempotency key from colliding, so this cannot loop.
    """
    kind = _script_job_kind()
    try:
        rows = db.read(
            "SELECT i.id::text, p.user_id::text, "
            "  (SELECT count(*) FROM jobs j WHERE j.payload->>'idea_id' = i.id::text "
            "   AND j.kind = %s) "
            "FROM video_ideas i "
            "JOIN creator_channels c ON c.id = i.channel_id "
            "JOIN creator_profiles p ON p.id = c.profile_id "
            "WHERE i.script_state = 'generating' "
            # A generating marker with a complete stored script is a stuck
            # marker, not work to re-queue; the write path now clears it.
            "AND COALESCE(jsonb_array_length(i.script->'narrative'), 0) = 0 "
            "AND NOT EXISTS (SELECT 1 FROM jobs j "
            "  WHERE j.payload->>'idea_id' = i.id::text AND j.kind = %s "
            "  AND j.state IN ('queued', 'running'))",
            (kind, kind),
        ) or []
    except Exception:  # noqa: BLE001 - a sweep is best effort
        return 0
    queued = 0
    for idea_id, user_id, gens in rows:
        if not user_id:
            continue
        if int(gens or 0) >= MAX_SCRIPT_REQUEUES:
            try:
                db.write_one(
                    "UPDATE video_ideas SET script_state = 'failed', "
                    "script_error = %s, script_updated_at = now() WHERE id = %s",
                    (STRANDED_SCRIPT_ERROR, idea_id))
            except Exception:  # noqa: BLE001 - a sweep is best effort
                pass
            continue
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    enqueue_script_job(cur, idea_id, user_id, int(gens or 0))
            queued += 1
        except Exception:  # noqa: BLE001 - one bad idea must not stop the sweep
            continue
    return queued


def _records_for_topic(topic_id: str) -> list[dict]:
    rows = db.read(
        "SELECT provider, method, source_url, external_id, title, summary, "
        "published_at, fingerprint, retrieved_at FROM evidence_items "
        "WHERE topic_id = %s ORDER BY retrieved_at DESC LIMIT 200",
        (topic_id,),
    )
    return [
        {
            "provider": r[0], "method": r[1], "source_url": r[2],
            "external_id": r[3], "title": r[4], "summary": r[5],
            "published_at": r[6].isoformat() if r[6] else None,
            # (Agent C, QA D8) stored per topic as "<fp>@<topic>"; the source's
            # own fingerprint is the part before "@".
            "fingerprint": str(r[7] or "").split("@", 1)[0],
            # When it was actually retrieved, so reused evidence shows its age.
            "retrieved_at": r[8].isoformat() if len(r) > 8 and r[8] else None,
        }
        for r in rows
    ]


def blocking_claims(idea: dict) -> list[dict]:
    """Flagged claims the creator has not yet resolved.

    A resolution clears the approval gate; it never rewrites the original
    external validation status, which stays on the claim and in version history.
    """
    resolved = {
        r.get("claim") for r in (idea.get("claim_resolutions") or [])
        if r.get("action") in GATE_RESOLVING_ACTIONS
    }
    return [
        c for c in (idea.get("claims") or [])
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
        and (c.get("text") or "") not in resolved
    ]


def repair_hint(claim: dict, records: list[dict]) -> dict:
    """A narrowly scoped repair suggestion for one unsupported claim.

    This never invents a citation. It either points at the closest real stored
    evidence (and says what revalidation would produce), or tells the creator to
    remove/rewrite the sentence or mark it as their own information.
    """
    text = (claim.get("text") or "").strip()
    base = {
        "text": text, "status": claim.get("status"), "reason": claim.get("reason"),
        "action": "edit_script", "evidence_ids": [], "becomes": None, "note": "",
    }
    if not text:
        return {**base, "note": "empty claim; remove it"}
    scored = []
    for record in scripts._labelled(records):
        evidence_tokens = scripts._tokens(
            f"{record.get('title') or ''} {record.get('summary') or ''}"
        )
        scored.append((scripts._overlap(scripts._tokens(text), evidence_tokens), record["id"]))
    scored.sort(reverse=True)
    best_ratio, best_id = scored[0] if scored else (0.0, None)
    if best_id and best_ratio >= 0.35:
        revalidated = scripts.validate_claims(
            [{"text": text, "source_ids": [best_id]}], records
        )[0]
        becomes = revalidated.get("status")
        if becomes == "SUPPORTED":
            return {
                **base, "action": "attach_evidence", "evidence_ids": [best_id],
                "becomes": becomes,
                "note": f"the closest stored source supports this ({best_ratio:.0%} term overlap)",
            }
        if becomes in ("PARTIALLY_SUPPORTED", "DISPUTED"):
            return {
                **base, "action": "attach_evidence", "evidence_ids": [best_id],
                "becomes": becomes,
                "note": "the closest stored source only partly supports this; "
                        "attach it with caution",
            }
    if scripts._FIRST_PERSON.search(text):
        return {
            **base, "action": "creator_supplied",
            "note": "asserts personal experience; mark as creator-supplied rather than verified",
        }
    return {
        **base, "action": "edit_script",
        "note": "no stored evidence supports this specific claim; remove or rewrite it",
    }


def missing_citations(idea: dict, records: list[dict]) -> list[dict]:
    """Claims citing evidence that is no longer stored.

    Approval is bound to the current script *and* to the evidence it relied on:
    a claim whose citation has disappeared can no longer be approved as if the
    source were still there.
    """
    known = {r.get("id") for r in records}
    return [
        c for c in (idea.get("claims") or [])
        if any(sid not in known for sid in (c.get("source_ids") or []))
    ]


def describe_applied_rules(rules_applied: list, versions: list[dict]) -> list[dict]:
    """Attach the published statement and sources to each applied rule id."""
    index = {
        (v["slug"], int(v["version"])): v for v in versions
    }
    out = []
    for item in rules_applied or []:
        key = (item.get("slug"), int(item.get("version") or 0))
        version = index.get(key)
        if version is None:
            continue
        out.append({
            "slug": version["slug"], "version": version["version"],
            "platform": version["platform"], "format": version["format"],
            "statement": version["statement"],
            "evidence_level": version["evidence_level"],
            "source_urls": version["source_urls"] or [],
            "enforcement_type": version["enforcement_type"],
            "limitations": version["limitations"],
        })
    return out


def script_fingerprint(script: dict | None) -> str:
    """Stable content fingerprint for the exact stored script."""
    import hashlib

    if not script:
        return ""
    return hashlib.sha256(
        json.dumps(script, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _claim_text_present(text: str, script: dict | None) -> bool:
    if not text or not script:
        return False
    parts = [
        script.get("hook") or "", script.get("why_now") or "",
        script.get("payoff") or "", script.get("angle") or "",
        " ".join(
            (beat or {}).get("narration", "")
            for beat in (script.get("narrative") or [])
        ),
    ]
    needle = " ".join(text.lower().split())
    return any(needle and needle in " ".join(part.lower().split()) for part in parts)


def approval_is_current(idea: dict) -> bool:
    """Approved only while the stored version and fingerprint still match."""
    version = idea.get("approved_version")
    fingerprint = idea.get("approval_fingerprint")
    if version is None or not fingerprint:
        return False
    return (
        version == idea.get("current_version")
        and fingerprint == script_fingerprint(idea.get("script"))
    )


def readiness(idea: dict) -> str:
    """Explicit readiness state; creator assertions stay distinct from evidence."""
    claims = idea.get("claims") or []
    actions = {r.get("action") for r in (idea.get("claim_resolutions") or [])}
    unresolved = blocking_claims(idea)
    if (
        idea.get("status") == "approved"
        and not approval_is_current(idea)
    ):
        return "NEEDS_REVALIDATION"
    if unresolved:
        return "BLOCKED" if any(
            c.get("status") == "DISPUTED" for c in unresolved
        ) else "NEEDS_FACT_CHECK"
    if not claims and "claim_free_format" not in actions:
        return "NEEDS_FACT_CHECK"
    if actions & {
        "creator_supplied", "personally_verified", "claim_free_format",
        "opinion_hypothesis", "acknowledged",
    }:
        return "READY_WITH_CREATOR_VERIFIED_INFORMATION"
    return "READY_WITH_VERIFIED_CLAIMS"


def valid_claim_free_reason(reason: str | None) -> bool:
    return reason in CLAIM_FREE_REASONS


# The creator-facing taxonomy, in the order a candidate travels. A candidate is
# only a "qualified recommendation" when the established bar (no hard blocker,
# no repairable weakness) is met; a VIABLE verdict below 70 is labelled as such,
# never as qualified.
TIER_LABELS = {
    "exploratory_candidate": "Exploratory candidate",
    "evidence_supported_opportunity": "Evidence-supported opportunity",
    "viable_recommendation": "Viable · below the qualified bar",
    "qualified_recommendation": "Qualified recommendation",
    "creator_approved_concept": "Creator-approved concept",
    "fact_verified_script": "Fact-verified script",
    "ready_to_record_package": "Ready-to-record package",
    "declined": "Declined",
    "archived": "Archived",
}


def tier(idea: dict) -> str:
    """One honest label for where this candidate actually is.

    Derived from stored state only: status, the editorial verdict, the
    qualification gates and the production state. It never promotes a candidate.
    """
    from . import calibration

    status = idea.get("status")
    if status == "rejected":
        return "declined"
    if status == "archived":
        return "archived"
    production = idea.get("production_status")
    if production in ("ready_to_record", "recorded", "editing",
                      "ready_to_publish", "published", "learning"):
        return "ready_to_record_package"
    if status == "approved":
        return ("fact_verified_script"
                if readiness(idea) == "READY_WITH_VERIFIED_CLAIMS"
                else "creator_approved_concept")
    editorial = idea.get("editorial") or {}
    verdict = editorial.get("verdict")
    score = editorial.get("score")
    selectable = calibration.selectable(idea)
    if selectable and verdict in ("BREAKOUT", "PROMISING"):
        return "qualified_recommendation"
    if selectable and verdict == "VIABLE":
        return "viable_recommendation"
    if score is not None or (idea.get("qualification") or {}).get("gates") is not None:
        return "evidence_supported_opportunity"
    return "exploratory_candidate"



def apply_claim_actions(idea: dict, actions: list, actor_id: str,
                        records: list[dict]) -> tuple[list, list]:
    """Return (claims, resolutions) with each explicit action applied.

    `attached_evidence` is the only action that can change a status, and it does
    so by deterministic revalidation against real stored evidence. Every other
    action is a recorded creator decision, not a verification.
    """
    claims = [dict(c) for c in (idea.get("claims") or [])]
    resolutions = [dict(r) for r in (idea.get("claim_resolutions") or [])]
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for action in actions or []:
        name = action.get("action")
        text = (action.get("text") or "").strip()
        if name not in CLAIM_ACTIONS:
            raise ValueError(f"unknown claim action: {name}")
        match = next(
            (c for c in claims if (c.get("text") or "").strip() == text), None
        )
        if match is None:
            raise ValueError("claim not found")
        if name == "removed" and _claim_text_present(text, idea.get("script")):
            raise ValueError(
                "claim is still present in the current script; edit the script "
                "before marking it removed"
            )
        if name == "rewritten":
            new_text = (action.get("new_text") or "").strip()
            if not new_text:
                raise ValueError("rewritten claims need new_text")
            revalidated = scripts.validate_claims(
                [{"text": new_text, "source_ids": match.get("source_ids") or []}],
                records,
            )[0]
            match["text"] = new_text
            match["status"] = revalidated.get("status")
            match["reason"] = revalidated.get("reason")
            match["evidence_overlap"] = revalidated.get("evidence_overlap")
            if revalidated.get("status") in ("UNSUPPORTED", "DISPUTED"):
                # A rewrite that remains unsupported stays blocking.
                resolutions.append({
                    "claim": new_text, "action": name,
                    "note": f"rewritten from {text!r}; still {revalidated.get('status')}",
                    "actor_id": actor_id, "created_at": now,
                })
                continue
        if name == "attached_evidence":
            extra = [i for i in (action.get("evidence_ids") or []) if i]
            match["source_ids"] = sorted(
                set((match.get("source_ids") or []) + extra)
            )
            revalidated = scripts.validate_claims([match], records)[0]
            match["status"] = revalidated.get("status")
            match["reason"] = revalidated.get("reason")
            match["evidence_overlap"] = revalidated.get("evidence_overlap")
            if revalidated.get("status") in ("UNSUPPORTED", "DISPUTED"):
                continue  # a non-supporting citation is not a resolution
        resolutions.append({
            "claim": match.get("text"), "action": name,
            "note": (action.get("note") or "")[:300],
            "actor_id": actor_id, "created_at": now,
        })
    return claims, resolutions


def apply_claim_free(idea: dict, reason: str, actor_id: str) -> list:
    if not valid_claim_free_reason(reason):
        raise ValueError("unknown claim-free format")
    resolutions = [dict(r) for r in (idea.get("claim_resolutions") or [])]
    resolutions.append({
        "claim": None, "action": "claim_free_format", "note": reason,
        "actor_id": actor_id,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    return resolutions


# --- API ------------------------------------------------------------------

@router.get("/ideas")
def ideas_index(request: Request, status: str | None = None,
                topic_id: str | None = None, run_id: str | None = None,
                channel_id: str | None = None, recommendation: str | None = None):
    """Ideas, each with ``recommendation`` ({state, missing}) and
    ``readiness``. ``?recommendation=complete|incomplete`` filters on it."""
    user = current_user(request)
    if status and status not in STATUSES:
        raise HTTPException(422, "unknown status")
    if recommendation and recommendation not in RECOMMENDATION_STATES:
        raise HTTPException(422, "recommendation must be complete or incomplete")
    # A creator sees only their own ideas; staff see every creator's.
    items = list_ideas(
        status=status, topic_id=topic_id, run_id=run_id, channel_id=channel_id,
        owner_id=None if user.get("role") == "admin" else user["id"],
        limit=200 if recommendation else 50,
    )
    for item in items:
        item["recommendation"] = _recommendation_of(item)
        item["readiness"] = readiness(item)
    counts = {state: sum(1 for i in items if i["recommendation"]["state"] == state)
              for state in RECOMMENDATION_STATES}
    if recommendation:
        items = [i for i in items if i["recommendation"]["state"] == recommendation][:50]
    return {"items": items, "recommendation_counts": counts}


@router.post("/ideas")
def create_idea(request: Request, payload: dict):
    """A creator's own idea, described in ordinary language.

    Nothing is fabricated: the brief is stored verbatim in `editorial.brief`
    and the required concept fields carry the creator's own words until a real
    preparation run deepens them. No research, no claims, no demo is invented.
    """
    user = current_user(request)
    brief = str(payload.get("brief") or "").strip()
    if not brief:
        raise HTTPException(422, "describe the idea first")
    title = str(payload.get("title") or "").strip() or brief[:80]
    channel_id = payload.get("channel_id")
    with db.session() as conn:
        with conn.cursor() as cur:
            if channel_id:
                cur.execute(
                    "SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                    "ON p.id = c.profile_id WHERE p.user_id = %s AND c.id = %s",
                    (user["id"], channel_id),
                )
                if not cur.fetchone():
                    raise HTTPException(404, "channel not found")
            cur.execute(
                "INSERT INTO video_ideas (fingerprint, title, angle, audience, why_now, "
                "hook, promise, platform, language, sources, editorial, rules_applied, "
                "claims, script, status, current_version, owner_id, channel_id, "
                "opportunity_type, demand_signal_ids, angles, gaps, qualification, "
                "concept) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'[]',%s,'[]','[]',NULL,"
                "'candidate',0,%s,%s,NULL,'[]','[]','[]','{}','{}') RETURNING id",
                (
                    f"custom:{uuid.uuid4().hex}",
                    title,
                    brief,
                    "",
                    brief,
                    "",
                    "",
                    "youtube_long",
                    None,
                    json.dumps({"brief": brief, "origin": "creator"}),
                    user["id"],
                    channel_id,
                ),
            )
            idea_id = str(cur.fetchone()[0])
    return {"id": idea_id, "title": title}


@router.get("/admin/creator-ideas", dependencies=[Depends(require_admin)])
def admin_creator_ideas(channel_id: str | None = None):
    """Every creator idea with its channel, for the admin control dashboard."""
    return {"items": list_ideas(owner_id=None, channel_id=channel_id, limit=200)}


@router.get("/admin/creator-channels", dependencies=[Depends(require_admin)])
def admin_creator_channels():
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.id, c.platform, c.channel_ref, c.resolved_handle, "
                "c.display_name AS channel_name, c.connection_method, "
                "c.verified_ownership, p.display_name, u.email "
                "FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id "
                "LEFT JOIN users u ON u.id = p.user_id "
                "ORDER BY p.display_name, c.platform"
            )
            rows = cur.fetchall()
    return {"items": [{
        "id": str(r[0]), "platform": r[1], "channel_ref": r[2], "handle": r[3],
        "channel_name": r[4], "connection_method": r[5],
        "verified_ownership": bool(r[6]), "profile_name": r[7], "owner_email": r[8],
    } for r in rows]}


def _invalidate_dashboard(*user_ids: str | None) -> None:
    """Drop the cached dashboard so the change shows at once. Never fatal."""
    try:
        from . import dashboard

        for user_id in user_ids:
            if user_id:
                dashboard.invalidate(str(user_id))
    except Exception:
        pass


@router.get("/ideas/{idea_id}")
def idea_detail(idea_id: str, request: Request):
    """The idea and its current script: one statement, no validation, no model.

    Readiness and the blocking-claim list are derived in memory from the stored
    claim statuses. Old script versions (`/versions`) and repair suggestions
    (`/repair-hints`) are separate, on-demand reads; approval still validates
    server-side at approve time.
    """
    user, idea = load_for_viewer(request, idea_id)
    rules = idea.pop("rules")
    payload = {
        **idea, "blocking_claims": blocking_claims(idea),
        "readiness": readiness(idea),
        "tier": tier(idea),
        "tier_label": TIER_LABELS.get(tier(idea), tier(idea)),
        "delivery": delivery_state(idea),
        "recommendation": recommendation(idea),
        # Lets the page decide what to show without a second request. No email.
        "viewer": {"role": user["role"]},
    }
    if idea.get("rules_applied"):
        payload["rules"] = rules
    return payload


@router.get("/ideas/{idea_id}/versions")
def idea_versions(idea_id: str, request: Request):
    """Every stored script version, loaded when the history is opened."""
    load_for_viewer(request, idea_id)
    rows = db.read(
        "SELECT id, version, script, claims, edit_note, created_at "
        "FROM video_idea_versions WHERE idea_id = %s ORDER BY version",
        (idea_id,),
    )
    return {"items": [
        {
            "id": str(r[0]), "version": r[1], "script": r[2],
            "claims": r[3], "edit_note": r[4],
            "created_at": r[5].isoformat() if r[5] else None,
        }
        for r in rows
    ]}


@router.get("/ideas/{idea_id}/repair-hints")
def idea_repair_hints(idea_id: str, request: Request):
    """Repair suggestions for the unresolved claims, on request only.

    This is the one read that re-runs the deterministic validator, so it is not
    part of opening the idea. The evidence is read once, not once per claim.
    """
    _, idea = load_for_viewer(request, idea_id)
    blocking = blocking_claims(idea)
    if not blocking:
        return {"items": []}
    records = _labelled_records(idea)
    return {"items": [repair_hint(claim, records) for claim in blocking]}


@router.get("/ideas/{idea_id}/claims")
def idea_claim_review(idea_id: str, request: Request):
    """The claim-level review of the current script (claim-review.tsx).

    Each row: id, sentence, normalized, kind, location, status, explanation,
    source {id,title,url,authority,published_at,relation}, excerpt,
    correction, script_version. ``summary`` counts by status; ``excluded``
    counts the sentences that are not claims, by kind."""
    _user, idea = load_for_viewer(request, idea_id)
    claims = idea.get("claims") or []
    by_status: dict[str, int] = {}
    for claim in claims:
        by_status[claim.get("status") or "NOT_YET_CHECKED"] = by_status.get(
            claim.get("status") or "NOT_YET_CHECKED", 0) + 1
    return {
        "idea_id": idea_id, "current_version": idea.get("current_version"),
        "review_version": claim_plan.REVIEW_VERSION if uses_claim_review(idea) else None,
        "claims": claims, "summary": by_status,
        "excluded": ((idea.get("script") or {}).get("claim_review") or {}).get("excluded") or {},
        "blocking": len(blocking_claims(idea)), "readiness": readiness(idea),
    }


@router.post("/ideas/{idea_id}/claims/{claim_id}/revalidate")
def revalidate_one_claim(idea_id: str, claim_id: str, request: Request,
                         payload: dict | None = None):
    """Correct ONE claim and/or recheck it, without rewriting the script.

    ``{"text": "corrected sentence"}`` replaces exactly that sentence in the
    current script (a new version; every other sentence and its review stay)
    and reviews it again; ``{"evidence_ids": ["e4"]}`` rechecks it against
    those sources first (they must actually support it). With neither, the
    claim is simply rechecked. Approval binding is cleared by a text change."""
    payload = payload or {}
    user, idea = load_for_viewer(request, idea_id)
    claims = [dict(c) for c in idea.get("claims") or []]
    match = next((c for c in claims if c.get("id") == claim_id), None)
    if match is None:
        raise HTTPException(404, "claim not found")
    new_text = " ".join(str(payload.get("text") or "").split())
    if len(new_text) > 600:
        raise HTTPException(422, "a corrected sentence is at most 600 characters")
    evidence_ids = [str(i) for i in payload.get("evidence_ids") or [] if i][:5]
    records, topic_name = review_records(idea)
    old_sentence = (match.get("sentence") or match.get("text") or "").strip()
    row = claim_plan.revalidate_claim(
        match, records, text=new_text or None, evidence_ids=evidence_ids,
        topic_name=topic_name, concept=idea.get("concept") or {})
    row["revalidated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    row["revalidated_by"] = user["id"]
    expected = int(idea.get("current_version") or 0)
    with db.session() as conn:
        with conn.cursor() as cur:
            if new_text and new_text != old_sentence:
                script, state = _corrected_script(
                    idea.get("script") or {}, old_sentence, new_text)
                if script is None:
                    raise HTTPException(
                        409, "that sentence is no longer in the current script; reload")
                row["corrected_from"] = old_sentence
                kept = [c for c in claims if c.get("id") != claim_id]
                if not row.get("not_a_claim"):
                    kept.insert(claims.index(match), row)
                cur.execute(
                    "UPDATE video_ideas SET current_version = current_version + 1 "
                    "WHERE id = %s AND current_version = %s RETURNING current_version",
                    (idea_id, expected))
                got = cur.fetchone()
                if got is None:
                    raise HTTPException(409, "the script changed meanwhile; reload and retry")
                version = int(got[0])
                fingerprint = script_fingerprint(script)
                for claim in kept:
                    claim["script_version"] = version
                    claim["script_fingerprint"] = fingerprint
                cur.execute(
                    "INSERT INTO video_idea_versions (idea_id, version, script, claims, "
                    "edit_note, edited_by) VALUES (%s, %s, %s, %s, %s, %s)",
                    (idea_id, version, json.dumps(script), json.dumps(kept),
                     f"claim correction: {claim_id}", user["id"]))
                cur.execute(
                    "UPDATE video_ideas SET script = %s, claims = %s, script_state = %s, "
                    "updated_at = now(), approved_version = NULL, approval_fingerprint = NULL, "
                    "edited_fields = ARRAY(SELECT DISTINCT unnest(edited_fields || %s)) "
                    "WHERE id = %s",
                    (json.dumps(script), json.dumps(kept), state, ["script"], idea_id))
            else:
                row["script_version"] = match.get("script_version", expected)
                row["script_fingerprint"] = match.get("script_fingerprint")
                kept = [row if c.get("id") == claim_id else c for c in claims]
                cur.execute(
                    "UPDATE video_ideas SET claims = %s, updated_at = now() "
                    "WHERE id = %s AND current_version = %s RETURNING id",
                    (json.dumps(kept), idea_id, expected))
                if cur.fetchone() is None:
                    raise HTTPException(409, "the script changed meanwhile; reload and retry")
    audit(user["id"], "idea.claim_revalidate", "video_idea", idea_id,
          {"claim": claim_id, "corrected": bool(new_text), "status": row.get("status")})
    _invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    fresh = get_idea(idea_id) or {}
    return {"claim": row, "removed": bool(row.get("not_a_claim")),
            "readiness": readiness(fresh), "blocking": len(blocking_claims(fresh)),
            "current_version": fresh.get("current_version")}


@router.patch("/ideas/{idea_id}")
def patch_idea(idea_id: str, request: Request, payload: dict):
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    changed = [k for k in payload if k in EDITABLE and payload[k] != idea.get(k)]
    if "recording_id" in changed:
        # recording_id is FK-less; validate the uuid and its ownership here.
        rid = payload.get("recording_id")
        if rid in (None, ""):
            payload["recording_id"] = None
        elif not _recording_owned(user["id"], rid):
            raise HTTPException(404, "recording not found")
    # Re-approving an already-approved but edited script must count as a change:
    # otherwise the stale binding would never be refreshed.
    if (
        payload.get("status") == "approved"
        and "status" not in changed
        and not approval_is_current(idea)
    ):
        changed.append("status")
    actions = payload.get("claim_actions")
    claim_free = payload.get("claim_free_reason")
    if not changed and not actions and not claim_free:
        return idea
    # A script edit creates a new version first; every later decision (claim
    # gates, approval binding, production gates) uses the freshly stored row.
    if "script" in changed:
        with db.session() as conn:
            with conn.cursor() as cur:
                edited_script = dict(payload["script"])
                # Claim validation belongs to the idea, not to whatever claim
                # array an older script version happens to carry.
                edited_script["claims"] = idea.get("claims") or []
                _store_version(cur, idea, edited_script, user["id"], "creator edit")
        idea = get_idea(idea_id)
    effective_claims = [dict(c) for c in (idea.get("claims") or [])]
    effective_res = [dict(r) for r in (idea.get("claim_resolutions") or [])]
    try:
        if actions:
            effective_claims, effective_res = apply_claim_actions(
                {**idea, "claims": effective_claims,
                 "claim_resolutions": effective_res},
                actions, user["id"], _labelled_records(idea),
            )
        if claim_free:
            effective_res = apply_claim_free(
                {**idea, "claim_resolutions": effective_res}, claim_free, user["id"]
            )
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    approving_now = False
    if "status" in changed:
        new_status = payload["status"]
        if new_status not in STATUSES:
            raise HTTPException(422, "unknown status")
        if new_status == "approved":
            effective = {
                **idea, "claims": effective_claims,
                "claim_resolutions": effective_res,
            }
            blocking = blocking_claims(effective)
            if missing_citations(effective, _labelled_records(idea)):
                raise HTTPException(
                    409,
                    "a cited source is no longer stored; re-source or remove the "
                    "claim before approval",
                )
            # (Agent F) Never approve an unsupported script: a bare
            # acknowledgement (past or present) does not count here.
            acted = {r.get("claim") for r in effective_res
                     if r.get("action") in CLAIM_ACTIONS}
            blocking = [c for c in effective.get("claims") or []
                        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
                        and (c.get("text") or "") not in acted]
            if blocking:
                # Never approve an unsupported script: an
                # acknowledgement no longer clears an UNSUPPORTED or DISPUTED
                # claim. Each one is corrected (and revalidated), removed,
                # re-sourced, or recorded as the creator's own verified
                # statement or opinion.
                raise HTTPException(
                    409,
                    f"{len(blocking)} unsupported or disputed claim(s) must be "
                    "corrected, removed, re-sourced, or marked personally "
                    "verified / creator-supplied / opinion before approval",
                )
            if not _script_complete(idea):
                raise HTTPException(
                    409, "a complete script is required before approval")
            if (effective.get("qualification") or {}).get("outcome_pending") and not (
                payload.get("acknowledge_claims") or payload.get("acknowledge_outcome")
            ):
                raise HTTPException(
                    409,
                    "this concept asserts an experiment result that has not been "
                    "run and confirmed yet; record the actual outcome, or "
                    "explicitly acknowledge that the result is still pending, "
                    "before approval",
                )
            if claim_free and not _script_complete(idea):
                raise HTTPException(
                    409,
                    "a complete script is required before approving as claim-free",
                )
            if not effective_claims and not any(
                r.get("action") == "claim_free_format" for r in effective_res
            ):
                raise HTTPException(
                    409,
                    "an evidence-backed idea needs at least one claim, or an "
                    "explicit claim-free format reason, before approval",
                )
            if payload.get("acknowledge_claims"):
                # Acknowledgement clears the workflow gate only. The stored
                # validation status stays UNSUPPORTED/DISPUTED and is audited.
                now = datetime.datetime.now(datetime.timezone.utc).isoformat()
                for claim in blocking:
                    effective_res.append({
                        "claim": claim.get("text"), "action": "acknowledged",
                        "note": "creator acknowledged the unresolved claim",
                        "actor_id": user["id"], "created_at": now,
                    })
    approving_now = "status" in changed and payload.get("status") == "approved"
    if not approving_now and "production_status" in changed:
        new_prod = payload["production_status"]
        if new_prod in ("ready_to_record", "recorded", "editing",
                        "ready_to_publish", "published") and (
            not approval_is_current(idea)
            or missing_citations(idea, _labelled_records(idea))
        ):
            raise HTTPException(
                409,
                "the current script version is not approved against the stored "
                "evidence; re-approve before moving it into production",
            )
    if "production_status" in changed:
        new_status = payload["production_status"]
        if new_status not in PRODUCTION_STATUSES:
            raise HTTPException(422, "unknown production status")
        current = idea.get("production_status") or "idea"
        if approving_now and current == "idea":
            current = "approved"  # D11: the approval in this request moves it first
        if new_status != current and new_status not in TRANSITIONS.get(current, set()):
            raise HTTPException(
                409, f"cannot move production from {current} to {new_status}"
            )
        effective_recording = payload.get("recording_id", idea.get("recording_id"))
        effective_drafts = payload.get("platform_drafts", idea.get("platform_drafts"))
        if new_status == "ready_to_publish" and not _recording_owned(
            user["id"], effective_recording
        ):
            raise HTTPException(
                409, "attach a recording you own before marking ready to publish"
            )
        if new_status == "published" and not effective_drafts:
            raise HTTPException(
                409, "write at least one platform draft before publishing"
            )
    with db.session() as conn:
        with conn.cursor() as cur:
            sets, params = [], []
            for field in changed:
                if field == "script":
                    continue
                sets.append(f"{field} = %s")
                params.append(json.dumps(payload[field]) if isinstance(payload[field], (list, dict)) else payload[field])
            if actions or claim_free or payload.get("acknowledge_claims"):
                sets.append("claims = %s")
                params.append(json.dumps(effective_claims))
                sets.append("claim_resolutions = %s")
                params.append(json.dumps(effective_res))
            if "status" in changed and payload.get("status") == "approved":
                sets.append("approved_version = %s")
                params.append(idea.get("current_version"))
                sets.append("approval_fingerprint = %s")
                params.append(script_fingerprint(idea.get("script")))
                # D11 (QA 2026-12-03): approving moves production out of
                # "idea", so ready_to_record is reachable at once.
                if ("production_status" not in changed
                        and (idea.get("production_status") or "idea") == "idea"):
                    sets.append("production_status = 'approved'")
            elif "status" in changed:
                sets.append("approved_version = NULL")
                sets.append("approval_fingerprint = NULL")
                if ("production_status" not in changed
                        and idea.get("production_status") == "approved"):
                    sets.append("production_status = 'idea'")
            if sets:
                cur.execute(
                    f"UPDATE video_ideas SET {', '.join(sets)}, updated_at = now(), "
                    "edited_fields = ARRAY(SELECT DISTINCT unnest(edited_fields || %s)) "
                    "WHERE id = %s",
                    params + [list(changed), idea_id],
                )
    audit(user["id"], "idea.update", "video_idea", idea_id, {"fields": changed})
    _invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    updated = get_idea(idea_id)
    if "status" in changed:
        from . import strategy_reeval

        status = payload.get("status")
        if strategy_reeval.meaningful_idea_status(status):
            updated["strategy_reeval"] = strategy_reeval.record_feedback_event(
                user, idea.get("channel_id"))
    return updated


def _labelled_records(idea: dict) -> list[dict]:
    """Evidence in the same e-id form the validator expects."""
    rows = (
        _records_for_topic(str(idea.get("topic_id")))
        if idea.get("topic_id") else []
    )
    return [
        {"id": f"e{i + 1}", "title": r.get("title"), "summary": r.get("summary")}
        for i, r in enumerate(rows)
    ]


def uses_claim_review(idea: dict) -> bool:
    """Ideas written (or reviewed) with the claim-level review keep using it;
    older ideas keep their legacy validation until re-checked."""
    return bool((idea.get("script") or {}).get("claim_review")) or any(
        c.get("validator") == claim_plan.REVIEW_VERSION for c in idea.get("claims") or [])


def review_records(idea: dict) -> tuple[list[dict], str]:
    """(labelled evidence with url, date and authority, topic name) for the
    claim review of a stored idea, ranked as the research run ranked it."""
    if not idea.get("topic_id"):
        return [], ""
    rows = db.read("SELECT name FROM topics WHERE id = %s", (idea["topic_id"],))
    name = rows[0][0] if rows else ""
    records = _records_for_topic(str(idea["topic_id"]))
    try:
        from . import intelligence  # late: intelligence imports this module

        records = intelligence.rank_evidence({"name": name, "keywords": []}, records)
    except Exception:  # noqa: BLE001 - unranked evidence is still evidence
        pass
    return scripts._labelled(records), name


def _replace_sentence(script: dict, old: str, new: str) -> dict | None:
    """The script with ONE occurrence of sentence ``old`` replaced, or None."""
    out = json.loads(json.dumps(script))
    for field in ("hook", "why_now", "payoff"):
        if old in (out.get(field) or ""):
            out[field] = out[field].replace(old, new, 1)
            return out
    for beat in out.get("narrative") or []:
        if old in (beat.get("narration") or ""):
            beat["narration"] = beat["narration"].replace(old, new, 1)
            return out
    return None


def _corrected_script(script: dict, old: str, new: str) -> tuple[dict | None, str]:
    """Replace one sentence, repair the honesty contract, re-derive the state.

    A correction can introduce a phrase the honesty gate rejects (a first-hand
    "In my experience" inside a proposed experiment), so ``script_state`` must
    be derived from the corrected body rather than left at its previous value.
    Returns ``(script, state)``; ``script`` is None when the sentence is gone.
    """
    updated = _replace_sentence(script, old, new)
    if updated is None:
        return None, "none"
    updated = scripts.repair_unrun_narration(updated)
    complete, _reason = scripts.completeness(updated)
    return updated, scripts.script_state(complete)


def _store_version(cur, idea: dict, script: dict, user_id: str, note: str) -> int:
    # Legacy Cycle 3 scripts predate the plan-bound field; accept them on edit
    # instead of locking a creator out of their own idea.
    script = {**script, "used_fact_ids": script.get("used_fact_ids") or []}
    try:
        jsonschema.validate(script, scripts.SCRIPT_SCHEMA)
    except jsonschema.ValidationError as exc:
        raise HTTPException(422, f"script does not match the schema: {exc.message}")
    # A creator edit must not randomly flip already-validated claims: identical
    # claim text keeps its recorded validation unless new evidence was attached.
    previous = {
        (c.get("text") or "").strip(): c for c in (idea.get("claims") or [])
    }
    records = _labelled_records(idea)
    claims = []
    for raw in script.get("claims") or []:
        text = (raw.get("text") or "").strip()
        prior = previous.get(text)
        extra = sorted(set((raw.get("source_ids") or [])) -
                       set((prior or {}).get("source_ids") or []))
        if prior is not None and not extra:
            entry = dict(prior)
            entry["source_ids"] = sorted(set(
                (entry.get("source_ids") or []) + (raw.get("source_ids") or [])
            ))
            claims.append(entry)
        else:
            claims.append(scripts.validate_claims([raw], records)[0])
    # A creator edit may introduce a new concrete assertion the plan never saw.
    # Flag those too, so an edit cannot smuggle in an unsupported claim.
    script_text = " ".join(
        [script.get("hook") or "", script.get("why_now") or "",
         script.get("payoff") or ""]
        + [(beat or {}).get("narration", "")
           for beat in (script.get("narrative") or [])]
    )
    covered = [
        f"{r.get('title') or ''} {r.get('summary') or ''}" for r in records
    ]
    known = {(c.get("text") or "").strip() for c in claims}
    for flagged in claim_plan.detect_uncited_specifics(script_text, covered):
        if flagged["text"] not in known:
            claims.append(scripts.validate_claims([flagged], records)[0])
    if uses_claim_review(idea):
        # Claim-level review: every factual sentence of the NEW text, with
        # the decision already recorded on an unchanged sentence kept.
        rows, topic_name = review_records(idea)
        claims = claim_plan.review_script(
            script, rows, topic_name=topic_name, concept=idea.get("concept") or {},
            previous=idea.get("claims") or [])["claims"]
    # Reserve the next version under the version the editor actually saw; two
    # concurrent edits must not both write the same version number.
    expected = int(idea.get("current_version") or 0)
    cur.execute(
        "UPDATE video_ideas SET current_version = current_version + 1 "
        "WHERE id = %s AND current_version = %s RETURNING current_version",
        (idea["id"], expected),
    )
    row = cur.fetchone()
    if row is None:
        raise HTTPException(
            409, "the script changed while you were editing; reload and retry"
        )
    version = int(row[0])
    for claim in claims:
        claim["script_version"] = version
    script = {**script, "claim_validation": claims, "sources": sorted({
        sid for c in claims for sid in c.get("source_ids", [])
    })}
    validation_fingerprint = script_fingerprint(script)
    for claim in claims:
        claim["script_fingerprint"] = validation_fingerprint
    cur.execute(
        "INSERT INTO video_idea_versions (idea_id, version, script, claims, edit_note, edited_by) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (idea["id"], version, json.dumps(script), json.dumps(claims), note, user_id),
    )
    cur.execute(
        "UPDATE video_ideas SET script = %s, claims = %s, updated_at = now(), "
        "approved_version = NULL, approval_fingerprint = NULL, "
        "edited_fields = ARRAY(SELECT DISTINCT unnest(edited_fields || %s)) "
        "WHERE id = %s",
        (json.dumps(script), json.dumps(claims), ["script"], idea["id"]),
    )
    return version


@router.post("/ideas/{idea_id}/deepen")
def deepen_idea(idea_id: str, request: Request):
    """Queue a durable deepen. Returns immediately with the run's job id."""
    from . import intelligence

    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    try:
        return intelligence.start_deepen(idea_id, user)
    except ValueError as exc:
        if "not found" in str(exc):
            raise HTTPException(404, str(exc))
        raise HTTPException(422, str(exc))


@router.get("/ideas/{idea_id}/deepen")
def deepen_status(idea_id: str, request: Request):
    """The latest durable deepen run for this opportunity."""
    from . import intelligence

    load_for_viewer(request, idea_id)
    run = intelligence.latest_deepen(idea_id)
    return {"run": run}


@router.post("/ideas/{idea_id}/deepen/{run_id}/cancel")
def deepen_cancel(idea_id: str, run_id: str, request: Request):
    from . import intelligence

    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    run = intelligence._deepen_run(run_id)
    if run is None or run["idea_id"] != idea_id:
        raise HTTPException(404, "deep research run not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE deep_research_runs SET cancel_requested = true "
                "WHERE id = %s AND status IN ('queued','running')",
                (run_id,),
            )
    audit(user["id"], "research.deepen.cancel", "video_idea", idea_id,
          {"run_id": run_id})
    return intelligence._deepen_run(run_id)


@router.post("/ideas/{idea_id}/assign", dependencies=[require_role("director", "editor")])
def assign_idea(idea_id: str, request: Request, payload: dict):
    """Assign an approved opportunity to a creator. Idempotent, audited.

    Assignment is a production transition: the current script version must be
    approved against the stored evidence first, so an unapproved script can never
    reach a creator's Today.
    """
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None or not _same_tenant(user, idea):
        raise HTTPException(404, "idea not found")
    assignee_id = payload.get("assignee_id")
    if not assignee_id:
        raise HTTPException(422, "assignee_id is required")
    priority = payload.get("priority") or "medium"
    if priority not in ("low", "medium", "high"):
        raise HTTPException(422, "priority must be low, medium or high")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, role, display_name FROM users WHERE id = %s",
                (assignee_id,),
            )
            assignee = cur.fetchone()
            # Tenant boundary: a director/editor assigns only work owned by,
            # and only to, people who share an organization with them.
            if assignee is None or not _same_tenant(user, idea, str(assignee[0])):
                raise HTTPException(404, "assignee not found")
            if assignee[1] not in ("creator", "editor"):
                raise HTTPException(422, "assignee must be a creator or editor")
            if idea.get("status") != "approved" or not approval_is_current(idea):
                raise HTTPException(
                    409,
                    "an opportunity must be approved against the stored evidence "
                    "before it can be assigned",
                )
            current = idea.get("production_status") or "idea"
            if current not in ("idea", "approved", "ready_to_record"):
                raise HTTPException(
                    409, f"cannot assign from production state {current}"
                )
            cur.execute(
                "UPDATE video_ideas SET assignee_id = %s, assigned_by = %s, "
                "assigned_at = now(), due_date = %s, priority = %s, "
                "production_status = 'assigned', updated_at = now() WHERE id = %s",
                (
                    assignee_id, user["id"],
                    payload.get("due_date") or None, priority, idea_id,
                ),
            )
    audit(user["id"], "idea.assign", "video_idea", idea_id, {
        "assignee_id": str(assignee_id), "priority": priority,
    })
    _invalidate_dashboard(user["id"], str(assignee_id), idea.get("owner_id"))
    return get_idea(idea_id)


def _idea_owner(idea: dict) -> str | None:
    """The account an idea belongs to: its owner, else its channel's owner."""
    if idea.get("owner_id"):
        return str(idea["owner_id"])
    if idea.get("channel_id"):
        rows = db.read(
            "SELECT p.user_id FROM creator_channels c JOIN creator_profiles p "
            "ON p.id = c.profile_id WHERE c.id = %s", (idea["channel_id"],))
        if rows and rows[0][0]:
            return str(rows[0][0])
    return None


def _same_tenant(user: dict, idea: dict, assignee_id: str | None = None) -> bool:
    """Whether ``user`` may act on ``idea`` (and assign it to ``assignee_id``)
    across accounts: everyone involved must share an organization with the
    user. The platform admin is global."""
    from . import orgs

    if orgs.is_platform_admin(user):
        return True
    owner = _idea_owner(idea)
    if owner is None or not orgs.share_an_org(user["id"], owner):
        return False
    if assignee_id is not None:
        return orgs.share_an_org(user["id"], assignee_id) and orgs.share_an_org(owner, assignee_id)
    return True


@router.get("/director/team", dependencies=[require_role("director", "editor")])
def director_team(request: Request):
    """Creators and editors available for assignment: people who share an
    organization with the caller (everyone, for the platform admin)."""
    from . import orgs

    peers = orgs.peer_user_ids(current_user(request))
    rows = db.read(
        "SELECT id, email, display_name, role FROM users "
        "WHERE role IN ('creator', 'editor') "
        "AND (%s::uuid[] IS NULL OR id = ANY(%s::uuid[])) ORDER BY display_name",
        (peers, peers),
    )
    return {"items": [
        {"id": str(r[0]), "email": r[1], "display_name": r[2], "role": r[3]}
        for r in rows
    ]}


# Everything the dossier and the publishing package need besides the idea, in
# one statement: the viewer's channel (ownership-scoped, as `get_channel`), the
# creator profile with the channel's persona and strategy, and the stored
# evidence for the idea's topic.
_PRODUCTION_CONTEXT_SQL = """
SELECT
    (SELECT jsonb_build_object(
                'id', c.id, 'display_name', c.display_name,
                'persona', c.persona, 'strategy', c.strategy)
       FROM creator_channels c JOIN creator_profiles p ON p.id = c.profile_id
      WHERE c.id = %(channel)s::uuid AND p.user_id = %(user)s::uuid) AS channel,
    (SELECT jsonb_build_object(
                'expertise', p.expertise, 'interests', p.interests,
                'audience', p.audience, 'language', p.language,
                'region', p.region, 'goals', p.goals,
                'preferred_formats', p.preferred_formats,
                'production_resources', p.production_resources,
                'avoid_topics', p.avoid_topics)
       FROM creator_profiles p WHERE p.user_id = %(user)s::uuid LIMIT 1) AS profile,
    (SELECT coalesce(jsonb_agg(to_jsonb(e) ORDER BY e.retrieved_at DESC), '[]'::jsonb)
       FROM (SELECT provider, method, source_url, external_id, title, summary,
                    published_at, split_part(fingerprint, '@', 1) AS fingerprint,
                    retrieved_at  -- (Agent C, QA D8) topic-scoped fingerprint
               FROM evidence_items WHERE topic_id = %(topic)s::uuid
              ORDER BY retrieved_at DESC LIMIT 200) e) AS records
"""


def _production_context(user: dict, idea: dict) -> tuple[dict | None, dict | None, list[dict]]:
    """(channel, creator, records) for the dossier, in one round trip.

    Mirrors `creators.get_channel` + `intelligence._creator_context` +
    `_records_for_topic`: the channel answers win over the user-level profile,
    and a blank channel answer never erases a useful profile value.
    """
    row = db.read(_PRODUCTION_CONTEXT_SQL, {
        "channel": idea.get("channel_id"), "user": user["id"],
        "topic": idea.get("topic_id"),
    })[0]
    channel_row, profile_row, record_rows = row[0], row[1], row[2] or []
    channel = None
    merged: dict = {}
    if profile_row:
        merged = {
            "expertise": profile_row.get("expertise") or [],
            "interests": profile_row.get("interests") or [],
            "audience": profile_row.get("audience"),
            "language": profile_row.get("language"),
            "region": profile_row.get("region"),
            "goals": profile_row.get("goals") or [],
            "preferred_formats": profile_row.get("preferred_formats") or [],
            "production_resources": profile_row.get("production_resources") or {},
            "avoid_topics": profile_row.get("avoid_topics") or [],
        }
    if channel_row:
        channel = {
            "id": str(channel_row.get("id")),
            "display_name": channel_row.get("display_name"),
        }
        for key, value in (channel_row.get("persona") or {}).items():
            if value in (None, [], {}, ""):
                continue
            merged[key] = value
        if channel_row.get("strategy"):
            merged["strategy"] = channel_row["strategy"]
    records = [
        {
            "provider": r.get("provider"), "method": r.get("method"),
            "source_url": r.get("source_url"), "external_id": r.get("external_id"),
            "title": r.get("title"), "summary": r.get("summary"),
            "published_at": r.get("published_at"),
            "fingerprint": r.get("fingerprint"),
        }
        for r in record_rows
    ]
    return channel, (merged or None), records


def _build_dossier(user: dict, idea: dict) -> dict:
    from . import dossier as dossier_store

    channel, creator, records = _production_context(user, idea)
    return dossier_store.build(
        idea, channel=channel, creator=creator, records=records
    )


@router.get("/ideas/{idea_id}/dossier")
def idea_dossier(idea_id: str, request: Request):
    """The complete production dossier for the current script version."""
    user, idea = load_for_viewer(request, idea_id)
    return _build_dossier(user, idea)


@router.get("/ideas/{idea_id}/pdf")
def idea_pdf(idea_id: str, request: Request):
    """A real, version-bound PDF. Drafts carry an explicit needs-fact-check banner."""
    from . import pdf as pdf_store

    # Two reads in total (viewer + idea, then the dossier context); the dossier
    # is built from the idea already in hand instead of loading it again.
    user, idea = load_for_viewer(request, idea_id)
    from . import dossier as dossier_store

    channel, creator, records = _production_context(user, idea)
    dossier = dossier_store.build(idea, channel=channel, creator=creator, records=records)
    try:
        # Records + claims let each claim show the evidence it cites.
        data = pdf_store.render(dossier, records=records, claims=idea.get("claims"))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    from fastapi.responses import Response

    slug = "".join(
        c if c.isalnum() else "-" for c in (idea.get("title") or "dossier")
    ).strip("-")[:60]
    version = idea.get("current_version") or 1
    # Recorded so Recent work can show the export. Never blocks the download.
    try:
        audit(user["id"], "idea.dossier.pdf", "video_idea", idea["id"], {
            "version": version, "title": (idea.get("title") or "")[:200],
            "channel_id": idea.get("channel_id"),
            "draft": idea.get("status") != "approved" or not approval_is_current(idea),
        })
    except Exception:
        pass
    _invalidate_dashboard(user["id"])
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{slug}-v{version}.pdf"'
            ),
            "X-Clipdesk-Script-Version": str(version),
        },
    )


@router.post("/ideas/{idea_id}/production-review", dependencies=[require_role("director", "editor")])
def review_production(idea_id: str, request: Request, payload: dict):
    """An editor/director decision on submitted production work.

    The decision moves the existing production lifecycle; it never creates a
    parallel status system. A change request keeps the same project and script
    version and records the note for the creator.
    """
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    decision = payload.get("decision")
    if decision not in ("approve", "request_changes", "reject"):
        raise HTTPException(422, "decision must be approve, request_changes or reject")
    current = idea.get("production_status") or "idea"
    if current != "review_required":
        raise HTTPException(409, "this production is not awaiting review")
    if decision == "approve":
        # The same gates patch_idea enforces: a stale/unapproved script with no
        # recording must never become ready to publish.
        if not approval_is_current(idea) or missing_citations(idea, _labelled_records(idea)):
            raise HTTPException(
                409,
                "the current script version is not approved against the stored "
                "evidence; re-approve before marking it ready to publish",
            )
        if not _recording_owned(user["id"], idea.get("recording_id")):
            raise HTTPException(
                409, "attach a recording you own before marking ready to publish"
            )
    target = (
        "ready_to_publish" if decision == "approve" else "changes_requested"
    )
    note = (payload.get("note") or "").strip()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET production_status = %s, "
                "production_notes = %s, updated_at = now() WHERE id = %s",
                (target, note or f"review: {decision}", idea_id),
            )
    audit(user["id"], "idea.review", "video_idea", idea_id,
          {"decision": decision, "target": target})
    _invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    return get_idea(idea_id)


@router.get("/ideas/{idea_id}/publishing")
def idea_publishing(idea_id: str, request: Request):
    """The publishing package for the current script version."""
    from . import publishing as publishing_store

    user, idea = load_for_viewer(request, idea_id)
    channel, _creator, records = _production_context(user, idea)
    package = publishing_store.build(idea, records=records, channel=channel)
    with db.session() as conn:
        conn.autocommit = True  # one read-only statement: no transaction needed
        try:
            with conn.cursor() as cur:
                package["published"] = publishing_store.publications_for(cur, idea_id)
        finally:
            conn.autocommit = False
    package["ready"] = bool(
        package["ready"] and not package["published"]
    ) if package["published"] else package["ready"]
    return package


@router.post("/ideas/{idea_id}/publishing/record")
def record_publication(idea_id: str, request: Request, payload: dict):
    """Record a real manual publication. Never claims one without this."""
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    platform = (payload.get("platform") or "").strip()
    if platform not in (
        "youtube_long", "youtube_shorts", "youtube_live", "tiktok",
        "instagram_reels",
    ):
        raise HTTPException(422, "unknown platform")
    url = (payload.get("url") or "").strip() or None
    if url and not url.startswith("http"):
        raise HTTPException(422, "url must be a full http(s) link")
    if not approval_is_current(idea):
        raise HTTPException(
            409,
            "the current script version is not approved; record a publication "
            "against an approved version",
        )
    version = idea.get("approved_version") or idea.get("current_version")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO publications (idea_id, platform, url, published_at, "
                "version, recorded_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    idea_id, platform, url,
                    payload.get("published_at") or None,
                    version, user["id"],
                ),
            )
            cur.fetchone()
            # A real publication record advances a ready project; readiness alone
            # is never reported as published.
            cur.execute(
                "UPDATE video_ideas SET production_status = 'published', "
                "updated_at = now() WHERE id = %s AND production_status = 'ready_to_publish'",
                (idea_id,),
            )
    audit(user["id"], "idea.publish.record", "video_idea", idea_id,
          {"platform": platform, "url": url})
    return idea_publishing(idea_id, request)


def enqueue_script_job(cur, idea_id: str, user_id: str, generation: int,
                       mode: str = "rewrite", *, creator_priority: bool = False) -> str:
    """Queue a durable script write. Same queue, lease and fence as a run.

    Idempotent while a write is already in flight: a retry, a double click or a
    refresh must not stack a second model sequence on the same idea (measured
    2026-12-06: one idea had six queued script jobs, all waiting for the same
    computer). ``creator_priority`` stamps interactive claim priority so a
    creator-requested finish jumps ahead of autonomous discovery.
    """
    from . import research_worker
    from . import scheduler as _scheduler

    cur.execute(
        "SELECT id FROM jobs WHERE payload->>'idea_id' = %s AND kind = %s "
        "AND state IN ('queued', 'running') LIMIT 1",
        (str(idea_id), research_worker.KIND_SCRIPT),
    )
    row = cur.fetchone()
    if row:
        job_id = str(row[0])
        if creator_priority:
            # Boost an already-queued write without recreating it.
            cur.execute(
                "UPDATE jobs SET payload = jsonb_set("
                "COALESCE(payload, '{}'::jsonb), '{priority}', %s::jsonb, true), "
                "updated_at = now() WHERE id = %s AND state = 'queued'",
                (json.dumps(_scheduler.PRIORITY_INTERACTIVE), job_id),
            )
        return job_id
    payload = {
        "idea_id": str(idea_id), "user_id": str(user_id),
        "mode": mode, "generation": int(generation),
    }
    if creator_priority:
        payload["priority"] = _scheduler.PRIORITY_INTERACTIVE
        payload["creator_priority"] = True
    return research_worker.enqueue(
        cur, research_worker.KIND_SCRIPT, payload,
        f"script:{idea_id}:{int(generation)}",
    )


def _persist_script_progress(idea_id: str, progress: dict) -> None:
    """Write each finished script stage as it lands, so a script interrupted by
    a dead process or a disappeared device resumes from what already exists
    instead of planning and narrating the whole thing again. Never raises."""
    if not idea_id:
        return
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                save_script_progress(cur, idea_id, {
                    "outline": progress.get("outline"),
                    "beats": progress.get("beats")})
    except Exception:  # noqa: BLE001 - a later attempt rewrites it
        pass


def execute_script_job(job_id: str | None, payload: dict | None = None) -> dict:
    """Write one script as a durable research job (worker-dispatched).

    Survives an API restart, a worker disconnect and an agent terminating: the
    job is re-queued under its lease, and the writer resumes from the stored
    ``script_progress`` rather than starting over. Idempotent by generation.
    """
    from . import intelligence  # imported late: intelligence imports this module

    payload = payload or {}
    idea_id = str(payload.get("idea_id") or "")
    user = {"id": str(payload.get("user_id") or "")}
    idea = get_idea(idea_id)
    if idea is None:
        raise ValueError("idea not found")
    topic_id = idea.get("topic_id")
    if not topic_id:
        raise ValueError("this idea has no stored evidence to write from")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, slug, name, region, language FROM topics "
                        "WHERE id = %s", (topic_id,))
            row = cur.fetchone()
    if row is None:
        raise ValueError("topic no longer exists")
    topic = {"id": str(row[0]), "slug": row[1], "name": row[2],
             "region": row[3], "language": row[4]}
    candidate = {
        "title": idea.get("title") or "", "angle": idea.get("angle") or "",
        "audience": idea.get("audience") or "", "why_now": idea.get("why_now") or "",
        "hook": idea.get("hook") or "", "promise": idea.get("promise") or "",
        "platform": idea.get("platform") or "", "sources": idea.get("sources") or [],
        "concept": idea.get("concept") or {},
    }
    records = intelligence.rank_evidence(topic, _records_for_topic(topic["id"]))
    with db.session() as conn:
        with conn.cursor() as cur:
            _set_script_state(cur, idea_id, "generating")
    # Keep the research lease fresh across the several model calls; the
    # inference jobs have their own renewers, this job did not.
    stop = threading.Event()

    def _beat() -> None:
        while not stop.wait(20):
            try:
                intelligence._heartbeat(job_id, "script")
            except Exception:  # noqa: BLE001 - a heartbeat is best effort
                pass

    threading.Thread(target=_beat, name=f"script-job-{idea_id[:8]}",
                     daemon=True).start()
    resume = load_script_progress(idea_id)
    progress: dict = {}
    # This job is run-scoped so remote_inference consults the resume job: a
    # requeued script must reuse the inference call it parked on rather than
    # asking the model again (the earlier answer would arrive orphaned).
    from .ai import set_research_run_id as _set_run_id
    from .remote_inference import set_resume_job as _set_resume_job

    _set_run_id(str(job_id))
    _set_resume_job(payload.get("resume_inference_job") or None)
    try:
        written = intelligence.write_script(user, topic, candidate, records, None,
                                            progress=progress, resume=resume,
                                            on_progress=lambda p: _persist_script_progress(
                                                idea_id, p))
    except (intelligence.RemotePending, intelligence.RunBudgetSpent) as exc:
        # Waiting for the device is not a failure: the worker's park handler
        # re-queues this job and it resumes from script_progress. Catching it
        # here would fail a script that is merely queued behind other work.
        # Record the call it parked on so the resumed attempt answers from that
        # job instead of asking the model again (which orphaned real output).
        parked_job = getattr(exc, "job_id", None)
        if parked_job:
            try:
                with db.session() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE jobs SET payload = payload || %s::jsonb "
                            "WHERE id = %s",
                            (json.dumps({"resume_inference_job": str(parked_job)}),
                             job_id),
                        )
                        conn.commit()
            except Exception:  # noqa: BLE001 - the marker is an optimisation
                pass
        # Persist what was already generated: without this a park restarted the
        # whole script and an intermittently-available device never converged.
        if progress.get("outline"):
            try:
                with db.session() as conn:
                    with conn.cursor() as cur:
                        save_script_progress(cur, idea_id,
                                             {"outline": progress["outline"],
                                              "beats": progress.get("beats")})
            except Exception:  # noqa: BLE001 - a later attempt rewrites it
                pass
        raise
    except Exception as exc:  # noqa: BLE001 - recorded, never left generating
        written = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    finally:
        _set_resume_job(None)
        stop.set()
    if written.get("error"):
        with db.session() as conn:
            with conn.cursor() as cur:
                if progress.get("outline"):
                    save_script_progress(cur, idea_id,
                                         {"outline": progress["outline"],
                                          "beats": progress.get("beats")})
                fail_script(cur, idea_id, written["error"])
        raise HTTPException(503, f"no complete script was written: {written['error']}")
    repaired = scripts.repair_unrun_narration(written.get("script") or {})
    # The honesty repair can add words to a line; shape again so the gate reads
    # the stored teleprompter lines, not a flattened paragraph.
    if isinstance(repaired.get("narrative"), list):
        repaired["narrative"] = scripts.finish_narrative(
            repaired["narrative"], face=scripts._face_for(candidate, repaired))
    # The repair runs after the writer's own condensation, so it can push a
    # script that already fit back over the runtime ceiling. Condense again
    # rather than failing a script the condenser has already proven recordable.
    repaired = scripts.condense_overlong_narration(
        repaired, scripts.narration_ceiling(repaired))
    written["script"] = repaired
    ok, reason = scripts.completeness(repaired)
    if not ok:
        with db.session() as conn:
            with conn.cursor() as cur:
                fail_script(cur, idea_id, reason or "script incomplete after honesty repair")
        raise HTTPException(503, f"no complete script was written: {reason}")
    with db.session() as conn:
        with conn.cursor() as cur:
            attached = attach_script(cur, idea_id, written["script"], written["claims"])
    if not attached:
        # Idempotent: a resumed or duplicate write found a complete script
        # already stored. Mark it ready instead of failing the job, or the
        # reconciler re-queues a finished idea forever (measured: one idea
        # looping 409s for six hours while its script sat complete).
        live = get_idea(idea_id) or {}
        if (live.get("script") or {}).get("narrative"):
            with db.session() as conn:
                with conn.cursor() as cur:
                    _set_script_state(cur, idea_id, "ready")
            return live
        raise HTTPException(409, "this idea already has a script")
    _complete_package(user, topic, candidate, idea_id, written["script"])
    audit(user["id"], "idea.regenerate", "video_idea", idea_id, {"durable": True})
    return get_idea(idea_id)


def enqueue_package_job(cur, idea_id: str, user_id: str) -> str:
    """Queue the packaging fill for a saved script. Same queue, lease and fence
    as a script write, so a busy device parks it instead of the inline call
    being swallowed, and it resumes when a heavy slot frees.

    Idempotent per script version: a retry, a double save or a second replica
    returns the job already queued or running rather than stacking a duplicate
    model call on the same idea."""
    from . import research_worker

    idea_id = str(idea_id)
    cur.execute(
        "SELECT id FROM jobs WHERE payload->>'idea_id' = %s AND kind = %s "
        "AND state IN ('queued', 'running') LIMIT 1",
        (idea_id, research_worker.KIND_PACKAGE),
    )
    row = cur.fetchone()
    if row:
        return str(row[0])
    cur.execute("SELECT current_version FROM video_ideas WHERE id = %s", (idea_id,))
    version_row = cur.fetchone()
    version = int(version_row[0]) if version_row and version_row[0] else 0
    return research_worker.enqueue(
        cur, research_worker.KIND_PACKAGE,
        {"idea_id": idea_id, "user_id": str(user_id), "version": version},
        f"package:{idea_id}:{version}",
    )


def execute_package_job(job_id: str | None, payload: dict | None = None) -> dict:
    """Fill the packaging of one saved script as a durable research job.

    The narration is already stored, so this only merges the missing packaging
    fields; a device that is busy raises ``RemotePending`` and the job parks,
    then resumes and retries only the sections still pending. A creator edit of
    a packaging field wins (``patch_saved_script``), and a script that is
    already packaged is a no-op."""
    from . import intelligence  # imported late: intelligence imports this module

    payload = payload or {}
    idea_id = str(payload.get("idea_id") or "")
    idea = get_idea(idea_id)
    if idea is None:
        raise ValueError("idea not found")
    topic_id = idea.get("topic_id")
    if not topic_id:
        raise ValueError("this idea has no topic to package from")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, slug, name, region, language FROM topics "
                        "WHERE id = %s", (topic_id,))
            row = cur.fetchone()
    if row is None:
        raise ValueError("topic no longer exists")
    topic = {"id": str(row[0]), "slug": row[1], "name": row[2],
             "region": row[3], "language": row[4]}
    script = idea.get("script") or {}
    if not script.get("package_pending"):
        return {"state": "ready", "error": None}
    candidate = {
        "title": idea.get("title") or "", "angle": idea.get("angle") or "",
        "audience": idea.get("audience") or "", "why_now": idea.get("why_now") or "",
        "hook": idea.get("hook") or "", "promise": idea.get("promise") or "",
        "platform": idea.get("platform") or "", "sources": idea.get("sources") or [],
        "concept": idea.get("concept") or {},
    }
    user = {"id": str(payload.get("user_id") or "")}
    out = intelligence._apply_package_fill(user, topic, candidate, idea_id, script)
    audit(user["id"], "idea.package", "video_idea", idea_id,
          {"state": out["state"], "error": out["error"]})
    return out


def _queue_script_for_creator(user: dict, idea: dict, *, mode: str | None = None,
                              creator_priority: bool = True) -> dict:
    """Queue or boost a script write the creator asked for. Shared by regenerate,
    prioritize, resume and finish.
    """
    idea_id = idea["id"]
    if not idea.get("topic_id"):
        raise HTTPException(422, "this idea has no stored evidence to regenerate from")
    had_script = bool((idea.get("script") or {}).get("narrative")) \
        or int(idea.get("current_version") or 0) > 0
    write_mode = mode or ("rewrite" if had_script else "new")
    with db.session() as conn:
        with conn.cursor() as cur:
            _set_script_state(cur, idea_id, "generating")
            cur.execute(
                "UPDATE video_ideas SET priority = %s, updated_at = now() "
                "WHERE id = %s AND COALESCE(priority, '') <> %s",
                ("high", idea_id, "high"),
            )
            from . import research_worker

            cur.execute(
                "SELECT count(*) FROM jobs WHERE payload->>'idea_id' = %s "
                "AND kind = %s", (idea_id, research_worker.KIND_SCRIPT),
            )
            generation = int(cur.fetchone()[0])
            job_id = enqueue_script_job(
                cur, idea_id, user["id"], generation, write_mode,
                creator_priority=creator_priority,
            )
            if creator_priority:
                # Stop admitting lower-priority background research for this
                # user until the script job leaves the queue: cancel queued
                # background topic runs so the device can take the script next.
                # Running work is left alone — never kill an in-flight lease.
                cur.execute(
                    "UPDATE jobs SET state = 'cancelled', "
                    "error = %s, updated_at = now() "
                    "WHERE payload->>'user_id' = %s AND kind = %s "
                    "AND state = 'queued' "
                    "AND COALESCE((payload->>'priority')::int, 99) >= %s "
                    "AND id <> %s "
                    "AND COALESCE(payload->>'creator_priority', 'false') <> 'true'",
                    (
                        "deferred: creator prioritized a script",
                        user["id"], research_worker.KIND_TOPIC,
                        research_worker.PRIORITY_BACKGROUND, job_id,
                    ),
                )
    out = get_idea(idea_id) or {}
    out["script_state"] = "generating"
    out["queued"] = True
    out["priority"] = "high"
    out["job_id"] = str(job_id)
    out["deadline_seconds"] = SCRIPT_DEADLINE_SECONDS
    return out


@router.post("/ideas/{idea_id}/regenerate")
def regenerate_idea(idea_id: str, request: Request, payload: dict | None = None):
    """Append a new AI version; creator-edited fields survive the rewrite."""
    user = current_user(request)
    from .user_limits import enforce

    enforce(user, "script")
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    # A complete script is 4-5 model calls on the paired computer (minutes,
    # not seconds). It used to run inside this request, so the web proxy
    # timed out and the creator saw an error while the Mac kept writing.
    # It now runs in the background under a hard deadline; the idea shows
    # "Writing script" and every page picks the result up when it lands.
    out = _queue_script_for_creator(user, idea, creator_priority=True)
    audit(user["id"], "idea.regenerate", "video_idea", idea_id,
          {"background": True, "durable": True, "job_id": out.get("job_id")})
    return out


@router.post("/ideas/{idea_id}/prioritize")
def prioritize_idea(idea_id: str, request: Request):
    """Creator priority: finish this video next.

    Acknowledges immediately, stamps interactive claim priority, boosts any
    already-queued script job, and defers lower-priority background research
    for this account. Does not destroy in-flight work on other ideas — only
    cancels *queued* background topic jobs.
    """
    user = current_user(request)
    from .user_limits import enforce

    enforce(user, "script")
    idea = get_idea(idea_id)
    if idea is None or not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    out = _queue_script_for_creator(user, idea, creator_priority=True)
    out["control"] = "prioritized"
    out["display_status"] = "up_next" if out.get("queued") else "writing_now"
    audit(user["id"], "idea.prioritize", "video_idea", idea_id,
          {"job_id": out.get("job_id")})
    return out


@router.post("/ideas/{idea_id}/resume-script")
def resume_script(idea_id: str, request: Request):
    """Resume writing from saved script_progress without destroying work."""
    user = current_user(request)
    from .user_limits import enforce

    enforce(user, "script")
    idea = get_idea(idea_id)
    if idea is None or not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    out = _queue_script_for_creator(user, idea, mode="resume",
                                    creator_priority=True)
    out["control"] = "resumed"
    audit(user["id"], "idea.resume_script", "video_idea", idea_id,
          {"job_id": out.get("job_id")})
    return out


@router.post("/ideas/{idea_id}/pause-script")
def pause_script(idea_id: str, request: Request):
    """Pause a queued or generating script write; keep saved progress."""
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None or not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    from . import research_worker

    cancelled = 0
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'cancelled', error = %s, updated_at = now() "
                "WHERE payload->>'idea_id' = %s AND kind = %s "
                "AND state IN ('queued', 'running') RETURNING id",
                ("paused by creator", idea_id, research_worker.KIND_SCRIPT),
            )
            cancelled = len(cur.fetchall() or [])
            # Keep progress; clear the generating marker so the UI shows Ready
            # to resume rather than Writing now.
            if (idea.get("script_state") or "") == "generating":
                state = "none" if not (idea.get("script") or {}).get("narrative") \
                    else "ready"
                # A partial body is still progress — never mark ready unless
                # the completeness gate would. Prefer an honest 'none'.
                if not (idea.get("script") or {}).get("narrative"):
                    state = "none"
                _set_script_state(cur, idea_id, state)
    audit(user["id"], "idea.pause_script", "video_idea", idea_id,
          {"cancelled_jobs": cancelled})
    out = get_idea(idea_id) or {}
    out["control"] = "paused"
    out["cancelled_jobs"] = cancelled
    out["display_status"] = "ready_to_resume"
    return out


# Hard ceiling for one script written outside a research run: outline, two
# narration parts, an optional top-up and the package. Sized for the local
# 27B creative model (~25–35 tok/s) plus queueing behind other work; queue
# wait is credited back separately (see remote_inference / queue_credit).
SCRIPT_DEADLINE_SECONDS = 600


@router.post("/me/channels/{channel_id}/retry-failed-scripts")
def retry_failed_scripts(channel_id: str, request: Request, payload: dict | None = None):
    """Write every failed (or listed) script for this channel, one at a time.

    Retry all used to fire N parallel regenerates; each burned its own 360s
    deadline while waiting behind one Mac. This path hands them to
    ``continue_scripts`` so state goes failed → generating → ready|failed
    under one sequential pipeline with queue credit.
    """
    user = current_user(request)
    from .user_limits import enforce
    from . import intelligence

    enforce(user, "script")
    owned = db.read(
        "SELECT c.id FROM creator_channels c JOIN creator_profiles p "
        "ON p.id = c.profile_id WHERE c.id = %s AND p.user_id = %s",
        (channel_id, user["id"]),
    )
    if not owned:
        raise HTTPException(404, "channel not found")
    wanted = [str(x) for x in ((payload or {}).get("idea_ids") or []) if x]
    if wanted:
        rows = db.read(
            "SELECT id::text, topic_id::text, title, angle, audience, why_now, "
            "hook, promise, platform, sources, concept, script_state "
            "FROM video_ideas WHERE channel_id = %s AND id::text = ANY(%s) "
            "AND COALESCE(status, '') <> 'archived' "
            "ORDER BY script_updated_at NULLS LAST, created_at",
            (channel_id, wanted),
        )
    else:
        rows = db.read(
            "SELECT id::text, topic_id::text, title, angle, audience, why_now, "
            "hook, promise, platform, sources, concept, script_state "
            "FROM video_ideas WHERE channel_id = %s AND script_state = 'failed' "
            "AND COALESCE(status, '') <> 'archived' "
            "ORDER BY script_updated_at NULLS LAST, created_at",
            (channel_id,),
        )
    if not rows:
        return {"queued": 0, "idea_ids": [], "deadline_seconds": SCRIPT_DEADLINE_SECONDS}

    by_topic: dict[str, list] = {}
    for row in rows:
        topic_id = row[1]
        if not topic_id:
            continue
        by_topic.setdefault(topic_id, []).append({
            "idea_id": row[0],
            "candidate": {
                "title": row[2], "angle": row[3], "audience": row[4],
                "why_now": row[5], "hook": row[6], "promise": row[7],
                "platform": row[8], "sources": row[9] or [],
                "concept": row[10] or {},
            },
            "partial": load_script_progress(row[0]),
            "plan": None,
            "index": 0,
        })

    queued: list[str] = []
    for topic_id, items in by_topic.items():
        topic_row = db.read(
            "SELECT id::text, slug, name, region, language FROM topics WHERE id = %s",
            (topic_id,),
        )
        if not topic_row:
            continue
        t = topic_row[0]
        topic = {"id": t[0], "slug": t[1], "name": t[2], "region": t[3], "language": t[4]}
        records = intelligence.rank_evidence(topic, _records_for_topic(topic_id))
        queued.extend(intelligence.continue_scripts(
            user, topic, items, records, run_id=None,
            deadline_seconds=SCRIPT_DEADLINE_SECONDS, background=True,
        ))
    audit(user["id"], "channel.scripts.retry", "creator_channel", channel_id,
          {"queued": len(queued), "idea_ids": queued})
    return {
        "queued": len(queued),
        "idea_ids": queued,
        "deadline_seconds": SCRIPT_DEADLINE_SECONDS,
        "mode": "sequential",
    }


def _write_in_background(user: dict, idea: dict, topic: dict, candidate: dict,
                         had_script: bool) -> None:
    """Write the script; never leaves the idea "generating". Never raises."""
    from .ai import set_research_deadline

    idea_id = str(idea["id"])
    from .ai import reset_queue_credit

    reset_queue_credit(0)  # its own deadline, no inherited credit
    set_research_deadline(time.time() + SCRIPT_DEADLINE_SECONDS)
    # A regenerate runs on its own thread, independent of any research run, and a
    # script is several model calls (minutes). Without a heartbeat the stranded
    # sweep declares it dead 20 minutes after the last write and fails a script
    # that is still being written. This keeper restamps while it runs.
    stop = threading.Event()

    def _keep_alive() -> None:
        while not stop.wait(240):
            try:
                with db.session() as conn:
                    with conn.cursor() as cur:
                        restamp_generating(cur, idea_id)
            except Exception:  # noqa: BLE001 - a heartbeat is best effort
                pass

    threading.Thread(target=_keep_alive, name=f"script-keepalive-{idea_id[:8]}",
                     daemon=True).start()
    try:
        if not had_script:
            # The research run saved this concept but never delivered its
            # script: write the one the run would have written, as version 1.
            _retry_research_script(user, idea, topic, candidate)
        else:
            _rewrite_script(user, idea, topic, candidate)
    except HTTPException:
        pass  # the helpers already recorded the failure on the idea
    except Exception as exc:  # noqa: BLE001 - recorded, never silent
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    if had_script:
                        _set_script_state(cur, idea_id, "ready",
                                          f"regeneration failed: {str(exc)[:200]}")
                    else:
                        fail_script(cur, idea_id, f"{type(exc).__name__}: {str(exc)[:200]}")
        except Exception:  # noqa: BLE001
            pass
    finally:
        set_research_deadline(None)
        stop.set()
        # A regenerate writes on its own thread, independent of the research run,
        # so a run being interrupted or deferred must not fail it as "pending".
        mark_continuing([idea_id], on=False)


def _complete_package(user: dict, topic: dict, candidate: dict, idea_id: str,
                     script: dict) -> None:
    """Fill the package fields and the treatment after a manual rewrite.

    The script is already saved, so a fill that cannot run (a device away, the
    deadline spent) leaves the fields pending with the reason; it never fails
    the idea. This is what keeps a package from depending on a second manual
    page.
    """
    from . import intelligence  # imported late: intelligence imports this module

    try:
        intelligence.fill_saved_package(user, topic, candidate, idea_id, script)
    except Exception:  # noqa: BLE001 - the saved script is still complete
        pass
    try:
        intelligence.fill_treatment(user, topic, candidate, idea_id, script)
    except Exception:  # noqa: BLE001
        pass


def _rewrite_script(user: dict, idea: dict, topic: dict, candidate: dict) -> None:
    """A new complete version of an existing script. Creator edits survive;
    on failure the current script stays and is marked ready again."""
    from . import intelligence  # imported late: intelligence imports this module

    idea_id = str(idea["id"])
    candidate = {**candidate, "concept": idea.get("concept") or {}}
    records = intelligence.rank_evidence(topic, _records_for_topic(topic["id"]))
    written = intelligence.write_script(user, topic, candidate, records, None)
    if written.get("error"):
        with db.session() as conn:
            with conn.cursor() as cur:
                _set_script_state(cur, idea_id, "ready",
                                  f"no new version was written: {written['error'][:200]}")
        return
    script = written["script"]
    protected = set(idea.get("edited_fields") or [])
    with db.session() as conn:
        with conn.cursor() as cur:
            # Re-apply creator edits onto the fresh script instead of losing them.
            for field in ("title", "hook", "angle", "audience", "why_now", "promise",
                          "thumbnail_concept", "alternative_titles", "production_effort",
                          "platform", "duration_seconds", "language"):
                if field in protected and field in script:
                    script[field] = idea.get(field)
            _store_version(cur, idea, script, user["id"], "ai regeneration")
            _set_script_state(cur, idea_id, "ready")
    _complete_package(user, topic, candidate, idea_id, script)


def _retry_research_script(user: dict, idea: dict, topic: dict, candidate: dict):
    """Write the script a research run failed to deliver for a saved concept."""
    from . import intelligence  # imported late: intelligence imports this module

    idea_id = str(idea["id"])
    candidate = {**candidate, "concept": idea.get("concept") or {}}
    records = intelligence.rank_evidence(topic, _records_for_topic(topic["id"]))
    with db.session() as conn:
        with conn.cursor() as cur:
            _set_script_state(cur, idea_id, "generating")
    # Resume from what an earlier attempt already wrote (an outline, narrated
    # beats): only the missing sections are written again.
    resume = load_script_progress(idea_id)
    progress: dict = {}
    try:
        written = intelligence.write_script(user, topic, candidate, records, None,
                                            progress=progress, resume=resume,
                                            on_progress=lambda p: _persist_script_progress(
                                                idea_id, p))
    except Exception as exc:  # noqa: BLE001 - the state must not stay "generating"
        written = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    if written.get("error"):
        with db.session() as conn:
            with conn.cursor() as cur:
                if progress.get("outline"):
                    save_script_progress(cur, idea_id, {
                        "outline": progress["outline"], "beats": progress.get("beats")})
                fail_script(cur, idea_id, written["error"])
        raise HTTPException(
            503, f"no complete script was written: {written['error']}"
        )
    with db.session() as conn:
        with conn.cursor() as cur:
            attached = attach_script(cur, idea_id, written["script"], written["claims"])
    if not attached:
        raise HTTPException(409, "this idea already has a script")
    _complete_package(user, topic, candidate, idea_id, written["script"])
    audit(user["id"], "idea.regenerate", "video_idea", idea_id,
          {"retry": True, "words": written.get("words")})
    return get_idea(idea_id)


@router.post("/ideas/{idea_id}/review")
def review_idea(idea_id: str, request: Request):
    """One bounded model review: anchored ratings with rationale and evidence."""
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    records = _records_for_topic(str(idea["topic_id"])) if idea.get("topic_id") else []
    labelled = [
        {
            "id": item["id"], "title": item["title"],
            "summary": (item.get("summary") or "")[:160],
            "published_at": item.get("published_at"),
        }
        for item in scripts._labelled(records)
    ]
    prompt = (
        f"Opportunity: {idea['title']}\nAngle: {idea['angle']}\n"
        f"Why now: {idea['why_now']}\nPromise: {idea['promise']}\n\n"
        "Evidence (cite ids exactly):\n" + json.dumps(labelled, ensure_ascii=False)
    )
    result, fallback = run_ai(
        user, "research", "editorial_review", REVIEW_SYSTEM, prompt, REVIEW_SCHEMA,
        model=settings.verify_model or settings.script_model or None,
    )
    if fallback or not result:
        raise HTTPException(503, "the local AI produced no valid editorial review")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET editorial_review = %s, updated_at = now() "
                "WHERE id = %s",
                (json.dumps({"review": result, "algorithm_version": "ccie-editorial-1"}),
                 idea_id),
            )
    audit(user["id"], "idea.review", "video_idea", idea_id, {})
    _invalidate_dashboard(user["id"], idea.get("owner_id"))
    return {"editorial_review": get_idea(idea_id)["editorial_review"]}


@router.post("/ideas/{idea_id}/feedback")
def idea_feedback(idea_id: str, request: Request, payload: dict):
    """Record an explicit rejection reason and apply a bounded preference nudge."""
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    reason = payload.get("reason")
    if reason not in personalization.REASONS:
        raise HTTPException(422, "unknown rejection reason")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT preferences FROM creator_profiles WHERE user_id = %s",
                (user["id"],),
            )
            row = cur.fetchone()
    prefs = personalization.apply_feedback((row[0] if row else None) or {},
                                           reason, payload.get("note"))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO creator_profiles (user_id) VALUES (%s) "
                "ON CONFLICT (user_id) DO NOTHING",
                (user["id"],),
            )
            cur.execute(
                "UPDATE creator_profiles SET preferences = %s WHERE user_id = %s",
                (personalization.json_dumps(prefs), user["id"]),
            )
            cur.execute(
                "UPDATE video_ideas SET status = 'rejected', "
                "rejection_reason = %s, updated_at = now() WHERE id = %s",
                (reason, idea_id),
            )
    audit(user["id"], "idea.feedback", "video_idea", idea_id,
          {"reason": reason})
    from . import strategy_reeval

    reeval = strategy_reeval.record_feedback_event(user, idea.get("channel_id"))
    return {"idea": get_idea(idea_id), "preferences": prefs, "strategy_reeval": reeval}


@router.post("/ideas/{idea_id}/reaction")
def idea_reaction(idea_id: str, request: Request, payload: dict):
    """Record or reverse a like/dislike on an idea (reversible preference signal).

    Distinct from a rejection: it never changes the idea's status, and
    `unlike` / `undislike` undo the exact learning contribution of the
    previous reaction. Like is a positive evaluation, not creator approval.
    """
    user = current_user(request)
    idea = get_idea(idea_id)
    if idea is None:
        raise HTTPException(404, "idea not found")
    if not _can_view(user, idea):
        raise HTTPException(404, "idea not found")
    action = payload.get("action")
    if action not in personalization.REACTION_ACTIONS:
        raise HTTPException(422, "unknown reaction action")
    reason = payload.get("reason")
    if action == "dislike" and reason and reason not in personalization.REASONS:
        raise HTTPException(422, "unknown dislike reason")
    if action == "like" and reason and reason not in personalization.LIKE_REASONS:
        raise HTTPException(422, "unknown like reason")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT preferences FROM creator_profiles WHERE user_id = %s",
                (user["id"],),
            )
            row = cur.fetchone()
    prefs = personalization.apply_reaction(
        (row[0] if row else None) or {}, idea_id, action, reason, payload.get("note")
    )
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO creator_profiles (user_id) VALUES (%s) "
                "ON CONFLICT (user_id) DO NOTHING",
                (user["id"],),
            )
            cur.execute(
                "UPDATE creator_profiles SET preferences = %s WHERE user_id = %s",
                (personalization.json_dumps(prefs), user["id"]),
            )
    audit(user["id"], "idea.reaction", "video_idea", idea_id, {"action": action, "reason": reason})
    return {"reaction": prefs.get("reactions", {}).get(idea_id) or None,
            "preferences": prefs}


def _creator_overview(user: dict) -> dict:
    """Everything the 'what is worth creating today' workspace needs in one read."""
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT display_name, expertise, interests, audience, language, region, "
                "goals, preferred_formats, weekly_recording_minutes, avoid_topics, "
                "research_timezone, research_hour, daily_research_enabled, "
                "preferences FROM creator_profiles WHERE user_id = %s",
                (user["id"],),
            )
            profile_row = cur.fetchone()
            cur.execute(
                "SELECT id, platform, channel_ref, resolved_handle, display_name, "
                "subscriber_count, connection_method, verified_ownership "
                "FROM creator_channels WHERE profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (user["id"],),
            )
            channels = [
                {
                    "id": str(r[0]), "platform": r[1], "channel_ref": r[2],
                    "handle": r[3], "display_name": r[4], "subscribers": r[5],
                    "connection_method": r[6], "verified_ownership": bool(r[7]),
                }
                for r in cur.fetchall()
            ]
            cur.execute(
                "SELECT id, topic_id, status, stage, detail, counters, "
                "source_counts, ideas_count, error, created_at, finished_at, "
                "channel_id FROM research_runs WHERE topic_id IS NOT NULL "
                "ORDER BY created_at DESC LIMIT 20"
            )
            runs = [
                {
                    "id": str(r[0]), "topic_id": str(r[1]) if r[1] else None,
                    "status": r[2], "stage": r[3], "detail": r[4],
                    "counters": r[5] or {}, "source_counts": r[6] or {},
                    "ideas_count": r[7], "error": r[8],
                    "created_at": r[9].isoformat() if r[9] else None,
                    "finished_at": r[10].isoformat() if r[10] else None,
                    "channel_id": str(r[11]) if r[11] else None,
                }
                for r in cur.fetchall()
            ]
    latest: dict[str, dict] = {}
    for run in runs:
        tid = run["topic_id"]
        if tid and tid not in latest:
            latest[tid] = run
    topics = []
    for tid, run in latest.items():
        topics.append({"topic_id": tid, "latest_run": run})
    candidates = list_ideas(owner_id=user["id"], limit=20)
    candidates = [i for i in candidates if i["status"] == "candidate"][:6]
    # One leading decision, honestly stated. A candidate leads only when it has
    # no hard gate and no creative defect; otherwise we say what is missing
    # rather than dressing up the best of a weak set.
    leading = None
    leading_state = "NO_QUALIFIED_OPPORTUNITY"
    for item in candidates:
        gates = (item.get("qualification") or {}).get("gates") or []
        defects = (item.get("creative") or {}).get("defects") or []
        if not gates and not defects:
            leading = item
            leading_state = "VIABLE"
            break
    if leading is None and candidates:
        leading_state = "NEEDS_MORE_RESEARCH"
    approved = [
        i for i in list_ideas(owner_id=user["id"], limit=50)
        if (i.get("production_status") or "idea") != "idea"
    ]
    # One read for every finished run's result; a per-run query here made the
    # creator workspace as slow as the old admin overview.
    finished = [
        r["id"] for r in runs if r["status"] in ("done", "partially_completed", "budget_exhausted")
    ]
    results: dict[str, dict] = {}
    if finished:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, result FROM research_runs WHERE id = ANY(%s::uuid[])",
                    (finished,),
                )
                results = {str(r[0]): (r[1] or {}) for r in cur.fetchall()}
    emerging = []
    for run in runs:
        if run["status"] not in ("done", "partially_completed", "budget_exhausted"):
            continue
        result = results.get(run["id"]) or {}
        for cluster in result.get("clusters") or []:
            if cluster.get("members", 0) >= 2:
                emerging.append({
                    "topic_id": run["topic_id"],
                    "title": cluster.get("title"),
                    "members": cluster.get("members"),
                    "providers": cluster.get("providers"),
                    "newest": cluster.get("newest"),
                })
    emerging = sorted(emerging, key=lambda c: c.get("newest") or "", reverse=True)[:6]
    return {
        "date": today,
        "profile": (
            None if profile_row is None else {
                "display_name": profile_row[0], "expertise": profile_row[1] or [],
                "interests": profile_row[2] or [], "audience": profile_row[3],
                "language": profile_row[4], "region": profile_row[5],
                "goals": profile_row[6] or [], "preferred_formats": profile_row[7] or [],
                "weekly_recording_minutes": profile_row[8],
                "avoid_topics": profile_row[9] or [],
                "research_timezone": profile_row[10],
                "research_hour": profile_row[11],
                "daily_research_enabled": bool(profile_row[12]),
                "preferences": profile_row[13] or {},
            }
        ),
        "channels": channels,
        "topics": topics,
        "leading": leading,
        "leading_state": leading_state,
        "top_opportunities": candidates,
        "production_queue": approved,
        "emerging": emerging,
        "recent_activity": [],
    }


_CREATOR_CACHE: dict = {}
CREATOR_TTL = 10.0


@router.get("/creator/overview")
def creator_overview(request: Request):
    """Per-user cached read; the workspace polls it while research runs."""
    user = current_user(request)
    now = time.monotonic()
    hit = _CREATOR_CACHE.get(user["id"])
    if hit and now - hit["at"] < CREATOR_TTL:
        return hit["data"]
    data = _creator_overview(user)
    _CREATOR_CACHE[user["id"]] = {"at": now, "data": data}
    return data


@router.get("/creator/my-work")
def creator_my_work(request: Request):
    """The work assigned to the signed-in creator, most urgent first."""
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {IDEA_COLUMNS} FROM video_ideas "
                "WHERE assignee_id = %s AND status <> 'archived' "
                "ORDER BY COALESCE(due_date, 'infinity'::timestamptz), "
                "(editorial->>'score')::numeric DESC NULLS LAST LIMIT 50",
                (user["id"],),
            )
            rows = cur.fetchall()
    return {"items": [_idea(r) for r in rows]}
