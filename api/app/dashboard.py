"""The dashboard read model: one statement for first paint, one for the poll.

Every database round trip to Neon costs on the order of a hundred milliseconds
from here, so round trips are the budget. `/dashboard` is a single statement of
JSON sub-selects; `/dashboard/activity` is a second, smaller one. Both are
projections of rows that already exist (research runs, jobs, deep-research
runs, ideas); nothing is written for display.

Script bodies are never selected: a summary says whether a recordable script
exists by validating the stored body in SQL (`_HAS_SCRIPT`, which mirrors
`scripts.completeness`), never by trusting a version number, a generated hook or
a status flag. A hook-only placeholder is not a script.
"""
from __future__ import annotations

import datetime
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db, scripts
from .users import audit, current_user
from .worker_protocol import ONLINE_WINDOW_SECONDS as ONLINE_SECONDS

router = APIRouter()

NEW_DAYS = 3
IDEAS_LIMIT = 12
RECENT_LIMIT = 15
ACTIVE_LIMIT = 20
ACTION_SCAN_LIMIT = 200
FEED_DEFAULT, FEED_MAX = 20, 500
SEEN_MAX = 200
DASHBOARD_TTL = 3.0
# A queued job with no parent run is shown for this long, then drops out of
# Live execution (it stays in the queue and in Settings; it is not deleted).
JOB_WINDOW_MINUTES = 30
# The poll re-reads this much before its cursor: a row committed by a
# transaction that started before the previous poll would otherwise be missed.
# The client merges by id, so the overlap can only repeat, never duplicate.
CURSOR_OVERLAP_SECONDS = 5
ACTIVITY_IDEAS_LIMIT = 30
INFERENCE_JOB_KINDS = ("TEXT_INFERENCE", "CREATIVE_INFERENCE")
# Audit actions that mean "a production dossier / PDF was generated".
DOSSIER_ACTIONS = ("idea.pdf", "idea.dossier", "idea.dossier.pdf", "idea.pdf.download")
SCRIPT_PENDING = ("generating", "pending", "queued", "running")
SCRIPT_FAILED = ("failed", "error")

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
    # Execution-budget transparency: the owner sees the ceiling, what is left
    # and how long the run actually executed (queued time is reported apart).
    "budget_seconds", "budget_remaining_seconds", "active_seconds",
    "queued_seconds", "wall_seconds",
    # The persisted absolute deadline, so the page counts down live instead of
    # repeating the remaining-seconds snapshot from the last checkpoint.
    "deadline_epoch",
)
FEED_FILTERS = (
    "latest", "unread", "recommended", "approved", "rejected", "in_production",
    "all", "archived",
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
    "onboarding_niches": ("inference", "Personalising niche suggestions"),
    "onboarding_questions": ("inference", "Personalising follow-up questions"),
    "onboarding_scenarios": ("inference", "Personalising channel directions"),
    "onboarding_persona": ("inference", "Personalising the persona"),
    "interest_suggestions": ("inference", "Suggesting research interests"),
    "editorial_review": ("inference", "Editorial review"),
}
_JOB_KINDS = {
    "research_topic": ("research", "Research"),
    "research_topic.v2": ("research", "Research"),
    "research_deepen.v2": ("deep_research", "Deep research"),
    "script_write.v2": ("script_generation", "Writing the script"),
    "script_package.v2": ("script_generation", "Finishing the package"),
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


def script_state(has_script: bool, run_status: str | None,
                 marker: str | None = None) -> str:
    """Deprecated shim: the canonical derivations live in `scripts`."""
    return scripts.script_state(bool(has_script), run_status, marker)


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
                   has_recording: bool = False,
                   script: str | None = None) -> str:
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
    if script == "failed":
        return "script_failed"
    if script == "generating":
        return "generating_script"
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
    """Stage position only — never a completion percentage.

    Research stages are unequal in duration. Clients must show
    ``Stage {done+1} of {total}`` (or the stage name), not a progress bar.
    """
    if stage in STAGES:
        index = STAGES.index(stage)
        return {
            "done": index,
            "total": len(STAGES),
            "label": f"Stage {index + 1} of {len(STAGES)}",
            "kind": "stage_index",
        }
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


def _names(raw) -> list[str]:
    out: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        name = item.get("source") or item.get("provider") if isinstance(item, dict) else item
        if isinstance(name, str) and name and name not in out:
            out.append(name)
    return out


def _reasons(raw) -> list[dict]:
    """[{source, reason, detail?, count?}] from a list or a keyed object."""
    out: list[dict] = []
    if isinstance(raw, dict):
        raw = [{"source": k, **(v if isinstance(v, dict) else {"reason": v})}
               for k, v in raw.items()]
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str):
            item = {"source": item}
        if not isinstance(item, dict) or not (item.get("source") or item.get("provider")):
            continue
        reason = item.get("reason") or item.get("error")
        entry = {"source": str(item.get("source") or item.get("provider")),
                 "reason": str(reason)[:160] if reason else None}
        if item.get("detail"):
            entry["detail"] = str(item["detail"])[:200]
        if isinstance(item.get("count"), (int, float)):
            entry["count"] = item["count"]
        out.append(entry)
    return out[:20]


_CREDENTIAL_WORDS = ("credential", "api key", "api_key", "not configured",
                     "missing key", "no key", "token", "unauthor")


def run_sources(counters, plan=None) -> dict | None:
    """What a run asked for versus what it actually reached. Never guessed.

    Reads the counters the pipeline records today (`source_plan`,
    `sources_skipped`, `failures`, `requests`, `requests_by_provider`,
    `providers`, `evidence`) and, when present, the newer `coverage` object and
    `queried` list. A number the run did not record is `None`, not zero.
    """
    counters = counters if isinstance(counters, dict) else {}
    coverage = counters.get("coverage") if isinstance(counters.get("coverage"), dict) else {}
    selected = _names(plan) or _names(coverage.get("selected")) or _names(counters.get("source_plan"))
    skipped = _reasons(coverage.get("skipped") or counters.get("sources_skipped"))
    failed = _reasons(coverage.get("failed") or coverage.get("failures")
                      or counters.get("failures"))
    by_provider = counters.get("requests_by_provider")
    queried = _names(coverage.get("queried")) or _names(counters.get("queried"))
    if not queried and isinstance(by_provider, dict):
        queried = [k for k, v in by_provider.items() if isinstance(v, (int, float)) and v > 0]
    missing = _names(coverage.get("missing_credentials")) or _names(
        counters.get("missing_credentials"))
    if not missing:
        missing = [e["source"] for e in skipped
                   if any(w in (e.get("reason") or "").lower() for w in _CREDENTIAL_WORDS)]

    def number(*values):
        for value in values:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return value
        return None

    requests = number(coverage.get("requests"), counters.get("requests"))
    successful = number(coverage.get("successful_requests"), coverage.get("successful"),
                        counters.get("successful_requests"))
    if successful is None and requests is not None:
        failures = sum(e.get("count") or 1 for e in failed)
        successful = max(0, requests - failures)
    evidence = number(coverage.get("evidence"), counters.get("evidence"))
    if not (selected or queried or skipped or failed or requests is not None
            or evidence is not None):
        return None
    return {
        "selected": selected, "queried": queried if queried or by_provider is not None
        or coverage else None,
        "skipped": skipped, "failed": failed, "missing_credentials": missing,
        "requests": requests, "successful_requests": successful, "evidence": evidence,
        "coverage": {k: v for k, v in coverage.items()
                     if isinstance(v, (str, int, float, bool)) or v is None} or None,
    }


def worker_reason(paired: bool, mine: bool = True) -> str:
    if not mine:
        return ("The owner's paired device is offline." if paired
                else "The owner has no paired local worker.")
    if paired:
        return ("Your paired device is offline. Start the Clipdesk worker on it "
                "to continue.")
    return "No local worker is paired. Pair a device in Settings to run this."


def run_status(status: str, inference_state: str | None, device_online: bool) -> str:
    """queued | running | waiting_for_worker | paused for an active research run."""
    if status == "paused":
        return "paused"
    if inference_state == "running":
        return "running"
    if status == "waiting":
        return "queued" if device_online else "waiting_for_worker"
    if inference_state == "queued" and not device_online:
        return "waiting_for_worker"
    return "running"


# ------------------------------------------------------------------ shaping

def _summary(row: dict, now: datetime.datetime | None = None) -> dict:
    state = script_state(bool(row.get("has_script")), row.get("run_status"),
                         row.get("script_marker"))
    # A body that is still being written (or failed) is not a script to review.
    has_script = bool(row.get("has_script")) and state == "ready"
    retry = state == "failed" and row.get("status") not in ("rejected", "archived")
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
            script=state,
        ),
        "evidence_count": int(row.get("evidence_count") or 0),
        "has_script": has_script,
        # The same gate under its own name, so a page can say "partial" without
        # re-deriving it from `has_script`.
        "script_complete": has_script,
        "script_state": state,
        # Narration and packaging are separate: a saved script can be ready to
        # record while its thumbnail, titles and description are still filling.
        # A missing treatment is a missing package too, never a silent pass.
        "package_state": (
            "pending" if (
                int(row.get("package_pending") or 0) > 0
                or not bool(row.get("has_treatment"))
            )
            else "complete" if has_script else "none"
        ),
        "score": row.get("score"),
        "verdict": row.get("verdict"),
        # Recovered history and creator approval are separate signals from the
        # mechanical narration/package gates above.
        "recovery": bool(row.get("recovery")),
        "approved": bool(row.get("approved")),
        "is_new": is_new(not row.get("unseen"), row.get("created_at"), now),
        "run_id": row.get("run_id"),
        "recommended": bool(row.get("recommended")),
        "updated_at": row.get("updated_at") or row.get("created_at"),
        # The existing regenerate route writes a fresh script version.
        "retry": ({"method": "POST", "path": f"/ideas/{row['id']}/regenerate"}
                  if retry else None),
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
    child = None
    if row.get("inf_id"):
        _, child_label = job_kind("TEXT_INFERENCE", row.get("inf_kind"))
        child_status = "running" if row.get("inf_state") == "running" else "queued"
        if child_status == "queued" and not row.get("device_online"):
            child_status = "waiting_for_worker"
        child = {
            "id": row["inf_id"], "kind": row.get("inf_kind"), "label": child_label,
            "status": child_status, "stage": row.get("inf_stage"),
            "model": row.get("model"), "worker_name": row.get("worker_name"),
        }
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
        # Only meaningful before the run starts executing.
        "queue_ahead": (
            int(row.get("queue_ahead") or 0)
            if (stage in (None, "", "queued")) and row.get("queue_ahead") is not None
            else None
        ),
        # Only a run truly running/waiting can be cancelled or paused; only a
        # paused one can be resumed here (a failed/interrupted run is resumed
        # from Recent work instead, once it has left this active list).
        # Agent B (D5): the cancel route now accepts a paused run too.
        "cancel": {"method": "POST", "path": f"/me/research-runs/{row['id']}/cancel"},
        "pause": (
            {"method": "POST", "path": f"/me/research-runs/{row['id']}/pause"}
            if status != "paused" else None
        ),
        "resume": (
            {"method": "POST", "path": f"/me/research-runs/{row['id']}/resume"}
            if status == "paused" else None
        ),
        "instruct": {"method": "POST", "path": f"/me/research-runs/{row['id']}/instructions"},
        "href": f"/channels/{channel_id}" if channel_id else "/research",
        # The inference job this run is waiting on, shown under the run row.
        "child": child,
        "sources": run_sources(row.get("src"), row.get("plan")),
    }


def _job_item(row: dict) -> dict:
    kind, label = job_kind(row.get("kind"), row.get("ikind"))
    status = "running" if row.get("state") == "running" else "queued"
    reason = None
    # Only worker-claimed jobs (typed capability) can wait for a device.
    if status == "queued" and row.get("capability") and not row.get("device_online"):
        status = "waiting_for_worker"
        reason = worker_reason(bool(row.get("device_paired")), bool(row.get("mine")))
    inference = row.get("kind") in INFERENCE_JOB_KINDS
    onboarding = str(row.get("ikind") or "").startswith("onboarding_")
    channel_id = row.get("channel_id")
    # The owner's own inference job can be cancelled queued or running: a
    # running device stops generating at its next live-output post (409).
    cancel = (
        {"method": "POST", "path": f"/dashboard/jobs/{row['id']}/cancel"}
        if inference and row.get("mine") and row.get("state") in ("queued", "running")
        else None
    )
    return {
        "id": row["id"],
        "source": "job",
        "kind": kind,
        "label": label,
        "channel_id": channel_id,
        "channel_name": row.get("channel_name"),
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
        "cancel": cancel,
        "href": (
            "/channels/new" if onboarding
            else f"/channels/{channel_id}" if channel_id
            else "/settings" if row.get("capability") else "/production"
        ),
        "child": None,
        "sources": None,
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
        "child": None,
        "sources": None,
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
        "count": count,
        "title": title_one if count == 1 else title_many.format(n=count),
        "detail": (first_title or detail) if count == 1 else detail,
        "href": f"/research/ideas/{first_id}" if single else list_href,
    }


# --------------------------------------------------------------- incidents

# Recorded error text -> one cause a creator can act on. Ordered: the first
# pattern that matches wins. Nothing is guessed beyond the recorded text; an
# error that matches nothing is shown as recorded ("other").
_MODEL_CAUSE = "The local AI model failed or returned output that could not be used."
_MODEL_FIX = {"label": "Check models", "href": "/settings/devices"}
_FAILURE_CAUSES: tuple[tuple[str, tuple[str, ...], str, dict], ...] = (
    ("provider_credentials", ("credential", "api key", "api_key", "not configured",
                              "unauthorized", "forbidden", " 401", " 403"),
     "A research source rejected its key or is not configured.",
     {"label": "Review sources", "href": "/settings"}),
    ("provider_limits", ("rate limit", "rate-limit", "429", "quota", "credits",
                         "too many requests", "daily budget"),
     "A source's rate limit, quota or daily budget was reached.",
     {"label": "Retry later", "href": None}),
    ("model", ("json", "parse", "ollama", "context length", "out of memory", " oom"),
     _MODEL_CAUSE, _MODEL_FIX),
    ("device", ("worker", "device", "offline", "lease", "heartbeat", "no computer"),
     "Your computer stopped or went offline while the run needed it.",
     {"label": "Check your computer", "href": "/settings/devices"}),
    ("timeout", ("timeout", "timed out", "deadline", "took too long"),
     "The run ran out of time before it finished.",
     {"label": "Retry", "href": None}),
    ("model", ("model", "inference", "llm", "generation"), _MODEL_CAUSE, _MODEL_FIX),
    ("no_evidence", ("no evidence", "no sources", "nothing found", "no results",
                     "no usable"),
     "No source returned usable evidence for the topic.",
     {"label": "Refine the topic", "href": None}),
)


def classify_failure(error: str | None) -> dict:
    """The cause of a recorded failure and the fix a creator can take."""
    text = f" {(error or '').lower()}"
    for key, words, cause, fix in _FAILURE_CAUSES:
        if any(w in text for w in words):
            return {"key": key, "cause": cause, "fix": dict(fix)}
    first = (error or "").strip().splitlines()[0][:200] if (error or "").strip() else ""
    return {"key": "other",
            "cause": first or "The run ended without a recorded error.",
            "fix": {"label": "Retry", "href": None}}


def group_failures(failed: list[dict]) -> list[dict]:
    """Failed runs grouped by cause: one incident per cause with every run it
    covers, so ten runs that failed for the same reason are one line with one
    fix, not ten warnings."""
    groups: dict[str, dict] = {}
    for run in failed or []:
        c = classify_failure(run.get("error"))
        g = groups.setdefault(c["key"], {**c, "runs": []})
        g["runs"].append(run)
    out = []
    for key, g in groups.items():
        runs = g["runs"]
        names = list(dict.fromkeys(
            r.get("topic_name") or r.get("channel_name") or "a topic" for r in runs))
        channels = {r.get("channel_id") for r in runs if r.get("channel_id")}
        channel_id = next(iter(channels)) if len(channels) == 1 else None
        n = len(runs)
        fix = dict(g["fix"])
        # Retry, Retry later and Refine all act on the runs themselves.
        fix["run_ids"] = [r["id"] for r in runs if r.get("id")]
        if fix.get("href") is None and key == "no_evidence" and channel_id:
            fix["href"] = f"/channels/{channel_id}#topics"
        latest = runs[0].get("error")
        out.append({
            "id": f"research_failed:{key}" if n > 1 else f"research_failed:{runs[0]['id']}",
            "kind": "research_failed",
            "severity": "blocker",
            "count": n,
            "title": (f"Research failed: {names[0]}" if n == 1
                      else f"{n} research runs failed: {', '.join(names[:3])}"
                      + (f" +{len(names) - 3}" if len(names) > 3 else "")),
            "detail": g["cause"] if key != "other" else (latest or g["cause"]),
            "cause": key,
            "count": n,
            "fix": fix,
            "href": f"/channels/{channel_id}#research" if channel_id else "/research",
        })
    return out


def build_actions(waiting: list[dict], worker: dict, failed: list[dict],
                  aggregates: dict, recent: list[dict] | None = None) -> list[dict]:
    """Real blockers only; anything that cannot be determined is omitted
    (quota and model availability are not derivable from stored rows).
    `waiting` is the user's own work that is waiting for a worker."""
    actions: list[dict] = []
    if waiting:
        many = len(waiting) > 1
        if worker.get("paired") and not worker.get("online"):
            actions.append({
                "id": "worker_offline", "kind": "worker_offline",
                "severity": "blocker", "count": len(waiting),
                "title": f"{worker.get('device_name') or 'Your device'} is offline",
                "detail": (f"{len(waiting)} tasks are" if many else "1 task is")
                + " waiting for it. Start the Clipdesk worker to continue.",
                "href": "/settings",
            })
        else:
            actions.append({
                "id": "waiting_for_worker", "kind": "waiting_for_worker",
                "severity": "blocker", "count": len(waiting),
                "title": (f"{len(waiting)} tasks are" if many else "1 task is")
                + " waiting for a local worker",
                "detail": waiting[0]["reason"],
                "href": "/settings",
            })
    actions.extend(group_failures(failed))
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
    # A run that stopped before it finished can be continued from its last
    # checkpoint; it needs the creator as much as a failed one does, so it
    # belongs in the same canonical list the chrome counts.
    covered: set[str] = set()
    for a in actions:
        fix = a.get("fix")
        if isinstance(fix, dict):
            covered.update(fix.get("run_ids") or [])
    stopped = [r for r in (recent or [])
               if r.get("resume") and r.get("id", "").replace("research_run:", "") not in covered]
    if stopped:
        # Two runs can research the same topic; the summary must not repeat it.
        seen: set[str] = set()
        names = []
        for r in stopped:
            t = r.get("title")
            if t and t not in seen:
                seen.add(t)
                names.append(t)
        n = len(stopped)
        actions.append({
            "id": "stopped_runs", "kind": "stopped_runs", "severity": "warning",
            "count": n,
            "title": (f"Stopped before it finished: {names[0]}" if n == 1
                      else f"{n} research runs stopped before they finished"),
            "detail": ((", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else ""))
                       if n > 1 else None),
            "href": None,
            "fix": {
                "label": stopped[0]["resume"]["label"] if n == 1 else "Resume all",
                "href": None,
                "run_ids": [r["id"].replace("research_run:", "") for r in stopped],
            },
        })
    return actions


# ---------------------------------------------------------------------- SQL

_SEEN_TABLE = "idea_seen"

_MYCH = (
    "mych AS MATERIALIZED (SELECT c.id FROM creator_channels c "
    "JOIN creator_profiles p ON p.id = c.profile_id "
    "WHERE p.user_id = %(uid)s::uuid)"
)

# Operating dashboard is channel-scoped. Admin role must not leak other users'
# channel ideas onto this surface (admin tools remain elsewhere).
_IDEA_VISIBLE = (
    "(i.owner_id = %(uid)s::uuid OR i.channel_id IN ("
    " SELECT c.id FROM creator_channels c "
    " JOIN creator_profiles p ON p.id = c.profile_id "
    " WHERE p.user_id = %(uid)s::uuid))"
)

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
# The script state the pipeline stores on the idea while the script is still
# being written. Read through to_jsonb so the statement is valid whether it is
# a column (`script_state` / `script_status`) or a key inside the script.
_SCRIPT_MARKER = (
    "lower(COALESCE(to_jsonb(i)->>'script_state', to_jsonb(i)->>'script_status', "
    "CASE WHEN jsonb_typeof(i.script) = 'object' THEN "
    "COALESCE(i.script->>'_state', i.script->>'state') END))"
)
# A script counts only when its body is a recordable script: enough spoken
# beats, a hook, spoken words for the runtime its scenes plan
# (`scripts.narration_floor`/`narration_ceiling`), no beat under 12 words, no
# beat over `MAX_BEAT_WORDS` and no spoken line over 22. This mirrors
# `scripts.completeness` exactly; a unit test asserts the two agree on a
# corpus. Before 2026-12-06 this only required a non-empty JSON object, so the
# placeholder `{"hook": ..., "narrative": []}` that candidate_recovery writes
# for a recovered concept was counted as a ready script: 64 of 75 ideas showed
# "ready" with nothing to record.
# The runtime a script plans, in seconds: the scene durations when the outline
# declared a longer video than its scenes fill. Mirrors scripts.declared_seconds.
_DECLARED_SECONDS = (
    "(CASE WHEN COALESCE((i.script->>'estimated_minutes')::numeric, 0) * 60 > 0 "
    "AND COALESCE((SELECT sum(COALESCE((b->>'duration_seconds')::numeric, 0)) "
    "FROM jsonb_array_elements(i.script->'narrative') b), 0) > 0 "
    "THEN LEAST(COALESCE((i.script->>'estimated_minutes')::numeric, 0) * 60, "
    "COALESCE((SELECT sum(COALESCE((b->>'duration_seconds')::numeric, 0)) "
    "FROM jsonb_array_elements(i.script->'narrative') b), 0)) "
    "WHEN COALESCE((i.script->>'estimated_minutes')::numeric, 0) * 60 > 0 "
    "THEN COALESCE((i.script->>'estimated_minutes')::numeric, 0) * 60 "
    "ELSE COALESCE((SELECT sum(COALESCE((b->>'duration_seconds')::numeric, 0)) "
    "FROM jsonb_array_elements(i.script->'narrative') b), 0) END)"
)
_HAS_SCRIPT = (
    "(i.script IS NOT NULL AND jsonb_typeof(i.script) = 'object' "
    "AND jsonb_array_length(COALESCE(i.script->'narrative', '[]'::jsonb)) >= 3 "
    "AND length(btrim(COALESCE(i.script->>'hook', ''))) > 0 "
    "AND COALESCE((SELECT sum(COALESCE(array_length(regexp_split_to_array("
    "nullif(btrim(b->>'narration'), ''), '\\s+'), 1), 0)) "
    "FROM jsonb_array_elements(i.script->'narrative') b), 0) >= "
    f"CASE WHEN {_DECLARED_SECONDS} > 0 "
    f"THEN GREATEST(20, ({_DECLARED_SECONDS} * 28 / 15)::int) "
    "ELSE 140 END "
    "AND COALESCE((SELECT sum(COALESCE(array_length(regexp_split_to_array("
    "nullif(btrim(b->>'narration'), ''), '\\s+'), 1), 0)) "
    "FROM jsonb_array_elements(i.script->'narrative') b), 0) <= "
    f"CASE WHEN {_DECLARED_SECONDS} > 0 "
    f"THEN GREATEST(20, ({_DECLARED_SECONDS} * 91 / 30)::int) "
    "ELSE 280 END "
    "AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(i.script->'narrative') b "
    "WHERE COALESCE(array_length(regexp_split_to_array("
    "nullif(btrim(b->>'narration'), ''), '\\s+'), 1), 0) < 12) "
    "AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(i.script->'narrative') b "
    "WHERE COALESCE(array_length(regexp_split_to_array("
    "nullif(btrim(b->>'narration'), ''), '\\s+'), 1), 0) > 140 "
    "OR EXISTS (SELECT 1 FROM regexp_split_to_table(b->>'narration', '\\n') ln "
    "WHERE COALESCE(array_length(regexp_split_to_array("
    "nullif(btrim(ln), ''), '\\s+'), 1), 0) > 22)))"
)
_RECOMMENDED = (
    "(i.status = 'candidate' AND i.editorial->>'verdict' = 'VIABLE' "
    "AND COALESCE(i.editorial->>'rejected', 'false') <> 'true' "
    "AND COALESCE(jsonb_array_length(CASE WHEN jsonb_typeof(i.qualification->'gates') "
    "= 'array' THEN i.qualification->'gates' END), 0) = 0 "
    # A repairable weakness must be resolved before the Ideas tab recommends a
    # concept; uncertainty alone does not block it.
    "AND COALESCE(jsonb_array_length(CASE WHEN jsonb_typeof("
    "i.qualification->'repairable') = 'array' THEN i.qualification->'repairable' "
    "END), 0) = 0)"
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
    "script_marker", "script_complete", "package_pending", "updated_at",
    "recovery", "approved", "has_treatment",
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
    "(s.idea_id IS NULL) AS unseen, "
    f"{_SCRIPT_MARKER} AS script_marker, "
    f"{_HAS_SCRIPT} AS script_complete, "
    "CASE WHEN jsonb_typeof(i.script->'package_pending') = 'array' "
    "THEN jsonb_array_length(i.script->'package_pending') ELSE 0 END "
    "AS package_pending, "
    # A script recovered from the pre-reset archive is history, not a fresh
    # recommendation: the page keeps it out of the flagship slots.
    "(i.qualification->>'recovery') IS NOT NULL AS recovery, "
    # Approval is a creator assertion, kept distinct from narration readiness.
    "(i.approved_version IS NOT NULL AND i.approved_version = i.current_version) "
    "AS approved, "
    # A real (non-fallback) treatment is part of the filming package; without it
    # the package is not complete even when the script declared nothing pending.
    "EXISTS (SELECT 1 FROM story_treatments t "
    "WHERE t.idea_id = i.id AND NOT t.fallback) AS has_treatment, "
    "i.updated_at "
    "FROM video_ideas i "
    "LEFT JOIN creator_channels cc ON cc.id = i.channel_id "
    "LEFT JOIN research_runs rr ON rr.id = i.run_id "
    f"LEFT JOIN {_SEEN_TABLE} s ON s.idea_id = i.id AND s.user_id = %(uid)s::uuid "
)

_RUN_VISIBLE = (
    "(r.channel_id IN (SELECT id FROM mych) "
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
    " rj.created_at AS job_created, "
    " to_jsonb(r)->'source_plan' AS plan, "
    " COALESCE(rj.user_id::text, rj.payload->>'user_id') AS run_user "
    " FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id "
    " WHERE r.status IN ('running', 'waiting', 'paused') AND r.topic_id IS NOT NULL "
    f" AND {_RUN_VISIBLE} "
    " ORDER BY r.created_at DESC, r.id DESC LIMIT %(active)s), "
    "run_items AS MATERIALIZED ("
    " SELECT r.id, r.channel_id, r.status, r.stage, left(r.detail, 240) AS detail, "
    " (SELECT COALESCE(jsonb_object_agg(e.k, e.v), '{}'::jsonb) FROM jsonb_each("
    "  CASE WHEN jsonb_typeof(r.counters) = 'object' THEN r.counters "
    "  ELSE '{}'::jsonb END) e(k, v) WHERE e.k = ANY(%(counter_keys)s) "
    "  AND jsonb_typeof(e.v) = 'number') AS counters, "
    " r.created_at, r.mode, r.job_updated, t.name AS topic_name, "
    # Source transparency: small keys only, never the evidence itself.
    " CASE WHEN jsonb_typeof(r.counters) = 'object' THEN jsonb_build_object("
    "  'source_plan', r.counters->'source_plan', "
    "  'sources_skipped', r.counters->'sources_skipped', "
    "  'failures', r.counters->'failures', 'coverage', r.counters->'coverage', "
    "  'queried', r.counters->'queried', 'requests', r.counters->'requests', "
    "  'requests_by_provider', r.counters->'requests_by_provider', "
    "  'missing_credentials', r.counters->'missing_credentials', "
    "  'evidence', r.counters->'evidence') END AS src, "
    " CASE WHEN jsonb_typeof(r.plan) = 'array' THEN r.plan END AS plan, "
    " cc.display_name AS channel_name, (r.run_user = %(uid)s::text) AS mine, "
    " (SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id) AS ideas, "
    # Research ahead of this run in the one-at-a-time lane, so a queued run says
    # why it has not started instead of looking stuck.
    " (SELECT count(*) FROM jobs q WHERE q.kind IN "
    "  ('research_topic.v2', 'research_deepen.v2') "
    "  AND q.state IN ('queued', 'running') AND q.created_at < r.job_created) "
    "  AS queue_ahead, "
    " ij.id AS inf_id, ij.state AS inf_state, ij.model, ij.updated_at AS inf_updated, "
    " ij.worker_name, ij.stage AS inf_stage, ij.ikind AS inf_kind, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = r.run_user AND dev.online) "
    "  AS device_online, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = r.run_user) AS device_paired "
    " FROM runs r LEFT JOIN topics t ON t.id = r.topic_id "
    " LEFT JOIN creator_channels cc ON cc.id = r.channel_id "
    " LEFT JOIN LATERAL (SELECT a.meta->>'job_id' AS job_id FROM audit_log a "
    "  WHERE a.action = 'research.waiting' AND a.target_id = r.id::text "
    "  ORDER BY a.created_at DESC LIMIT 1) wj ON true "
    " LEFT JOIN LATERAL (SELECT j.id, j.state, j.payload->>'model' AS model, "
    "  j.updated_at, wd.name AS worker_name, j.stage, j.payload->>'kind' AS ikind "
    "  FROM jobs j "
    "  LEFT JOIN worker_devices wd ON wd.id = j.worker_device_id "
    "  WHERE j.kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
    "  AND j.state IN ('queued', 'running') "
    # Exact parentage first (the parked job, or a job stamped with the run);
    # otherwise the run owner's newest inference started after the run, never
    # an onboarding job, which belongs to no run.
    "  AND (COALESCE(j.id::text = wj.job_id, false) "
    "       OR COALESCE(j.payload->>'run_id' = r.id::text, false) "
    "       OR (wj.job_id IS NULL AND j.user_id::text = r.run_user "
    "           AND j.created_at >= r.created_at "
    "           AND j.payload->>'run_id' IS NULL "
    "           AND left(COALESCE(j.payload->>'kind', ''), 11) <> 'onboarding_')) "
    "  ORDER BY (COALESCE(j.id::text = wj.job_id, false) "
    "            OR COALESCE(j.payload->>'run_id' = r.id::text, false)) DESC, "
    "           j.created_at DESC LIMIT 1) ij ON true), "
    "job_items AS MATERIALIZED ("
    " SELECT x.id, x.kind, x.state, x.stage, x.capability, x.created_at, "
    " x.updated_at, x.ikind, x.model, x.worker_name, x.channel_id, "
    " (SELECT c2.display_name FROM creator_channels c2 "
    "  WHERE c2.id::text = x.channel_id) AS channel_name, "
    " (x.job_user = %(uid)s::text) AS mine, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = x.job_user AND dev.online) "
    "  AS device_online, "
    " EXISTS (SELECT 1 FROM dev WHERE dev.user_id::text = x.job_user) AS device_paired "
    " FROM (SELECT j.id, j.kind, j.state, j.stage, j.capability, j.created_at, "
    "  j.updated_at, j.payload->>'kind' AS ikind, j.payload->>'model' AS model, "
    "  wd.name AS worker_name, j.payload->>'channel_id' AS channel_id, "
    "  COALESCE(j.user_id::text, j.payload->>'user_id', pr.user_id::text, "
    "           sr.user_id::text, asg.user_id::text) AS job_user "
    "  FROM jobs j LEFT JOIN worker_devices wd ON wd.id = j.worker_device_id "
    "  LEFT JOIN projects pr ON pr.id::text = j.payload->>'project_id' "
    "  LEFT JOIN studio_recordings sr ON sr.id::text = j.payload->>'recording_id' "
    "  LEFT JOIN assignments asg ON asg.id::text = j.payload->>'assignment_id' "
    "  WHERE j.state IN ('queued', 'running') "
    # Hygiene: a job is live when it is recent, when it is demonstrably being
    # worked on, or when it belongs to an active run. An orphan that has sat
    # in the queue for hours is not "live execution".
    "  AND (j.created_at > now() - make_interval(mins => %(job_window)s) "
    "       OR (j.state = 'running' AND (j.capability IS NULL OR j.updated_at > "
    "           now() - make_interval(mins => %(job_window)s))) "
    "       OR COALESCE(j.payload->>'run_id', '') IN (SELECT id::text FROM runs)) "
    "  AND j.id NOT IN (SELECT inf_id FROM run_items WHERE inf_id IS NOT NULL) "
    "  AND NOT (j.kind IN ('research_topic.v2', 'research_topic') AND COALESCE(j.payload->>'run_id', '') "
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
    "  WHERE r.status IN ('done', 'partially_completed', 'budget_exhausted', 'failed', "
    "  'cancelled', 'interrupted') "
    f"  AND r.topic_id IS NOT NULL AND {_RUN_VISIBLE} "
    "  ORDER BY COALESCE(r.finished_at, r.created_at) DESC LIMIT %(recent)s) "
    " UNION ALL "
    " (SELECT i.id, 'idea', left(i.title, 160), i.channel_id, i.status, i.created_at, "
    "  NULL::uuid "
    f"  FROM video_ideas i WHERE {_IDEA_VISIBLE} "
    "  ORDER BY i.created_at DESC LIMIT %(recent)s) "
    " UNION ALL "
    # A generated script: the newest stored version of an idea whose script is
    # ready (first drafts included). When the pipeline fills the script in
    # place on a concept it saved earlier, the untouched candidate's last
    # change is that write.
    " (SELECT i.id, 'script', left(i.title, 160), i.channel_id, "
    "  'v' || GREATEST(COALESCE(i.current_version, 1), 1), "
    "  GREATEST(COALESCE((SELECT max(v.created_at) FROM video_idea_versions v "
    "    WHERE v.idea_id = i.id), i.created_at), "
    "   CASE WHEN i.status = 'candidate' AND i.approved_version IS NULL "
    "    AND i.assigned_at IS NULL THEN i.updated_at END) AS at, NULL::uuid "
    f"  FROM video_ideas i WHERE {_HAS_SCRIPT} AND i.status <> 'archived' "
    f"  AND {_IDEA_VISIBLE} "
    "  ORDER BY i.updated_at DESC NULLS LAST LIMIT %(recent)s) "
    " UNION ALL "
    # A production dossier / PDF leaves no row of its own: it is read from the
    # audit trail (one line per idea, the latest generation).
    " (SELECT i.id, 'dossier', left(i.title, 160), i.channel_id, "
    "  COALESCE('v' || NULLIF(a.meta->>'version', ''), 'pdf'), a.at, NULL::uuid "
    "  FROM (SELECT al.target_id, max(al.created_at) AS at, "
    "   (array_agg(al.meta ORDER BY al.created_at DESC))[1] AS meta "
    "   FROM audit_log al WHERE al.action = ANY(%(dossier_actions)s) "
    "   AND al.actor_id = %(uid)s::uuid "
    "   AND al.created_at > now() - interval '30 days' "
    "   GROUP BY al.target_id ORDER BY max(al.created_at) DESC LIMIT %(recent)s) a "
    "  JOIN video_ideas i ON i.id::text = a.target_id "
    f"  WHERE {_IDEA_VISIBLE}) "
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
    "  AND r.status IN ('done', 'partially_completed', 'budget_exhausted')) AS last_research_at, "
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
    "  AND n.status IN ('done', 'partially_completed', 'budget_exhausted', 'running', 'waiting') "
    "  AND (n.channel_id = r.channel_id "
    "       OR (r.channel_id IS NULL AND n.topic_id = r.topic_id))) "
    " ORDER BY r.created_at DESC, r.id DESC LIMIT 25) x) AS failed, "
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
           # Created OR changed since the cursor: a script that finished, a
           # claim that was resolved, an approval.
           "AND GREATEST(i.created_at, COALESCE(i.updated_at, i.created_at)) > "
           "%(cursor)s::timestamptz - make_interval(secs => %(overlap)s) "
           "ORDER BY i.created_at DESC, i.id DESC LIMIT %(activity_ideas)s")
    + " AS changed_ideas, "
    "(SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json) FROM ("
    " (SELECT r.id, CASE WHEN r.mode = 'deep' THEN 'deep_research' ELSE 'research' END "
    "  AS kind, COALESCE(t.name, 'Research') AS title, r.status, r.channel_id, "
    "  NULL::uuid AS idea_id, r.finished_at AS at, "
    "  (SELECT count(*) FROM video_ideas vi WHERE vi.run_id = r.id) AS ideas, "
    # Two scalars out of the stored result; the result body is never selected.
    "  (r.result->>'no_new_opportunities') AS no_new, "
    "  (r.result->>'no_new_reason') AS no_new_reason, "
    "  (SELECT c2.display_name FROM creator_channels c2 WHERE c2.id = r.channel_id) "
    "   AS channel_name "
    "  FROM research_runs r LEFT JOIN jobs rj ON rj.id = r.job_id "
    "  LEFT JOIN topics t ON t.id = r.topic_id "
    "  WHERE r.finished_at > %(cursor)s::timestamptz "
    "   - make_interval(secs => %(overlap)s) AND r.topic_id IS NOT NULL "
    "  AND r.status NOT IN ('running', 'waiting') "
    f"  AND {_RUN_VISIBLE} ORDER BY r.finished_at DESC LIMIT 10) "
    " UNION ALL "
    " (SELECT d.id, 'deep_research', i.title, d.status, i.channel_id, i.id, "
    "  d.finished_at, NULL::bigint, NULL::text, NULL::text, NULL::text "
    "  FROM deep_research_runs d JOIN video_ideas i ON i.id = d.idea_id "
    "  WHERE d.finished_at > %(cursor)s::timestamptz "
    f"   - make_interval(secs => %(overlap)s) AND {_IDEA_VISIBLE} "
    "  ORDER BY d.finished_at DESC LIMIT 10)) x) AS finished"
)


def _params(user: dict, **extra) -> dict:
    return {
        "uid": user["id"], "admin": user.get("role") == "admin",
        "gate": list(GATE_RESOLVING_ACTIONS), "online": ONLINE_SECONDS,
        "new_days": NEW_DAYS, "counter_keys": list(COUNTER_KEYS),
        "active": ACTIVE_LIMIT, "ideas": IDEAS_LIMIT,
        "recent": RECENT_LIMIT, "scan": ACTION_SCAN_LIMIT,
        "job_window": JOB_WINDOW_MINUTES, "overlap": CURSOR_OVERLAP_SECONDS,
        "activity_ideas": ACTIVITY_IDEAS_LIMIT,
        "dossier_actions": list(DOSSIER_ACTIONS),
        "script_not_ready": list(SCRIPT_PENDING + SCRIPT_FAILED), **extra,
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
            # A run that stopped before it finished can always be continued
            # from its last checkpoint (or started over if it never began).
            "resume": (
                {"method": "POST", "path": f"/me/research-runs/{row['id']}/resume",
                 "label": RESUME_LABEL.get(row.get("status"), "Resume")}
                if row["kind"] == "research_run" and row.get("status") in RESUME_LABEL
                else None
            ),
        })
    return out


RESUME_LABEL = {
    "interrupted": "Resume",
    "failed": "Retry",
    "budget_exhausted": "Continue",
    # Resume continues from the last checkpoint; it does not start over.
    "cancelled": "Resume",
}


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
    recent_items = _recent(_rows(_RECENT_COLS, recent))
    return {
        "generated_at": stamp,
        "cursor": stamp,
        "channels": _channels(_rows(_CHANNEL_COLS, channels)),
        "active": active,
        "ideas": [_summary(r, now) for r in _rows(_IDEA_COLS, ideas)],
        "recent": recent_items,
        "actions": build_actions(own_waiting, worker, failed, aggregates or {}, recent_items),
        "worker": worker,
    }


def split_changed(summaries: list[dict],
                  cursor: datetime.datetime | None) -> tuple[list[dict], list[dict]]:
    """(created since the cursor, changed since the cursor but older)."""
    if cursor is None:
        return [], []
    edge = cursor - datetime.timedelta(seconds=CURSOR_OVERLAP_SECONDS)
    new, updated = [], []
    for item in summaries:
        created = parse_cursor(str(item.get("created_at") or ""))
        (new if created is not None and created > edge else updated).append(item)
    return new, updated


def build_activity(user: dict, cursor: datetime.datetime | None) -> dict:
    # Without a cursor the poll reports only what is active now: it must never
    # degrade into a second full-state endpoint.
    (now, runs, jobs, deepens, worker_row, changed_ideas, finished) = _read(
        _ACTIVITY_SQL, _params(user, cursor=cursor or "infinity")
    )[0]
    done = [
        {
            "id": f["id"], "kind": f["kind"], "title": f.get("title"),
            "status": f.get("status"), "channel_id": f.get("channel_id"),
            "channel_name": f.get("channel_name"),
            # How many ideas the run saved, and whether the run itself recorded
            # that it found nothing new. `None` = not recorded, never assumed.
            "ideas": int(f["ideas"]) if f.get("ideas") is not None else None,
            "no_new_opportunities": (
                str(f["no_new"]).lower() == "true" if f.get("no_new") is not None
                else None
            ),
            "no_new_reason": f.get("no_new_reason"),
            "href": (
                f"/research/ideas/{f['idea_id']}" if f.get("idea_id")
                else f"/channels/{f['channel_id']}" if f.get("channel_id")
                else "/research"
            ),
        }
        for f in sorted(finished, key=lambda f: f.get("at") or "", reverse=True)
    ]
    new_ideas, updated_ideas = split_changed(
        [_summary(r, now) for r in _rows(_IDEA_COLS, changed_ideas)], cursor
    )
    return {
        "cursor": _iso(now),
        "changed": bool(new_ideas or updated_ideas or done),
        "active": _active({"runs": runs, "jobs": jobs, "deepens": deepens})[0],
        # Created since the cursor, newest first.
        "new_ideas": new_ideas,
        # Already known to the client but changed since (script finished or
        # failed, claims resolved, approved): merge by id, keep position.
        "updated_ideas": updated_ideas,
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

    Call after a write that should show immediately. The TTL already bounds
    staleness to a few seconds, so a missing call is a short delay, not a bug.
    Hooks other modules should call (all take the acting user's id):
      ideas.py              approve / reject (PATCH status), assign, regenerate,
                            PDF generated
      channel_research.py   research start, run cancel
      intelligence.py       each idea saved, each script ready/failed, run finish
      creators.py           channel create / update / refresh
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


@router.post("/dashboard/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request):
    """Cancel the caller's OWN queued inference job.

    Owner-scoped: another user's job does not exist here, admin or not. A
    queued job is never started; a running one is stopped on the device at its
    next live-output post (the device gets 409 and closes the model stream).
    A run that was waiting on the job sees it as a failed inference, exactly
    as if the model had failed; nothing is fabricated in its place.
    """
    user = current_user(request)
    try:
        job_id = str(uuid.UUID(job_id))
    except ValueError:
        raise HTTPException(404, "job not found")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE jobs SET state = 'failed', error = 'cancelled by the user', "
                "lease_expires_at = NULL, updated_at = now() WHERE id = %s AND user_id = %s "
                "AND kind = ANY(%s) AND state IN ('queued', 'running') RETURNING id",
                (job_id, user["id"], list(INFERENCE_JOB_KINDS)),
            )
            done = cur.fetchone() is not None
            state = None
            if not done:
                cur.execute(
                    "SELECT state FROM jobs WHERE id = %s AND user_id = %s "
                    "AND kind = ANY(%s)",
                    (job_id, user["id"], list(INFERENCE_JOB_KINDS)),
                )
                row = cur.fetchone()
                if row is None:
                    raise HTTPException(404, "job not found")
                state = row[0]
    if not done:
        return {"ok": False, "status": state}
    audit(user["id"], "job.cancel", "job", job_id, {})
    invalidate(user["id"])
    return {"ok": True, "status": "cancelled"}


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
    # Explicit archive view: only what the creator (or retention) archived.
    "archived": "i.status = 'archived'",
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
    items = [_summary(r, now) for r in page]
    # The creator's reaction travels with each idea, so every surface that
    # shows an idea (Ideas, channel home, search) agrees without a second call.
    try:
        from . import creators

        prefs = (creators.get_profile(user["id"]) or {}).get("preferences") or {}
        reactions = prefs.get("reactions") or {}
        for item in items:
            item["reaction"] = reactions.get(item["id"])
    except Exception:  # noqa: BLE001 - a reaction is optional, never a failed feed
        pass
    return {"items": items, "next_before": next_before}
