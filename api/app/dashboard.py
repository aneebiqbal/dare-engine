"""The dashboard read model: one statement for first paint, one for the poll.

Every database round trip to Neon costs on the order of a hundred milliseconds
from here, so round trips are the budget. `/dashboard` is a single statement of
JSON sub-selects; `/dashboard/activity` is a second, smaller one. Both are
projections of rows that already exist (research runs, jobs, deep-research
runs, ideas); nothing is written for display.

Script bodies, transcripts and evidence blobs are never selected: the summaries
use `IS NOT NULL` and `jsonb_array_length` only.
"""
from __future__ import annotations

import datetime
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db
from .users import current_user

router = APIRouter()

# The idle worker claims every 5 s and renews a lease every 60 s while a long
# generation runs (local/worker_client.py); every authenticated worker call
# touches `last_seen_at`. 90 s therefore tolerates one missed renewal beat.
ONLINE_SECONDS = 90
NEW_DAYS = 14
IDEAS_LIMIT = 12
RECENT_LIMIT = 15
ACTIVE_LIMIT = 20
ACTION_SCAN_LIMIT = 200
FEED_DEFAULT, FEED_MAX = 20, 50
SEEN_MAX = 200
DASHBOARD_TTL = 3.0

# Mirrors ideas.GATE_RESOLVING_ACTIONS / intelligence.STAGES. Kept literal so
# this module imports nothing heavy; a unit test pins them to the originals.
GATE_RESOLVING_ACTIONS = (
    "removed", "rewritten", "creator_supplied", "personally_verified",
    "opinion_hypothesis", "attached_evidence", "acknowledged",
)
STAGES = (
    "plan", "retrieve", "demand", "cluster", "gap", "qualify", "ideate",
    "angle", "gate", "script", "validate", "save",
)
STAGE_LABELS = {
    "queued": "Queued", "plan": "Planning the research",
    "retrieve": "Retrieving sources", "demand": "Measuring demand",
    "cluster": "Clustering evidence", "gap": "Looking for gaps",
    "qualify": "Qualifying opportunities", "ideate": "Generating ideas",
    "angle": "Finding angles", "gate": "Applying editorial gates",
    "script": "Writing scripts", "validate": "Checking claims",
    "save": "Saving ideas",
}
COUNTER_KEYS = (
    "queries", "retrieved", "evidence", "clusters", "candidates", "qualified",
    "angles", "scripts", "flagged_claims", "stored",
)
FEED_FILTERS = (
    "latest", "unread", "recommended", "approved", "rejected", "in_production",
    "all",
)

_INFERENCE_KINDS = {
    "video_script": ("script_generation", "Writing a script"),
    "script": ("script_generation", "Writing a script"),
    "ideate": ("idea_generation", "Generating ideas"),
    "original_angles": ("idea_generation", "Finding original angles"),
    "concept": ("idea_generation", "Shaping a concept"),
    "creative_critique": ("idea_generation", "Critiquing ideas"),
    "topic_candidates": ("idea_generation", "Generating ideas"),
    "deepen": ("deep_research", "Deep research"),
    "evidence_plan": ("deep_research", "Planning evidence"),
    "claim_review": ("inference", "Reviewing claims"),
}
_JOB_KINDS = {
    "research_topic": ("research", "Research"),
    "detect_moments": ("media_analysis", "Finding moments"),
    "run_pipeline": ("media_analysis", "Processing a recording"),
    "run_project": ("media_analysis", "Processing a project"),
    "render_clip": ("render", "Rendering a clip"),
    "TRANSCRIPTION": ("transcription", "Transcribing"),
    "transcribe": ("transcription", "Transcribing"),
}


# ---------------------------------------------------------------- pure logic

def is_new(seen: bool, created_at, now: datetime.datetime | None = None,
           days: int = NEW_DAYS) -> bool:
    """New = this user has no seen row AND the idea is at most `days` old."""
    if seen or created_at is None:
        return False
    if isinstance(created_at, str):
        try:
            created_at = datetime.datetime.fromisoformat(created_at)
        except ValueError:
            return False
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=datetime.timezone.utc)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return now - created_at <= datetime.timedelta(days=days)


def script_state(has_script: bool, run_status: str | None) -> str:
    """none | generating | ready | failed, from the idea and its source run."""
    if has_script:
        return "ready"
    if run_status in ("running", "waiting"):
        return "generating"
    if run_status == "failed":
        return "failed"
    return "none"


def needs_fact_check(has_script: bool, open_claims: int, claims_total: int,
                     claim_free: bool) -> bool:
    """Same gate as ideas.readiness: unresolved flagged claims, or no claims
    at all without an explicit claim-free format."""
    if not has_script:
        return False
    return open_claims > 0 or (claims_total == 0 and not claim_free)


def display_status(*, status: str | None, production_status: str | None,
                   has_script: bool, open_claims: int = 0, claims_total: int = 0,
                   claim_free: bool = False, run_status: str | None = None,
                   deepening: bool = False, assigned: bool = False,
                   has_recording: bool = False) -> str:
    production = production_status or "idea"
    if status == "rejected":
        return "rejected"
    if production in ("ready_to_publish", "published", "learning"):
        return "ready_to_publish"
    if has_recording or production in (
        "recorded", "editing", "review_required", "changes_requested",
    ):
        return "recorded"
    if assigned or production in ("assigned", "preparing", "ready_to_record"):
        return "assigned"
    if status == "approved":
        return "approved"
    if deepening:
        return "researching"
    if not has_script:
        return (
            "generating_script" if run_status in ("running", "waiting")
            else "researching"
        )
    if needs_fact_check(has_script, open_claims, claims_total, claim_free):
        return "needs_fact_check"
    return "ready_to_review"


def parse_cursor(raw: str | None) -> datetime.datetime | None:
    """The cursor is an opaque server timestamp; anything else is no cursor."""
    if not raw:
        return None
    try:
        value = datetime.datetime.fromisoformat(raw.strip().replace(" ", "+"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value


def encode_before(created_at: str, idea_id: str) -> str:
    return f"{created_at}|{idea_id}"


def parse_before(raw: str | None) -> tuple[datetime.datetime, str] | None:
    if not raw or "|" not in raw:
        return None
    stamp, _, ident = raw.rpartition("|")
    when = parse_cursor(stamp)
    try:
        ident = str(uuid.UUID(ident))
    except ValueError:
        return None
    return (when, ident) if when else None


def connection_label(method: str | None, verified: bool, resolved: bool) -> str:
    if verified:
        return "verified"
    if method == "manual" and not resolved:
        return "planned"
    return "public" if resolved or method == "public_reference" else "planned"


def progress_for(stage: str | None) -> dict | None:
    if stage in STAGES:
        return {"done": STAGES.index(stage), "total": len(STAGES)}
    return None


def job_kind(kind: str | None, inference_kind: str | None) -> tuple[str, str]:
    """Map a queue row to the contract `kind` and a human label."""
    if kind in ("TEXT_INFERENCE", "CREATIVE_INFERENCE"):
        return _INFERENCE_KINDS.get(inference_kind or "", ("inference", "Local AI task"))
    if kind in _JOB_KINDS:
        return _JOB_KINDS[kind]
    lowered = (kind or "").lower()
    if "pdf" in lowered or "dossier" in lowered:
        return ("pdf", "Building a PDF")
    if "transcri" in lowered:
        return ("transcription", "Transcribing")
    if "download" in lowered or "pull" in lowered:
        return ("model_download", "Downloading a model")
    if "render" in lowered or "export" in lowered:
        return ("render", "Rendering")
    return ("media_analysis", (kind or "task").replace("_", " ").capitalize())


def worker_reason(paired: bool, mine: bool = True) -> str:
    if not mine:
        return ("The owner's paired device is offline." if paired
                else "The owner has no paired local worker.")
    if paired:
        return ("Your paired device is offline. Start the Clipdesk worker on it "
                "to continue.")
    return "No local worker is paired. Pair a device in Settings to run this."


def run_status(status: str, inference_state: str | None, device_online: bool) -> str:
    """queued | running | waiting_for_worker for an active research run."""
    if inference_state == "running":
        return "running"
    if status == "waiting":
        return "queued" if device_online else "waiting_for_worker"
    if inference_state == "queued" and not device_online:
        return "waiting_for_worker"
    return "running"


# ------------------------------------------------------------------ shaping

def _summary(row: dict, now: datetime.datetime | None = None) -> dict:
    has_script = bool(row.get("has_script"))
    return {
        "id": row["id"],
        "title": row.get("title"),
        "channel_id": row.get("channel_id"),
        "channel_name": row.get("channel_name"),
        "created_at": row.get("created_at"),
        "status": row.get("status"),
        "display_status": display_status(
            status=row.get("status"),
            production_status=row.get("production_status"),
            has_script=has_script,
            open_claims=int(row.get("open_claims") or 0),
            claims_total=int(row.get("claims_total") or 0),
            claim_free=bool(row.get("claim_free")),
            run_status=row.get("run_status"),
            deepening=bool(row.get("deepening")),
            assigned=bool(row.get("assigned")),
            has_recording=bool(row.get("has_recording")),
        ),
        "evidence_count": int(row.get("evidence_count") or 0),
        "has_script": has_script,
        "script_state": script_state(has_script, row.get("run_status")),
        "score": row.get("score"),
        "verdict": row.get("verdict"),
        "is_new": is_new(not row.get("unseen"), row.get("created_at"), now),
        "run_id": row.get("run_id"),
        "recommended": bool(row.get("recommended")),
    }


def _counters(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    return {k: raw[k] for k in COUNTER_KEYS if isinstance(raw.get(k), (int, float))}


def _run_item(row: dict) -> dict:
    status = run_status(row["status"], row.get("inf_state"), bool(row.get("device_online")))
    stage = row.get("stage")
    topic = row.get("topic_name")
    deep = row.get("mode") == "deep"
    label = ("Deep research" if deep else "Research") + (f": {topic}" if topic else "")
    channel_id = row.get("channel_id")
    return {
        "id": row["id"],
        "source": "research_run",
        "kind": "deep_research" if deep else "research",
        "label": label,
        "channel_id": channel_id,
        "channel_name": row.get("channel_name"),
        "status": status,
        "stage": stage,
        "detail": row.get("detail") or STAGE_LABELS.get(stage or ""),
        "progress": progress_for(stage),
        "counters": _counters(row.get("counters")),
        "started_at": row.get("created_at"),
        "updated_at": row.get("inf_updated") or row.get("job_updated") or row.get("created_at"),
        "worker_name": row.get("worker_name"),
        "model": row.get("model"),
        "reason": (
            worker_reason(bool(row.get("device_paired")), bool(row.get("mine")))
            if status == "waiting_for_worker" else None
        ),
        "_mine": bool(row.get("mine")),
        "partial": {"ideas": int(row.get("ideas") or 0)},
        "cancel": {"method": "POST", "path": f"/me/research-runs/{row['id']}/cancel"},
        "href": f"/channels/{channel_id}" if channel_id else "/research",
    }


def _job_item(row: dict) -> dict:
    kind, label = job_kind(row.get("kind"), row.get("ikind"))
    status = "running" if row.get("state") == "running" else "queued"
    reason = None
    # Only worker-claimed jobs (typed capability) can wait for a device.
    if status == "queued" and row.get("capability") and not row.get("device_online"):
        status = "waiting_for_worker"
        reason = worker_reason(bool(row.get("device_paired")), bool(row.get("mine")))
    return {
        "id": row["id"],
        "source": "job",
        "kind": kind,
        "label": label,
        "channel_id": None,
        "channel_name": None,
        "status": status,
        "stage": row.get("stage"),
        "detail": None,
        "progress": None,
        "counters": {},
        "started_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "worker_name": row.get("worker_name"),
        "model": row.get("model"),
        "reason": reason,
        "_mine": bool(row.get("mine")),
        "partial": None,
        "cancel": None,
        "href": "/settings" if row.get("capability") else "/production",
    }


def _deepen_item(row: dict) -> dict:
    idea_id = row["idea_id"]
    return {
        "id": row["id"],
        "source": "deepen",
        "kind": "deep_research",
        "label": f"Deep research: {row.get('title')}" if row.get("title") else "Deep research",
        "channel_id": row.get("channel_id"),
        "channel_name": row.get("channel_name"),
        "status": "running" if row.get("status") == "running" else "queued",
        "stage": row.get("stage"),
        "detail": row.get("detail"),
        "progress": None,
        "counters": {"added": int(row.get("added") or 0)},
        "started_at": row.get("created_at"),
        "updated_at": row.get("created_at"),
        "worker_name": None,
        "model": None,
        "reason": None,
        "partial": None,
        "cancel": {"method": "POST",
                   "path": f"/ideas/{idea_id}/deepen/{row['id']}/cancel"},
        "href": f"/research/ideas/{idea_id}",
    }


def _active(raw: dict) -> tuple[list[dict], list[dict]]:
    """Active items, plus the signed-in user's own items that wait for a worker
    (an admin also sees other users' jobs; those are not this user's blocker)."""
    items = [_run_item(r) for r in raw.get("runs") or []]
    items += [_deepen_item(r) for r in raw.get("deepens") or []]
    items += [_job_item(r) for r in raw.get("jobs") or []]
    items = items[:ACTIVE_LIMIT]
    own_waiting = [
        i for i in items
        if i.pop("_mine", False) and i["status"] == "waiting_for_worker"
    ]
    return items, own_waiting


def _worker(row: dict | None) -> dict:
    if not row:
        return {"paired": False, "online": False, "device_name": None,
                "last_seen_at": None, "capabilities": []}
    caps = row.get("capabilities")
    return {
        "paired": True,
        "online": bool(row.get("online")),
        "device_name": row.get("name"),
        "last_seen_at": row.get("last_seen_at"),
        "capabilities": caps if isinstance(caps, list) else [],
    }


def _count_action(kind: str, agg: dict | None, title_one: str, title_many: str,
                  detail: str, list_href: str) -> dict | None:
    count = int((agg or {}).get("n") or 0)
    if count <= 0:
        return None
    first_id, first_title = agg.get("id"), agg.get("title")
    single = count == 1 and first_id
    return {
        "id": f"{kind}:{first_id}" if single else kind,
        "kind": kind,
        "severity": "warning",
        "title": title_one if count == 1 else title_many.format(n=count),
        "detail": (first_title or detail) if count == 1 else detail,
        "href": f"/research/ideas/{first_id}" if single else list_href,
    }


def build_actions(waiting: list[dict], worker: dict, failed: list[dict],
                  aggregates: dict) -> list[dict]:
    """Real blockers only; anything that cannot be determined is omitted
    (quota and model availability are not derivable from stored rows).
    `waiting` is the user's own work that is waiting for a worker."""
    actions: list[dict] = []
    if waiting:
        many = len(waiting) > 1
        if worker.get("paired") and not worker.get("online"):
            actions.append({
                "id": "worker_offline", "kind": "worker_offline",
                "severity": "blocker",
                "title": f"{worker.get('device_name') or 'Your device'} is offline",
                "detail": (f"{len(waiting)} tasks are" if many else "1 task is")
                + " waiting for it. Start the Clipdesk worker to continue.",
                "href": "/settings",
            })
        else:
            actions.append({
                "id": "waiting_for_worker", "kind": "waiting_for_worker",
                "severity": "blocker",
                "title": (f"{len(waiting)} tasks are" if many else "1 task is")
                + " waiting for a local worker",
                "detail": waiting[0]["reason"],
                "href": "/settings",
            })
    for run in failed or []:
        name = run.get("topic_name") or run.get("channel_name") or "a topic"
        channel_id = run.get("channel_id")
        actions.append({
            "id": f"research_failed:{run['id']}", "kind": "research_failed",
            "severity": "blocker",
            "title": f"Research failed: {name}",
            "detail": run.get("error") or "The run ended without a recorded error.",
            "href": f"/channels/{channel_id}" if channel_id else "/research",
        })
    for action in (
        _count_action(
            "claims_need_verification", aggregates.get("claims"),
            "1 idea has claims to verify", "{n} ideas have claims to verify",
            "Unsupported claims block approval until they are resolved.",
            "/research",
        ),
        _count_action(
            "script_awaiting_approval", aggregates.get("approval"),
            "1 script is awaiting approval", "{n} scripts are awaiting approval",
            "Review and approve to move them into production.",
            "/research",
        ),
        _count_action(
            "recording_missing", aggregates.get("recording"),
            "1 approved idea has no recording", "{n} approved ideas have no recording",
            "Record or attach footage to continue production.",
            "/production",
        ),
    ):
        if action:
            actions.append(action)
    return actions


# ---------------------------------------------------------------------- SQL

_SEEN_TABLE = "idea_seen"

_MYCH = (
    "mych AS MATERIALIZED (SELECT c.id FROM creator_channels c "
    "JOIN creator_profiles p ON p.id = c.profile_id "
    "WHERE p.user_id = %(uid)s::uuid)"
)

_IDEA_VISIBLE = "(%(admin)s OR i.owner_id = %(uid)s::uuid OR i.owner_id IS NULL)"

_OPEN_CLAIMS = (
    "(SELECT count(*) FROM jsonb_array_elements(CASE WHEN jsonb_typeof(i.claims) = "
    "'array' THEN i.claims ELSE '[]'::jsonb END) c "
    "WHERE c->>'status' IN ('UNSUPPORTED', 'DISPUTED') AND NOT EXISTS ("
    "SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(i.claim_resolutions) "
    "= 'array' THEN i.claim_resolutions ELSE '[]'::jsonb END) r "
    "WHERE r->>'action' = ANY(%(gate)s) AND r->>'claim' = COALESCE(c->>'text', '')))"
)
_CLAIM_FREE = (
    "EXISTS (SELECT 1 FROM jsonb_array_elements(CASE WHEN "
    "jsonb_typeof(i.claim_resolutions) = 'array' THEN i.claim_resolutions "
    "ELSE '[]'::jsonb END) r WHERE r->>'action' = 'claim_free_format')"
)
_HAS_SCRIPT = "(i.script IS NOT NULL AND jsonb_typeof(i.script) = 'object' AND i.script <> '{}'::jsonb)"
_RECOMMENDED = (
    "(i.status = 'candidate' AND i.editorial->>'verdict' = 'VIABLE' "
    "AND COALESCE(i.editorial->>'rejected', 'false') <> 'true' "
    "AND COALESCE(jsonb_array_length(CASE WHEN jsonb_typeof(i.qualification->'gates') "
    "= 'array' THEN i.qualification->'gates' END), 0) = 0)"
)
_IN_PRODUCTION = (
    "(COALESCE(i.production_status, 'idea') NOT IN ('idea', 'archived') "
    "OR i.assignee_id IS NOT NULL OR i.recording_id IS NOT NULL)"
)

_IDEA_COLS = (
    "id", "title", "channel_id", "channel_name", "created_at", "status",
    "production_status", "run_id", "assigned", "has_recording", "has_script",
    "evidence_count", "claims_total", "open_claims", "claim_free", "score",
    "verdict", "recommended", "run_status", "deepening", "unseen",
)
_RECENT_COLS = ("id", "kind", "title", "channel_id", "status", "at", "ref",
                "channel_name")
_CHANNEL_COLS = (
    "id", "display_name", "avatar_url", "avatar_color", "resolved_handle",
    "platform", "niche", "connection_method", "verified_ownership", "resolved",
    "category", "metadata_refreshed_at", "last_research_at", "active_runs",
    "ideas_total", "new_ideas",
)


def _agg(cols: tuple, subquery: str) -> str:
    """Aggregate a sub-select as positional JSON arrays.

    Measured from the API container: a result over roughly 12 KB costs a second
    network flight to Neon (~300 ms). Repeating every key on every row was
    most of the payload, so list sections travel as arrays and are re-keyed
    here with `_rows`.
    """
    fields = ", ".join(f"x.{c}" for c in cols)
    return (
        f"(SELECT COALESCE(json_agg(json_build_array({fields})), '[]'::json) "
        f"FROM ({subquery}) x)"
    )


def _rows(cols: tuple, raw) -> list[dict]:
    return [dict(zip(cols, r)) for r in raw or []]


# One compact idea row. No script body, claim text or source list leaves the
# database: only booleans and lengths.
_IDEA_SELECT = (
    "SELECT i.id, left(i.title, 160) AS title, i.channel_id, "
    "cc.display_name AS channel_name, "
    "i.created_at, i.status, i.production_status, i.run_id, "
    "(i.assignee_id IS NOT NULL) AS assigned, "
    "(i.recording_id IS NOT NULL) AS has_recording, "
    f"{_HAS_SCRIPT} AS has_script, "
    "CASE WHEN jsonb_typeof(i.sources) = 'array' THEN jsonb_array_length(i.sources) "
    "ELSE 0 END AS evidence_count, "
    "CASE WHEN jsonb_typeof(i.claims) = 'array' THEN jsonb_array_length(i.claims) "
    "ELSE 0 END AS claims_total, "
    f"{_OPEN_CLAIMS} AS open_claims, {_CLAIM_FREE} AS claim_free, "
    "CASE WHEN i.editorial->>'score' ~ '^-?[0-9]+([.][0-9]+)?$' "
    "THEN (i.editorial->>'score')::float8 END AS score, "
    "i.editorial->>'verdict' AS verdict, "
    f"{_RECOMMENDED} AS recommended, rr.status AS run_status, "
    "EXISTS (SELECT 1 FROM deep_research_runs d WHERE d.idea_id = i.id "
    "AND d.status IN ('queued', 'running')) AS deepening, "
    "(s.idea_id IS NULL) AS unseen "
    "FROM video_ideas i "
    "LEFT JOIN creator_channels cc ON cc.id = i.channel_id "
    "LEFT JOIN research_runs rr ON rr.id = i.run_id "
    f"LEFT JOIN {_SEEN_TABLE} s ON s.idea_id = i.id AND s.user_id = %(uid)s::uuid "
)

_RUN_VISIBLE = (
    "(%(admin)s OR r.channel_id IN (SELECT id FROM mych) "
    "OR COALESCE(rj.user_id::text, rj.payload->>'user_id') = %(uid)s::text)"
)

# Active work, shared by both endpoints. A research run's child inference job
# is the one recorded when the run parked (audit `research.waiting`), else the
# run owner's newest active inference job started after the run.
_ACTIVE_CTES = (
    "dev AS MATERIALIZED ("
    " SELECT d.user_id, d.name, d.last_seen_at, d.capabilities, "
    " (d.last_seen_at > now() - make_interval(secs => %(online)s)) AS online "
    " FROM worker_devices d WHERE d.status = 'paired' "
    " AND (%(admin)s OR d.user_id = %(uid)s::uuid)), "
    "runs AS MATERIALIZED ("
    " SELECT r.id, r.topic_id, r.channel_id, r.status, r.stage, r.detail, "
    " r.counters, r.created_at, r.mode, rj.updated_at AS job_updated, "
    " COALESCE(rj.user_id::text, rj.payload->>'user_id') AS run_user "
    " FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id "
    " WHERE r.status IN ('running', 'waiting') AND r.topic_id IS NOT NULL "
    f" AND {_RUN_VISIBLE} "
    " ORDER BY r.created_at DESC, r.id DESC LIMIT %(active)s), "
    "run_items AS MATERIALIZED ("
    " SELECT r.id, r.channel_id, r.status, r.stage, left(r.detail, 240) AS detail, "
    " (SELECT COALESCE(jsonb_object_agg(e.k, e.v), '{}'::jsonb) FROM jsonb_each("
    "  CASE WHEN jsonb_typeof(r.counters) = 'object' THEN r.counters "
    "  ELSE '{}'::jsonb END) e(k, v) WHERE e.k = ANY(%(counter_keys)s) "
    "  AND jsonb_typeof(e.v) = 'number') AS counters, "
    " r.created_at, r.mode, r.job_updated, t.name AS topic_name, "
    " cc.display_name AS channel_name, (r.run_user = %(uid)s::text) AS mine, "
    " (SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id) AS ideas, "
    " ij.id AS inf_id, ij.state AS inf_state, ij.model, ij.updated_at AS inf_updated, "
    " ij.worker_name, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = r.run_user AND dev.online) "
    "  AS device_online, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = r.run_user) AS device_paired "
    " FROM runs r LEFT JOIN topics t ON t.id = r.topic_id "
    " LEFT JOIN creator_channels cc ON cc.id = r.channel_id "
    " LEFT JOIN LATERAL (SELECT a.meta->>'job_id' AS job_id FROM audit_log a "
    "  WHERE a.action = 'research.waiting' AND a.target_id = r.id::text "
    "  ORDER BY a.created_at DESC LIMIT 1) wj ON true "
    " LEFT JOIN LATERAL (SELECT j.id, j.state, j.payload->>'model' AS model, "
    "  j.updated_at, wd.name AS worker_name FROM jobs j "
    "  LEFT JOIN worker_devices wd ON wd.id = j.worker_device_id "
    "  WHERE j.kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
    "  AND j.state IN ('queued', 'running') "
    "  AND (j.id::text = wj.job_id OR (wj.job_id IS NULL "
    "       AND j.user_id::text = r.run_user AND j.created_at >= r.created_at)) "
    "  ORDER BY j.created_at DESC LIMIT 1) ij ON true), "
    "job_items AS MATERIALIZED ("
    " SELECT x.id, x.kind, x.state, x.stage, x.capability, x.created_at, "
    " x.updated_at, x.ikind, x.model, x.worker_name, "
    " (x.job_user = %(uid)s::text) AS mine, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = x.job_user AND dev.online) "
    "  AS device_online, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = x.job_user) AS device_paired "
    " FROM (SELECT j.id, j.kind, j.state, j.stage, j.capability, j.created_at, "
    "  j.updated_at, j.payload->>'kind' AS ikind, j.payload->>'model' AS model, "
    "  wd.name AS worker_name, "
    "  COALESCE(j.user_id::text, j.payload->>'user_id', pr.user_id::text, "
    "           sr.user_id::text, asg.user_id::text) AS job_user "
    "  FROM jobs j LEFT JOIN worker_devices wd ON wd.id = j.worker_device_id "
    "  LEFT JOIN projects pr ON pr.id::text = j.payload->>'project_id' "
    "  LEFT JOIN studio_recordings sr ON sr.id::text = j.payload->>'recording_id' "
    "  LEFT JOIN assignments asg ON asg.id::text = j.payload->>'assignment_id' "
    "  WHERE j.state IN ('queued', 'running') "
    "  AND j.id NOT IN (SELECT inf_id FROM run_items WHERE inf_id IS NOT NULL) "
    "  AND NOT (j.kind = 'research_topic' AND COALESCE(j.payload->>'run_id', '') "
    "           IN (SELECT id::text FROM runs))) x "
    " WHERE (%(admin)s OR x.job_user = %(uid)s::text) "
    " ORDER BY x.updated_at DESC, x.id DESC LIMIT %(active)s), "
    "deepen_items AS MATERIALIZED ("
    " SELECT d.id, d.idea_id, d.status, d.stage, left(d.detail, 240) AS detail, "
    " d.added, d.created_at, i.title, i.channel_id, cc.display_name AS channel_name "
    " FROM deep_research_runs d JOIN video_ideas i ON i.id = d.idea_id "
    " LEFT JOIN creator_channels cc ON cc.id = i.channel_id "
    f" WHERE d.status IN ('queued', 'running') AND {_IDEA_VISIBLE} "
    " ORDER BY d.created_at DESC, d.id DESC LIMIT %(active)s)"
)

_ACTIVE_COLUMNS = (
    "(SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json) FROM run_items x) AS runs, "
    "(SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json) FROM job_items x) AS jobs, "
    "(SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json) FROM deepen_items x) AS deepens, "
    "(SELECT row_to_json(x) FROM (SELECT name, last_seen_at, capabilities, online "
    " FROM dev WHERE user_id = %(uid)s::uuid "
    " ORDER BY online DESC NULLS LAST, last_seen_at DESC NULLS LAST LIMIT 1) x) AS worker"
)

_RECENT = (
    "SELECT * FROM ("
    " (SELECT r.id, 'research_run' AS kind, COALESCE(t.name, 'Research') AS title, "
    "  r.channel_id, r.status, COALESCE(r.finished_at, r.created_at) AS at, "
    "  NULL::uuid AS ref "
    "  FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id "
    "  LEFT JOIN topics t ON t.id = r.topic_id "
    "  WHERE r.status IN ('done', 'partially_completed', 'failed', 'cancelled') "
    f"  AND r.topic_id IS NOT NULL AND {_RUN_VISIBLE} "
    "  ORDER BY r.created_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    " (SELECT i.id, 'idea', left(i.title, 160), i.channel_id, i.status, i.created_at, "
    "  NULL::uuid "
    f"  FROM video_ideas i WHERE {_IDEA_VISIBLE} "
    "  ORDER BY i.created_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    " (SELECT v.id, 'script', left(i.title, 160), i.channel_id, 'v' || v.version, "
    "  v.created_at, i.id "
    "  FROM video_idea_versions v JOIN video_ideas i ON i.id = v.idea_id "
    f"  WHERE v.version > 1 AND {_IDEA_VISIBLE} "
    "  ORDER BY v.created_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    " (SELECT i.id, 'assignment', left(i.title, 160), i.channel_id, "
    "  i.production_status, i.assigned_at, NULL::uuid FROM video_ideas i "
    f"  WHERE i.assigned_at IS NOT NULL AND {_IDEA_VISIBLE} "
    "  ORDER BY i.assigned_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    # No approval timestamp is stored; `updated_at` of a currently approved
    # idea is its last change, which is the approval unless production moved on.
    " (SELECT i.id, 'approval', left(i.title, 160), i.channel_id, 'approved', "
    "  i.updated_at, NULL::uuid "
    "  FROM video_ideas i WHERE i.status = 'approved' "
    f"  AND i.approved_version IS NOT NULL AND {_IDEA_VISIBLE} "
    "  ORDER BY i.updated_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    " (SELECT sr.id, 'recording', sr.filename, NULL::uuid, 'recorded', sr.created_at, "
    "  NULL::uuid FROM studio_recordings sr WHERE sr.user_id = %(uid)s::uuid "
    "  ORDER BY sr.created_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    " (SELECT c.id, CASE WHEN c.render_key IS NOT NULL THEN 'export' ELSE 'clip' END, "
    "  COALESCE(c.export_title, c.title), NULL::uuid, c.state, c.created_at, NULL::uuid "
    "  FROM clips c JOIN assignments asg ON asg.id = c.assignment_id "
    "  WHERE asg.user_id = %(uid)s::uuid "
    "  ORDER BY c.created_at DESC LIMIT %(recent)s) "
    ") u ORDER BY u.at DESC NULLS LAST, u.id DESC LIMIT %(recent)s"
)

_DASHBOARD_SQL = (
    f"WITH {_MYCH}, {_ACTIVE_CTES}, "
    "ch AS MATERIALIZED ("
    " SELECT c.id, c.display_name, c.avatar_url, c.avatar_color, c.resolved_handle, "
    " c.platform, c.niche, c.connection_method, c.verified_ownership, "
    " (c.resolved_id IS NOT NULL) AS resolved, c.created_at, "
    # 0055 (channel metadata) adds these; read through to_jsonb so the
    # statement is valid before and after that migration.
    " to_jsonb(c)->>'category' AS category, "
    " to_jsonb(c)->>'metadata_refreshed_at' AS metadata_refreshed_at "
    " FROM creator_channels c WHERE c.id IN (SELECT id FROM mych)), "
    "vi AS MATERIALIZED ("
    f" {_IDEA_SELECT} WHERE {_IDEA_VISIBLE} AND i.status <> 'archived' "
    " ORDER BY i.created_at DESC, i.id DESC LIMIT %(scan)s) "
    "SELECT now() AS now, "
    + _agg(_CHANNEL_COLS, ""
    " SELECT ch.id, ch.display_name, ch.avatar_url, ch.avatar_color, "
    " ch.resolved_handle, ch.platform, ch.niche, ch.connection_method, "
    " ch.verified_ownership, ch.resolved, ch.category, ch.metadata_refreshed_at, "
    " (SELECT max(COALESCE(r.finished_at, r.created_at)) FROM research_runs r "
    "  WHERE r.channel_id = ch.id "
    "  AND r.status IN ('done', 'partially_completed')) AS last_research_at, "
    " (SELECT count(*) FROM research_runs r WHERE r.channel_id = ch.id "
    "  AND r.status IN ('running', 'waiting')) AS active_runs, "
    " (SELECT count(*) FROM video_ideas i WHERE i.channel_id = ch.id "
    "  AND i.status <> 'archived') AS ideas_total, "
    " (SELECT count(*) FROM video_ideas i WHERE i.channel_id = ch.id "
    "  AND i.status <> 'archived' "
    "  AND i.created_at > now() - make_interval(days => %(new_days)s) "
    f"  AND NOT EXISTS (SELECT 1 FROM {_SEEN_TABLE} s WHERE s.idea_id = i.id "
    "   AND s.user_id = %(uid)s::uuid)) AS new_ideas "
    " FROM ch ORDER BY ch.created_at, ch.id") + " AS channels, "
    f"{_ACTIVE_COLUMNS}, "
    + _agg(_IDEA_COLS,
           "SELECT * FROM vi ORDER BY created_at DESC, id DESC LIMIT %(ideas)s")
    + " AS ideas, "
    + _agg(_RECENT_COLS,
           f"SELECT u.*, cc.display_name AS channel_name FROM ({_RECENT}) u "
           "LEFT JOIN creator_channels cc ON cc.id = u.channel_id "
           "ORDER BY u.at DESC NULLS LAST, u.id DESC")
    + " AS recent, "
    "(SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json) FROM ("
    " SELECT r.id, left(r.error, 200) AS error, r.channel_id, t.name AS topic_name, "
    " cc.display_name AS channel_name "
    " FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id "
    " LEFT JOIN topics t ON t.id = r.topic_id "
    " LEFT JOIN creator_channels cc ON cc.id = r.channel_id "
    " WHERE r.status = 'failed' AND r.topic_id IS NOT NULL "
    " AND r.created_at > now() - interval '24 hours' "
    f" AND {_RUN_VISIBLE} "
    # Superseded: a later run on the same channel (or topic, for runs with no
    # channel) succeeded or is in flight.
    " AND NOT EXISTS (SELECT 1 FROM research_runs n WHERE n.created_at > r.created_at "
    "  AND n.status IN ('done', 'partially_completed', 'running', 'waiting') "
    "  AND (n.channel_id = r.channel_id "
    "       OR (r.channel_id IS NULL AND n.topic_id = r.topic_id))) "
    " ORDER BY r.created_at DESC, r.id DESC LIMIT 3) x) AS failed, "
    "(SELECT json_build_object("
    " 'claims', json_build_object("
    "  'n', count(*) FILTER (WHERE c1), "
    "  'id', (array_agg(id ORDER BY created_at DESC, id DESC) FILTER (WHERE c1))[1], "
    "  'title', (array_agg(title ORDER BY created_at DESC, id DESC) FILTER (WHERE c1))[1]), "
    " 'approval', json_build_object("
    "  'n', count(*) FILTER (WHERE c2), "
    "  'id', (array_agg(id ORDER BY created_at DESC, id DESC) FILTER (WHERE c2))[1], "
    "  'title', (array_agg(title ORDER BY created_at DESC, id DESC) FILTER (WHERE c2))[1]), "
    " 'recording', json_build_object("
    "  'n', count(*) FILTER (WHERE c3), "
    "  'id', (array_agg(id ORDER BY created_at DESC, id DESC) FILTER (WHERE c3))[1], "
    "  'title', (array_agg(title ORDER BY created_at DESC, id DESC) FILTER (WHERE c3))[1])) "
    " FROM (SELECT id, title, created_at, "
    "  (status = 'candidate' AND has_script AND (open_claims > 0 "
    "    OR (claims_total = 0 AND NOT claim_free))) AS c1, "
    "  (status = 'candidate' AND has_script AND NOT (open_claims > 0 "
    "    OR (claims_total = 0 AND NOT claim_free))) AS c2, "
    "  (status = 'approved' AND NOT has_recording AND COALESCE(production_status, "
    "    'idea') IN ('idea', 'approved', 'assigned', 'preparing', 'ready_to_record')) "
    "   AS c3 FROM vi) f) AS aggregates"
)

_ACTIVITY_SQL = (
    f"WITH {_MYCH}, {_ACTIVE_CTES} "
    f"SELECT now() AS now, {_ACTIVE_COLUMNS}, "
    + _agg(_IDEA_COLS,
           f"{_IDEA_SELECT} WHERE {_IDEA_VISIBLE} AND i.status <> 'archived' "
           "AND i.created_at > %(cursor)s::timestamptz "
           "ORDER BY i.created_at DESC, i.id DESC LIMIT %(ideas)s")
    + " AS new_ideas, "
    "(SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json) FROM ("
    " (SELECT r.id, CASE WHEN r.mode = 'deep' THEN 'deep_research' ELSE 'research' END "
    "  AS kind, COALESCE(t.name, 'Research') AS title, r.status, r.channel_id, "
    "  NULL::uuid AS idea_id, r.finished_at AS at "
    "  FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id "
    "  LEFT JOIN topics t ON t.id = r.topic_id "
    "  WHERE r.finished_at > %(cursor)s::timestamptz AND r.topic_id IS NOT NULL "
    "  AND r.status NOT IN ('running', 'waiting') "
    f"  AND {_RUN_VISIBLE} ORDER BY r.finished_at DESC LIMIT 10) "
    " UNION ALL "
    " (SELECT d.id, 'deep_research', i.title, d.status, i.channel_id, i.id, d.finished_at "
    "  FROM deep_research_runs d JOIN video_ideas i ON i.id = d.idea_id "
    f"  WHERE d.finished_at > %(cursor)s::timestamptz AND {_IDEA_VISIBLE} "
    "  ORDER BY d.finished_at DESC LIMIT 10)) x) AS finished"
)


def _params(user: dict, **extra) -> dict:
    return {
        "uid": user["id"], "admin": user.get("role") == "admin",
        "gate": list(GATE_RESOLVING_ACTIONS), "online": ONLINE_SECONDS,
        "new_days": NEW_DAYS, "counter_keys": list(COUNTER_KEYS),
        "active": ACTIVE_LIMIT, "ideas": IDEAS_LIMIT,
        "recent": RECENT_LIMIT, "scan": ACTION_SCAN_LIMIT, **extra,
    }


def _read(sql: str, params: dict) -> list[tuple]:
    """One statement, one round trip.

    The pool hands out non-autocommit connections, so a plain read costs three
    round trips (BEGIN, the statement, COMMIT). A single read-only statement
    needs no transaction, so it runs in autocommit and the flag is restored
    before the connection goes back to the pool.
    """
    with db.session() as conn:
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()
        finally:
            conn.autocommit = False


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime.datetime) else value


_RECENT_HREF = {
    "research_run": lambda r: f"/channels/{r['channel_id']}" if r.get("channel_id") else "/research",
    "recording": lambda r: "/production",
    "clip": lambda r: "/production",
    "export": lambda r: "/production",
}


def _recent(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        href = _RECENT_HREF.get(row["kind"])
        out.append({
            # One idea can appear as idea, approval and assignment, so the
            # row id is kind-qualified to stay unique as a list key.
            "id": f"{row['kind']}:{row['id']}", "kind": row["kind"],
            "title": row.get("title"),
            "channel_id": row.get("channel_id"),
            "channel_name": row.get("channel_name"),
            "status": row.get("status"), "at": row.get("at"),
            "href": href(row) if href else f"/research/ideas/{row.get('ref') or row['id']}",
        })
    return out


def _channels(rows: list[dict]) -> list[dict]:
    return [
        {
            "id": r["id"], "name": r.get("display_name") or r.get("resolved_handle"),
            "avatar_url": r.get("avatar_url"), "avatar_color": r.get("avatar_color"),
            "handle": r.get("resolved_handle"), "platform": r.get("platform"),
            "category": r.get("category") or r.get("niche"),
            "connection": connection_label(
                r.get("connection_method"), bool(r.get("verified_ownership")),
                bool(r.get("resolved")),
            ),
            "metadata_refreshed_at": r.get("metadata_refreshed_at"),
            "last_research_at": r.get("last_research_at"),
            "new_ideas": int(r.get("new_ideas") or 0),
            "ideas_total": int(r.get("ideas_total") or 0),
            "active_runs": int(r.get("active_runs") or 0),
        }
        for r in rows
    ]


def build_dashboard(user: dict) -> dict:
    (now, channels, runs, jobs, deepens, worker_row, ideas, recent, failed,
     aggregates) = _read(_DASHBOARD_SQL, _params(user))[0]
    active, own_waiting = _active({"runs": runs, "jobs": jobs, "deepens": deepens})
    worker = _worker(worker_row)
    stamp = _iso(now)
    return {
        "generated_at": stamp,
        "cursor": stamp,
        "channels": _channels(_rows(_CHANNEL_COLS, channels)),
        "active": active,
        "ideas": [_summary(r, now) for r in _rows(_IDEA_COLS, ideas)],
        "recent": _recent(_rows(_RECENT_COLS, recent)),
        "actions": build_actions(own_waiting, worker, failed, aggregates or {}),
        "worker": worker,
    }


def build_activity(user: dict, cursor: datetime.datetime | None) -> dict:
    # Without a cursor the poll reports only what is active now: it must never
    # degrade into a second full-state endpoint.
    (now, runs, jobs, deepens, worker_row, new_ideas, finished) = _read(
        _ACTIVITY_SQL, _params(user, cursor=cursor or "infinity")
    )[0]
    done = [
        {
            "id": f["id"], "kind": f["kind"], "title": f.get("title"),
            "status": f.get("status"), "channel_id": f.get("channel_id"),
            "href": (
                f"/research/ideas/{f['idea_id']}" if f.get("idea_id")
                else f"/channels/{f['channel_id']}" if f.get("channel_id")
                else "/research"
            ),
        }
        for f in sorted(finished, key=lambda f: f.get("at") or "", reverse=True)
    ]
    summaries = [_summary(r, now) for r in _rows(_IDEA_COLS, new_ideas)]
    return {
        "cursor": _iso(now),
        "changed": bool(summaries or done),
        "active": _active({"runs": runs, "jobs": jobs, "deepens": deepens})[0],
        "new_ideas": summaries,
        "finished": done,
        "worker": _worker(worker_row),
    }


# -------------------------------------------------------------------- cache

# Keyed by (user id, role): a response is never shared across users, and a
# role change cannot be served the previous role's view.
_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 512


def invalidate(user_id: str | None = None) -> None:
    """Drop cached dashboards: one user's, or everyone's when `user_id` is None.

    Call after a write that should show immediately (idea saved, run finished,
    channel changed). The TTL already bounds staleness to a few seconds.
    """
    with _CACHE_LOCK:
        if user_id is None:
            _CACHE.clear()
            return
        for key in [k for k in _CACHE if k[0] == str(user_id)]:
            _CACHE.pop(key, None)


def _cached(user: dict) -> dict | None:
    hit = _CACHE.get((user["id"], user.get("role") or ""))
    if hit and time.monotonic() - hit[0] < DASHBOARD_TTL:
        return hit[1]
    return None


def _store(user: dict, data: dict) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[(user["id"], user.get("role") or "")] = (time.monotonic(), data)


# ------------------------------------------------------------------- routes

@router.get("/dashboard")
def dashboard(request: Request):
    user = current_user(request)
    data = _cached(user)
    if data is None:
        data = build_dashboard(user)
        _store(user, data)
    return data


@router.get("/dashboard/activity")
def dashboard_activity(request: Request, cursor: str | None = None):
    """The cheap poll. Job state is never cached."""
    user = current_user(request)
    data = build_activity(user, parse_cursor(cursor))
    if data["changed"]:
        invalidate(user["id"])
    return data


def _mark_seen(user: dict, ids: list[str]) -> None:
    clean: list[str] = []
    for raw in ids[:SEEN_MAX]:
        try:
            clean.append(str(uuid.UUID(str(raw))))
        except ValueError:
            raise HTTPException(422, "ids must be idea ids")
    if not clean:
        return
    with db.session() as conn:
        with conn.cursor() as cur:
            # Only ideas this user may view; a foreign id is silently ignored.
            cur.execute(
                f"INSERT INTO {_SEEN_TABLE} (user_id, idea_id) "
                "SELECT %(uid)s::uuid, i.id FROM video_ideas i "
                f"WHERE i.id = ANY(%(ids)s::uuid[]) AND {_IDEA_VISIBLE} "
                "ON CONFLICT (user_id, idea_id) DO NOTHING",
                {"uid": user["id"], "admin": user.get("role") == "admin",
                 "ids": clean},
            )
    invalidate(user["id"])


@router.post("/ideas/seen")
def ideas_seen(request: Request, payload: dict):
    user = current_user(request)
    ids = payload.get("ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise HTTPException(422, "ids must be a list")
    _mark_seen(user, ids)
    return {"ok": True}


@router.post("/ideas/{idea_id}/seen")
def idea_seen(idea_id: str, request: Request):
    user = current_user(request)
    _mark_seen(user, [idea_id])
    return {"ok": True}


_FEED_WHERE = {
    "latest": "i.status IN ('candidate', 'approved')",
    "unread": (
        "i.status IN ('candidate', 'approved') AND s.idea_id IS NULL "
        "AND i.created_at > now() - make_interval(days => %(new_days)s)"
    ),
    "recommended": _RECOMMENDED,
    "approved": "i.status = 'approved'",
    "rejected": "i.status = 'rejected'",
    "in_production": f"i.status <> 'archived' AND {_IN_PRODUCTION}",
    "all": "i.status <> 'archived'",
}


@router.get("/ideas/feed")
def ideas_feed(request: Request, channel_id: str | None = None,
               filter: str = "latest", limit: int = FEED_DEFAULT,
               before: str | None = None):
    user = current_user(request)
    if filter not in FEED_FILTERS:
        raise HTTPException(422, f"filter must be one of {', '.join(FEED_FILTERS)}")
    limit = max(1, min(int(limit), FEED_MAX))
    where = [_IDEA_VISIBLE, _FEED_WHERE[filter]]
    params = _params(user, limit=limit + 1)
    if channel_id:
        try:
            params["channel"] = str(uuid.UUID(channel_id))
        except ValueError:
            raise HTTPException(422, "channel_id must be a channel id")
        where.append("i.channel_id = %(channel)s::uuid")
    if before:
        key = parse_before(before)
        if key is None:
            raise HTTPException(422, "before is not a valid page key")
        params["before_at"], params["before_id"] = key
        where.append(
            "(i.created_at, i.id) < (%(before_at)s::timestamptz, %(before_id)s::uuid)"
        )
    rows = _read(
        "SELECT now(), " + _agg(
            _IDEA_COLS,
            f"{_IDEA_SELECT} WHERE {' AND '.join(where)} "
            "ORDER BY i.created_at DESC, i.id DESC LIMIT %(limit)s",
        ),
        params,
    )
    now, raw = rows[0]
    raw = _rows(_IDEA_COLS, raw)
    page = raw[:limit]
    # The page key is the raw database timestamp, so the keyset is exact.
    next_before = (
        encode_before(page[-1]["created_at"], page[-1]["id"])
        if len(raw) > limit and page else None
    )
    return {"items": [_summary(r, now) for r in page], "next_before": next_before}
