"""The production dossier: one practical document per approved opportunity.

Every section is assembled from persisted records — the opportunity, its concept,
its script version, its validated claims and its channel persona. Nothing here
invents a production step the research did not support. A dossier is a snapshot:
the caller passes the exact idea and script version it wants documented.
"""
from __future__ import annotations

import html

from . import creative, ideas as idea_store


def production_integrity(idea: dict) -> dict:
    from .production import integrity  # late: production imports ideas

    return integrity(idea)


def build(idea: dict, *, channel: dict | None = None,
          creator: dict | None = None, records: list[dict] | None = None,
          assignee: dict | None = None) -> dict:
    """Return the ten production-dossier sections for one opportunity."""
    script = idea.get("script") or {}
    concept = idea.get("concept") or {}
    claims = idea.get("claims") or []
    qualification = idea.get("qualification") or {}
    editorial = idea.get("editorial") or {}
    narrative = script.get("narrative") or []
    sources = idea.get("sources") or []
    records = records or []
    by_url = {r.get("source_url"): r for r in records}

    evidence_lines = []
    for url in sources[:8]:
        record = by_url.get(url) or {}
        # YouTube titles can carry HTML entities (&#39;); show the real character.
        title = html.unescape(record.get("title") or "") or url
        evidence_lines.append({"title": title, "url": url,
                               "published_at": record.get("published_at"),
                               "retrieved_at": record.get("retrieved_at")})

    unresolved = [
        c for c in claims
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
    ]
    verified = [
        c for c in claims
        if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED")
    ]
    experiment_status = concept.get("experiment_status") or "PROPOSED_EXPERIMENT"
    outcome_pending = creative.outcome_pending(idea)

    return {
        "version": idea.get("current_version"),
        "script_version": idea.get("current_version"),
        "approval_current": idea_store.approval_is_current(idea),
        "readiness": idea_store.readiness(idea),
        "integrity": production_integrity(idea),
        "generated_from": {
            "idea_id": idea.get("id"),
            "run_id": idea.get("run_id"),
            "opportunity_type": idea.get("opportunity_type"),
            "classification": qualification.get("classification"),
        },
        "executive_brief": {
            "title": idea.get("title"),
            "channel": (channel or {}).get("display_name"),
            "format": idea.get("platform"),
            "target_duration": script.get("estimated_minutes"),
            "production_effort": script.get("production_effort"),
            "audience": idea.get("audience"),
            "objective": concept.get("viewer_transformation")
            or idea.get("promise"),
        },
        "why_this_video": {
            "audience_problem": concept.get("audience_problem"),
            "premise": concept.get("premise"),
            "why_now": idea.get("why_now"),
            "differentiation": concept.get("unique_contribution"),
            "creator_fit": (creator or {}).get("expertise"),
            "expected_viewer_value": idea.get("promise"),
            "evidence": evidence_lines,
            "editorial": {
                "score": editorial.get("score"),
                "coverage": editorial.get("coverage"),
                "uncertainty": editorial.get("uncertainty"),
                "verdict": editorial.get("verdict"),
            },
            "competing_angles": idea.get("angles") or [],
        },
        "creative_direction": {
            "premise": concept.get("premise"),
            "experiment_status": experiment_status,
            "outcome_pending": outcome_pending,
            "hook": script.get("hook") or idea.get("hook"),
            "alternative_hooks": script.get("alternative_hooks") or [],
            "narrative": [
                {
                    "beat": b.get("beat"),
                    "narration": b.get("narration"),
                    "visual": b.get("visual"),
                    "duration_seconds": b.get("duration_seconds"),
                }
                for b in narrative
            ],
            "visual_concept": concept.get("demonstration"),
            "viewer_payoff": script.get("payoff"),
        },
        "recording_script": {
            "hook": script.get("hook"),
            "beats": [
                {
                    "beat": b.get("beat"),
                    "narration": b.get("narration"),
                    "visual": b.get("visual"),
                    "duration_seconds": b.get("duration_seconds"),
                }
                for b in narrative
            ],
            "payoff": script.get("payoff"),
            "delivery_notes": (
                "Spoken material only; read naturally and keep each beat to one "
                "idea. Emphasise the demonstration steps."
            ),
        },
        "shot_list": script.get("shot_list") or [],
        "preparation": {
            "demo_requirements": script.get("demo_requirements") or [],
            "broll_requirements": script.get("broll_requirements") or [],
            "software": _software(concept, narrative),
            "hardware": (creator or {}).get("equipment"),
            "setup_checklist": [
                "Audio device tested",
                "Video source selected",
                "Storage available",
                "Demonstration assets prepared",
            ],
        },
        "packaging": {
            "title": idea.get("title"),
            "alternative_titles": script.get("alternative_titles") or [],
            "thumbnail_concept": script.get("thumbnail_concept"),
            "description_draft": _description(idea, script),
        },
        "fact_checking": {
            "verified_claims": [
                {"text": c.get("text"), "status": c.get("status"),
                 "source_ids": c.get("source_ids") or []}
                for c in verified
            ],
            "unresolved_claims": [
                {"text": c.get("text"), "status": c.get("status"),
                 "reason": c.get("reason")}
                for c in unresolved
            ],
            "creator_verification_required": bool(unresolved) or outcome_pending,
            "experiment_status": experiment_status,
            "outcome_pending": outcome_pending,
            "note": (
                "This concept asserts an experiment result that has not been run "
                "and confirmed. Record the actual measured outcome before "
                "publishing; do not present the proposed result as fact."
                if outcome_pending else
                "Unresolved claims must be corrected, removed or explicitly "
                "acknowledged before publication."
                if unresolved else
                "Every claim is bound to the stored script version and its "
                "validated evidence."
            ),
        },
        "editing_instructions": {
            "narrative_structure": [
                b.get("beat") for b in narrative
            ],
            "important_moments": [
                b.get("visual") for b in narrative if b.get("visual")
            ],
            "captions": "English and Urdu captions; keep them inside the safe margins.",
            "visual_rhythm": "Cut on the demonstration; hold on the visible result.",
            "shorts": "The hook and the payoff can be cut as a standalone Short.",
        },
        "delivery_requirements": {
            "output_format": "H.264 MP4, 1080x1920 for Shorts / 1920x1080 for long-form",
            "file_naming": f"{_slug(idea.get('title'))}-v{idea.get('current_version')}.mp4",
            "submission": "Attach the recording to the production project, then mark it recorded.",
            "assignee": (assignee or {}).get("display_name"),
            "due_date": (assignee or {}).get("due_date"),
        },
    }


def _software(concept: dict, narrative: list[dict]) -> list[str]:
    """Derive the software a demonstration needs from the script itself."""
    text = " ".join(
        [concept.get("demonstration") or ""]
        + [b.get("visual") or "" for b in narrative]
    ).lower()
    found = []
    for tool in ("django", "python", "docker", "postgres", "sqlite", "git",
                 "node", "react", "ffmpeg", "obs", "basedpyright", "gunicorn"):
        if tool in text and tool not in found:
            found.append(tool)
    return found


def _description(idea: dict, script: dict) -> str:
    lines = [script.get("payoff") or idea.get("promise") or ""]
    titles = script.get("alternative_titles") or []
    if titles:
        lines.append("Also in this video: " + titles[0])
    return "\n".join(line for line in lines if line)


def _slug(text: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60] or "video"
