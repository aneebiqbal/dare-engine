"""The production dossier: one practical document per approved opportunity.

Every section is assembled from persisted records — the opportunity, its concept,
its script version, its validated claims and its channel persona. Nothing here
invents a production step the research did not support. A dossier is a snapshot:
the caller passes the exact idea and script version it wants documented.

Spoken narration and recording directions are separate objects. The PDF prints
one, then the other, so a creator never reads a camera note as a line to say.
"""
from __future__ import annotations

import html

from . import creative, ideas as idea_store


def production_integrity(idea: dict) -> dict:
    from .production import integrity  # late: production imports ideas

    return integrity(idea)


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _on_screen(beat: dict) -> str:
    """On-screen text only when the saved beat actually carries it."""
    for key in ("on_screen", "on_screen_text", "overlay"):
        text = _text(beat.get(key))
        if text:
            return text
    return ""


def _thumb_row(title: str | None, concept: str, *, extra: dict | None = None) -> dict:
    extra = extra or {}
    return {
        "title": _text(extra.get("title")) or title,
        "concept": concept,
        "composition": _text(extra.get("composition")),
        "focal_point": _text(extra.get("focal_point")),
        "contrast": _text(extra.get("contrast")),
        "text": _text(extra.get("text") or extra.get("on_screen_text")),
    }


def _thumbnails(idea: dict, script: dict) -> list[dict]:
    """Saved thumbnail directions. A plain string stays a plain concept."""
    rows: list[dict] = []
    raw = script.get("thumbnail_concepts")
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                concept = _text(item.get("concept") or item.get("on_screen")
                                or item.get("thumbnail"))
                row = _thumb_row(idea.get("title"), concept, extra=item)
                if any(row.get(k) for k in ("concept", "composition", "focal_point",
                                            "contrast", "text")):
                    rows.append(row)
            elif isinstance(item, str) and item.strip():
                rows.append(_thumb_row(idea.get("title"), item.strip()))
    if not rows:
        concept = _text(script.get("thumbnail_concept") or idea.get("thumbnail_concept"))
        if concept:
            rows.append(_thumb_row(idea.get("title"), concept))
    return rows


def _shorts(script: dict) -> list[dict]:
    """Exact saved Shorts. Nothing is cut from the script at export time."""
    out = []
    for item in script.get("shorts") or []:
        if not isinstance(item, dict):
            continue
        out.append({
            "title": item.get("title"),
            "hook": item.get("hook"),
            "from_beat": item.get("from_beat"),
            "script": item.get("script"),
        })
    return out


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
    from .production import SETUP_ITEMS  # same four checks the recording plan prints

    saved_description = _text(script.get("publishing_description"))
    spoken = [
        {
            "beat": b.get("beat"),
            "narration": b.get("narration"),
            "duration_seconds": b.get("duration_seconds"),
        }
        for b in narrative if isinstance(b, dict)
    ]
    directions = [
        {
            "beat": b.get("beat"),
            "visual": b.get("visual"),
            "duration_seconds": b.get("duration_seconds"),
            "on_screen": _on_screen(b),
        }
        for b in narrative if isinstance(b, dict)
    ]
    prep_items = [p.strip() for p in script.get("recording_prep") or []
                  if isinstance(p, str) and p.strip()]
    shorts = _shorts(script)

    # round4/I: contract-#5 scenes (or the beats read as scenes), the
    # contract-#4 creative fields and the equipment checklist, all verbatim.
    from .recording import normalize_scenes

    scene_source, scenes = normalize_scenes(script)
    production_effort = concept.get("production_effort")
    if not isinstance(production_effort, dict):
        production_effort = {"level": production_effort or script.get("production_effort"),
                             "why": None}
    packaging_alternatives = []
    for item in concept.get("packaging") or []:
        if isinstance(item, dict) and _text(item.get("title")):
            thumb = item.get("thumbnail") if isinstance(item.get("thumbnail"), dict) else {}
            packaging_alternatives.append({
                "title": _text(item.get("title")),
                "composition": _text(thumb.get("composition")),
                "focal_point": _text(thumb.get("focal_point")),
                "contrast": _text(thumb.get("contrast")),
                "text": _text(thumb.get("text")),
                "curiosity": _text(thumb.get("curiosity")),
            })
    software = _software(concept, narrative)
    equipment = [
        {"item": "Camera or screen recorder", "detail": None},
        {"item": "Microphone", "detail": None},
    ]
    hardware = (creator or {}).get("equipment")
    if isinstance(hardware, list):
        equipment = [{"item": _text(h) if isinstance(h, str) else str(h), "detail": "from your profile"}
                     for h in hardware if h] or equipment
    elif _text(hardware):
        equipment = [{"item": _text(hardware), "detail": "from your profile"}]
    resources = [r.strip() for r in concept.get("required_resources") or []
                 if isinstance(r, str) and r.strip()]

    return {
        "version": idea.get("current_version"),
        "language": idea.get("language"),
        "scene_source": scene_source,
        "scenes": scenes,
        "concept_direction": {
            "premise_sentence": _text(concept.get("premise_sentence")),
            "target_audience": _text(concept.get("target_audience")),
            "reason_to_watch": _text(concept.get("reason_to_watch")),
            "original_contribution": _text(concept.get("original_contribution")
                                           or concept.get("unique_contribution")),
            "mechanism": _text(concept.get("mechanism")),
            "humor_mechanism": _text(concept.get("humor_mechanism")),
            "twist": _text(concept.get("twist")),
            "visual_direction": _text(concept.get("visual_direction")),
            "viewer_payoff": _text(concept.get("viewer_payoff")),
            "production_effort": production_effort,
            "exploratory": bool(concept.get("exploratory")),
        },
        "equipment": {
            "hardware": equipment,
            "software": software,
            "resources": resources,
        },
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
            "audience": idea.get("audience") or script.get("audience"),
            "objective": concept.get("viewer_transformation")
            or idea.get("promise"),
            "viewer_promise": idea.get("promise") or concept.get("viewer_transformation"),
            # The stored premise is the click reason; why_keep_watching is the
            # reason to stay. Neither is rewritten at export.
            "why_click": concept.get("premise"),
            "why_continue": concept.get("why_keep_watching"),
            "opening_hook": script.get("hook") or idea.get("hook"),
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
                for b in narrative if isinstance(b, dict)
            ],
            "visual_concept": concept.get("demonstration"),
            "viewer_payoff": script.get("payoff"),
        },
        # Narration only. Recording notes live on recording_directions.
        "spoken_script": {
            "hook": script.get("hook") or idea.get("hook"),
            "lines": spoken,
            "payoff": script.get("payoff"),
        },
        "recording_directions": {"scenes": directions},
        "recording_script": {
            "hook": script.get("hook"),
            "beats": [
                {
                    "beat": b.get("beat"),
                    "narration": b.get("narration"),
                    "visual": b.get("visual"),
                    "duration_seconds": b.get("duration_seconds"),
                    "on_screen": _on_screen(b),
                }
                for b in narrative if isinstance(b, dict)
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
            # Saved shoot prep, verbatim. The four standard checks stay a
            # separate list so the recording plan and the PDF match.
            "recording_prep": prep_items,
            "setup_checklist": list(SETUP_ITEMS),
        },
        "packaging": {
            "title": idea.get("title"),
            "alternative_titles": script.get("alternative_titles") or [],
            "thumbnail_concept": script.get("thumbnail_concept") or idea.get("thumbnail_concept"),
            "thumbnails": _thumbnails(idea, script),
            "description_draft": saved_description or _description(idea, script),
            "description_saved": bool(saved_description),
            "shorts": shorts,
            "alternatives": packaging_alternatives,
        },
        "fact_checking": {
            "verified_claims": [
                {"text": c.get("text"), "status": c.get("status"),
                 "source_ids": c.get("source_ids") or [],
                 "reason": c.get("reason")}
                for c in verified
            ],
            "unresolved_claims": [
                {"text": c.get("text"), "status": c.get("status"),
                 "reason": c.get("reason"),
                 "source_ids": c.get("source_ids") or []}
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
                b.get("beat") for b in narrative if isinstance(b, dict)
            ],
            "important_moments": [
                b.get("visual") for b in narrative
                if isinstance(b, dict) and b.get("visual")
            ],
            "captions": "English and Urdu captions; keep them inside the safe margins.",
            "visual_rhythm": "Cut on the demonstration; hold on the visible result.",
            "shorts": (
                "Saved Shorts are listed in the publishing section."
                if shorts else
                "No Short is saved on this script version."
            ),
            "potential_shorts": shorts,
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
