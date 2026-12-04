"""Honest projection of pipelines that actually exist in Clipdesk.

This is not a second executor. It catalogs real job kinds, stages and
capabilities already wired through research_worker, worker_protocol,
intelligence, onboarding and personalization.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import db
from .research_worker import JOB_CONTRACT_VERSION, KIND_DEEPEN, KIND_TOPIC
from .intelligence import STAGES
from .users import current_user
from .worker_protocol import CAPABILITIES

router = APIRouter(tags=["pipelines"])


def _job_kinds() -> dict:
    """Real job-kind stamps from the modules that own them, with safe defaults."""
    kinds: dict = {"lab": "lab_invent.v1", "intel": "intel_competitors.v1"}
    try:
        from .invention import KIND_LAB

        kinds["lab"] = KIND_LAB
    except Exception:
        pass
    try:
        from .competitor_intel import KIND as INTEL_KIND

        kinds["intel"] = INTEL_KIND
    except Exception:
        pass
    return kinds


_KINDS = _job_kinds()
invention_KIND_LAB = _KINDS["lab"]
intel_KIND = _KINDS["intel"]

# Logical workflows requested by Channel Intelligence Studio V2.
# status reflects implementation truth, not aspiration.
CATALOG = (
    {
        "id": "CHANNEL_INTELLIGENCE",
        "label": "Channel intelligence / onboarding",
        "status": "AVAILABLE",
        "trigger": "Wizard niches, questions, scenarios, persona",
        "input": "Category, niches, answers, optional public channel",
        "output": "Versioned persona + strategy draft",
        "required_worker": "Local device for AI enrichment (curated fallback without)",
        "required_model": "TEXT_INFERENCE / CREATIVE_INFERENCE",
        "stages": [
            "onboarding_niches",
            "onboarding_questions",
            "onboarding_scenarios",
            "onboarding_persona",
        ],
        "job_kinds": [
            "onboarding_niches",
            "onboarding_questions",
            "onboarding_scenarios",
            "onboarding_persona",
        ],
        "dependencies": ["creator_channels", "onboarding_drafts"],
    },
    {
        "id": "TOPIC_DISCOVERY",
        "label": "Topic discovery",
        "status": "AVAILABLE",
        "trigger": "Manual interests + curated suggest; AI topic discovery bounded (partial)",
        "input": "Channel persona, niches, interests",
        "output": "channel_interests (+ optional topics rows)",
        "required_worker": "None for curated suggest",
        "required_model": "Optional TEXT_INFERENCE for future AI suggest",
        "stages": ["suggest", "save_interest", "ensure_topic"],
        "job_kinds": [],
        "dependencies": ["channel_interests", "topics"],
        "notes": "Curated POST /interests/suggest exists. Bounded AI topic discovery for existing channels is not a separate executor yet.",
    },
    {
        "id": "RESEARCH",
        "label": "Channel topic research",
        "status": "AVAILABLE",
        "trigger": "POST /me/channels/{id}/research (quick/daily/deep/more)",
        "input": "Interest/topic, mode, optional feedback steer",
        "output": "research_runs + evidence + ideas",
        "required_worker": "API_RESEARCH runner; local device when RemotePending",
        "required_model": "TEXT_INFERENCE / CREATIVE_INFERENCE on device",
        "stages": list(STAGES),
        "job_kinds": [KIND_TOPIC],
        "dependencies": [
            "topics", "research_runs", "research_execution_events", "jobs",
            "socialcrawl (primary multi search when enabled)",
        ],
        "notes": "SocialCrawl /v1/search/multi is the primary social/web provider when enabled; "
                 "native YouTube/Reddit/Brave remain optional fallbacks. Hacker News stays excluded.",
    },
    {
        "id": "CREATIVE_IDEATION",
        "label": "Creative ideation",
        "status": "AVAILABLE",
        "trigger": "Internal stage of RESEARCH (ideate/angle/gate)",
        "input": "Evidence clusters + channel brief + preference boost",
        "output": "Qualified video concepts",
        "required_worker": "Same as RESEARCH",
        "required_model": "CREATIVE_INFERENCE preferred",
        "stages": ["ideate", "angle", "gate"],
        "job_kinds": [KIND_TOPIC, KIND_DEEPEN],
        "dependencies": ["RESEARCH"],
        "notes": "Projection of RESEARCH stages — not a separate queue kind.",
    },
    {
        "id": "SCRIPT_GENERATION",
        "label": "Script generation",
        "status": "AVAILABLE",
        "trigger": "RESEARCH script stage or POST /ideas/{id}/regenerate",
        "input": "Approved concept + evidence",
        "output": "Spoken script versions on video_ideas",
        "required_worker": "Local device for model",
        "required_model": "CREATIVE_INFERENCE / TEXT_INFERENCE",
        "stages": ["script", "validate"],
        "job_kinds": [KIND_TOPIC, "TEXT_INFERENCE", "CREATIVE_INFERENCE"],
        "dependencies": ["video_ideas", "video_idea_versions"],
    },
    {
        "id": "CLAIM_VALIDATION",
        "label": "Claim validation",
        "status": "AVAILABLE",
        "trigger": "validate stage + editorial review routes",
        "input": "Script claims + evidence ids",
        "output": "Claim resolutions / review state",
        "required_worker": "Optional local AI for review",
        "required_model": "TEXT_INFERENCE",
        "stages": ["validate"],
        "job_kinds": [KIND_TOPIC],
        "dependencies": ["claim_resolutions"],
    },
    {
        "id": "PRODUCTION_DOSSIER",
        "label": "Production dossier",
        "status": "AVAILABLE",
        "trigger": "Idea detail / publishing package / assignment",
        "input": "Approved idea + script",
        "output": "Dossier / PDF / assignment package",
        "required_worker": "None",
        "required_model": "None",
        "stages": ["package"],
        "job_kinds": [],
        "dependencies": ["video_ideas", "production assignment"],
    },
    {
        "id": "TRANSCRIPTION",
        "label": "Transcription",
        "status": "AVAILABLE",
        "trigger": "Media / studio jobs",
        "input": "Recording asset",
        "output": "Transcript",
        "required_worker": "Paired device with TRANSCRIPTION",
        "required_model": "Whisper / MLX as configured",
        "stages": ["transcribe"],
        "job_kinds": ["TRANSCRIPTION"],
        "dependencies": ["worker_protocol"],
    },
    {
        "id": "CLIP_DISCOVERY",
        "label": "Clip discovery",
        "status": "AVAILABLE",
        "trigger": "Studio / pipeline media lane",
        "input": "Transcript + video",
        "output": "Clip candidates",
        "required_worker": "Device / host bridge",
        "required_model": "Optional vision",
        "stages": ["detect", "score"],
        "job_kinds": [],
        "dependencies": ["pipeline", "clips"],
        "notes": "Uses media pipeline tables, not research_topic.v2.",
    },
    {
        "id": "VIDEO_RENDER",
        "label": "Video render",
        "status": "AVAILABLE",
        "trigger": "Render jobs from studio",
        "input": "Clip / long-form assembly",
        "output": "Rendered media",
        "required_worker": "Device / host",
        "required_model": "None",
        "stages": ["render"],
        "job_kinds": [],
        "dependencies": ["pipeline"],
    },
    {
        "id": "PREFERENCE_LEARNING",
        "label": "Preference learning",
        "status": "AVAILABLE",
        "trigger": "POST /ideas/{id}/feedback",
        "input": "Rejection reason / signals",
        "output": "Bounded creator_profiles.preferences + ranking_boost",
        "required_worker": "None",
        "required_model": "None",
        "stages": ["apply_feedback", "ranking_boost"],
        "job_kinds": [],
        "dependencies": ["personalization", "creator_profiles"],
        "notes": "Strategy evolution proposals from learning are not implemented yet.",
    },
    {
        "id": "CREATIVE_LAB",
        "label": "Creative invention lab",
        "status": "AVAILABLE",
        "trigger": "POST /lab/invent (topic, optional steer)",
        "input": "Channel evidence + prior concepts to avoid",
        "output": "4-5 qualified concepts with mechanism, humor, twist and payoff",
        "required_worker": "Local device for model inference",
        "required_model": "CREATIVE_INFERENCE",
        "stages": ["invent", "critique", "select"],
        "job_kinds": [invention_KIND_LAB],
        "dependencies": ["topics", "lab_runs", "lab_concepts", "RESEARCH"],
        "notes": "Deterministic breadth/duplication gates run before the critic; "
                 "an empty or all-rejected pool is reported as failed, not as zero ideas.",
    },
    {
        "id": "STORYTREATMENT",
        "label": "Storytelling treatment and scene plan",
        "status": "AVAILABLE",
        "trigger": "POST /story/treatment {idea_id}",
        "input": "Approved idea + its saved script version",
        "output": "Title/thumbnail alternatives, humor beats, scene-by-scene plan",
        "required_worker": "Local device for model inference",
        "required_model": "CREATIVE_INFERENCE",
        "stages": ["treatment"],
        "job_kinds": [],
        "dependencies": ["video_ideas", "story_treatments"],
    },
    {
        "id": "PRODUCTION_BOOK",
        "label": "Production book PDF",
        "status": "AVAILABLE",
        "trigger": "GET /production/book/{idea_id}",
        "input": "Saved idea + script version + claims + sources",
        "output": "Version-bound production PDF, recording script, editing handoff",
        "required_worker": "None",
        "required_model": "None",
        "stages": ["book"],
        "job_kinds": [],
        "dependencies": ["story_treatments", "claim_resolutions"],
        "notes": "Reflects the exact saved version; never regenerates AI content at export.",
    },
    {
        "id": "COMPETITOR_INTEL",
        "label": "Competitor intelligence and audience problems",
        "status": "AVAILABLE",
        "trigger": "GET /intel/competitors, GET /intel/audience-problems",
        "input": "Stored evidence + permitted reference channels",
        "output": "Editorial profiles, audience problem map",
        "required_worker": "API_RESEARCH runner",
        "required_model": "Optional TEXT_INFERENCE for phrasing",
        "stages": ["profiles", "problems"],
        "job_kinds": [intel_KIND],
        "dependencies": ["references", "research_runs"],
        "notes": "Never invents CTR, retention, revenue or audience overlap; those stay null.",
    },
    {
        "id": "ASSISTANT",
        "label": "Assistant chat (every page)",
        "status": "AVAILABLE",
        "trigger": "POST /assistant/chat",
        "input": "Message + page context",
        "output": "Reply + real action (add topic, start research, record feedback)",
        "required_worker": "None for actions; local device for a model answer",
        "required_model": "Optional TEXT_INFERENCE",
        "stages": ["intent", "act", "reply"],
        "job_kinds": [],
        "dependencies": ["assistant_threads", "creative_signals"],
        "notes": "Every action is re-checked server-side; an unavailable model is "
                 "reported, never answered from memory.",
    },
    {
        "id": "RESEARCH_DEEPEN",
        "label": "Idea deepen / research more (idea)",
        "status": "AVAILABLE",
        "trigger": "POST /ideas/{id}/deepen",
        "input": "Existing idea + evidence",
        "output": "deep_research_runs + improved concept/script",
        "required_worker": "API_RESEARCH + device when needed",
        "required_model": "CREATIVE_INFERENCE",
        "stages": ["deepen"],
        "job_kinds": [KIND_DEEPEN],
        "dependencies": ["deep_research_runs", "RESEARCH"],
    },
)


def _counts_for_kinds(kinds: list[str]) -> dict:
    if not kinds:
        return {
            "queued": 0,
            "running": 0,
            "failed_recent": 0,
            "done_recent": 0,
            "last_success_at": None,
            "last_failure_at": None,
            "current": [],
        }
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT state, count(*)::int
                  FROM jobs
                 WHERE kind = ANY(%s)
                   AND state IN ('queued', 'running')
                 GROUP BY state
                """,
                (kinds,),
            )
            by_state = {row[0]: row[1] for row in cur.fetchall()}
            cur.execute(
                """
                SELECT id::text, kind, state, locked_by, updated_at
                  FROM jobs
                 WHERE kind = ANY(%s) AND state = 'running'
                 ORDER BY updated_at DESC
                 LIMIT 5
                """,
                (kinds,),
            )
            current = [
                {
                    "id": r[0],
                    "kind": r[1],
                    "state": r[2],
                    "locked_by": r[3],
                    "updated_at": r[4].isoformat() if r[4] else None,
                }
                for r in cur.fetchall()
            ]
            cur.execute(
                """
                SELECT max(updated_at) FILTER (WHERE state = 'done'),
                       max(updated_at) FILTER (WHERE state = 'failed'),
                       count(*) FILTER (
                         WHERE state = 'failed'
                           AND updated_at > now() - interval '24 hours'
                       )::int,
                       count(*) FILTER (
                         WHERE state = 'done'
                           AND updated_at > now() - interval '24 hours'
                       )::int
                  FROM jobs
                 WHERE kind = ANY(%s)
                """,
                (kinds,),
            )
            last_ok, last_fail, fail_n, done_n = cur.fetchone()
    return {
        "queued": by_state.get("queued", 0),
        "running": by_state.get("running", 0),
        "failed_recent": fail_n or 0,
        "done_recent": done_n or 0,
        "last_success_at": last_ok.isoformat() if last_ok else None,
        "last_failure_at": last_fail.isoformat() if last_fail else None,
        "current": current,
    }


def _live_status(base: str, counts: dict) -> str:
    if counts.get("running"):
        return "RUNNING"
    if counts.get("queued"):
        return "WAITING"
    if base == "UNIMPLEMENTED":
        return "UNIMPLEMENTED"
    if base == "DISABLED":
        return "DISABLED"
    return base


@router.get("/pipelines")
def list_pipelines(request: Request):
    """Catalog of real pipelines for the Pipeline Center."""
    current_user(request)
    items = []
    for entry in CATALOG:
        kinds = list(entry.get("job_kinds") or [])
        counts = _counts_for_kinds(kinds)
        status = _live_status(entry["status"], counts)
        items.append(
            {
                **entry,
                "status": status,
                "contract_version": JOB_CONTRACT_VERSION if any(
                    k in (KIND_TOPIC, KIND_DEEPEN) for k in kinds
                ) else None,
                "execution": counts,
            }
        )
    return {
        "items": items,
        "contract_version": JOB_CONTRACT_VERSION,
        "capabilities": list(CAPABILITIES),
        "research_stages": list(STAGES),
        # Real skill versions and counters, read from the same registry the
        # Settings skill page uses — never a second copy of the truth.
        "skills": _skills_brief(),
    }


def _skills_brief() -> dict:
    try:
        from .skill_registry import registry

        entries = registry()
    except Exception:
        return {"items": [], "counts": {"total": 0, "active": 0, "missing": 0}}
    return {
        "items": [
            {
                "id": entry["id"],
                "name": entry["name"],
                "version": entry["version"],
                "status": entry["status"],
                "model": entry.get("model"),
                "stats": entry.get("stats") or {},
            }
            for entry in entries
        ],
        "counts": {
            "total": len(entries),
            "active": sum(1 for e in entries if e["status"] == "ACTIVE"),
            "missing": sum(1 for e in entries if e["status"] == "MISSING"),
        },
    }
